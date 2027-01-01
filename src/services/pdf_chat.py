"""PDF Chat 服务 - PDF实时问答核心功能

提供PDF上传、索引构建和RAG增强问答能力。
"""

import asyncio
import base64
import json
import logging
import re
import time
from collections import OrderedDict
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import AsyncGenerator, Optional
import uuid
import numpy as np

logger = logging.getLogger(__name__)

# 对话线程默认标题（自动命名只在标题仍为默认时触发）
DEFAULT_THREAD_TITLES = {"新对话", "新会话", "New Conversation", "New Chat"}

from src.config import get_settings
from src.models.pdf_chat import (
    MAX_SELECTION_RADIUS,
    QUOTE_RADIUS,
    PDFChatSession,
    PDFChatMessage,
    PDFChatSessionInfo,
    SelectionContext,
    SelectionWindow,
    SelectionType,
    QueryIntent,
    AnswerCitation,
    generate_session_id,
    generate_message_id,
)
from src.services.database import get_database
from src.services.document_library import parse_tags as _parse_session_tags
from src.services.rag import (
    EmbeddingService,
    VectorIndex,
    get_embedding_service,
)
from src.services.llm import get_llm_service
from src.services.kb_tool import is_kb_tool, parse_kb_citations
from src.services.chat_generation import (
    LLM_FAILURE_MARKER,
    ChatGenerationMixin,
    GenerationOptions,
    _normalize_reasoning_effort,
)
from src.services.pdf_selection import (
    locate_selection, quick_ask_prompts, quote_page_ranges, select_context, selection_excerpt,
    standalone_passage,
)


def _image_data_url(data: str | None, mime: str, path: str | None = None) -> str:
    """Accept raw uploads and older PDF previews, then emit one canonical image URL."""
    if data:
        data = data.strip()
        if data[:5].lower() == "data:":
            header, _, data = data.partition(",")
            if not header.lower().endswith(";base64"):
                raise ValueError("Expected a base64 image")
            mime = header[5:].split(";", 1)[0]
        data = "".join(data.split())
        base64.b64decode(data, validate=True)
    elif path:
        data = base64.b64encode(Path(path).read_bytes()).decode("ascii")

    mime = (mime or "image/png").split(";", 1)[0].strip().lower()
    if not data or not re.fullmatch(r"image/[\w.+-]+", mime, re.ASCII):
        raise ValueError("Invalid image attachment")
    return f"data:{mime};base64,{data}"


# 单机阅读场景下限制两类大对象的常驻数量。淘汰的文档下次使用时按需重建。
_DOCUMENT_CACHE_SIZE = 8


def _remember_document(cache: OrderedDict, session_id: str, value) -> None:
    cache[session_id] = value
    cache.move_to_end(session_id)
    if len(cache) > _DOCUMENT_CACHE_SIZE:
        cache.popitem(last=False)


def _resolve_regenerate_reasoning_effort(
    requested_effort: Optional[str],
    regenerate: bool,
    cache_key: str,
    last_efforts: dict[str, str],
) -> Optional[str]:
    """Resolve reasoning effort for regenerate requests using a per-thread/session cache."""
    if requested_effort == "off":
        last_efforts.pop(cache_key, None)
        return None
    effort = _normalize_reasoning_effort(requested_effort)
    if effort:
        last_efforts[cache_key] = effort
        return effort
    if regenerate and cache_key in last_efforts:
        return last_efforts[cache_key]
    return None


# =============================================================================
# 文本分块
# =============================================================================

def chunk_text(
    text: str,
    chunk_size: int = 500,
    overlap: int = 50,
    method: str = "recursive",
    embedding_service=None,
) -> list[dict]:
    """将文本分割成重叠的块

    Args:
        text: 原始文本
        chunk_size: 每块的目标字符数
        overlap: 块之间的重叠字符数
        method: 分块方法 "recursive" | "sliding_window" | "semantic"
        embedding_service: EmbeddingService 实例（semantic 方法必需）

    Returns:
        块列表，每块包含 {id, text, start, end}
    """
    if not text:
        return []

    if method == "semantic":
        # 超过 50K 字符自动降级到 recursive（语义分块太慢）
        if len(text) > 50000:
            logger.info(f"[chunk] 文本过长 ({len(text)} chars)，语义分块降级为 recursive")
            return _chunk_recursive(text, chunk_size, overlap)
        if embedding_service is None:
            logger.warning("[chunk] semantic 方法缺少 embedding_service，降级为 recursive")
            return _chunk_recursive(text, chunk_size, overlap)
        return _chunk_semantic(text, chunk_size, overlap, embedding_service)

    if method == "recursive":
        return _chunk_recursive(text, chunk_size, overlap)
    return _chunk_sliding_window(text, chunk_size, overlap)


def _chunk_recursive(
    text: str,
    chunk_size: int = 500,
    overlap: int = 50,
) -> list[dict]:
    """RecursiveCharacterTextSplitter 实现

    按分隔符层级递归分割文本：
    1. 先按最大粒度分隔符(段落)分割
    2. 若分割后的片段仍超过 chunk_size，用下一级分隔符继续分割
    3. 合并小片段直到接近 chunk_size
    """
    separators = ["\n\n", "\n", "。", "！", "？", ".", "!", "?", "；", ";", " ", ""]

    # 递归分割
    raw_chunks = _split_recursive(text, separators, chunk_size)

    # 合并小片段 + 添加重叠
    merged = _merge_with_overlap(raw_chunks, chunk_size, overlap)

    # 构建结果
    results = []
    offset = 0
    for idx, chunk_text_str in enumerate(merged):
        start = text.find(chunk_text_str, offset)
        if start == -1:
            start = offset
        end = start + len(chunk_text_str)
        results.append({
            "id": f"chunk_{idx}",
            "text": chunk_text_str,
            "start": start,
            "end": end,
        })
        offset = max(offset, start + 1)

    return results


def _split_recursive(text: str, separators: list[str], chunk_size: int) -> list[str]:
    """按分隔符层级递归分割文本"""
    if not text or len(text) <= chunk_size:
        return [text] if text.strip() else []

    # 找到当前层级有效的分隔符
    sep = ""
    for s in separators:
        if s == "":
            sep = s
            break
        if s in text:
            sep = s
            break

    # 按分隔符分割
    if sep:
        parts = text.split(sep)
    else:
        # 最后手段：按字符切割
        parts = [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]

    # 递归处理超长的片段
    result = []
    remaining_seps = separators[separators.index(sep) + 1:] if sep in separators else [""]
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(part) <= chunk_size:
            result.append(part)
        else:
            # 用下一级分隔符递归分割
            sub_chunks = _split_recursive(part, remaining_seps, chunk_size)
            result.extend(sub_chunks)

    return result


def _merge_with_overlap(chunks: list[str], chunk_size: int, overlap: int) -> list[str]:
    """合并小片段并添加重叠"""
    if not chunks:
        return []

    merged = []
    current = chunks[0]

    for i in range(1, len(chunks)):
        candidate = current + " " + chunks[i]
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            merged.append(current.strip())
            # 添加重叠：从上一块末尾取 overlap 个字符
            if overlap > 0 and len(current) > overlap:
                overlap_text = current[-overlap:]
                current = overlap_text + " " + chunks[i]
            else:
                current = chunks[i]

    if current.strip():
        merged.append(current.strip())

    return merged


def _chunk_semantic(
    text: str,
    chunk_size: int = 500,
    overlap: int = 50,
    embedding_service=None,
    similarity_threshold: float = 0.5,
) -> list[dict]:
    """语义分块：基于相邻句子的语义相似度在低谷处切分

    流程:
    1. 按句子切分（中英文句末标点）
    2. 批量 embed 所有句子
    3. 计算相邻句子余弦相似度
    4. 在相似度低谷处（< threshold）切分
    5. 合并过小的块，拆分过大的块（回退到 recursive）
    """
    import re as _re

    # Step 1: 按句子切分
    sentence_pattern = r'(?<=[。！？.!?\n])\s*'
    raw_sentences = _re.split(sentence_pattern, text)
    sentences = [s.strip() for s in raw_sentences if s.strip()]

    if len(sentences) <= 1:
        return _chunk_recursive(text, chunk_size, overlap)

    # Step 2: 批量 embed
    embeddings = embedding_service.embed_batch(sentences)

    # Step 3: 计算相邻句子余弦相似度
    similarities = []
    for i in range(len(embeddings) - 1):
        sim = float(np.dot(embeddings[i], embeddings[i + 1]))
        similarities.append(sim)

    # 动态阈值: 使用 mean - 1*std 和固定阈值的较大者
    if similarities:
        mean_sim = np.mean(similarities)
        std_sim = np.std(similarities)
        dynamic_threshold = max(similarity_threshold, mean_sim - std_sim)
    else:
        dynamic_threshold = similarity_threshold

    # Step 4: 在相似度低谷处切分
    groups: list[list[str]] = []
    current_group: list[str] = [sentences[0]]

    for i in range(len(similarities)):
        if similarities[i] < dynamic_threshold:
            groups.append(current_group)
            current_group = [sentences[i + 1]]
        else:
            current_group.append(sentences[i + 1])

    if current_group:
        groups.append(current_group)

    # Step 5: 合并过小的块，拆分过大的块
    min_chunk_size = chunk_size // 4
    merged_texts: list[str] = []

    for group in groups:
        group_text = " ".join(group)
        if len(group_text) < min_chunk_size and merged_texts:
            # 合并到上一个块
            merged_texts[-1] = merged_texts[-1] + " " + group_text
        elif len(group_text) > chunk_size * 2:
            # 过大则回退到 recursive 切分
            sub_chunks = _chunk_recursive(group_text, chunk_size, overlap)
            for sc in sub_chunks:
                merged_texts.append(sc["text"])
        else:
            merged_texts.append(group_text)

    # 构建结果（格式与其他方法一致）
    results = []
    offset = 0
    for idx, chunk_text_str in enumerate(merged_texts):
        start = text.find(chunk_text_str[:50], offset)
        if start == -1:
            start = offset
        end = start + len(chunk_text_str)
        results.append({
            "id": f"chunk_{idx}",
            "text": chunk_text_str,
            "start": start,
            "end": end,
        })
        offset = max(offset, start + 1)

    return results


def _chunk_sliding_window(
    text: str,
    chunk_size: int = 500,
    overlap: int = 50
) -> list[dict]:
    """原始滑窗分块方法（保留作为 fallback）"""
    chunks = []
    start = 0
    chunk_idx = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))

        # 尝试在句子边界处分割
        if end < len(text):
            # 查找最近的句子结束符
            for sep in ['。', '！', '？', '.', '!', '?', '\n\n']:
                last_sep = text.rfind(sep, start, end)
                if last_sep > start + chunk_size // 2:
                    end = last_sep + 1
                    break

        chunk_text_str = text[start:end].strip()
        if chunk_text_str:
            chunks.append({
                "id": f"chunk_{chunk_idx}",
                "text": chunk_text_str,
                "start": start,
                "end": end,
            })
            chunk_idx += 1

        # 下一块的起始位置（考虑重叠）
        start = end - overlap
        if start >= len(text) - overlap:
            break

    return chunks


# =============================================================================
# PDF Chat 服务
# =============================================================================

class PDFChatService(ChatGenerationMixin):
    """PDF问答服务

    功能：
    1. 上传PDF并创建会话
    2. 为PDF构建向量索引
    3. 执行RAG增强问答
    4. 管理会话和消息
    """

    def __init__(self):
        self.settings = get_settings()
        self.db = get_database()
        self.llm = get_llm_service()

        # PDF存储路径
        self.pdf_dir = self.settings.data_dir / "pdf_chat"
        self.pdf_dir.mkdir(parents=True, exist_ok=True)

        # 索引存储路径
        self.index_dir = self.settings.data_dir / "pdf_chat_indexes"
        self.index_dir.mkdir(parents=True, exist_ok=True)

        # 内存中的索引缓存
        self._session_indexes: OrderedDict[str, VectorIndex] = OrderedDict()
        self._index_lock = asyncio.Lock()
        # 全文（含页码标记）按 session 缓存，避免每条消息重复解析 PDF
        self._session_paged_text: OrderedDict[str, str] = OrderedDict()
        # Remember last reasoning effort per thread/session for regenerate retries
        self._last_reasoning_effort: dict[str, str] = {}

    @cached_property
    def embedding(self) -> EmbeddingService:
        return get_embedding_service()

    async def create_session(
        self,
        pdf_content: bytes,
        filename: str,
        title: Optional[str] = None
    ) -> PDFChatSession:
        """创建新的问答会话

        Args:
            pdf_content: PDF文件内容
            filename: 原始文件名
            title: 可选的标题，如果不提供则从PDF提取

        Returns:
            创建的会话对象
        """
        session_id = generate_session_id()

        # 保存PDF文件
        safe_filename = self._sanitize_filename(filename)
        pdf_path = self.pdf_dir / f"{session_id}_{safe_filename}"
        await asyncio.to_thread(pdf_path.write_bytes, pdf_content)

        # 提取文本
        extract_result = await self._extract_pdf_text(pdf_path)
        full_text = extract_result.get("text", "")
        page_count = extract_result.get("page_count", 0)

        # 不再自动执行结构化解析，用户需手动触发
        markdown_text = ""
        structure_status = "disabled"

        # 如果没有提供标题，尝试从文本提取
        if not title:
            title = self._extract_title(full_text, filename)

        # 上传和普通划词不需要嵌入模型。首次 RAG 时再构建索引并回填块数。
        session = PDFChatSession(
            id=session_id,
            title=title,
            filename=filename,
            pdf_path=str(pdf_path),
            full_text=full_text,
            page_count=page_count,
            text_length=len(full_text),
            indexed_chunks=0,
        )

        # 保存到数据库 - 使用 mode='json' 确保 datetime 序列化为字符串
        session_data = session.model_dump(mode='json')
        # 添加结构化解析相关字段
        session_data['markdown_text'] = markdown_text
        session_data['structure_status'] = structure_status
        if not await asyncio.to_thread(self.db.add_pdf_chat_session, session_data):
            pdf_path.unlink(missing_ok=True)
            raise ValueError(f"Failed to save session to database: {session_id}")

        return session

    async def chat(
        self,
        session_id: str,
        message: str,
        selection: Optional[SelectionContext] = None,
        max_history: int = 10,
        system_prompt: Optional[str] = None,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        provider_type: Optional[str] = None,
        api_host: Optional[str] = None,
        api_key: Optional[str] = None,
        thread_id: Optional[str] = None,
        mcp_mode: Optional[str] = None,
        mcp_servers: Optional[list[str]] = None,
        regenerate: bool = False,
        regenerate_message_id: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        context_count: Optional[int] = None,
        enable_pdf_context: bool = True,
        attachments: Optional[list] = None,
        selections: Optional[list[dict]] = None,
        context_range: Optional[int] = None,
        knowledge_base_ids: Optional[list[str]] = None,
        web_search_enabled: Optional[bool] = None,
        assistant_id: Optional[str] = None,
        skills_enabled: bool = True,
        skill_names: Optional[list[str]] = None,
        session_data: dict | None = None,
    ) -> AsyncGenerator[dict, None]:
        """执行问答（流式输出）

        Args:
            session_id: 会话ID
            message: 用户消息
            selection: 选区上下文
            max_history: 包含的历史消息轮数
            system_prompt: 自定义系统提示词（可选）
            provider_id: LLM提供商ID
            model_id: 模型ID
            provider_type: Provider类型 (openai/anthropic/gemini等)
            api_host: API Host URL
            api_key: API Key
            thread_id: 对话线程ID（可选）
            mcp_mode: MCP工具模式 (off/auto/manual)
            mcp_servers: 选中的MCP服务器列表（manual模式）
            reasoning_effort: Thinking effort (off/low/medium/high)
            skills_enabled: 是否注入技能包加载工具（默认常驻）
            skill_names: 限定技能目录范围；None=全部技能

        Yields:
            流式响应块：
            - {"type": "intent", "intent": "..."}
            - {"type": "chunk", "content": "..."}
            - {"type": "citations", "citations": [...]}
            - {"type": "tool_call", "tool": "...", "args": {...}}
            - {"type": "tool_result", "tool": "...", "result": "..."}
            - {"type": "done", "message_id": "..."}
        """
        # 获取会话
        if session_data is None:
            session_data = await asyncio.to_thread(self.db.get_pdf_chat_metadata, session_id)
        if not session_data:
            yield {"type": "error", "content": "会话不存在"}
            return

        # ==================== 助手配置生效 ====================
        # 选中助手时：人格提示词 / 绑定模型 / 记忆 / 联网·知识库·MCP 能力 / 上下文轮数
        # 仅对未传入的开关使用助手默认值。空列表和 off 均为显式关闭。
        generation = None
        if assistant_id:
            try:
                from src.services.assistant_service import get_assistant_service
                a_cfg = get_assistant_service().get_resolved_config(assistant_id)
            except Exception as e:
                logger.warning(f"[PDF Chat] 助手配置读取失败: {e}")
                a_cfg = None

            if a_cfg:
                try:
                    from src.models.assistant import AssistantSettings
                    a_settings = AssistantSettings.model_validate(a_cfg.get('settings') or {}).model_dump()
                except Exception:
                    a_settings = a_cfg.get('settings') or {}

                # 系统提示词：助手人格为基底，会话/技能提示词追加其后
                a_prompt = (a_cfg.get('systemPrompt') or '').strip()
                if a_prompt:
                    session_prompt = (system_prompt or '').strip()
                    system_prompt = f"{a_prompt}\n\n{session_prompt}" if session_prompt else a_prompt

                # 记忆注入
                if a_cfg.get('memoryEnabled'):
                    try:
                        from src.services.user_memory import get_user_memory_service
                        mem_ctx = get_user_memory_service().get_memory_context(assistant_id)
                        if mem_ctx:
                            system_prompt = f"{(system_prompt or '').strip()}\n\n{mem_ctx}".strip()
                            logger.info("[PDF Chat] 已注入助手记忆上下文")
                    except Exception as e:
                        logger.warning(f"[PDF Chat] 记忆注入失败: {e}")

                # 模型绑定：助手绑定了 provider+model 时以助手为准
                a_provider_id = a_cfg.get('modelProviderId')
                a_model_id = a_cfg.get('modelId')
                if a_provider_id and a_model_id:
                    provider = self.db.get_llm_provider(a_provider_id)
                    if provider:
                        provider_id = a_provider_id
                        model_id = a_model_id
                        provider_type = provider.get('type')
                        api_host = provider.get('apiHost')
                        api_key = provider.get('apiKey')
                        logger.info(f"[PDF Chat] 使用助手绑定模型: {a_provider_id}/{a_model_id}")
                    else:
                        logger.warning(f"[PDF Chat] 助手绑定的 Provider 不存在: {a_provider_id}")

                generation = GenerationOptions.from_settings(a_settings)
                if web_search_enabled is None:
                    web_search_enabled = bool(a_settings.get('webSearchEnabled'))
                if knowledge_base_ids is None:
                    knowledge_base_ids = list(a_settings.get('knowledgeBaseIds') or [])
                if mcp_mode is None:
                    mcp_mode = a_cfg.get('mcpMode') or 'off'
                if mcp_mode == "manual" and mcp_servers is None:
                    mcp_servers = list(a_cfg.get('mcpServers') or [])

                # 上下文轮数 / 思考强度：会话未显式指定时用助手设置
                if context_count is None and a_settings.get('contextCount') is not None:
                    context_count = int(a_settings['contextCount'])
                if not reasoning_effort and a_settings.get('reasoningEffort'):
                    reasoning_effort = a_settings['reasoningEffort']

        # 落本轮消息前读取历史，避免把当前问题当成上一轮。重试只恢复目标前的那一问。
        rounds = context_count if context_count is not None else max_history
        recent = await asyncio.to_thread(
            self.db.get_pdf_chat_history, session_id, thread_id,
            max(0, min(rounds, 5)) * 2 + (2 if regenerate else 0),
            regenerate_message_id if regenerate else None,
        )
        previous_question = None
        if regenerate:
            if recent and recent[-1]["role"] == "assistant":
                recent.pop()
            if recent and recent[-1]["role"] == "user":
                previous_question = recent.pop()
                if not selections:
                    selections = json.loads(previous_question["selections_json"] or "[]")
        if not selection and selections:
            first = selections[0]
            selection = SelectionContext(
                type=first.get("type") or "text",
                text="\n---\n".join(str(s.get("text") or "") for s in selections),
                page=first.get("page"), element_type=first.get("elementType"),
            )
        history = self._format_history(recent[-rounds * 2:] if rounds > 0 else [])

        # Resolve reasoning effort for retries (align with Cherry Studio behavior)
        effort_key = thread_id or session_id
        effective_reasoning_effort = _resolve_regenerate_reasoning_effort(
            reasoning_effort, regenerate, effort_key, self._last_reasoning_effort
        )

        intent = await self._classify_intent(message, selection)
        yield {"type": "intent", "intent": intent.value}

        # 处理附件内容（在保存用户消息之前，以便持久化附件上下文）
        attachment_context = ""
        attachment_image_urls = []  # 图片附件的 data URL 列表
        attachment_blocks = []  # 附件文件块（用于前端展示）
        if attachments:
            try:
                att_result = await asyncio.to_thread(self._process_attachments, attachments)
            except ValueError as exc:
                yield {"type": "error", "content": str(exc)}
                return
            attachment_context = att_result["text_context"]
            attachment_image_urls = att_result["image_urls"]
            # 构建文件块元数据供前端展示
            for att in attachments:
                att_name = att.name if hasattr(att, 'name') else att.get('name', 'unknown')
                att_mime = att.mime_type if hasattr(att, 'mime_type') else att.get('mime_type', '')
                att_size = att.size if hasattr(att, 'size') else att.get('size', 0)
                att_server_path = att.server_path if hasattr(att, 'server_path') else att.get('server_path', '')
                import uuid
                attachment_blocks.append({
                    "id": str(uuid.uuid4()),
                    "type": "file",
                    "filename": att_name,
                    "path": att_server_path or '',
                    "mimeType": att_mime,
                    "size": att_size,
                    "status": "complete",
                    "createdAt": int(datetime.now().timestamp() * 1000),
                })
        elif previous_question:
            attachment_context = previous_question.get("attachment_context") or ""
            # Regeneration sends only the original message ID. Reuse its saved PDF crops.
            for item in selections or ():
                preview = item.get("regionImageBase64")
                if preview:
                    try:
                        url = _image_data_url(preview, "image/png")
                    except ValueError:
                        yield {"type": "error", "content": "原图片无效，请重新框选后再试。"}
                        return
                    attachment_image_urls.append({"url": url, "name": "figure.png"})

        # 保存用户消息 (regenerate 时跳过，避免重复)
        if not regenerate:
            user_message = PDFChatMessage(
                session_id=session_id,
                role="user",
                content=message,
                selection=selection,
                selections=selections or (
                    [selection.model_dump(exclude={"context"}, exclude_none=True)]
                    if selection else None
                ),
                intent=intent,
            )
            user_msg_data = user_message.model_dump()
            user_msg_data['thread_id'] = thread_id
            # 持久化附件上下文和文件块
            if attachment_context:
                user_msg_data['attachment_context'] = attachment_context
            if attachment_blocks:
                user_msg_data['blocks'] = attachment_blocks
            if not await asyncio.to_thread(self.db.add_pdf_chat_message, user_msg_data):
                yield {"type": "error", "content": "问题保存失败，请重试。"}
                return
            # 把真实 id 告诉前端：编辑/删除历史消息要拿它调后端接口，
            # 否则前端只有本地生成的 UUID，删除会静默失败、旧消息留在库里
            yield {"type": "user_message", "message_id": user_message.id}

        # 索引懒加载：只有走 RAG 检索的分支才构建/加载向量索引（全文模式无需 embedding）
        async def _rag_context() -> tuple[str, list]:
            index = self._session_indexes.get(session_id)
            if index is None:
                # 仅冷启动互斥，同一份 PDF 上的并发问题共用一次建索引。
                async with self._index_lock:
                    index = await self._get_or_load_index(session_id, session_data)
            else:
                self._session_indexes.move_to_end(session_id)
            return await asyncio.to_thread(
                self._build_context_with_selection, message, selection, index,
            )

        # 构建上下文（考虑选区）- 如果禁用 PDF 上下文则跳过检索
        FULL_TEXT_THRESHOLD = 30000  # 自适应策略：全文低于该字符数直接整段进 prompt，否则走 RAG
        if enable_pdf_context:
            # 自适应单段引用优先定位原文。显式选择全文、RAG、页范围时尊重用户设置。
            if (context_range is None and selection and selection.type == SelectionType.TEXT
                    and selection.text and selection.page_index is not None
                    and len(selections or []) <= 1):
                page = selection.page_index + 1
                window = await self._selection_window(
                    session_data, selection.text, page, selection.context,
                )
                context = "[用户选中的内容]\n" + selection_excerpt(selection.text, page, window)
                relevant_chunks = []
            elif context_range is None and (session_data.get("text_length") or 0) > FULL_TEXT_THRESHOLD:
                context, relevant_chunks = await _rag_context()
            elif context_range is None or context_range == -1:
                page_context = await self._get_full_paged_text(session_id, session_data)
                use_full = bool(page_context) and (
                    context_range == -1 or len(page_context) <= FULL_TEXT_THRESHOLD
                )
                if use_full:
                    pinned = f"[用户选中的内容]\n{selection.text}\n\n" if selection and selection.text else ""
                    context = f"{pinned}[论文全文]\n{page_context}"
                    relevant_chunks = []
                    logger.info(f"[PDF Chat] 全文上下文: context_len={len(context)}, has_selection={bool(pinned)}, mode={'强制' if context_range == -1 else '自适应'}")
                else:
                    context, relevant_chunks = await _rag_context()
                    logger.info(f"[PDF Chat] 自适应→RAG: full_len={len(page_context)}, relevant_chunks={len(relevant_chunks)}, context_len={len(context)}")
            elif context_range >= 0 and selection:
                pages = [selection.page_index]
                pages.extend(s.get("page", s.get("page_index")) for s in selections or [])
                ranges = quote_page_ranges(
                    pages, context_range, session_data.get("page_count") or 0,
                )
                excerpts = []
                for start, end in ranges:
                    text = await self._extract_page_range_text(session_data, start, end)
                    if text:
                        excerpts.append(text)
                if excerpts:
                    pinned = f"[用户选中的内容]\n{selection.text}\n\n" if selection.text else ""
                    context = pinned + "[引用周围页面]\n" + "\n\n".join(excerpts)
                    relevant_chunks = []
                else:
                    context, relevant_chunks = await _rag_context()
            else:
                context, relevant_chunks = await _rag_context()
                logger.info(f"[PDF Chat] RAG检索: relevant_chunks={len(relevant_chunks)}, context_len={len(context)}")
        else:
            context, relevant_chunks = "", []
            logger.info("[PDF Chat] PDF上下文已禁用，跳过RAG检索")

        # 知识库工具注入（Tool Calling 模式）
        kb_search_results = []
        _kb_tool_ids = knowledge_base_ids or []  # 保存到实例变量供工具执行使用

        # attachment_context 和 attachment_image_urls 已在上方处理附件时生成

        effective_mcp_mode = mcp_mode
        effective_mcp_servers = mcp_servers

        # 获取 MCP 工具（如果启用）
        mcp_tools = []
        hub_system_prompt = None
        if effective_mcp_mode and effective_mcp_mode != 'off':
            mcp_tools, hub_system_prompt = await self._get_mcp_tools(effective_mcp_mode, effective_mcp_servers)
            import logging
            logging.info(
                f"[PDF Chat] MCP工具获取: mode={effective_mcp_mode}, servers={effective_mcp_servers}, "
                f"tools_count={len(mcp_tools)}, tool_names={[t.get('name') for t in mcp_tools[:5]]}, "
                f"has_hub_prompt={hub_system_prompt is not None}"
            )

        # 注入技能包（.claude/skills/）渐进式加载工具：默认常驻，模型自行判断要不要用
        # 会话级字段只用于缩小目录范围（skill_names）或整体关闭（skills_enabled=False）
        # （放在 KB 注入之前，同样是为了让 has_tool_support 感知到工具循环已激活）
        if skills_enabled:
            try:
                from src.services.skill_tool import get_skill_tool_definitions
                _seen_tool_names = {t.get("name") for t in mcp_tools}
                for _tool_def in get_skill_tool_definitions(skill_names):
                    if _tool_def["name"] not in _seen_tool_names:
                        mcp_tools.append(_tool_def)
                        _seen_tool_names.add(_tool_def["name"])
                logger.info(f"[PDF Chat] 技能工具已注入 (scope={skill_names or 'all'})")
            except Exception as e:
                logger.warning(f"[PDF Chat] 技能工具注入失败: {e}")

        # 注入内嵌 Python 沙箱工具（execute_code / run_skill_script）：常驻，模型自行判断。
        # 两者都是 CODE_EXEC 级别，pipeline 每次执行前都会向用户申请批准。
        # 与技能工具配套 —— 不注入 run_skill_script，技能包里的 scripts/*.py 就跑不起来。
        try:
            from src.services.sandbox import sandbox_runtime_info
            if sandbox_runtime_info().get("available"):
                from src.services.tools import get_tool_executor
                _exec = get_tool_executor()
                sandbox_tools = ("execute_code", "run_skill_script") if skills_enabled else ("execute_code",)
                for _name in sandbox_tools:
                    _t = _exec.get(_name)
                    if _t and not any(t.get("name") == _name for t in mcp_tools):
                        mcp_tools.append(_t.to_claude_tool_schema())
                logger.info("[PDF Chat] 代码执行工具已注入")
            else:
                logger.info("[PDF Chat] 沙箱运行时未安装，跳过代码执行工具注入")
        except Exception as e:
            logger.warning(f"[PDF Chat] 代码执行工具注入失败: {e}")

        # 注入内置联网搜索工具（会话开关）
        # （放在 KB 注入之前，使 KB 的 has_tool_support 判断能感知到工具循环已激活）
        effective_web_search = web_search_enabled
        if effective_web_search:
            try:
                from src.services.tools import get_tool_executor
                _executor = get_tool_executor()
                _ws_tool = _executor.get("web_search")
                if _ws_tool and not any(t.get("name") == "web_search" for t in mcp_tools):
                    mcp_tools.append(_ws_tool.to_claude_tool_schema())
                    logger.info("[PDF Chat] 联网搜索工具已注入")
                # 联网时一并注入网页抓取（受设置页「联网搜索」开关控制）
                try:
                    from src.services.web_search import get_web_search_service
                    if get_web_search_service().is_fetch_url_enabled():
                        _fetch_tool = _executor.get("fetch_url")
                        if _fetch_tool and not any(t.get("name") == "fetch_url" for t in mcp_tools):
                            mcp_tools.append(_fetch_tool.to_claude_tool_schema())
                            logger.info("[PDF Chat] 网页抓取工具 fetch_url 已注入")
                except Exception as e:
                    logger.warning(f"[PDF Chat] fetch_url 注入失败: {e}")
            except Exception as e:
                logger.warning(f"[PDF Chat] 联网搜索工具注入失败: {e}")

        # 注入知识库搜索工具（当选择了知识库时）
        # 策略：优先 Tool Calling，如果没有工具支持则回退到 Prompt 注入
        kb_injected_context = ""
        if _kb_tool_ids:
            try:
                from src.services.kb_tool import get_kb_tool_definition, inject_kb_context
                from src.services.knowledge_base import get_knowledge_base_service
                kb_svc = get_knowledge_base_service()
                kb_names = []
                for kid in _kb_tool_ids:
                    kb_info = kb_svc.get_knowledge_base(kid)
                    if kb_info:
                        kb_names.append(kb_info.get("name", kid))
                
                # 判断是否有工具调用能力（有工具注入 或 MCP 模式非 off）
                has_tool_support = bool(mcp_tools) or (effective_mcp_mode and effective_mcp_mode != 'off')
                
                if has_tool_support:
                    # Tool Calling 模式：注入工具定义，让 LLM 决定是否搜索
                    kb_tool_def = get_kb_tool_definition(kb_names)
                    mcp_tools.append(kb_tool_def)
                    logger.info(f"[PDF Chat] 知识库工具已注入(Tool Calling): kb_ids={_kb_tool_ids}, kb_names={kb_names}")
                else:
                    # Prompt 注入模式：直接搜索知识库，结果注入系统提示
                    logger.info(f"[PDF Chat] 知识库使用 Prompt 注入模式: kb_ids={_kb_tool_ids}")
                    kb_injected_context = await inject_kb_context(
                        query=message,
                        base_ids=_kb_tool_ids,
                    )
                    if kb_injected_context:
                        logger.info(f"[PDF Chat] 知识库上下文已注入: {len(kb_injected_context)} chars")
                        # Prompt 注入模式同样给出"参考来源"（此前只有 Tool Calling 模式有）
                        kb_search_results = parse_kb_citations(kb_injected_context)
                    else:
                        logger.info(f"[PDF Chat] 知识库搜索无结果，跳过注入")
            except Exception as e:
                logger.warning(f"[PDF Chat] 知识库集成失败: {e}")

        # 构建提示词（Auto 模式时注入 Hub 系统提示）
        effective_system_prompt = system_prompt
        if hub_system_prompt:
            # 在 Auto 模式下，将 Hub 系统提示与自定义系统提示合并
            if system_prompt:
                effective_system_prompt = f"{hub_system_prompt}\n\n---\n\n{system_prompt}"
            else:
                effective_system_prompt = hub_system_prompt
        # 注入知识库上下文到系统提示（Prompt 注入模式）
        if kb_injected_context:
            if effective_system_prompt:
                effective_system_prompt = f"{effective_system_prompt}\n\n{kb_injected_context}"
            else:
                effective_system_prompt = kb_injected_context
        prompt = self._build_prompt(
            message, context, history, selection, intent, effective_system_prompt,
            attachment_context=attachment_context,
        )
        system_prompt_text = (effective_system_prompt or "").strip()
        user_prompt = prompt
        if system_prompt_text and prompt.startswith(system_prompt_text):
            user_prompt = prompt[len(system_prompt_text):].lstrip()

        # 调试：打印 provider 配置
        import logging
        logging.info(
            f"[PDF Chat] Provider配置: provider_type={provider_type}, "
            f"api_host={api_host}, api_key={'***' if api_key else None}, model_id={model_id}"
        )

        # 生成回复
        assistant_content = ""
        tool_calls = []

        # 重新生成：原地复用旧助手消息（旧回答先固化为历史版本），否则新建空消息占位
        reuse_message_id: Optional[str] = None
        if regenerate and regenerate_message_id:
            reuse_message_id = regenerate_message_id
            assistant_message = PDFChatMessage(
                id=regenerate_message_id,
                session_id=session_id,
                role="assistant",
                content="",
                citations=[],
                references=[c["text"][:200] for c in relevant_chunks],
            )
        else:
            # 提前保存空的助手消息到数据库（防止页面刷新/跳转丢失对话）
            assistant_message = PDFChatMessage(
                session_id=session_id,
                role="assistant",
                content="",
                citations=[],
                references=[c["text"][:200] for c in relevant_chunks],
            )
            assistant_msg_data = assistant_message.model_dump()
            assistant_msg_data['thread_id'] = thread_id
            if not await asyncio.to_thread(self.db.add_pdf_chat_message, assistant_msg_data):
                yield {"type": "error", "content": "无法创建回答，请重试。"}
                return
        last_save_len = 0
        last_save_ts = time.monotonic()

        try:
            async for event in self._generate_response_with_tools(
                prompt,
                provider_id,
                model_id,
                provider_type,
                api_host,
                api_key,
                mcp_tools,
                effective_mcp_mode,
                system_prompt=system_prompt_text,
                user_prompt=user_prompt,
                reasoning_effort=effective_reasoning_effort,
                image_urls=attachment_image_urls,
                kb_tool_ids=_kb_tool_ids,
                generation=generation,
            ):
                if event["type"] == "error":
                    yield event
                    return
                if event["type"] == "chunk":
                    if event["content"].lstrip().startswith(LLM_FAILURE_MARKER):
                        yield {"type": "error", "content": event["content"].strip()}
                        return
                    assistant_content += event["content"]
                    yield event
                    # 时间节流：每 2 秒增量保存一次（防止页面刷新丢失），
                    # 避免长回复按字符数落库导致每秒多次磁盘写
                    now = time.monotonic()
                    if not reuse_message_id and now - last_save_ts >= 2.0:
                        if await asyncio.to_thread(
                            self.db.update_pdf_chat_message_content, assistant_message.id, assistant_content,
                        ):
                            last_save_len = len(assistant_content)
                        last_save_ts = now
                elif event["type"] in ("thinking_start", "thinking_delta", "thinking_complete"):
                    # 思考事件直接透传给前端（显示思考块）
                    yield event
                elif event["type"] == "tool_call":
                    tool_calls.append(event)
                    yield event
                elif event["type"] == "tool_result":
                    yield event
                    # 捕获知识库搜索结果用于引用渲染
                    if is_kb_tool(event.get("tool") or "") and event.get("result"):
                        try:
                            parsed = parse_kb_citations(str(event["result"]))
                            if parsed:
                                kb_search_results = parsed
                        except Exception as e:
                            logger.warning(f"[PDF Chat] 知识库引用解析失败: {e}")
                elif event["type"] in ("pending_approval", "notice"):
                    yield event

            if not assistant_content.strip():
                yield {"type": "error", "content": "模型没有返回正文，请重试。"}
                return

            # 先确认回答已保存，再发送引用和完成事件。重试不将半截内容写回原版本。
            done_event: dict = {"type": "done", "message_id": assistant_message.id}
            if reuse_message_id:
                updated = await asyncio.to_thread(
                    self.db.add_pdf_message_version, reuse_message_id, assistant_content, [],
                )
                if not updated:
                    yield {"type": "error", "content": "保存新版本失败，已保留原回答。"}
                    return
                done_event["versions"] = len(updated.get("versions") or [])
                done_event["active_version"] = updated.get("activeVersion", 0)
            elif len(assistant_content) > last_save_len:
                saved = await asyncio.to_thread(
                    self.db.update_pdf_chat_message_content, assistant_message.id, assistant_content,
                )
                last_save_len = len(assistant_content)
                if not saved:
                    yield {"type": "error", "content": "回答保存失败，请复制内容后重试。"}
                    return

            # 生成citations
            citations = self._generate_citations(relevant_chunks, assistant_content)
            if citations:
                yield {"type": "citations", "citations": [c.model_dump() for c in citations]}

            # 知识库引用
            if kb_search_results:
                yield {"type": "kb_citations", "kb_citations": kb_search_results}
                # 落库：刷新/重进对话后仍能显示"参考来源"
                self.db.update_pdf_chat_message_kb_citations(
                    assistant_message.id, kb_search_results
                )

            # 会话自动命名（首轮完成后，标题仍为默认时）
            if thread_id and assistant_content and not reuse_message_id:
                try:
                    thread_now = self.db.get_pdf_chat_thread(thread_id)
                    if thread_now and (thread_now.get('title') or '') in DEFAULT_THREAD_TITLES:
                        new_title = await self._auto_name_thread(
                            message, assistant_content, provider_id, model_id
                        )
                        if new_title:
                            self.db.update_pdf_chat_thread(thread_id, {"title": new_title})
                            yield {"type": "thread_updated", "thread_id": thread_id, "title": new_title}
                except Exception as e:
                    logger.warning(f"[PDF Chat] 会话自动命名失败: {e}")

            yield done_event
        except (GeneratorExit, asyncio.CancelledError):
            raise
        except Exception:
            logger.exception("PDF 问答生成中断")
            yield {"type": "error", "content": "生成中断，请重试。"}
        finally:
            # 新回答断流后仍可找回已生成的片段，重试则保留旧版本。
            if not reuse_message_id and len(assistant_content) > last_save_len:
                self.db.update_pdf_chat_message_content(assistant_message.id, assistant_content)

    # =========================================================================
    # 选区速答（伴随窗口）
    # =========================================================================

    async def _selection_window(
        self, session: dict, text: str, page: int | None, context: SelectionWindow | None,
        *, radius: int = QUOTE_RADIUS,
    ) -> SelectionWindow | None:
        # 读者给出的确切位置优先。空窗口也是有效位置，例如整页被选中。
        if context is not None and radius < MAX_SELECTION_RADIUS:
            return SelectionWindow(before=context.before[-radius:], after=context.after[:radius])
        if context is not None or not page:
            return context
        try:
            page_text = await self._extract_page_range_text(session, page, page)
            return locate_selection(page_text, text, radius=radius)
        except Exception as exc:
            logger.warning("无法定位 PDF 选区，使用原文回答: %s", exc)
            return None

    async def quick_ask(
        self,
        session_id: str,
        action: str,
        text: str,
        page: Optional[int] = None,
        message: Optional[str] = None,
        history: Optional[list[dict]] = None,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        provider_type: Optional[str] = None,
        api_host: Optional[str] = None,
        api_key: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        web_search: bool = False,
        context: SelectionWindow | None = None,
        session_data: dict | None = None,
    ) -> AsyncGenerator[dict, None]:
        """选区速答在伴随窗口显示。此服务不写入消息，路由可在成功后提取本地主题词指纹。

        与 chat() 的区别：不创建消息、不属于任何 thread、不做 RAG 检索——
        优先使用选区的同页前后文。用户满意后再由
        attach_quick_ask() 落成正式对话。

        Args:
            action: explain / translate / summarize / search / ask（追问）
            text: 选中的原文
            page: 选区页码（1-indexed）
            message: 追问内容（action='ask' 时必填）
            history: 伴随窗口内的多轮上下文 [{role, content}]
            web_search: 强制开启联网（action='search' 时自动开启）

        Yields: 与 chat() 同构的事件（chunk / thinking_* / tool_* / done / error）
        """
        if session_data is None:
            session_data = await asyncio.to_thread(self.db.get_pdf_chat_metadata, session_id)
        if not session_data:
            yield {"type": "error", "content": "会话不存在"}
            return

        selection_text = (text or "").strip()
        if not selection_text:
            yield {"type": "error", "content": "没有选中内容"}
            return

        action = (action or "explain").lower()

        # 选区可独立翻译或总结时，旧客户端也不必为前后文再读取 PDF。
        candidates = context
        if candidates is None and not standalone_passage(action, selection_text):
            candidates = await self._selection_window(
                session_data, selection_text, page, None, radius=MAX_SELECTION_RADIUS,
            )
        window = select_context(action, selection_text, candidates)
        title = session_data.get("title") or session_data.get("filename") or "当前文档"
        system_prompt, user_prompt = quick_ask_prompts(
            title, action, selection_text, page, window, message, history,
        )
        prompt = f"{system_prompt}\n\n{user_prompt}"

        # 模型解析：前端传入的内联配置优先，否则回退到全局 active model
        if not (provider_type and (api_key or (provider_type or "").lower() == "ollama")):
            try:
                active = self.db.get_active_model()
                if active:
                    provider_id = provider_id or active.get("providerId")
                    model_id = model_id or active.get("modelId")
                if provider_id:
                    provider = self.db.get_llm_provider(provider_id)
                    if provider:
                        provider_type = provider.get("type")
                        api_host = provider.get("apiHost")
                        api_key = provider.get("apiKey")
            except Exception as e:
                logger.warning(f"[PDF Chat] 速答模型解析失败: {e}")

        # 联网：search 动作强制开，其余看开关
        tools: list[dict] = []
        if web_search or action == "search":
            try:
                from src.services.tools import get_tool_executor
                executor = get_tool_executor()
                ws_tool = executor.get("web_search")
                if ws_tool:
                    tools.append(ws_tool.to_claude_tool_schema())
                from src.services.web_search import get_web_search_service
                if get_web_search_service().is_fetch_url_enabled():
                    fetch_tool = executor.get("fetch_url")
                    if fetch_tool:
                        tools.append(fetch_tool.to_claude_tool_schema())
            except Exception as e:
                logger.warning(f"[PDF Chat] 速答联网工具注入失败: {e}")

        if action == "search" and not any(t.get("name") == "web_search" for t in tools):
            yield {"type": "error", "content": "联网搜索不可用，请检查搜索设置后重试。"}
            return

        # 此模型默认先推理。只对已验证的文本速答请求关闭，尊重显式推理与工具模式。
        effort = _normalize_reasoning_effort(reasoning_effort)
        disable_thinking = (
            not tools and not effort
            and (model_id or "").lower() == "deepseek-v4.1-flash"
            and (provider_type or "").lower() in {"newapi", "openai", "deepseek"}
        )
        try:
            has_answer = False
            async for event in self._generate_response_with_tools(
                prompt,
                provider_id,
                model_id,
                provider_type,
                api_host,
                api_key,
                tools,
                'manual' if tools else None,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                reasoning_effort=effort,
                disable_thinking=disable_thinking,
            ):
                if event["type"] == "error":
                    yield event
                    return
                if event["type"] == "chunk":
                    content = (event.get("content") or "").strip()
                    if content.startswith(LLM_FAILURE_MARKER):
                        yield {"type": "error", "content": content}
                        return
                    has_answer = has_answer or bool(content)
                if event["type"] in (
                    "chunk", "thinking_start", "thinking_delta", "thinking_complete",
                    "tool_call", "tool_result", "notice",
                ):
                    yield event
            if not has_answer:
                yield {"type": "error", "content": "模型没有返回正文，请重试。"}
                return
            done = {"type": "done"}
            if context is not None and window is not None:
                # 仅回传模型实际看到的前后文长度，前端从内存中的同一选区还原。
                done["context_used"] = {
                    "before": len(window.before.strip()), "after": len(window.after.strip()),
                }
            yield done
        except GeneratorExit:
            logger.info("[PDF Chat] 选区速答中断: 客户端断开")
            raise
        except Exception as e:
            logger.warning(f"[PDF Chat] 选区速答失败: {e}")
            yield {"type": "error", "content": str(e)}

    def attach_quick_ask(
        self,
        session_id: str,
        question: str,
        answer: str,
        blocks: Optional[list[dict]] = None,
        selection: Optional[dict] = None,
        thread_id: Optional[str] = None,
        title: Optional[str] = None,
        followups: list[dict] | None = None,
    ) -> dict | None:
        """一次转入全部问答，只在首轮保存引用位置。兼容原有单轮请求。"""
        created = not thread_id
        if thread_id:
            thread = self.db.get_pdf_chat_thread(thread_id)
            if not thread or thread["session_id"] != session_id:
                return None
            title = thread["title"]
        else:
            thread_id = f"thread_{uuid.uuid4().hex[:12]}"
            title = re.sub(r"\s+", " ", (title or question).strip())[:18] or "新对话"

        messages = []
        first = {"question": question, "answer": answer, "blocks": blocks}
        for pair in [first, *(followups or [])]:
            messages.append({
                "id": generate_message_id(), "role": "user", "content": pair["question"],
                "selections": [selection] if not messages and selection else None,
            })
            messages.append({
                "id": generate_message_id(), "role": "assistant", "content": pair["answer"],
                "blocks": pair.get("blocks"),
            })
        if not self.db.save_pdf_chat_messages(
            session_id, thread_id, messages, new_title=title if created else None,
        ):
            return None
        return {
            "thread_id": thread_id,
            "title": title,
            "created": created,
            "user_message_id": messages[0]["id"],
            "assistant_message_id": messages[1]["id"],
        }

    async def _classify_intent(
        self,
        message: str,
        selection: Optional[SelectionContext]
    ) -> QueryIntent:
        """识别查询意图"""
        # 基于选区类型快速判断
        if selection:
            if selection.type == SelectionType.TABLE_CELL:
                return QueryIntent.TABLE_DATA
            if selection.element_id and "fig" in selection.element_id.lower():
                return QueryIntent.FIGURE_EXPLAIN

        # 基于关键词判断
        message_lower = message.lower()
        if any(kw in message_lower for kw in ["表格", "table", "数值", "数据", "行", "列"]):
            return QueryIntent.TABLE_DATA
        if any(kw in message_lower for kw in ["图", "figure", "可视化", "图表"]):
            return QueryIntent.FIGURE_EXPLAIN
        if any(kw in message_lower for kw in ["复现", "reproduce", "代码", "实现"]):
            return QueryIntent.REPRO_DETAIL
        if any(kw in message_lower for kw in ["什么是", "定义", "概念", "解释"]):
            return QueryIntent.CONCEPT

        return QueryIntent.GENERAL

    def _build_context_with_selection(
        self,
        message: str,
        selection: Optional[SelectionContext],
        index: VectorIndex,
    ) -> tuple[str, list[dict]]:
        """构建上下文（考虑选区）"""
        # 选区文本作为 pinned context
        pinned_context = ""
        if selection and selection.text:
            pinned_context = f"[用户选中的内容]\n{selection.text}\n\n"

        # 检索相关片段
        top_k = 3 if selection else 5  # 有选区时减少检索量
        query = f"{message}\n{selection.text[:500]}" if selection and selection.text else message
        relevant_chunks = self._retrieve_chunks(query, index, top_k=top_k)

        # 构建上下文
        context_parts = []
        if pinned_context:
            context_parts.append(pinned_context)

        for i, chunk in enumerate(relevant_chunks):
            context_parts.append(f"[片段 {i+1}] (相关度: {chunk.get('score', 0):.2f})\n{chunk['text']}")

        context = "\n\n".join(context_parts) if context_parts else "未找到相关内容。"
        return context, relevant_chunks

    def _generate_citations(
        self,
        chunks: list[dict],
        answer: str,
    ) -> list[AnswerCitation]:
        """生成citations"""
        citations = []

        for chunk in chunks[:3]:  # 最多3个citation
            # 计算置信度（基于相关度分数）
            confidence = max(0.0, min(1.0, chunk.get("score", 0.5)))

            citations.append(AnswerCitation(
                element_id=chunk.get("id", f"chunk_{len(citations)}"),
                page_index=chunk.get("page_index"),
                bbox=chunk.get("bbox"),
                snippet=chunk["text"][:150],
                confidence=confidence,
            ))

        return citations

    def _process_attachments(self, attachments: list) -> dict:
        """处理附件，提取内容和图片

        Args:
            attachments: AttachmentData 列表

        Returns:
            dict with:
              - text_context: str  (文本/PDF 附件的提取内容)
              - image_urls: list[dict]  (图片附件的 data URL，每项 {url, name})
        """
        text_parts = []
        image_urls = []

        for att in attachments:
            att_name = att.name if hasattr(att, 'name') else att.get('name', 'unknown')
            att_type = att.type if hasattr(att, 'type') else att.get('type', 'unknown')
            att_base64 = att.base64 if hasattr(att, 'base64') else att.get('base64')
            att_server_path = att.server_path if hasattr(att, 'server_path') else att.get('server_path')
            att_mime = att.mime_type if hasattr(att, 'mime_type') else att.get('mime_type', '')

            try:
                if att_type == 'text':
                    content = self._read_attachment_text(att_base64, att_server_path)
                    if content:
                        text_parts.append(f"[文件: {att_name}]\n{content[:10000]}")

                elif att_type == 'pdf':
                    content = self._read_attachment_pdf(att_base64, att_server_path)
                    if content:
                        text_parts.append(f"[PDF文件: {att_name}]\n{content[:20000]}")

                elif att_type == 'image':
                    url = _image_data_url(att_base64, att_mime, att_server_path)
                    image_urls.append({"url": url, "name": att_name})

            except Exception as e:
                if att_type == 'image':
                    raise ValueError("图片附件无效，请重新选择图片或重新框选后再试。") from e
                logger.warning(f"处理附件 {att_name} 失败: {e}")
                text_parts.append(f"[附件: {att_name}] (处理失败)")

        return {
            "text_context": "\n\n".join(text_parts),
            "image_urls": image_urls,
        }

    def _read_attachment_text(self, base64_data: Optional[str], server_path: Optional[str]) -> Optional[str]:
        """读取文本附件内容"""
        if base64_data:
            try:
                return base64.b64decode(base64_data).decode('utf-8', errors='replace')
            except Exception:
                return None
        if server_path:
            try:
                return Path(server_path).read_text(encoding='utf-8', errors='replace')
            except Exception:
                return None
        return None

    def _read_attachment_pdf(self, base64_data: Optional[str], server_path: Optional[str]) -> Optional[str]:
        """读取 PDF 附件文本"""
        import tempfile

        pdf_path = None
        temp_file = None
        try:
            if server_path and Path(server_path).exists():
                pdf_path = server_path
            elif base64_data:
                temp_file = tempfile.NamedTemporaryFile(suffix='.pdf', delete=False)
                temp_file.write(base64.b64decode(base64_data))
                temp_file.close()
                pdf_path = temp_file.name

            if not pdf_path:
                return None

            # 优先使用 pdfplumber
            try:
                import pdfplumber
                doc = pdfplumber.open(str(pdf_path))
                texts = []
                for page in doc.pages:
                    t = page.extract_text()
                    if t and t.strip():
                        texts.append(t)
                doc.close()
                if texts:
                    return "\n\n".join(texts)
            except Exception:
                pass

            # 降级使用 PyMuPDF
            try:
                import fitz
                doc = fitz.open(pdf_path)
                texts = []
                for page in doc:
                    text = page.get_text()
                    if text.strip():
                        texts.append(text)
                doc.close()
                return "\n\n".join(texts)
            except Exception as e:
                logger.warning(f"PDF 文本提取失败: {e}")
                return None
        finally:
            if temp_file:
                try:
                    Path(temp_file.name).unlink()
                except Exception:
                    pass

    def _build_prompt(
        self,
        question: str,
        context: str,
        history: list[dict],
        selection: Optional[SelectionContext],
        intent: QueryIntent,
        system_prompt_override: Optional[str] = None,
        attachment_context: str = "",
    ) -> str:
        """构建LLM提示词"""
        # 根据意图调整系统提示
        intent_prompts = {
            QueryIntent.TABLE_DATA: "对于表格数据问题，请精确引用表格中的数值，说明数据来源。",
            QueryIntent.FIGURE_EXPLAIN: "对于图表问题，请详细解释图表含义，描述关键趋势和发现。",
            QueryIntent.REPRO_DETAIL: "对于复现问题，请提供具体的实现细节、参数设置和代码片段。",
            QueryIntent.CONCEPT: "对于概念问题，请先给出简洁定义，然后提供详细解释和例子。",
            QueryIntent.GENERAL: "",
        }

        if system_prompt_override is None:
            base_system_prompt = getattr(self.settings.llm, "default_system_prompt", "") or ""
        else:
            base_system_prompt = system_prompt_override or ""

        # 如果没有自定义系统提示且有 PDF 上下文，使用默认的 PDF 分析提示
        if not base_system_prompt.strip() and context:
            base_system_prompt = (
                "你是一个专业的论文/文档分析助手。用户已上传一篇 PDF 文档，系统已自动提取文档内容并提供给你。"
                "下方【文档相关内容】中的信息即为文档的相关内容，请直接基于这些内容回答用户的问题。"
                "不要询问用户是否需要提供更多内容，不要质疑内容的完整性，直接根据已有信息给出专业、准确的回答。"
                "如果已有内容不足以完整回答问题，可以说明并给出基于现有信息的最佳回答。"
            )

        intent_hint = intent_prompts.get(intent, "")
        system_prompt = "\n".join(
            p for p in [base_system_prompt.strip(), intent_hint.strip()] if p
        )

        # 选区提示
        selection_hint = ""
        if selection:
            if selection.type == SelectionType.TEXT:
                selection_hint = "用户选中了一段文本，请围绕选中内容回答。"
            elif selection.type == SelectionType.TABLE_CELL:
                selection_hint = f"用户点击了表格单元格（行{selection.row}, 列{selection.col}），请解释该数据。"
            elif selection.type == SelectionType.BBOX:
                selection_hint = "用户框选了PDF中的一个区域，请分析该区域内容。"
            elif selection.type == SelectionType.ELEMENT:
                el_type = getattr(selection, 'element_type', None) or ''
                if el_type == 'table':
                    selection_hint = "用户选中了一个表格，请围绕该表格内容回答。"
                elif el_type == 'figure':
                    selection_hint = "用户选中了一个图片/图表，请分析该图片内容。"
                else:
                    selection_hint = "用户选中了文档中的一个结构化元素，请分析该内容。"

        # 构建对话历史
        history_text = ""
        if history:
            lines = ["### 对话历史"]
            for msg in history[-10:]:
                role = "用户" if msg["role"] == "user" else "助手"
                lines.append(f"{role}: {msg['content']}")
            history_text = "\n".join(lines)

        sections = []
        if system_prompt:
            sections.append(system_prompt)
        if selection_hint:
            sections.append(selection_hint)
        # 引用原文必须进 prompt：全文/±N页/RAG 分支已在 context 里带了 [用户选中的内容]，
        # 但关闭 PDF 上下文时 context 为空——那时引用会整段丢失，这里兜底补上
        selection_text = (getattr(selection, "text", "") or "").strip() if selection else ""
        if selection_text and "[用户选中的内容]" not in (context or ""):
            sections.append("### 用户选中的内容\n" + selection_text)
        if context:
            sections.append("### 文档相关内容\n" + context)
        if attachment_context:
            sections.append("### 附件内容\n" + attachment_context)
        if history_text:
            sections.append(history_text)
        if question.strip():
            sections.append("### 当前问题\n" + question)
            sections.append("请回答用户的问题。")
        elif selection_text:
            # 只引用不提问：把引用本身当作问题
            sections.append("### 当前问题\n请针对上面选中的内容进行讲解与分析。")
        else:
            sections.append("### 当前问题\n" + question)
            sections.append("请回答用户的问题。")

        prompt = "\n\n".join(sections)

        return prompt

    def get_sessions(self, limit: int = 20, offset: int = 0) -> list[PDFChatSessionInfo]:
        """获取会话列表"""
        sessions = self.db.get_pdf_chat_sessions(limit, offset)
        return [
            PDFChatSessionInfo(
                id=s["id"],
                title=s["title"],
                filename=s["filename"],
                page_count=s.get("page_count", 0),
                message_count=s.get("message_count", 0),
                last_message_at=s.get("last_message_at"),
                created_at=s["created_at"],
                folder_id=s.get("folder_id"),
                tags=_parse_session_tags(s.get("tags_json")),
                pinned=bool(s.get("pinned")),
                archived=bool(s.get("archived")),
            )
            for s in sessions
        ]

    def get_session(self, session_id: str) -> Optional[PDFChatSession]:
        """获取会话详情"""
        data = self.db.get_pdf_chat_session(session_id)
        if data:
            return PDFChatSession(**data)
        return None

    def get_messages(
        self,
        session_id: str,
        limit: int = 50,
        offset: int = 0
    ) -> list[PDFChatMessage]:
        """获取消息历史"""
        messages = self.db.get_pdf_chat_messages(session_id, limit, offset)
        return [PDFChatMessage(**m) for m in messages]

    def delete_session(self, session_id: str) -> bool:
        """删除会话"""
        # 获取会话信息
        session_data = self.db.get_pdf_chat_metadata(session_id)
        if not session_data:
            return False

        # 删除PDF文件
        pdf_path = Path(session_data.get("pdf_path", ""))
        if pdf_path.exists():
            pdf_path.unlink()

        # 清除缓存
        self._session_indexes.pop(session_id, None)
        self._session_paged_text.pop(session_id, None)

        # 删除数据库记录
        return self.db.delete_pdf_chat_session(session_id)

    def clear_messages(self, session_id: str) -> bool:
        """清空会话消息"""
        return self.db.clear_pdf_chat_messages(session_id)

    def rename_session(self, session_id: str, new_title: str) -> bool:
        """重命名会话"""
        return self.db.rename_pdf_chat_session(session_id, new_title)

    # =========================================================================
    # 对话线程管理
    # =========================================================================

    def create_thread(self, session_id: str, title: str = "新对话") -> dict | None:
        """创建新的对话线程"""
        thread_id = f"thread_{uuid.uuid4().hex[:12]}"
        thread_data = {
            "id": thread_id,
            "session_id": session_id,
            "title": title,
            "message_count": 0,
            "created_at": datetime.now().isoformat(),
            "updated_at": None
        }
        if self.db.add_pdf_chat_thread(thread_data):
            return thread_data
        return None

    def get_threads(self, session_id: str) -> list[dict]:
        """获取会话的所有对话线程"""
        return self.db.get_pdf_chat_threads(session_id)

    def get_thread(self, thread_id: str) -> dict | None:
        """获取单个对话线程"""
        return self.db.get_pdf_chat_thread(thread_id)

    async def _auto_name_thread(
        self,
        question: str,
        answer: str,
        provider_id: Optional[str],
        model_id: Optional[str],
    ) -> Optional[str]:
        """用当前模型生成 ≤12 字的对话标题（与助手页话题自动命名一致）"""
        prompt = (
            "根据以下对话生成一个简短的话题标题。要求：不超过12个字，"
            "不要引号、标点或任何解释，直接输出标题本身。\n\n"
            f"用户: {question[:500]}\n助手: {answer[:500]}"
        )
        try:
            name = await asyncio.wait_for(
                self.llm.generate(
                    prompt=prompt,
                    provider_id=provider_id,
                    model_id=model_id,
                    max_tokens=64,
                    temperature=0.3,
                ),
                timeout=30,
            )
            name = (name or '').strip().strip('"\'“”‘’《》').split('\n')[0].strip()
            return name[:20] or None
        except Exception as e:
            logger.warning(f"[PDF Chat] 会话自动命名生成失败: {e}")
            return None

    def rename_thread(self, thread_id: str, new_title: str) -> bool:
        """重命名对话线程"""
        return self.db.update_pdf_chat_thread(thread_id, {"title": new_title})

    def delete_thread(self, thread_id: str) -> bool:
        """删除对话线程（级联删除消息）"""
        return self.db.delete_pdf_chat_thread(thread_id)

    def get_thread_messages(
        self,
        thread_id: str,
        limit: int = 50,
        offset: int = 0
    ) -> list[PDFChatMessage]:
        """获取线程的消息列表"""
        messages = self.db.get_pdf_chat_thread_messages(thread_id, limit, offset)
        return [PDFChatMessage(**m) for m in messages]

    def clear_thread_messages(self, thread_id: str) -> bool:
        """清空线程消息"""
        return self.db.clear_pdf_chat_thread_messages(thread_id)

    def set_message_version(self, message_id: str, index: int) -> Optional[dict]:
        """切换助手回答展示的版本"""
        return self.db.set_active_pdf_message_version(message_id, index)

    def delete_message(self, message_id: str) -> bool:
        """删除单条消息"""
        return self.db.delete_pdf_chat_message(message_id)

    def delete_messages_from(self, thread_id: str, message_id: str) -> int:
        """删除从指定消息开始的所有后续消息（包括指定消息）"""
        return self.db.delete_pdf_chat_messages_from(thread_id, message_id)

    def update_message_blocks(self, message_id: str, blocks: list) -> bool:
        """更新消息的 blocks（工具调用信息）"""
        return self.db.update_pdf_chat_message_blocks(message_id, blocks)

    # =========================================================================
    # 私有方法
    # =========================================================================

    def _sanitize_filename(self, filename: str) -> str:
        """清理文件名"""
        # 移除扩展名
        name = Path(filename).stem
        # 只保留安全字符
        name = re.sub(r'[^\w\-_\u4e00-\u9fff]', '_', name)
        # 限制长度
        name = name[:50]
        return f"{name}.pdf"

    async def _extract_page_range_text(
        self,
        session_data: dict,
        page_start: Optional[int],
        page_end: Optional[int],
    ) -> str:
        """从 PDF 中提取指定页码范围的文本

        Args:
            session_data: 会话数据
            page_start: 起始页码 (1-indexed)，None 表示从第 1 页
            page_end: 结束页码 (1-indexed, inclusive)，None 表示到最后一页

        Returns:
            提取的文本，失败返回空字符串
        """
        # pdfplumber/fitz 解析为同步重活，放线程池避免阻塞事件循环
        return await asyncio.to_thread(
            self._extract_page_range_text_sync, session_data, page_start, page_end
        )

    def _extract_page_range_text_sync(
        self,
        session_data: dict,
        page_start: Optional[int],
        page_end: Optional[int],
    ) -> str:
        """同步实现：从 PDF 中提取指定页码范围的文本"""
        pdf_path = session_data.get("pdf_path", "")
        if not pdf_path or not Path(pdf_path).exists():
            return ""

        page_start = max(1, page_start or 1)
        page_count = session_data.get("page_count", 0)
        page_end = min(page_end or page_count or 9999, page_count) if page_count else (page_end or 9999)

        if page_start > page_end:
            return ""

        def read_by_index() -> str:
            import fitz

            with fitz.open(str(pdf_path)) as doc:
                texts = []
                for i in range(page_start - 1, min(page_end, len(doc))):
                    text = doc[i].get_text()
                    if text.strip():
                        texts.append(f"--- 第 {i + 1} 页 ---\n{text}")
                return "\n\n".join(texts)

        single_page = page_start == page_end
        if single_page:
            # 兼容未提供浏览器窗口的客户端，直接定位目标页，避免枚举整篇。
            try:
                text = read_by_index()
                if text:
                    return text
            except Exception as exc:
                logger.warning("fitz 单页提取失败: %s", exc)

        try:
            import pdfplumber

            with pdfplumber.open(str(pdf_path)) as doc:
                texts = []
                for page in doc.pages[page_start - 1:page_end]:
                    text = page.extract_text()
                    if text and text.strip():
                        texts.append(f"--- 第 {page.page_number} 页 ---\n{text}")
                if texts:
                    return "\n\n".join(texts)
        except Exception as exc:
            logger.warning("pdfplumber 页范围提取失败: %s", exc)

        if not single_page:
            try:
                return read_by_index()
            except Exception as exc:
                logger.warning("fitz 页范围提取失败: %s", exc)
        return ""

    async def _get_full_paged_text(self, session_id: str, session_data: dict) -> str:
        """获取全文（含页码标记），按 session 缓存，避免每条消息重复解析 PDF

        优先级：内存缓存 → PDF 解析（带页码标记） → DB 已存 full_text（无页码标记，兜底）
        """
        cached = self._session_paged_text.get(session_id)
        if cached is not None:
            self._session_paged_text.move_to_end(session_id)
            return cached

        text = await self._extract_page_range_text(session_data, 1, None)
        if not text.strip():
            # PDF 文件缺失/解析失败时退回 DB 已存全文（无页码标记）
            if "full_text" not in session_data:
                session_data = await asyncio.to_thread(self.db.get_pdf_chat_session, session_id) or {}
            text = session_data.get("full_text", "") or ""

        if text.strip():
            _remember_document(self._session_paged_text, session_id, text)
        return text

    async def _extract_pdf_text(self, pdf_path: Path) -> dict:
        """提取PDF文本（同步解析放线程池，避免阻塞事件循环）"""
        return await asyncio.to_thread(self._extract_pdf_text_sync, pdf_path)

    def _extract_pdf_text_sync(self, pdf_path: Path) -> dict:
        """同步实现：提取PDF文本"""
        # 优先使用 pdfplumber（兼容 Python 3.13）
        try:
            import pdfplumber
            with pdfplumber.open(str(pdf_path)) as doc:
                page_count = len(doc.pages)
                text = "".join(t + "\n" for page in doc.pages if (t := page.extract_text()))
            if text.strip():
                return {"text": text, "page_count": page_count}
        except Exception as e:
            logger.warning(f"pdfplumber 提取失败: {e}")

        # 降级：使用 PDFSpecialist
        try:
            from src.agents.pdf_specialist import PDFSpecialist
            result = PDFSpecialist.extract_text_from_pdf(pdf_path)
            if result.get("text"):
                return result
        except Exception as e:
            logger.warning(f"PDFSpecialist 提取失败: {e}")

        # 最终降级：使用PyMuPDF
        try:
            import fitz
            with fitz.open(pdf_path) as doc:
                page_count = len(doc)
                text = "".join(page.get_text() for page in doc)
            return {"text": text, "page_count": page_count}
        except Exception as e2:
            logger.error(f"所有PDF提取方式均失败: {e2}")
            return {"text": "", "page_count": 0, "error": str(e2)}

    def _extract_title(self, text: str, filename: str) -> str:
        """从文本中提取标题"""
        if not text:
            return Path(filename).stem

        # 尝试从前几行提取标题
        lines = text.strip().split('\n')
        for line in lines[:10]:
            line = line.strip()
            # 跳过太短或太长的行
            if 10 < len(line) < 200:
                # 跳过明显不是标题的行
                if not any(skip in line.lower() for skip in ['abstract', 'introduction', 'arxiv', 'http']):
                    return line

        return Path(filename).stem

    async def update_parsed_document(self, session_id: str, method: str, markdown: str) -> bool:
        """全文重解析更新了检索素材。等正在构建的旧索引结束后再使它失效。"""
        async with self._index_lock:
            saved = await asyncio.to_thread(
                self.db.update_pdf_chat_session, session_id, {
                    "structure_status": "completed",
                    "markdown_text": markdown,
                    "current_parse_method": method,
                    "indexed_chunks": 0,
                },
            )
            if saved:
                self._session_indexes.pop(session_id, None)
            return saved

    def _build_index(self, text: str) -> VectorIndex:
        """为文本块构建向量索引"""
        chunks = chunk_text(text)
        index = VectorIndex(self.embedding.dimension)
        vectors = self.embedding.embed_batch([chunk["text"] for chunk in chunks])
        index.add_batch([
            (chunk["id"], vector, chunk) for chunk, vector in zip(chunks, vectors, strict=True)
        ])
        return index

    async def _get_or_load_index(
        self,
        session_id: str,
        session_data: dict
    ) -> VectorIndex:
        """获取或加载会话索引"""
        if session_id in self._session_indexes:
            self._session_indexes.move_to_end(session_id)
            return self._session_indexes[session_id]

        # 只有冷启动时读取大字段。
        if "full_text" not in session_data:
            session_data = await asyncio.to_thread(self.db.get_pdf_chat_session, session_id) or {}
        markdown_text = session_data.get("markdown_text") or ""
        full_text = session_data.get("full_text") or ""
        chunk_source = markdown_text if markdown_text.strip() else full_text

        # 如果 chunk_source 为空，先复用会话级全文缓存，再考虑重新解析 PDF
        if not chunk_source.strip():
            cached_paged = self._session_paged_text.get(session_id, "")
            if cached_paged.strip():
                chunk_source = cached_paged
            else:
                pdf_path = session_data.get("pdf_path", "")
                if pdf_path and Path(pdf_path).exists():
                    logger.info(f"[PDF Chat] full_text 为空，重新提取: {pdf_path}")
                    extract_result = await self._extract_pdf_text(Path(pdf_path))
                    full_text = extract_result.get("text", "")
                    page_count = extract_result.get("page_count", 0)
                    if full_text.strip():
                        chunk_source = full_text
                        # 更新数据库
                        try:
                            self.db.update_pdf_chat_session(session_id, {
                                "full_text": full_text,
                                "text_length": len(full_text),
                                "page_count": page_count,
                            })
                            logger.info(f"[PDF Chat] 重新提取成功: text_length={len(full_text)}")
                        except Exception as e:
                            logger.warning(f"[PDF Chat] 更新数据库失败: {e}")

        index = await asyncio.to_thread(self._build_index, chunk_source)
        if session_data.get("indexed_chunks") != len(index):
            await asyncio.to_thread(
                self.db.update_pdf_chat_session, session_id, {"indexed_chunks": len(index)}
            )
        _remember_document(self._session_indexes, session_id, index)

        return index

    def _retrieve_chunks(
        self,
        query: str,
        index: VectorIndex,
        top_k: int = 5
    ) -> list[dict]:
        """检索相关文本块"""
        query_embedding = self.embedding.embed_text(query)
        results = index.search(query_embedding, top_k)

        retrieved = []
        for chunk_id, score in results:
            chunk_data = index.get_item(chunk_id)
            if chunk_data:
                retrieved.append({**chunk_data, "score": score})

        return retrieved

    @staticmethod
    def _format_history(messages: list[dict]) -> list[dict]:
        """仅带最近几轮的正文与有限的引用，避免重放工具结果和整份附件。"""
        history = []
        for msg in messages:
            content = msg["content"]
            if msg["role"] == "user":
                quotes = json.loads(msg.get("selections_json") or "[]")
                quoted = "\n".join(
                    selection_excerpt(
                        str(q["text"]), q["page"] + 1 if isinstance(q.get("page"), int) else None, None
                    ) for q in quotes if isinstance(q, dict) and q.get("text")
                )
                if quoted:
                    content += "\n" + quoted[:1200]
                if msg.get("attachment_context"):
                    content += "\n### 附件内容\n" + msg["attachment_context"][:2000]
            history.append({"role": msg["role"], "content": content})
        return history

# =============================================================================
# 全局实例
# =============================================================================

_pdf_chat_service: Optional[PDFChatService] = None


def get_pdf_chat_service() -> PDFChatService:
    """获取PDF Chat服务单例"""
    global _pdf_chat_service
    if _pdf_chat_service is None:
        _pdf_chat_service = PDFChatService()
    return _pdf_chat_service
