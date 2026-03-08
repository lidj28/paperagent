"""PDF Chat 服务 - PDF实时问答核心功能

提供PDF上传、索引构建和RAG增强问答能力。
"""

import asyncio
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import AsyncGenerator, Optional
from urllib.parse import urlparse
import uuid
import numpy as np

logger = logging.getLogger(__name__)

from src.config import get_settings
from src.models.pdf_chat import (
    PDFChatSession,
    PDFChatMessage,
    PDFChatSessionInfo,
    SelectionContext,
    SelectionType,
    QueryIntent,
    AnswerCitation,
    generate_session_id,
    generate_message_id,
)
from src.services.database import get_database
from src.services.rag import (
    EmbeddingService,
    VectorIndex,
    get_embedding_service,
)
from src.services.llm import get_llm_service, ModelTier
from src.services.llm_adapters.url_utils import is_openai_compatible


# =============================================================================
# Thinking / Reasoning helpers (align with Cherry Studio)
# =============================================================================

_REASONING_MODEL_PATTERNS = [
    # OpenAI
    r"^o1", r"^o3", r"^gpt-5",
    # Claude
    r"claude-3[.-]7-sonnet", r"claude-sonnet-4", r"claude-opus-4", r"claude-haiku-4",
    # Gemini
    r"gemini.*thinking", r"gemini-2\.5", r"gemini-3",
    # Qwen
    r"qwen.*thinking", r"qwq", r"qvq", r"qwen3", r"qwen-plus", r"qwen-turbo",
    # DeepSeek
    r"deepseek-v3", r"deepseek-chat", r"deepseek.*reasoner",
    # Doubao
    r"doubao.*thinking", r"doubao-seed",
    # Others
    r"hunyuan.*t1", r"hunyuan-a13b",
    r"glm-z1", r"glm-4\.[567]",
    r"grok-[34]", r"mimo-v2", r"kimi-k2",
    r"reasoning", r"reasoner", r"think",
]


def _is_reasoning_model(model_id: Optional[str]) -> bool:
    if not model_id:
        # Unknown model: allow reasoning params rather than silently dropping
        return True
    model_lower = model_id.lower()
    return any(re.search(pattern, model_lower) for pattern in _REASONING_MODEL_PATTERNS)


def _normalize_reasoning_effort(effort: Optional[str]) -> Optional[str]:
    if not effort:
        return None
    effort_raw = effort.lower()
    if effort_raw in {"off", "none"}:
        return None
    if effort_raw in {"low", "medium", "high"}:
        return effort_raw
    if effort_raw in {"very_high", "xhigh"}:
        return "high"
    if effort_raw in {"auto", "default"}:
        return "medium"
    return "medium"


def _build_chat_completions_reasoning_params(
    provider_type: Optional[str],
    model_id: Optional[str],
    reasoning_effort: Optional[str],
) -> dict:
    """Build reasoning params for OpenAI-compatible Chat Completions (Cherry Studio alignment)."""
    effort = _normalize_reasoning_effort(reasoning_effort)
    if not effort:
        return {}
    if not _is_reasoning_model(model_id):
        return {}

    pt = (provider_type or "").lower()

    # OpenRouter uses reasoning: { effort }
    if pt == "openrouter":
        return {"reasoning": {"effort": effort}}

    # OpenAI-compatible providers use camelCase reasoningEffort (Cherry Studio)
    if pt and is_openai_compatible(pt):
        return {"reasoningEffort": effort}

    return {}


def _should_use_responses_api(provider_type: Optional[str], api_host: Optional[str]) -> bool:
    """Prefer Responses API only for official OpenAI hosts."""
    pt = (provider_type or "").lower()
    if pt not in {"openai-response", "openai-responses"}:
        return False
    if not api_host:
        return True
    host = api_host.strip()
    if not host.startswith(("http://", "https://")):
        host = f"https://{host}"
    parsed = urlparse(host)
    hostname = parsed.hostname or ""
    return hostname.endswith("openai.com")


def _resolve_regenerate_reasoning_effort(
    requested_effort: Optional[str],
    regenerate: bool,
    cache_key: str,
    last_efforts: dict[str, str],
) -> Optional[str]:
    """Resolve reasoning effort for regenerate requests using a per-thread/session cache."""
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

class PDFChatService:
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
        self.embedding = get_embedding_service()
        self.llm = get_llm_service()

        # PDF存储路径
        self.pdf_dir = self.settings.data_dir / "pdf_chat"
        self.pdf_dir.mkdir(parents=True, exist_ok=True)

        # 索引存储路径
        self.index_dir = self.settings.data_dir / "pdf_chat_indexes"
        self.index_dir.mkdir(parents=True, exist_ok=True)

        # 内存中的索引缓存
        self._session_indexes: dict[str, VectorIndex] = {}
        self._session_chunks: dict[str, list[dict]] = {}
        # Remember last reasoning effort per thread/session for regenerate retries
        self._last_reasoning_effort: dict[str, str] = {}

    def _strip_tool_result_leaks(
        self,
        text: str,
        tool_results: list[tuple[str, str]],
    ) -> str:
        """移除 LLM 输出中泄漏的工具结果（JSON/工具回显）"""
        if not text or not tool_results:
            return text

        cleaned = text

        # 移除意外输出的 XML 工具结果块
        cleaned = re.sub(r"<tool_use_result>.*?</tool_use_result>", "", cleaned, flags=re.S | re.I)
        cleaned = re.sub(r"<tool_use>.*?</tool_use>", "", cleaned, flags=re.S | re.I)

        for tool_name, result_str in tool_results:
            if not result_str:
                continue
            compact = result_str.strip()
            if len(compact) < 60 and not (compact.startswith("{") or compact.startswith("[")):
                continue

            # 先移除带工具名前缀的回显
            cleaned = cleaned.replace(f"{tool_name} {result_str}", "")
            # 再移除纯结果回显
            cleaned = cleaned.replace(result_str, "")

        # 处理 "exec { ... }" / "search { ... }" 嵌在同一行的回显
        cleaned = re.sub(
            r"(?:^|\s)(exec|search)\s+\{[^\n]*\}\s*",
            " ",
            cleaned,
            flags=re.I,
        )

        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    def _resolve_effective_provider_type(
        self,
        provider_type: Optional[str],
        api_host: Optional[str],
        model_id: Optional[str],
    ) -> str:
        """Resolve provider type for adapters (handles OpenAI o-series routing).

        对齐 LLMService._effective_provider_type() 逻辑:
        - openai-response 只在直连 openai.com 时使用
        - 第三方代理统一用 Chat Completions（代理内部自动转换）
        """
        if not provider_type:
            return ""

        pt = provider_type.lower()
        model_lower = (model_id or "").lower()
        is_direct_openai = not api_host or "api.openai.com" in (api_host or "")

        effective = pt

        # 自动检测 o-series 模型 → 直连 OpenAI 时升级为 openai-response
        if pt == "openai" and re.match(r"^o\d", model_lower) and is_direct_openai:
            effective = "openai-response"
            logger.info(
                f"[PDF Chat] Detected OpenAI reasoning model {model_id} (direct), "
                "switching to openai-response adapter"
            )

        # 所有 openai-response（无论显式还是自动检测）在代理场景下一律降级
        if effective in ("openai-response", "openai-responses") and not is_direct_openai:
            logger.info(
                f"[PDF Chat] openai-response adapter not compatible with proxy {api_host}, "
                "downgrading to openai-chat"
            )
            effective = "openai"

        return effective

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
        pdf_path.write_bytes(pdf_content)

        # 提取文本
        extract_result = await self._extract_pdf_text(pdf_path)
        full_text = extract_result.get("text", "")
        page_count = extract_result.get("page_count", 0)

        # 不再自动执行结构化解析，用户需手动触发
        markdown_text = ""
        structure_status = "disabled"
        chunk_source = full_text

        # 如果没有提供标题，尝试从文本提取
        if not title:
            title = self._extract_title(full_text, filename)

        # 构建索引
        chunks = chunk_text(chunk_source)
        index = self._build_index(session_id, chunks)

        # 创建会话记录
        session = PDFChatSession(
            id=session_id,
            title=title,
            filename=filename,
            pdf_path=str(pdf_path),
            full_text=full_text,
            page_count=page_count,
            text_length=len(full_text),
            indexed_chunks=len(chunks),
        )

        # 保存到数据库 - 使用 mode='json' 确保 datetime 序列化为字符串
        session_data = session.model_dump(mode='json')
        # 添加结构化解析相关字段
        session_data['markdown_text'] = markdown_text
        session_data['structure_status'] = structure_status
        if not self.db.add_pdf_chat_session(session_data):
            raise ValueError(f"Failed to save session to database: {session_id}")

        # 缓存索引
        self._session_indexes[session_id] = index
        self._session_chunks[session_id] = chunks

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
        reasoning_effort: Optional[str] = None,
        skill_id: Optional[str] = None,
        assistant_id: Optional[str] = None,
        context_count: Optional[int] = None,
        enable_pdf_context: bool = True,
        attachments: Optional[list] = None,
        selections: Optional[list[dict]] = None,
        context_range: Optional[int] = None,
        knowledge_base_ids: Optional[list[str]] = None,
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
        session_data = self.db.get_pdf_chat_session(session_id)
        if not session_data:
            yield {"type": "error", "content": "会话不存在"}
            return

        # 识别查询意图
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
            att_result = self._process_attachments(attachments)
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
        elif regenerate and thread_id:
            # 重新生成时，从最近的用户消息中恢复附件上下文
            try:
                thread_msgs = self.db.get_pdf_chat_thread_messages(thread_id, limit=50)
                # 找到最后一条用户消息
                for msg in reversed(thread_msgs):
                    if msg["role"] == "user" and msg.get("attachment_context"):
                        attachment_context = msg["attachment_context"]
                        logger.info(f"[PDF Chat] 重新生成: 从历史用户消息恢复附件上下文 ({len(attachment_context)} 字符)")
                        break
            except Exception as e:
                logger.warning(f"[PDF Chat] 恢复附件上下文失败: {e}")

        # 保存用户消息 (regenerate 时跳过，避免重复)
        if not regenerate:
            user_message = PDFChatMessage(
                session_id=session_id,
                role="user",
                content=message,
                selection=selection,
                selections=selections,
                intent=intent,
            )
            user_msg_data = user_message.model_dump()
            user_msg_data['thread_id'] = thread_id
            # 持久化附件上下文和文件块
            if attachment_context:
                user_msg_data['attachment_context'] = attachment_context
            if attachment_blocks:
                user_msg_data['blocks'] = attachment_blocks
            self.db.add_pdf_chat_message(user_msg_data)

        # 加载索引
        index = await self._get_or_load_index(session_id, session_data)
        chunks = self._session_chunks.get(session_id, [])
        logger.info(f"[PDF Chat] 索引加载: session={session_id}, index_size={len(index)}, chunks={len(chunks)}")

        # 构建上下文（考虑选区）- 如果禁用 PDF 上下文则跳过检索
        if enable_pdf_context:
            # context_range: -1/None=全文, 1/2/3/5=引用页±N页, 0=仅RAG
            effective_range = context_range if context_range is not None else -1  # 默认全文
            if effective_range == -1:
                # 全文模式
                page_context = await self._extract_page_range_text(session_data, 1, None)
                if page_context:
                    pinned = f"[用户选中的内容]\n{selection.text}\n\n" if selection and selection.text else ""
                    context = f"{pinned}[论文全文]\n{page_context}"
                    relevant_chunks = []
                    logger.info(f"[PDF Chat] 全文上下文: context_len={len(context)}, has_selection={bool(pinned)}")
                else:
                    context, relevant_chunks = self._build_context_with_selection(
                        message, selection, index, chunks, intent
                    )
            elif context_range is not None and context_range > 0 and selection:
                # 引用页±N页模式：从 selection 中获取页码
                ref_page_0 = selection.page_index if selection.page_index is not None else (selection.page if selection.page is not None else None)
                if ref_page_0 is not None:
                    ref_page_1 = ref_page_0 + 1  # convert 0-indexed to 1-indexed
                    ps = max(1, ref_page_1 - context_range)
                    pe = ref_page_1 + context_range  # _extract_page_range_text will clamp
                    page_context = await self._extract_page_range_text(session_data, ps, pe)
                    if page_context:
                        # Also include the pinned selection text
                        pinned = f"[用户选中的内容]\n{selection.text}\n\n" if selection.text else ""
                        context = f"{pinned}[引用周围页面 (第{ps}-{pe}页)]\n{page_context}"
                        relevant_chunks = []
                        logger.info(f"[PDF Chat] 引用±{context_range}页上下文: ref_page={ref_page_1}, range={ps}-{pe}, context_len={len(context)}")
                    else:
                        context, relevant_chunks = self._build_context_with_selection(
                            message, selection, index, chunks, intent
                        )
                else:
                    # No page info on selection, fall back to RAG
                    context, relevant_chunks = self._build_context_with_selection(
                        message, selection, index, chunks, intent
                    )
            elif context_range is not None and context_range > 0 and not selection:
                # context_range > 0 but no selection — can't determine reference page, use RAG
                context, relevant_chunks = self._build_context_with_selection(
                    message, selection, index, chunks, intent
                )
                logger.info(f"[PDF Chat] context_range={context_range} 但无引用，回退RAG")
            else:
                context, relevant_chunks = self._build_context_with_selection(
                    message, selection, index, chunks, intent
                )
                logger.info(f"[PDF Chat] RAG检索: relevant_chunks={len(relevant_chunks)}, context_len={len(context)}")
        else:
            context, relevant_chunks = "", []
            logger.info("[PDF Chat] PDF上下文已禁用，跳过RAG检索")

        # 知识库工具注入（Tool Calling 模式）
        kb_search_results = []
        _kb_tool_ids = knowledge_base_ids or []  # 保存到实例变量供工具执行使用

        # 获取历史消息 (如果有 thread_id 则使用线程消息)
        # context_count 覆盖 max_history
        effective_history = context_count if context_count is not None else max_history
        if thread_id:
            history = self._get_thread_history(thread_id, effective_history)
        else:
            history = self._get_chat_history(session_id, effective_history)

        # 注入记忆上下文（如果助手启用了记忆）
        memory_context = ""

        # attachment_context 和 attachment_image_urls 已在上方处理附件时生成
        if assistant_id:
            try:
                from src.services.assistant_service import get_assistant_service
                from src.services.user_memory import get_user_memory_service
                assistant = get_assistant_service().get_assistant(assistant_id)
                if assistant and assistant.get('memoryEnabled'):
                    memory_context = get_user_memory_service().get_memory_context(assistant_id)
            except Exception:
                pass  # 记忆服务不可用时静默跳过

        # 记录 Skill 使用
        if skill_id:
            try:
                from src.services.skill_service import get_skill_service
                get_skill_service().record_usage(skill_id)
            except Exception:
                pass

        # 获取 MCP 工具（如果启用）
        mcp_tools = []
        hub_system_prompt = None
        if mcp_mode and mcp_mode != 'off':
            mcp_tools, hub_system_prompt = await self._get_mcp_tools(mcp_mode, mcp_servers)
            import logging
            logging.info(
                f"[PDF Chat] MCP工具获取: mode={mcp_mode}, servers={mcp_servers}, "
                f"tools_count={len(mcp_tools)}, tool_names={[t.get('name') for t in mcp_tools[:5]]}, "
                f"has_hub_prompt={hub_system_prompt is not None}"
            )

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
                
                # 判断是否有工具调用能力（有 MCP 工具 或 mcp_mode 非 off）
                has_tool_support = bool(mcp_tools) or (mcp_mode and mcp_mode != 'off')
                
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
        # 注入记忆上下文到系统提示
        if memory_context:
            if effective_system_prompt:
                effective_system_prompt = f"{effective_system_prompt}\n\n{memory_context}"
            else:
                effective_system_prompt = memory_context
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
        self.db.add_pdf_chat_message(assistant_msg_data)
        last_save_len = 0

        try:
            async for event in self._generate_response_with_tools(
                prompt,
                provider_id,
                model_id,
                provider_type,
                api_host,
                api_key,
                mcp_tools,
                mcp_mode,
                system_prompt=system_prompt_text,
                user_prompt=user_prompt,
                reasoning_effort=effective_reasoning_effort,
                image_urls=attachment_image_urls,
                kb_tool_ids=_kb_tool_ids,
            ):
                if event["type"] == "chunk":
                    assistant_content += event["content"]
                    yield event
                    # 每积累200字符增量保存一次，防止页面刷新丢失
                    if len(assistant_content) - last_save_len >= 200:
                        self.db.update_pdf_chat_message_content(assistant_message.id, assistant_content)
                        last_save_len = len(assistant_content)
                elif event["type"] in ("thinking_start", "thinking_delta", "thinking_complete"):
                    # 思考事件直接透传给前端（显示思考块）
                    yield event
                elif event["type"] == "tool_call":
                    tool_calls.append(event)
                    yield event
                elif event["type"] == "tool_result":
                    yield event
                    # 捕获知识库搜索结果用于引用渲染
                    if event.get("tool") == "knowledge_search" and event.get("result"):
                        try:
                            kb_search_results = self._parse_kb_citations(event["result"])
                        except Exception:
                            pass
                elif event["type"] in ("pending_approval", "notice"):
                    yield event

            # 生成citations
            citations = self._generate_citations(relevant_chunks, assistant_content)
            if citations:
                yield {"type": "citations", "citations": [c.model_dump() for c in citations]}

            # 知识库引用
            if kb_search_results:
                yield {"type": "kb_citations", "kb_citations": kb_search_results}

            yield {"type": "done", "message_id": assistant_message.id}
        except GeneratorExit:
            # 客户端断连（刷新/关闭），必须 re-raise GeneratorExit
            import logging
            logging.info(f"[PDF Chat] 流式响应中断: GeneratorExit, 已生成 {len(assistant_content)} 字符")
            raise
        except (asyncio.CancelledError, Exception) as e:
            # 任务取消或其他异常
            import logging
            logging.info(f"[PDF Chat] 流式响应中断: {type(e).__name__}, 已生成 {len(assistant_content)} 字符")
        finally:
            # 无论正常结束还是异常中断，都保存最终内容到数据库
            if len(assistant_content) > last_save_len:
                self.db.update_pdf_chat_message_content(assistant_message.id, assistant_content)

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
        chunks: list[dict],
        intent: QueryIntent,
    ) -> tuple[str, list[dict]]:
        """构建上下文（考虑选区）"""
        # 选区文本作为 pinned context
        pinned_context = ""
        if selection and selection.text:
            pinned_context = f"[用户选中的内容]\n{selection.text}\n\n"

        # 检索相关片段
        top_k = 3 if selection else 5  # 有选区时减少检索量
        relevant_chunks = self._retrieve_chunks(message, index, chunks, top_k=top_k)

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
            confidence = min(1.0, chunk.get("score", 0.5) / 1.0)

            citations.append(AnswerCitation(
                element_id=chunk.get("id", f"chunk_{len(citations)}"),
                page_index=chunk.get("page_index", 0),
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
        import base64 as b64mod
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
                    # 构建 data URL 用于 vision API
                    image_data_url = None
                    if att_base64:
                        mime = att_mime or 'image/png'
                        image_data_url = f"data:{mime};base64,{att_base64}"
                    elif att_server_path and Path(att_server_path).exists():
                        raw = Path(att_server_path).read_bytes()
                        encoded = b64mod.b64encode(raw).decode('utf-8')
                        mime = att_mime or 'image/png'
                        image_data_url = f"data:{mime};base64,{encoded}"

                    if image_data_url:
                        image_urls.append({"url": image_data_url, "name": att_name})
                    else:
                        text_parts.append(f"[图片附件: {att_name}] (无法读取图片数据)")

            except Exception as e:
                logger.warning(f"处理附件 {att_name} 失败: {e}")
                text_parts.append(f"[附件: {att_name}] (处理失败)")

        return {
            "text_context": "\n\n".join(text_parts),
            "image_urls": image_urls,
        }

    def _read_attachment_text(self, base64_data: Optional[str], server_path: Optional[str]) -> Optional[str]:
        """读取文本附件内容"""
        import base64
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
        import base64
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
        if context:
            sections.append("### 文档相关内容\n" + context)
        if attachment_context:
            sections.append("### 附件内容\n" + attachment_context)
        if history_text:
            sections.append(history_text)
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
        session_data = self.db.get_pdf_chat_session(session_id)
        if not session_data:
            return False

        # 删除PDF文件
        pdf_path = Path(session_data.get("pdf_path", ""))
        if pdf_path.exists():
            pdf_path.unlink()

        # 清除缓存
        self._session_indexes.pop(session_id, None)
        self._session_chunks.pop(session_id, None)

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
        pdf_path = session_data.get("pdf_path", "")
        if not pdf_path or not Path(pdf_path).exists():
            return ""

        page_start = max(1, page_start or 1)
        page_count = session_data.get("page_count", 0)
        page_end = min(page_end or page_count or 9999, page_count) if page_count else (page_end or 9999)

        try:
            import pdfplumber
            doc = pdfplumber.open(str(pdf_path))
            texts = []
            for i, page in enumerate(doc.pages):
                page_num = i + 1  # 1-indexed
                if page_num < page_start:
                    continue
                if page_num > page_end:
                    break
                t = page.extract_text()
                if t and t.strip():
                    texts.append(f"--- 第 {page_num} 页 ---\n{t}")
            doc.close()
            if texts:
                return "\n\n".join(texts)
        except Exception as e:
            logger.warning(f"pdfplumber 页范围提取失败: {e}")

        try:
            import fitz
            doc = fitz.open(str(pdf_path))
            texts = []
            for i in range(len(doc)):
                page_num = i + 1
                if page_num < page_start:
                    continue
                if page_num > page_end:
                    break
                text = doc[i].get_text()
                if text.strip():
                    texts.append(f"--- 第 {page_num} 页 ---\n{text}")
            doc.close()
            return "\n\n".join(texts)
        except Exception as e:
            logger.warning(f"fitz 页范围提取失败: {e}")

        return ""

    def _extract_structure(self, pdf_path: Path, session_id: str):
        """提取 PDF 结构化元素和 Markdown 文本

        Returns:
            StructureResult 或 None（如果失败）
        """
        try:
            from src.services.pdf_structure import get_pdf_structure_service
            service = get_pdf_structure_service()
            result = service.extract_structure(pdf_path, session_id)
            return result
        except Exception as e:
            logger.warning(f"结构化解析失败: {e}")
            return None

    async def _extract_pdf_text(self, pdf_path: Path) -> dict:
        """提取PDF文本"""
        # 优先使用 pdfplumber（兼容 Python 3.13）
        try:
            import pdfplumber
            doc = pdfplumber.open(str(pdf_path))
            text = ""
            page_count = len(doc.pages)
            for page in doc.pages:
                t = page.extract_text()
                if t:
                    text += t + "\n"
            doc.close()
            if text.strip():
                return {"text": text, "page_count": page_count}
        except Exception as e:
            logger.warning(f"pdfplumber 提取失败: {e}")

        # 降级：使用 PDFSpecialist
        try:
            from src.agents.pdf_specialist import PDFSpecialist
            specialist = PDFSpecialist()
            result = specialist.extract_text_from_pdf(pdf_path)
            if result.get("text"):
                return result
        except Exception as e:
            logger.warning(f"PDFSpecialist 提取失败: {e}")

        # 最终降级：使用PyMuPDF
        try:
            import fitz
            doc = fitz.open(pdf_path)
            text = ""
            page_count = len(doc)
            for page in doc:
                text += page.get_text()
            doc.close()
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

    def _build_index(self, session_id: str, chunks: list[dict]) -> VectorIndex:
        """为文本块构建向量索引"""
        index = VectorIndex(self.embedding.dimension)

        for chunk in chunks:
            embedding = self.embedding.embed_text(chunk["text"])
            index.add(chunk["id"], embedding, chunk)

        return index

    async def _get_or_load_index(
        self,
        session_id: str,
        session_data: dict
    ) -> VectorIndex:
        """获取或加载会话索引"""
        if session_id in self._session_indexes:
            return self._session_indexes[session_id]

        # 重建索引 — 优先使用 markdown 文本
        markdown_text = session_data.get("markdown_text", "")
        full_text = session_data.get("full_text", "")
        chunk_source = markdown_text if markdown_text.strip() else full_text

        # 如果 chunk_source 为空，尝试重新提取
        if not chunk_source.strip():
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

        chunks = chunk_text(chunk_source)
        index = self._build_index(session_id, chunks)

        self._session_indexes[session_id] = index
        self._session_chunks[session_id] = chunks

        return index

    def _retrieve_chunks(
        self,
        query: str,
        index: VectorIndex,
        chunks: list[dict],
        top_k: int = 5
    ) -> list[dict]:
        """检索相关文本块"""
        query_embedding = self.embedding.embed_text(query)
        results = index.search(query_embedding, top_k)

        retrieved = []
        for chunk_id, score in results:
            chunk_data = index.get_item(chunk_id)
            if chunk_data:
                chunk_data["score"] = score
                retrieved.append(chunk_data)

        return retrieved

    def _get_chat_history(self, session_id: str, max_rounds: int) -> list[dict]:
        """获取聊天历史"""
        messages = self.db.get_pdf_chat_messages(session_id, limit=max_rounds * 2)

        history = []
        for msg in messages:
            content = msg["content"]
            # 将持久化的附件上下文注入用户消息（保证后续对话能引用附件内容）
            if msg["role"] == "user" and msg.get("attachment_context"):
                content = f"{content}\n\n### 附件内容\n{msg['attachment_context']}"
            history.append({
                "role": msg["role"],
                "content": content,
            })

        return history

    def _get_thread_history(self, thread_id: str, max_rounds: int) -> list[dict]:
        """获取线程聊天历史"""
        messages = self.db.get_pdf_chat_thread_messages(thread_id, limit=max_rounds * 2)

        history = []
        for msg in messages:
            content = msg["content"]
            # 将持久化的附件上下文注入用户消息
            if msg["role"] == "user" and msg.get("attachment_context"):
                content = f"{content}\n\n### 附件内容\n{msg['attachment_context']}"
            history.append({
                "role": msg["role"],
                "content": content,
            })

        return history

    async def _generate_response(
        self,
        prompt: str,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        provider_type: Optional[str] = None,
        api_host: Optional[str] = None,
        api_key: Optional[str] = None,
        image_urls: Optional[list[dict]] = None,
        system_prompt: Optional[str] = None,
        user_prompt: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        """生成LLM响应（真正的流式输出）

        使用 LLM 服务的流式生成 API，实现真正的流式输出。
        当有图片附件时，使用适配器构建多模态消息（参考 Cherry Studio 的消息分离方式）。

        Args:
            prompt: 完整提示词（当 system_prompt/user_prompt 不可用时使用）
            provider_id: LLM提供商ID (如果为None则使用默认)
            model_id: 模型ID (如果为None则使用默认)
            provider_type: Provider类型 (openai/anthropic/gemini等)
            api_host: API Host URL
            api_key: API Key
            image_urls: 图片附件的 data URL 列表
            system_prompt: 系统提示词（独立消息，优先于 prompt 中的混合）
            user_prompt: 用户消息文本（优先于 prompt 中的混合）
        """
        has_adapter = provider_type and (api_key or (provider_type or "").lower() == "ollama")

        # 有图片但没有适配器时，记录警告（图片将无法传递给 LLM）
        if image_urls and not has_adapter:
            logger.warning(
                f"[PDF Chat] 有 {len(image_urls)} 张图片但无法构建适配器 "
                f"(provider_type={provider_type}, has_key={bool(api_key)})，图片将被忽略"
            )

        # 有图片时，使用 httpx 直接发请求（绕过 SDK，复刻 Cherry Studio）
        if image_urls and has_adapter:
            import httpx
            import json as _json
            from src.services.llm_adapters import format_provider_url

            prefer_responses = _should_use_responses_api(provider_type, api_host)
            text_content = user_prompt or prompt

            # 格式化 URL
            base_url = format_provider_url(provider_type, api_host) if api_host else api_host
            if base_url and not base_url.rstrip("/").endswith("/v1"):
                base_url = base_url.rstrip("/") + "/v1"
            if base_url and not base_url.startswith(("http://", "https://")):
                base_url = f"https://{base_url}"

            req_headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key or 'sk-placeholder'}",
                "HTTP-Referer": "https://cherry-ai.com",
                "X-Title": "Cherry Studio",
            }

            logger.info(
                f"[PDF Chat] _generate_response 多模态(httpx): prefer_responses={prefer_responses}, "
                f"text_len={len(text_content)}, images={len(image_urls)}, model={model_id}"
            )

            responded = False

            if prefer_responses:
                try:
                    url = f"{base_url}/responses"
                    input_messages = []
                    if system_prompt:
                        input_messages.append({
                            "role": "developer",
                            "content": [{"type": "input_text", "text": system_prompt}]
                        })
                    content_parts = [{"type": "input_text", "text": text_content}]
                    for img in image_urls:
                        content_parts.append({"type": "input_image", "detail": "auto", "image_url": img["url"]})
                    input_messages.append({"role": "user", "content": content_parts})
                    body = {"model": model_id, "input": input_messages, "stream": True}

                    async with httpx.AsyncClient(timeout=120.0) as hc:
                        async with hc.stream("POST", url, headers=req_headers,
                                              content=_json.dumps(body, ensure_ascii=False).encode("utf-8")) as resp:
                            if resp.status_code != 200:
                                error_body = await resp.aread()
                                raise Exception(f"Responses API {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}")
                            async for line in resp.aiter_lines():
                                if not line or not line.startswith("data: "):
                                    continue
                                data_str = line[6:]
                                if data_str.strip() == "[DONE]":
                                    break
                                try:
                                    event = _json.loads(data_str)
                                except _json.JSONDecodeError:
                                    continue
                                if event.get("type") == "response.output_text.delta":
                                    delta = event.get("delta", "")
                                    if delta:
                                        responded = True
                                        yield delta
                                elif event.get("type") == "response.completed":
                                    break
                    if responded:
                        return
                    logger.warning("[PDF Chat] Responses API 空响应，回退到 Chat Completions")
                except Exception as e:
                    logger.warning(f"[PDF Chat] Responses API 失败 ({e})，回退到 Chat Completions")

            # Chat Completions fallback
            try:
                url = f"{base_url}/chat/completions"
                sdk_messages = []
                if system_prompt:
                    sdk_messages.append({"role": "system", "content": system_prompt})
                content_parts = [{"type": "text", "text": text_content}]
                for img in image_urls:
                    content_parts.append({"type": "image_url", "image_url": {"url": img["url"]}})
                sdk_messages.append({"role": "user", "content": content_parts})
                body = {"model": model_id, "messages": sdk_messages, "stream": True, "max_tokens": 4096}

                async with httpx.AsyncClient(timeout=120.0) as hc:
                    async with hc.stream("POST", url, headers=req_headers,
                                          content=_json.dumps(body, ensure_ascii=False).encode("utf-8")) as resp:
                        if resp.status_code != 200:
                            error_body = await resp.aread()
                            raise Exception(f"Chat Completions {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}")
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data: "):
                                continue
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                chunk = _json.loads(data_str)
                            except _json.JSONDecodeError:
                                continue
                            choices = chunk.get("choices", [])
                            if choices:
                                content = choices[0].get("delta", {}).get("content")
                                if content:
                                    yield content
                return
            except Exception as e:
                logger.error(f"[PDF Chat] Chat Completions 多模态也失败: {e}", exc_info=True)
                yield f"\n[图片处理失败: {str(e)[:200]}，回退到纯文本模式]\n"

        try:
            # 使用 LLM 服务的流式生成
            async for chunk in self.llm.generate_stream(
                prompt=prompt,
                tier=ModelTier.SONNET,  # fallback tier
                provider_id=provider_id,
                model_id=model_id,
                provider_type=provider_type,
                api_host=api_host,
                api_key=api_key,
            ):
                yield chunk
        except Exception as e:
            # 如果有直接 provider 配置，不回退（避免触发 circuit breaker）
            if provider_type and api_key:
                import logging
                logging.error(f"LLM 流式生成失败 (provider={provider_type}): {e}")
                yield f"\n\n[错误: LLM 调用失败 - {e}]"
                return

            # 如果流式生成失败，回退到同步生成 + 模拟流式
            import logging
            logging.warning(f"流式生成失败，回退到模拟流式: {e}")

            # 获取完整响应
            response = await self.llm.generate(
                prompt=prompt,
                tier=ModelTier.SONNET,
                provider_id=provider_id,
                model_id=model_id,
            )

            # 按句子分割，模拟流式输出
            sentences = re.split(r'([。！？\.\!\?])', response)

            buffer = ""
            for i, part in enumerate(sentences):
                buffer += part
                # 当遇到句子结束符时，输出整个句子
                if part in '。！？.!?':
                    yield buffer
                    buffer = ""
                    # 添加短暂延迟模拟打字效果
                    await asyncio.sleep(0.02)

            # 输出剩余内容
            if buffer:
                yield buffer

    def _check_provider_tools_support(
        self,
        provider_type: Optional[str],
        api_host: Optional[str],
    ) -> bool:
        """检查提供商是否支持原生工具调用（function calling）

        只有官方 API 端点才使用原生工具调用，所有第三方/兼容 API 都使用
        Prompt Tool Use (XML注入) 以确保一致的 Hub 体验。

        Returns:
            True 如果应该使用原生工具调用，False 使用 Prompt Tool Use
        """
        # 只有官方 API 端点使用原生工具调用
        # 所有第三方/兼容 API 使用 Prompt Tool Use (更一致的体验)
        NATIVE_TOOLS_HOSTS = [
            'api.openai.com',      # OpenAI 官方
            'api.anthropic.com',   # Anthropic 官方
            'generativelanguage.googleapis.com',  # Google Gemini 官方
        ]

        if api_host:
            host_lower = api_host.lower()
            for native_host in NATIVE_TOOLS_HOSTS:
                if native_host in host_lower:
                    return True

        # 所有其他提供商（包括 DeepSeek、OpenRouter、兼容 API 等）
        # 都使用 Prompt Tool Use 模式
        return False

    async def _get_mcp_tools(
        self,
        mcp_mode: str,
        mcp_servers: Optional[list[str]] = None,
    ) -> tuple[list[dict], Optional[str]]:
        """获取 MCP 工具定义

        Args:
            mcp_mode: 'auto' 或 'manual'
            mcp_servers: manual 模式下选中的服务器列表

        Returns:
            (工具定义列表, Auto模式下的系统提示 或 None)
        """
        try:
            from src.services.mcp.manager import get_mcp_manager, initialize_mcp_manager
            manager = get_mcp_manager()

            # 确保 MCP 管理器已初始化（避免启动事件未触发的情况）
            if not manager.is_initialized:
                try:
                    await initialize_mcp_manager()
                    manager = get_mcp_manager()
                except Exception as e:
                    import logging
                    logging.error(f"MCP 管理器初始化失败: {e}")
                    return [], None

            if mcp_mode == 'auto':
                # Auto 模式：返回 Hub 工具 (search, exec) + Hub 系统提示
                # 按需启动所有启用的服务器（Hub 需要它们来聚合工具）
                servers = manager.list_servers()
                for server in servers:
                    if server.get("enabled") and not server.get("running"):
                        try:
                            await manager.start_server(server["name"])
                        except Exception as e:
                            import logging
                            logging.warning(f"MCP Server 启动失败: {server.get('name')}: {e}")

                # 获取 Hub Server
                hub = manager.get_hub_server()

                # 获取 Hub 工具定义和系统提示
                from src.services.mcp.hub.prompts import get_hub_system_prompt
                tools_for_prompt = await hub.get_tools_for_prompt()
                hub_system_prompt = get_hub_system_prompt(tools_for_prompt)
                return hub.get_hub_tools_schema(), hub_system_prompt

            elif mcp_mode == 'manual' and mcp_servers:
                # Manual 模式：只返回选中服务器的工具（不需要 Hub 提示）
                for server_name in mcp_servers:
                    status = manager.get_server_status(server_name)
                    if status and not status.get("running"):
                        try:
                            await manager.start_server(server_name)
                        except Exception as e:
                            import logging
                            logging.warning(f"MCP Server 启动失败: {server_name}: {e}")

                # 返回选中服务器的工具
                from src.services.mcp.naming import to_camel_case, MCP_PREFIX, MCP_DELIMITER
                all_tools = manager.get_claude_tools_schema()
                # 工具名格式: mcp__{serverCamel}__{toolCamel}
                selected_prefixes = [f"{MCP_PREFIX}{to_camel_case(s)}{MCP_DELIMITER}" for s in mcp_servers]
                tools = [
                    t for t in all_tools
                    if any(t.get("name", "").startswith(p) for p in selected_prefixes)
                ]
                return tools, None

            return [], None
        except Exception as e:
            import logging
            logging.error(f"获取 MCP 工具失败: {e}")
            return [], None

    async def _generate_response_with_tools(
        self,
        prompt: str,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        provider_type: Optional[str] = None,
        api_host: Optional[str] = None,
        api_key: Optional[str] = None,
        mcp_tools: list[dict] = None,
        mcp_mode: Optional[str] = None,
        system_prompt: Optional[str] = None,
        user_prompt: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        image_urls: Optional[list[dict]] = None,
        kb_tool_ids: Optional[list[str]] = None,
    ) -> AsyncGenerator[dict, None]:
        """生成 LLM 响应（支持工具调用）

        支持所有具有 tool calling 能力的 LLM 提供商（OpenAI、Anthropic、Gemini 等）。

        Args:
            prompt: 提示词
            provider_id: LLM提供商ID
            model_id: 模型ID
            provider_type: Provider类型 (openai/anthropic/gemini等)
            api_host: API Host URL
            api_key: API Key
            mcp_tools: MCP 工具定义列表 (Claude API 格式)

        Yields:
            事件字典：
            - {"type": "chunk", "content": "..."}
            - {"type": "tool_call", "tool": "...", "args": {...}}
            - {"type": "tool_result", "tool": "...", "result": "..."}
        """
        import logging
        logger = logging.getLogger(__name__)

        # 如果没有工具，回退到普通流式生成
        if not mcp_tools:
            logger.info("[PDF Chat] 没有MCP工具，使用普通流式生成")
            # If reasoning is enabled and we have adapter config, use adapter streaming for thinking
            use_adapter = provider_type and (api_key or (provider_type or "").lower() == "ollama")
            if reasoning_effort and reasoning_effort != 'off' and use_adapter:
                async for event in self._stream_with_thinking(
                    prompt, model_id, provider_type, api_host, api_key,
                    system_prompt, user_prompt, reasoning_effort,
                    image_urls=image_urls,
                ):
                    yield event
            elif image_urls and use_adapter:
                # 有图片附件时使用适配器构建多模态消息（参考 Cherry Studio）
                # 必须分离 system/user 消息，不能把所有内容塞进一个 text
                async for event in self._stream_multimodal(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt or prompt,
                    model_id=model_id,
                    provider_type=provider_type,
                    api_host=api_host,
                    api_key=api_key,
                    image_urls=image_urls,
                ):
                    yield event
            else:
                async for chunk in self._generate_response(
                    prompt, provider_id, model_id, provider_type, api_host, api_key,
                    image_urls=image_urls,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                ):
                    yield {"type": "chunk", "content": chunk}
            return

        # 检查是否有自定义 provider 配置
        # Ollama 不需要 API key
        use_adapter = provider_type and (
            api_key or provider_type.lower() == "ollama"
        )

        # 检查提供商是否支持工具调用
        # 某些国内 API 不支持 OpenAI 的 function calling 接口
        tools_supported = self._check_provider_tools_support(provider_type, api_host)
        if not tools_supported:
            logger.warning(f"[PDF Chat] 提供商不支持原生工具调用，使用 Prompt Tool Use: provider={provider_type}, host={api_host}")
            yield {"type": "notice", "content": "当前模型不支持原生工具调用，已切换到 XML 工具模式"}
            # 使用 Prompt Tool Use 回退
            async for event in self._generate_response_with_prompt_tool_use(
                prompt,
                provider_id,
                model_id,
                provider_type,
                api_host,
                api_key,
                mcp_tools,
                mcp_mode,
                kb_tool_ids=kb_tool_ids,
                image_urls=image_urls,
            ):
                yield event
            return

        logger.info(
            f"[PDF Chat] 工具调用判断: use_adapter={use_adapter}, "
            f"provider_type={provider_type}, has_api_key={bool(api_key)}, "
            f"mcp_tools_count={len(mcp_tools)}"
        )

        if use_adapter:
            # 使用 LLM 适配器进行带工具的生成
            async for event in self._generate_with_adapter_tools(
                prompt=prompt,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                provider_id=provider_id,
                model_id=model_id,
                provider_type=provider_type,
                api_host=api_host,
                api_key=api_key,
                mcp_tools=mcp_tools,
                mcp_mode=mcp_mode,
                reasoning_effort=reasoning_effort,
                image_urls=image_urls,
                kb_tool_ids=kb_tool_ids,
            ):
                yield event
        else:
            # 回退到默认的 Anthropic SDK（通过 self.llm.generate_with_tools）
            # 注意: Anthropic SDK 不支持多模态图片，当有图片时使用 Prompt Tool Use 代替
            if image_urls:
                logger.info("[PDF Chat] Anthropic SDK 不支持图片，回退到 Prompt Tool Use 模式")
                yield {"type": "notice", "content": "当前路径不支持图片工具调用，已切换到 XML 工具模式"}
                async for event in self._generate_response_with_prompt_tool_use(
                    prompt,
                    provider_id,
                    model_id,
                    provider_type or "",
                    api_host,
                    api_key,
                    mcp_tools,
                    mcp_mode,
                    kb_tool_ids=kb_tool_ids,
                    image_urls=image_urls,
                ):
                    yield event
                return

            try:
                result, tool_calls_history = await self.llm.generate_with_tools(
                    prompt=prompt,
                    tools=mcp_tools,
                    tier=ModelTier.SONNET,
                    max_tool_rounds=5,
                )

                # Yield tool call info for display
                for tool_call in tool_calls_history:
                    # Generate call_id if not present
                    call_id = tool_call.get("id") or f"call_{uuid.uuid4().hex[:16]}"
                    yield {
                        "type": "tool_call",
                        "tool": tool_call.get("name"),
                        "args": tool_call.get("input", {}),
                        "call_id": call_id,
                    }

                # 输出最终结果（模拟流式）
                sentences = re.split(r'([。！？\.\!\?])', result)
                buffer = ""
                for part in sentences:
                    buffer += part
                    if part in '。！？.!?':
                        yield {"type": "chunk", "content": buffer}
                        buffer = ""
                        await asyncio.sleep(0.02)
                if buffer:
                    yield {"type": "chunk", "content": buffer}

            except Exception as e:
                logger.error(f"Anthropic SDK 工具调用失败: {e}")
                # 回退到普通生成
                async for chunk in self._generate_response(
                    prompt, provider_id, model_id, provider_type, api_host, api_key,
                    image_urls=image_urls,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                ):
                    yield {"type": "chunk", "content": chunk}

    async def _generate_with_adapter_tools(
        self,
        prompt: str,
        provider_id: Optional[str],
        model_id: Optional[str],
        provider_type: str,
        api_host: Optional[str],
        api_key: str,
        mcp_tools: list[dict],
        mcp_mode: Optional[str] = None,
        max_tool_rounds: int = 5,
        system_prompt: Optional[str] = None,
        user_prompt: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        image_urls: Optional[list[dict]] = None,
        kb_tool_ids: Optional[list[str]] = None,
    ) -> AsyncGenerator[dict, None]:
        """使用 LLM 适配器进行带工具的生成

        支持 OpenAI、Anthropic、Gemini 等所有具有 tool calling 能力的提供商。

        Args:
            prompt: 提示词
            model_id: 模型ID
            provider_type: Provider 类型
            api_host: API Host URL
            api_key: API Key
            mcp_tools: Claude API 格式的工具定义列表
            max_tool_rounds: 最大工具调用轮数
            kb_tool_ids: 知识库相关工具 ID 列表
        """
        import logging
        logger = logging.getLogger(__name__)

        from src.services.llm_adapters import (
            create_adapter_for_provider,
            CompletionRequest,
            CompletionResponse,
            Message,
            MessageRole,
            MessageContent,
            ToolDefinition,
            UsageInfo,
        )

        logger.info(
            f"[PDF Chat] 使用适配器进行工具调用: provider_type={provider_type}, "
            f"model={model_id}, tools_count={len(mcp_tools)}"
        )

        # 转换工具定义格式：Claude API -> ToolDefinition
        tools = self._convert_claude_tools_to_adapter(mcp_tools)

        # 获取 MCP manager 用于执行工具
        from src.services.mcp.manager import get_mcp_manager
        from src.services.mcp.pipeline import ToolExecutionPipeline
        from src.services.mcp.config import get_mcp_settings
        mcp_manager = get_mcp_manager()
        mcp_settings = get_mcp_settings()

        # Create unified pipeline for tool execution (Cherry alignment)
        hub_server = mcp_manager.get_hub_server() if hasattr(mcp_manager, 'get_hub_server') else None
        pipeline = ToolExecutionPipeline(
            mcp_manager=mcp_manager,
            hub_server=hub_server,
            max_depth=max_tool_rounds,
            concurrent_limit=mcp_settings.max_concurrent_calls,
            kb_tool_ids=kb_tool_ids or [],
        )

        # 设置 Hub 审批回调（用于 Auto 模式下的工具审批）
        hub_approval_queue: asyncio.Queue = asyncio.Queue()
        if hub_server:
            def on_hub_approval_needed(request_id: str, server_name: str, tool_name: str, args: dict):
                """Hub 工具需要审批时的回调"""
                logger.info(f"[PDF Chat] Hub approval needed: {server_name}/{tool_name} (request_id={request_id})")
                hub_approval_queue.put_nowait({
                    "type": "pending_approval",
                    "tool": f"mcp__{server_name}__{tool_name}",
                    "call_id": f"hub_{request_id[:16]}",
                    "request_id": request_id,
                    "args": args,
                })
            hub_server.set_approval_callback(on_hub_approval_needed, timeout=60)

        adapter = None
        effective_provider_type = self._resolve_effective_provider_type(
            provider_type, api_host, model_id
        )
        try:
            # 创建适配器（用户选择 openai-response 或检测到 o 系列模型则使用 /responses 端点）
            adapter = create_adapter_for_provider(
                provider_type=effective_provider_type,
                api_key=api_key or "",
                api_host=api_host,
                default_model=model_id,
            )

            # 构建初始消息
            messages = []
            if system_prompt:
                messages.append(Message(role=MessageRole.SYSTEM, content=system_prompt))

            # 构建用户消息（支持多模态：文本 + 图片）
            user_text = user_prompt or prompt
            if image_urls:
                # 多模态消息：文本 + 图片
                content_parts = [MessageContent(type="text", text=user_text)]
                for img in image_urls:
                    content_parts.append(MessageContent(
                        type="image_url",
                        image_url=img["url"],
                    ))
                messages.append(Message(role=MessageRole.USER, content=content_parts))
                logger.info(f"[PDF Chat] 构建多模态消息: text + {len(image_urls)} 张图片")
            else:
                messages.append(Message(role=MessageRole.USER, content=user_text))

            # 工具调用循环
            has_yielded_content = False
            for round_num in range(max_tool_rounds):
                if not pipeline.check_depth():
                    logger.warning(f"[PDF Chat] Tool recursion depth limit reached: {pipeline.current_depth}/{pipeline.max_depth}")
                    break
                pipeline.increment_depth()
                logger.info(f"[PDF Chat] 工具调用轮次 {round_num + 1}/{max_tool_rounds}")

                # 调用 LLM
                extra_params = {}
                if reasoning_effort and reasoning_effort != 'off':
                    extra_params = self._build_reasoning_params(
                        reasoning_effort, effective_provider_type, model_id
                    )
                request = CompletionRequest(
                    messages=messages,
                    model=model_id,
                    tools=tools,
                    tool_choice="auto",
                    max_tokens=4096,
                    extra=extra_params,
                )

                # 使用流式调用以实时展示思考过程（而非 complete 一次性返回）
                thinking_started_round = False
                thinking_has_text_round = False
                text_parts = []
                final_tool_calls = None
                final_usage = None

                async for chunk in adapter.stream(request):
                    # 流式思考内容 → 实时推送前端
                    if chunk.thinking:
                        if chunk.thinking == "__reasoning_start__":
                            # 代理返回 reasoning 输出项但无 summary 文本
                            if not thinking_started_round:
                                thinking_started_round = True
                                yield {"type": "thinking_start"}
                                has_yielded_content = True
                        else:
                            # 实际思考文本（含 batch summary 回退文本）
                            if not thinking_started_round:
                                thinking_started_round = True
                                yield {"type": "thinking_start"}
                                has_yielded_content = True
                            yield {"type": "thinking_delta", "content": chunk.thinking}
                            thinking_has_text_round = True
                    # 流式文本 — Cherry Studio 模式：文本到达时关闭思考
                    if chunk.text:
                        if thinking_started_round:
                            yield {"type": "thinking_complete"}
                            thinking_started_round = False
                        text_parts.append(chunk.text)
                    # 最终 chunk 携带工具调用和 usage
                    if chunk.is_final:
                        final_tool_calls = chunk.tool_calls
                        final_usage = chunk.usage

                # 安全关闭
                if thinking_started_round:
                    yield {"type": "thinking_complete"}

                # 构造等效 response 对象以复用后续逻辑
                response = CompletionResponse(
                    text="".join(text_parts),
                    usage=final_usage or UsageInfo(input_tokens=0, output_tokens=0, total_tokens=0),
                    tool_calls=final_tool_calls or [],
                    finish_reason="completed",
                    model=model_id or "",
                    thinking_content="",
                )

                logger.info(
                    f"[PDF Chat] LLM响应: text_length={len(response.text or '')}, "
                    f"tool_calls_count={len(response.tool_calls) if response.tool_calls else 0}, "
                    f"finish_reason={getattr(response, 'finish_reason', 'N/A')}"
                )
                if response.tool_calls:
                    logger.info(f"[PDF Chat] 工具调用列表: {[tc.name for tc in response.tool_calls]}")

                # 检查是否有工具调用
                if response.tool_calls:
                    # 处理所有工具调用
                    tool_results = []
                    for tc in response.tool_calls:
                        # Use adapter's tool call id or generate one
                        call_id = tc.id or f"call_{uuid.uuid4().hex[:16]}"
                        logger.info(f"[PDF Chat] 调用工具: {tc.name} (call_id={call_id}) args={tc.arguments}")

                        # 发送工具调用事件
                        yield {
                            "type": "tool_call",
                            "tool": tc.name,
                            "args": tc.arguments,
                            "call_id": call_id,
                        }
                        has_yielded_content = True

                        # 使用统一 Pipeline 执行工具（带 Hub 审批事件轮询）
                        is_hub_tool = tc.name in ("search", "exec")
                        if is_hub_tool and hub_server:
                            # Hub 工具需要轮询审批队列
                            exec_task = asyncio.create_task(
                                pipeline.execute_tool(tc.name, tc.arguments, call_id)
                            )
                            while not exec_task.done():
                                # 检查队列中的审批事件
                                try:
                                    approval_event = hub_approval_queue.get_nowait()
                                    logger.info(f"[PDF Chat] Yielding Hub approval event: {approval_event}")
                                    yield approval_event
                                except asyncio.QueueEmpty:
                                    pass
                                # 短暂等待让任务继续执行
                                await asyncio.sleep(0.1)
                            result = await exec_task
                        else:
                            result = await pipeline.execute_tool(tc.name, tc.arguments, call_id)

                        # 检查是否需要审批（Manual 模式的工具）
                        if result.pending_approval and result.approval_request_id:
                            logger.info(f"[PDF Chat] 工具需要审批: {tc.name} (request_id={result.approval_request_id})")

                            # 发送审批请求事件到前端
                            yield {
                                "type": "pending_approval",
                                "tool": tc.name,
                                "call_id": call_id,
                                "request_id": result.approval_request_id,
                                "args": tc.arguments,
                            }

                            # 等待审批结果
                            from src.services.mcp.permissions import get_permission_manager
                            permission_manager = get_permission_manager()
                            approved = await permission_manager.wait_for_approval(
                                result.approval_request_id, timeout=60
                            )

                            if approved:
                                logger.info(f"[PDF Chat] 工具已批准，继续执行: {tc.name}")
                                # 执行已批准的工具
                                result = await pipeline.execute_approved_tool(tc.name, tc.arguments, call_id)
                                result_str = result.result
                            else:
                                # 审批被拒绝或超时
                                logger.info(f"[PDF Chat] 工具审批被拒绝或超时: {tc.name}")
                                result_str = f"Tool {tc.name} was rejected or approval timed out"
                        else:
                            result_str = result.result

                        # 发送工具结果事件 (with matching call_id)
                        tool_result_event = {
                            "type": "tool_result",
                            "tool": tc.name,
                            "result": pipeline.truncate_result(result_str),
                            "call_id": call_id,
                            "is_error": result.is_error,
                        }
                        logger.info(f"[PDF Chat] Yielding tool_result event: call_id={call_id}, tool={tc.name}")
                        yield tool_result_event

                        tool_results.append({
                            "id": tc.id,
                            "name": tc.name,
                            "result": result_str,
                        })

                    # 添加助手消息（包含工具调用）
                    assistant_content = []
                    for tc in response.tool_calls:
                        assistant_content.append(MessageContent(
                            type="tool_use",
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            tool_input=tc.arguments,
                        ))
                    messages.append(Message(role=MessageRole.ASSISTANT, content=assistant_content))

                    # 添加工具结果
                    for tr in tool_results:
                        messages.append(Message(
                            role=MessageRole.TOOL,
                            content=[MessageContent(
                                type="tool_result",
                                tool_call_id=tr["id"],
                                tool_name=tr["name"],
                                tool_result=tr["result"],
                            )],
                            name=tr["name"],
                        ))

                    # 中间轮次的文本（LLM 的 reasoning/commentary）不发送给用户
                    # 只有最终轮次（无工具调用）的文本才发送
                    if response.text:
                        logger.debug(f"[PDF Chat] 中间轮次文本（不发送）: {response.text[:200]}...")

                else:
                    # 没有工具调用，输出最终响应
                    if response.text:
                        cleaned_text = self._strip_tool_result_leaks(response.text, pipeline.results_history)
                        if cleaned_text != response.text:
                            logger.warning(f"[PDF Chat] _strip_tool_result_leaks removed content (fallback cleanup triggered)")
                        # 模拟流式输出
                        sentences = re.split(r'([。！？\.\!\?])', cleaned_text)
                        buffer = ""
                        for part in sentences:
                            buffer += part
                            if part in '。！？.!?':
                                yield {"type": "chunk", "content": buffer}
                                buffer = ""
                                await asyncio.sleep(0.02)
                        if buffer:
                            yield {"type": "chunk", "content": buffer}
                    break

        except Exception as e:
            import traceback
            logger.error(f"[PDF Chat] 适配器工具调用失败: {e}\n{traceback.format_exc()}")

            # 如果已经向前端发送了内容（工具调用/文本），不要回退重新生成（会导致重复内容）
            if has_yielded_content:
                logger.warning("[PDF Chat] 跳过回退：已有内容发送到前端，回退会导致重复")
                yield {"type": "chunk", "content": f"\n\n[工具调用出错: {str(e)[:100]}]"}
                return

            # 通知前端发生了回退
            yield {"type": "notice", "content": f"原生工具调用失败，尝试 XML 工具模式: {str(e)[:100]}"}
            # 尝试使用 Prompt Tool Use 回退
            try:
                async for event in self._generate_response_with_prompt_tool_use(
                    prompt,
                    provider_id,
                    model_id,
                    provider_type,
                    api_host,
                    api_key,
                    mcp_tools,
                    mcp_mode,
                    kb_tool_ids=kb_tool_ids,
                    image_urls=image_urls,
                ):
                    yield event
            except Exception as fallback_error:
                logger.error(f"[PDF Chat] Prompt Tool Use 也失败，回退到无工具模式: {fallback_error}")
                yield {"type": "notice", "content": f"工具调用完全失败，回退到普通对话: {str(fallback_error)[:100]}"}
                async for chunk in self._generate_response(
                    prompt, None, model_id, provider_type, api_host, api_key,
                    image_urls=image_urls,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                ):
                    yield {"type": "chunk", "content": chunk}
        finally:
            if adapter:
                await adapter.close()

    def _build_reasoning_params(
        self,
        reasoning_effort: str,
        provider_type: Optional[str],
        model_id: Optional[str],
    ) -> dict:
        """构建推理/思维链参数（传入 CompletionRequest.extra）

        根据提供商类型返回不同格式的推理参数。

        Args:
            reasoning_effort: low/medium/high
            provider_type: 适配器类型
            model_id: 模型ID

        Returns:
            extra params dict for CompletionRequest
        """
        pt = (provider_type or "").lower()
        model_lower = (model_id or "").lower()

        # Normalize effort
        effort_raw = (reasoning_effort or "").lower()
        if effort_raw in {"low", "medium", "high"}:
            effort = effort_raw
        elif effort_raw in {"very_high", "xhigh"}:
            effort = "high"
        elif effort_raw in {"auto"}:
            effort = "medium"
        else:
            effort = "medium"

        def wrap_newapi_params(params: dict) -> dict:
            if not params or pt != "newapi":
                return params
            if "extra_body" in params:
                return params
            # Keep native OpenAI reasoning fields at top-level
            if set(params.keys()) <= {"reasoning_effort", "reasoning", "reasoningEffort"}:
                return params
            return {"extra_body": params}

        # Effort → budget mapping (fraction of max_tokens=4096)
        budget_map = {"low": 1024, "medium": 4096, "high": 8192}
        budget = budget_map.get(effort, 4096)

        # Provider-specific handling first
        if pt == "openai-response":
            return wrap_newapi_params({
                "reasoning": {"effort": effort, "summary": "detailed"},
            })

        if pt in ("openrouter",):
            return wrap_newapi_params({"reasoning": {"effort": effort}})

        if pt in ("gemini", "google"):
            return wrap_newapi_params({
                "generationConfig": {
                    "thinkingConfig": {
                        "includeThoughts": True,
                        "thinkingBudget": budget,
                    }
                }
            })

        if pt == "anthropic":
            # Anthropic thinking
            return wrap_newapi_params({
                "thinking": {"type": "enabled", "budget_tokens": budget},
            })

        # Model-specific detection (these may use OpenAI-compatible APIs)
        if "deepseek" in model_lower:
            return wrap_newapi_params({"thinking": {"type": "enabled"}})
        if "qwen" in model_lower:
            return wrap_newapi_params({"enable_thinking": True, "thinking_budget": budget})
        if "doubao" in model_lower:
            return wrap_newapi_params({"reasoningEffort": effort})

        if pt in ("openai", "openai-chat", "openai-compatible", "newapi"):
            # OpenAI o1/o3/gpt-5 style reasoning models
            if re.match(r"^(o1|o3|gpt-5)", model_lower):
                effort_map = {"low": "low", "medium": "medium", "high": "high"}
                return wrap_newapi_params({"reasoning_effort": effort_map.get(effort, "medium")})
            # Gemini OpenAI-compatible endpoints (Gemini 3 thinking models)
            if "gemini" in model_lower:
                if "gemini-3" in model_lower:
                    return wrap_newapi_params({"reasoning_effort": effort})
                return wrap_newapi_params({
                    "extra_body": {
                        "google": {
                            "thinking_config": {
                                "thinking_budget": budget,
                                "include_thoughts": True,
                            }
                        }
                    }
                })
            return {}

        return {}

    def _is_responses_api(self, provider_type: str) -> bool:
        """Check if provider uses the OpenAI Responses API instead of Chat Completions.

        Returns True when the user explicitly configured the model's endpointType
        as 'openai-response', indicating the proxy supports the /v1/responses endpoint.
        """
        return (provider_type or "").lower() in ("openai-response", "openai-responses")

    async def _stream_multimodal(
        self,
        system_prompt: Optional[str],
        user_prompt: str,
        model_id: Optional[str],
        provider_type: str,
        api_host: Optional[str],
        api_key: str,
        image_urls: list[dict],
    ) -> AsyncGenerator[dict, None]:
        """流式生成多模态消息（绕过 SDK，用 httpx 复刻 Cherry Studio 的 HTTP 请求）

        fallback 链：
        1. openai-response → Responses API (POST /v1/responses)  — raw httpx
        2. 其他 / 回退     → Chat Completions (POST /v1/chat/completions) — raw httpx
        3. 全部失败        → 纯文本回退
        """
        import httpx
        import json as _json
        from src.services.llm_adapters import format_provider_url

        prefer_responses = _should_use_responses_api(provider_type, api_host)

        # 构建 base URL（与 Cherry Studio 保持一致）
        raw_host = api_host or ""
        base_url = format_provider_url(provider_type, api_host) if api_host else api_host
        if base_url and not base_url.rstrip("/").endswith("/v1"):
            base_url = base_url.rstrip("/") + "/v1"
        if base_url and not base_url.startswith(("http://", "https://")):
            base_url = f"https://{base_url}"

        # Cherry Studio 风格 headers
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key or 'sk-placeholder'}",
            "HTTP-Referer": "https://cherry-ai.com",
            "X-Title": "Cherry Studio",
        }

        logger.info(
            f"[PDF Chat] 多模态流式生成(httpx): prefer_responses={prefer_responses}, "
            f"system={'yes' if system_prompt else 'no'}, "
            f"text_len={len(user_prompt)}, images={len(image_urls)}, "
            f"base_url={base_url}, model={model_id}"
        )

        # === 尝试 1: Responses API (Cherry Studio 的 OpenAIResponseAPIClient 格式) ===
        if prefer_responses:
            try:
                url = f"{base_url}/responses"
                input_messages = []
                if system_prompt:
                    input_messages.append({
                        "role": "developer",
                        "content": [{"type": "input_text", "text": system_prompt}]
                    })
                content_parts = [{"type": "input_text", "text": user_prompt}]
                for img in image_urls:
                    content_parts.append({
                        "type": "input_image",
                        "detail": "auto",
                        "image_url": img["url"],
                    })
                input_messages.append({"role": "user", "content": content_parts})

                body = {
                    "model": model_id,
                    "input": input_messages,
                    "stream": True,
                }

                logger.info(f"[PDF Chat] httpx POST {url} (Responses API)")

                async with httpx.AsyncClient(timeout=120.0) as client:
                    async with client.stream(
                        "POST", url, headers=headers,
                        content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    ) as resp:
                        if resp.status_code != 200:
                            error_body = await resp.aread()
                            raise Exception(
                                f"Responses API {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}"
                            )

                        has_content = False
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data: "):
                                continue
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                event = _json.loads(data_str)
                            except _json.JSONDecodeError:
                                continue
                            # Responses API: response.output_text.delta
                            evt_type = event.get("type", "")
                            if evt_type == "response.output_text.delta":
                                delta = event.get("delta", "")
                                if delta:
                                    has_content = True
                                    yield {"type": "chunk", "content": delta}
                            # 也处理 response.completed
                            elif evt_type == "response.completed":
                                break

                        if has_content:
                            return
                        logger.warning("[PDF Chat] Responses API 返回空内容，回退到 Chat Completions")

            except Exception as e:
                logger.warning(f"[PDF Chat] Responses API 失败 ({e})，回退到 Chat Completions")

        # === 尝试 2: Chat Completions API (Cherry Studio 的 OpenAIApiClient 格式) ===
        try:
            url = f"{base_url}/chat/completions"
            sdk_messages = []
            if system_prompt:
                sdk_messages.append({"role": "system", "content": system_prompt})
            content_parts = [{"type": "text", "text": user_prompt}]
            for img in image_urls:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": img["url"]}
                })
            sdk_messages.append({"role": "user", "content": content_parts})

            body = {
                "model": model_id,
                "messages": sdk_messages,
                "stream": True,
                "max_tokens": 4096,
            }

            logger.info(f"[PDF Chat] httpx POST {url} (Chat Completions)")

            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST", url, headers=headers,
                    content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                ) as resp:
                    if resp.status_code != 200:
                        error_body = await resp.aread()
                        raise Exception(
                            f"Chat Completions {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}"
                        )

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str.strip() == "[DONE]":
                            break
                        try:
                            chunk = _json.loads(data_str)
                        except _json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices", [])
                        if choices:
                            delta = choices[0].get("delta", {})
                            content = delta.get("content")
                            if content:
                                yield {"type": "chunk", "content": content}

            return
        except Exception as e:
            error_msg = str(e)
            logger.error(f"[PDF Chat] Chat Completions 多模态也失败: {error_msg}", exc_info=True)

            # 告知用户图片处理失败，回退到纯文本
            yield {"type": "chunk", "content": f"\n\n[图片处理失败: {error_msg[:200]}，回退到纯文本模式]\n\n"}
            try:
                full_prompt = (system_prompt + "\n\n" if system_prompt else "") + user_prompt
                async for chunk in self._generate_response(
                    full_prompt, None, model_id, provider_type, api_host, api_key,
                ):
                    yield {"type": "chunk", "content": chunk}
            except Exception as fallback_err:
                logger.error(f"[PDF Chat] 多模态回退也失败: {fallback_err}")
                yield {"type": "chunk", "content": f"\n[LLM 调用失败: {str(fallback_err)[:100]}]"}

    async def _stream_with_thinking(
        self,
        prompt: str,
        model_id: Optional[str],
        provider_type: str,
        api_host: Optional[str],
        api_key: str,
        system_prompt: Optional[str],
        user_prompt: Optional[str],
        reasoning_effort: str,
        image_urls: Optional[list[dict]] = None,
    ) -> AsyncGenerator[dict, None]:
        """流式生成（支持 thinking 事件）

        对齐 Cherry Studio 实现：
        1. Responses API (httpx) — reasoning.effort + reasoning.summary
        2. Chat Completions (httpx) — reasoning_effort 顶层参数
        3. 全部失败 → _generate_response 纯文本回退
        """
        import httpx
        import json as _json
        from src.services.llm_adapters import format_provider_url

        use_responses = _should_use_responses_api(provider_type, api_host)

        # 格式化 URL
        base_url = format_provider_url(provider_type, api_host) if api_host else api_host
        if base_url and not base_url.rstrip("/").endswith("/v1"):
            base_url = base_url.rstrip("/") + "/v1"
        if base_url and not base_url.startswith(("http://", "https://")):
            base_url = f"https://{base_url}"

        user_text = user_prompt or prompt

        # Normalize effort (very_high/xhigh → high)
        effort = reasoning_effort.lower() if reasoning_effort else "medium"
        if effort in ("very_high", "xhigh"):
            effort = "high"
        elif effort not in ("low", "medium", "high"):
            effort = "medium"

        # Cherry Studio headers
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key or 'sk-placeholder'}",
            "HTTP-Referer": "https://cherry-ai.com",
            "X-Title": "Cherry Studio",
        }

        api_name = "Responses" if use_responses else "Chat Completions"
        logger.info(
            f"[PDF Chat] _stream_with_thinking ({api_name}): model={model_id}, "
            f"images={len(image_urls) if image_urls else 0}, reasoning={effort}, "
            f"base_url={base_url}"
        )

        thinking_started = False

        # === 尝试 1: Responses API (Cherry Studio 的 OpenAIResponseAPIClient 格式) ===
        if use_responses:
            try:
                input_messages = []
                if system_prompt:
                    input_messages.append({
                        "role": "developer",
                        "content": [{"type": "input_text", "text": system_prompt}]
                    })
                if image_urls:
                    content_parts = [{"type": "input_text", "text": user_text}]
                    for img in image_urls:
                        content_parts.append({
                            "type": "input_image",
                            "detail": "auto",
                            "image_url": img["url"],
                        })
                    input_messages.append({"role": "user", "content": content_parts})
                else:
                    input_messages.append({"role": "user", "content": user_text})

                # Cherry Studio 格式：reasoning.effort + reasoning.summary
                body: dict = {
                    "model": model_id,
                    "input": input_messages,
                    "stream": True,
                    "max_output_tokens": 4096,
                    "reasoning": {
                        "effort": effort,
                        "summary": "detailed",
                    },
                }

                url = f"{base_url}/responses"
                logger.info(f"[PDF Chat] httpx POST {url} (Responses + thinking, effort={effort})")

                has_content = False
                thinking_has_text = False  # 是否收到了实际的思考文本
                async with httpx.AsyncClient(timeout=180.0) as hc:
                    async with hc.stream(
                        "POST", url, headers=headers,
                        content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    ) as resp:
                        if resp.status_code != 200:
                            error_body = await resp.aread()
                            raise Exception(
                                f"Responses API {resp.status_code}: "
                                f"{error_body.decode('utf-8', errors='replace')[:300]}"
                            )
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data: "):
                                continue
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                event = _json.loads(data_str)
                            except _json.JSONDecodeError:
                                continue
                            evt_type = event.get("type", "")

                            # === 推理输出项开始（所有代理都会发送） ===
                            if evt_type == "response.output_item.added":
                                item = event.get("item", {})
                                if item.get("type") == "reasoning" and not thinking_started:
                                    thinking_started = True
                                    yield {"type": "thinking_start"}

                            # === 推理输出项完成 — 提取批量 summary 文本（Cherry Studio 模式） ===
                            elif evt_type == "response.output_item.done":
                                item = event.get("item", {})
                                if item.get("type") == "reasoning":
                                    # Cherry Studio: 不在 output_item.done 关闭思考
                                    # 提取 item.summary 中的批量文本作为回退
                                    summary_list = item.get("summary", [])
                                    if summary_list:
                                        for s in summary_list:
                                            if s.get("type") == "summary_text" and s.get("text"):
                                                if not thinking_started:
                                                    thinking_started = True
                                                    yield {"type": "thinking_start"}
                                                yield {"type": "thinking_delta", "content": s["text"]}
                                                thinking_has_text = True
                                                has_content = True

                            # Reasoning summary part separator (Cherry Studio alignment)
                            elif evt_type == "response.reasoning_summary_part.added":
                                if thinking_started:
                                    yield {"type": "thinking_delta", "content": "\n\n"}

                            # Reasoning text (thinking content — 部分代理支持)
                            elif evt_type in (
                                "response.reasoning_text.delta",
                                "response.reasoning_summary_text.delta",
                            ):
                                if not thinking_started:
                                    thinking_started = True
                                    yield {"type": "thinking_start"}
                                yield {"type": "thinking_delta", "content": event.get("delta", "")}
                                thinking_has_text = True
                                has_content = True

                            # Normal text output
                            elif evt_type == "response.output_text.delta":
                                # 安全检查：如果因为某种原因思考还没关闭，在此关闭
                                if thinking_started:
                                    yield {"type": "thinking_complete"}
                                    thinking_started = False
                                delta = event.get("delta", "")
                                if delta:
                                    has_content = True
                                    yield {"type": "chunk", "content": delta}

                            elif evt_type == "response.completed":
                                break

                if has_content:
                    if thinking_started:
                        yield {"type": "thinking_complete"}
                    return
                logger.warning("[PDF Chat] Responses API thinking 返回空内容，回退到 Chat Completions")

            except Exception as e:
                logger.warning(f"[PDF Chat] Responses API thinking 失败 ({e})，回退到 Chat Completions")

        # === 尝试 2: Chat Completions (httpx) — reasoning_effort 顶层参数 ===
        try:
            sdk_messages = []
            if system_prompt:
                sdk_messages.append({"role": "system", "content": system_prompt})
            if image_urls:
                content_parts = [{"type": "text", "text": user_text}]
                for img in image_urls:
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": img["url"]}
                    })
                sdk_messages.append({"role": "user", "content": content_parts})
            else:
                sdk_messages.append({"role": "user", "content": user_text})

            # Chat Completions 用 reasoning_effort 顶层参数（Cherry Studio 格式）
            body = {
                "model": model_id,
                "messages": sdk_messages,
                "stream": True,
                "max_tokens": 4096,
            }
            body.update(_build_chat_completions_reasoning_params(provider_type, model_id, effort))

            url = f"{base_url}/chat/completions"
            logger.info(f"[PDF Chat] httpx POST {url} (Chat Completions + thinking, effort={effort})")

            thinking_started = False

            async with httpx.AsyncClient(timeout=180.0) as hc:
                async with hc.stream(
                    "POST", url, headers=headers,
                    content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                ) as resp:
                    if resp.status_code != 200:
                        error_body = await resp.aread()
                        raise Exception(
                            f"Chat Completions {resp.status_code}: "
                            f"{error_body.decode('utf-8', errors='replace')[:300]}"
                        )
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str.strip() == "[DONE]":
                            break
                        try:
                            chunk = _json.loads(data_str)
                        except _json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices", [])
                        if not choices:
                            continue
                        delta = choices[0].get("delta", {})

                        # Thinking/reasoning content
                        thinking_content = delta.get("reasoning_content") or delta.get("reasoning") or ""
                        if thinking_content:
                            if not thinking_started:
                                thinking_started = True
                                yield {"type": "thinking_start"}
                            yield {"type": "thinking_delta", "content": thinking_content}

                        # Text content
                        content = delta.get("content")
                        if content:
                            if thinking_started:
                                yield {"type": "thinking_complete"}
                                thinking_started = False
                            yield {"type": "chunk", "content": content}

            if thinking_started:
                yield {"type": "thinking_complete"}
            return

        except Exception as e:
            error_msg = str(e)
            logger.error(f"[PDF Chat] Chat Completions thinking 也失败: {error_msg}", exc_info=True)

            # === 尝试 3: 回退到纯文本流式（无 reasoning）===
            yield {"type": "chunk", "content": f"\n\n[思考模式失败: {error_msg[:150]}，回退到普通模式]\n\n"}
            async for chunk in self._generate_response(
                prompt, None, model_id, provider_type, api_host, api_key,
                image_urls=image_urls,
                system_prompt=system_prompt,
                user_prompt=user_prompt or prompt,
            ):
                yield {"type": "chunk", "content": chunk}

    def _convert_claude_tools_to_adapter(self, claude_tools: list[dict]) -> list:
        """将 Claude API 格式的工具定义转换为适配器的 ToolDefinition 格式

        Claude API 格式:
        {
            "name": "tool_name",
            "description": "Tool description",
            "input_schema": {
                "type": "object",
                "properties": {...},
                "required": [...]
            }
        }

        ToolDefinition 格式:
        ToolDefinition(
            name="tool_name",
            description="Tool description",
            parameters={...}  # JSON Schema
        )
        """
        from src.services.llm_adapters import ToolDefinition

        tools = []
        for ct in claude_tools:
            tools.append(ToolDefinition(
                name=ct.get("name", ""),
                description=ct.get("description", ""),
                parameters=ct.get("input_schema", {}),
            ))
        return tools

    async def _generate_response_with_prompt_tool_use(
        self,
        prompt: str,
        provider_id: Optional[str],
        model_id: str,
        provider_type: str,
        api_host: Optional[str],
        api_key: Optional[str],
        mcp_tools: list[dict],
        mcp_mode: Optional[str] = None,
        max_tool_rounds: int = 5,
        kb_tool_ids: Optional[list[str]] = None,
        image_urls: Optional[list[dict]] = None,
    ) -> AsyncGenerator[dict, None]:
        """使用 Prompt Tool Use (XML格式) 生成带工具调用的响应

        用于不支持原生工具调用的模型的回退方案。

        Args:
            prompt: 用户问题
            provider_id: Provider ID
            model_id: 模型ID
            provider_type: Provider类型
            api_host: API Host URL
            api_key: API Key
            mcp_tools: Claude API 格式的工具定义列表
            max_tool_rounds: 最大工具调用轮数

        Yields:
            事件字典：
            - {"type": "chunk", "content": "..."}
            - {"type": "tool_call", "tool": "...", "args": {...}}
            - {"type": "tool_result", "tool": "...", "result": "..."}
        """
        from src.services.mcp.prompt_tool_use import (
            format_tools_prompt,
            format_tool_result,
            format_tool_error,
            StreamingTagExtractor,
        )
        from src.services.mcp.manager import get_mcp_manager
        from src.services.mcp.pipeline import ToolExecutionPipeline
        from src.services.mcp.config import get_mcp_settings

        logger.info(f"[PDF Chat] 使用 Prompt Tool Use 模式: tools_count={len(mcp_tools)}")

        # 生成工具提示（对齐 Cherry Studio）
        tools_prompt = format_tools_prompt(mcp_tools, user_system_prompt=prompt, mcp_mode=mcp_mode)

        # 构建增强的 prompt（系统提示 + 用户指令）
        enhanced_prompt = tools_prompt or prompt

        # 当有图片时，生成不含用户问题的工具系统提示（用于 system/user 消息分离）
        tools_system_only = None
        if image_urls:
            tools_system_only = format_tools_prompt(mcp_tools, user_system_prompt="", mcp_mode=mcp_mode)

        mcp_manager = get_mcp_manager()
        mcp_settings = get_mcp_settings()

        # Create unified pipeline for tool execution (Cherry alignment)
        hub_server = mcp_manager.get_hub_server() if hasattr(mcp_manager, 'get_hub_server') else None
        pipeline = ToolExecutionPipeline(
            mcp_manager=mcp_manager,
            hub_server=hub_server,
            max_depth=max_tool_rounds,
            concurrent_limit=mcp_settings.max_concurrent_calls,
            kb_tool_ids=kb_tool_ids or [],
        )

        # 设置 Hub 审批回调（用于 Auto 模式下的工具审批）
        hub_approval_queue: asyncio.Queue = asyncio.Queue()
        if hub_server:
            def on_hub_approval_needed(request_id: str, server_name: str, tool_name: str, args: dict):
                """Hub 工具需要审批时的回调"""
                logger.info(f"[PDF Chat] Hub approval needed (XML): {server_name}/{tool_name} (request_id={request_id})")
                hub_approval_queue.put_nowait({
                    "type": "pending_approval",
                    "tool": f"mcp__{server_name}__{tool_name}",
                    "call_id": f"hub_{request_id[:16]}",
                    "request_id": request_id,
                    "args": args,
                })
            hub_server.set_approval_callback(on_hub_approval_needed, timeout=60)

        for round_num in range(max_tool_rounds):
            if not pipeline.check_depth():
                logger.warning(f"[PDF Chat] Tool recursion depth limit reached: {pipeline.current_depth}/{pipeline.max_depth}")
                break
            pipeline.increment_depth()
            logger.info(f"[PDF Chat] Prompt Tool Use 轮次 {round_num + 1}/{max_tool_rounds}")

            # 创建流式提取器 (suppress_after_tool=True by default - Cherry alignment)
            extractor = StreamingTagExtractor()
            round_text = ""
            had_tool_calls = False
            text_already_streamed = False  # 防止最终轮文本重复输出

            # 生成响应（仅第一轮附带图片，避免重复传输）
            round_image_urls = image_urls if round_num == 0 else None
            # 当有图片时，分离 system/user 消息（参考 Cherry Studio）
            round_system = tools_system_only if round_image_urls else None
            round_user = prompt if round_image_urls else None
            async for chunk in self._generate_response(
                enhanced_prompt, provider_id, model_id, provider_type, api_host, api_key,
                image_urls=round_image_urls,
                system_prompt=round_system,
                user_prompt=round_user,
            ):
                extractor.feed(chunk)

                # 输出非工具调用的文本
                # 当 suppress_after_tool=True 时，工具调用后的文本会被自动抑制
                clean_text = extractor.get_clean_text()
                if clean_text:
                    # Stream pre-tool text immediately for better UX
                    if not had_tool_calls:
                        yield {"type": "chunk", "content": clean_text}
                        text_already_streamed = True
                    round_text += clean_text

                # 检查并处理完成的工具调用
                for call in extractor.get_completed_calls():
                    # Generate call_id for XML tool calls
                    call_id = f"call_{uuid.uuid4().hex[:16]}"
                    logger.info(f"[PDF Chat] 检测到 XML 工具调用: {call.name} (call_id={call_id})")
                    had_tool_calls = True

                    yield {
                        "type": "tool_call",
                        "tool": call.name,
                        "args": call.arguments,
                        "call_id": call_id,
                    }

                    # 使用统一 Pipeline 执行工具（带 Hub 审批事件轮询）
                    is_hub_tool = call.name in ("search", "exec")
                    if is_hub_tool and hub_server:
                        # Hub 工具需要轮询审批队列
                        exec_task = asyncio.create_task(
                            pipeline.execute_tool(call.name, call.arguments, call_id)
                        )
                        while not exec_task.done():
                            # 检查队列中的审批事件
                            try:
                                approval_event = hub_approval_queue.get_nowait()
                                logger.info(f"[PDF Chat] Yielding Hub approval event (XML): {approval_event}")
                                yield approval_event
                            except asyncio.QueueEmpty:
                                pass
                            # 短暂等待让任务继续执行
                            await asyncio.sleep(0.1)
                        result = await exec_task
                    else:
                        result = await pipeline.execute_tool(call.name, call.arguments, call_id)

                    # 检查是否需要审批（Manual 模式的工具）
                    if result.pending_approval and result.approval_request_id:
                        logger.info(f"[PDF Chat] XML 工具需要审批: {call.name} (request_id={result.approval_request_id})")

                        # 发送审批请求事件到前端
                        yield {
                            "type": "pending_approval",
                            "tool": call.name,
                            "call_id": call_id,
                            "request_id": result.approval_request_id,
                            "args": call.arguments,
                        }

                        # 等待审批结果
                        from src.services.mcp.permissions import get_permission_manager
                        permission_manager = get_permission_manager()
                        approved = await permission_manager.wait_for_approval(
                            result.approval_request_id, timeout=60
                        )

                        if approved:
                            logger.info(f"[PDF Chat] XML 工具已批准，继续执行: {call.name}")
                            # 执行已批准的工具
                            result = await pipeline.execute_approved_tool(call.name, call.arguments, call_id)
                            result_str = result.result
                        else:
                            # 审批被拒绝或超时
                            logger.info(f"[PDF Chat] XML 工具审批被拒绝或超时: {call.name}")
                            result_str = f"Tool {call.name} was rejected or approval timed out"
                            result = type(result)(
                                call_id=call_id,
                                tool_name=call.name,
                                result=result_str,
                                is_error=True,
                            )
                    else:
                        result_str = result.result

                    if result.is_error:
                        tool_result_xml = format_tool_error(call.name, result.result)
                    else:
                        tool_result_xml = format_tool_result(call.name, result.result)

                    tool_result_event = {
                        "type": "tool_result",
                        "tool": call.name,
                        "result": pipeline.truncate_result(result.result),
                        "call_id": call_id,
                        "is_error": result.is_error,
                    }
                    logger.info(f"[PDF Chat] Yielding XML tool_result event: call_id={call_id}, tool={call.name}")
                    yield tool_result_event

                    # 将工具结果注入到下一轮的 prompt
                    enhanced_prompt = f"{enhanced_prompt}\n\n{tool_result_xml}\n\nPlease continue based on the tool result."

            # Flush 剩余文本
            remaining = extractor.flush()
            if remaining:
                round_text += remaining

            # 如果本轮没有工具调用，直接返回文本
            if not had_tool_calls:
                # 只在文本尚未流式输出时才在这里输出（防止重复）
                if round_text and not text_already_streamed:
                    # Apply fallback cleanup (should rarely trigger with suppress_after_tool)
                    cleaned_text = self._strip_tool_result_leaks(round_text, pipeline.results_history)
                    if cleaned_text != round_text:
                        logger.warning(f"[PDF Chat] _strip_tool_result_leaks removed content (fallback cleanup triggered)")
                    if cleaned_text:
                        yield {"type": "chunk", "content": cleaned_text}
                elif remaining and text_already_streamed:
                    # 只输出 flush 出来的剩余文本（主体文本已流式输出）
                    cleaned_remaining = self._strip_tool_result_leaks(remaining, pipeline.results_history)
                    if cleaned_remaining:
                        yield {"type": "chunk", "content": cleaned_remaining}
                break

        logger.info(f"[PDF Chat] Prompt Tool Use 完成")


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
