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


# =============================================================================
# 文本分块
# =============================================================================

def chunk_text(
    text: str,
    chunk_size: int = 500,
    overlap: int = 50
) -> list[dict]:
    """将文本分割成重叠的块

    Args:
        text: 原始文本
        chunk_size: 每块的目标字符数
        overlap: 块之间的重叠字符数

    Returns:
        块列表，每块包含 {id, text, start, end}
    """
    if not text:
        return []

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

        chunk_text = text[start:end].strip()
        if chunk_text:
            chunks.append({
                "id": f"chunk_{chunk_idx}",
                "text": chunk_text,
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

        # 如果没有提供标题，尝试从文本提取
        if not title:
            title = self._extract_title(full_text, filename)

        # 构建索引
        chunks = chunk_text(full_text)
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
        intent = await self._classify_intent(message, selection)
        yield {"type": "intent", "intent": intent.value}

        # 保存用户消息 (regenerate 时跳过，避免重复)
        if not regenerate:
            user_message = PDFChatMessage(
                session_id=session_id,
                role="user",
                content=message,
                selection=selection,
                intent=intent,
            )
            user_msg_data = user_message.model_dump()
            user_msg_data['thread_id'] = thread_id
            self.db.add_pdf_chat_message(user_msg_data)

        # 加载索引
        index = await self._get_or_load_index(session_id, session_data)
        chunks = self._session_chunks.get(session_id, [])

        # 构建上下文（考虑选区）
        context, relevant_chunks = self._build_context_with_selection(
            message, selection, index, chunks, intent
        )

        # 获取历史消息 (如果有 thread_id 则使用线程消息)
        if thread_id:
            history = self._get_thread_history(thread_id, max_history)
        else:
            history = self._get_chat_history(session_id, max_history)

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

        # 构建提示词（Auto 模式时注入 Hub 系统提示）
        effective_system_prompt = system_prompt
        if hub_system_prompt:
            # 在 Auto 模式下，将 Hub 系统提示与自定义系统提示合并
            if system_prompt:
                effective_system_prompt = f"{hub_system_prompt}\n\n---\n\n{system_prompt}"
            else:
                effective_system_prompt = hub_system_prompt
        prompt = self._build_prompt(
            message, context, history, selection, intent, effective_system_prompt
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
            ):
                if event["type"] == "chunk":
                    assistant_content += event["content"]
                    yield event
                    # 每积累200字符增量保存一次，防止页面刷新丢失
                    if len(assistant_content) - last_save_len >= 200:
                        self.db.update_pdf_chat_message_content(assistant_message.id, assistant_content)
                        last_save_len = len(assistant_content)
                elif event["type"] == "tool_call":
                    tool_calls.append(event)
                    yield event
                elif event["type"] == "tool_result":
                    yield event
                elif event["type"] in ("pending_approval", "notice"):
                    yield event

            # 生成citations
            citations = self._generate_citations(relevant_chunks, assistant_content)
            if citations:
                yield {"type": "citations", "citations": [c.model_dump() for c in citations]}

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

    def _build_prompt(
        self,
        question: str,
        context: str,
        history: list[dict],
        selection: Optional[SelectionContext],
        intent: QueryIntent,
        system_prompt_override: Optional[str] = None,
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
        sections.append("### 文档相关内容\n" + context)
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

    async def _extract_pdf_text(self, pdf_path: Path) -> dict:
        """提取PDF文本"""
        try:
            from src.agents.pdf_specialist import PDFSpecialist
            specialist = PDFSpecialist()
            result = specialist.extract_text_from_pdf(pdf_path)
            return result
        except Exception as e:
            # 降级：使用PyMuPDF直接提取
            try:
                import fitz
                doc = fitz.open(pdf_path)
                text = ""
                page_count = len(doc)  # Get page count BEFORE closing
                for page in doc:
                    text += page.get_text()
                doc.close()
                return {
                    "text": text,
                    "page_count": page_count,
                }
            except Exception as e2:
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

        # 重建索引
        full_text = session_data.get("full_text", "")
        chunks = chunk_text(full_text)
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
            history.append({
                "role": msg["role"],
                "content": msg["content"],
            })

        return history

    def _get_thread_history(self, thread_id: str, max_rounds: int) -> list[dict]:
        """获取线程聊天历史"""
        messages = self.db.get_pdf_chat_thread_messages(thread_id, limit=max_rounds * 2)

        history = []
        for msg in messages:
            history.append({
                "role": msg["role"],
                "content": msg["content"],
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
    ) -> AsyncGenerator[str, None]:
        """生成LLM响应（真正的流式输出）

        使用 LLM 服务的流式生成 API，实现真正的流式输出。

        Args:
            prompt: 提示词
            provider_id: LLM提供商ID (如果为None则使用默认)
            model_id: 模型ID (如果为None则使用默认)
            provider_type: Provider类型 (openai/anthropic/gemini等)
            api_host: API Host URL
            api_key: API Key
        """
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
            async for chunk in self._generate_response(
                prompt, provider_id, model_id, provider_type, api_host, api_key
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
            ):
                yield event
        else:
            # 回退到默认的 Anthropic SDK（通过 self.llm.generate_with_tools）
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
                    prompt, provider_id, model_id, provider_type, api_host, api_key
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
        """
        import logging
        logger = logging.getLogger(__name__)

        from src.services.llm_adapters import (
            create_adapter_for_provider,
            CompletionRequest,
            Message,
            MessageRole,
            MessageContent,
            ToolDefinition,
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
        effective_provider_type = provider_type
        model_lower = (model_id or "").lower()

        # OpenAI 的 o 系列推理模型需要 /responses 端点
        # 但仅在直连 OpenAI API 时使用，代理服务通常不支持 /responses
        is_direct_openai = (
            not api_host
            or "api.openai.com" in (api_host or "")
        )

        if provider_type and provider_type.lower() == "openai":
            if re.match(r"^o\d", model_lower) and is_direct_openai:
                effective_provider_type = "openai-response"
                logger.info(
                    f"[PDF Chat] 检测到 OpenAI 推理模型 {model_id}（直连），切换到 openai-response 适配器"
                )
            elif re.match(r"^o\d", model_lower):
                logger.info(
                    f"[PDF Chat] 检测到推理模型 {model_id}，但通过代理 {api_host}，使用 openai-chat 适配器"
                )

        # 如果用户显式设置了 openai-response 但通过代理，降级到 openai-chat
        if effective_provider_type and effective_provider_type.lower() == "openai-response" and not is_direct_openai:
            logger.warning(
                f"[PDF Chat] openai-response 适配器不兼容代理 {api_host}，降级到 openai-chat"
            )
            effective_provider_type = "openai"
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
            messages.append(Message(role=MessageRole.USER, content=user_prompt or prompt))

            # 工具调用循环
            has_yielded_content = False
            for round_num in range(max_tool_rounds):
                if not pipeline.check_depth():
                    logger.warning(f"[PDF Chat] Tool recursion depth limit reached: {pipeline.current_depth}/{pipeline.max_depth}")
                    break
                pipeline.increment_depth()
                logger.info(f"[PDF Chat] 工具调用轮次 {round_num + 1}/{max_tool_rounds}")

                # 调用 LLM
                request = CompletionRequest(
                    messages=messages,
                    model=model_id,
                    tools=tools,
                    tool_choice="auto",
                    max_tokens=4096,
                )

                response = await adapter.complete(request)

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
                ):
                    yield event
            except Exception as fallback_error:
                logger.error(f"[PDF Chat] Prompt Tool Use 也失败，回退到无工具模式: {fallback_error}")
                yield {"type": "notice", "content": f"工具调用完全失败，回退到普通对话: {str(fallback_error)[:100]}"}
                async for chunk in self._generate_response(
                    prompt, None, model_id, provider_type, api_host, api_key
                ):
                    yield {"type": "chunk", "content": chunk}
        finally:
            if adapter:
                await adapter.close()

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

        mcp_manager = get_mcp_manager()
        mcp_settings = get_mcp_settings()

        # Create unified pipeline for tool execution (Cherry alignment)
        hub_server = mcp_manager.get_hub_server() if hasattr(mcp_manager, 'get_hub_server') else None
        pipeline = ToolExecutionPipeline(
            mcp_manager=mcp_manager,
            hub_server=hub_server,
            max_depth=max_tool_rounds,
            concurrent_limit=mcp_settings.max_concurrent_calls,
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

            # 生成响应
            async for chunk in self._generate_response(
                enhanced_prompt, provider_id, model_id, provider_type, api_host, api_key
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
