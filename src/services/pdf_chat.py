"""PDF Chat 服务 - PDF实时问答核心功能 (v2.0)

提供PDF上传、索引构建和RAG增强问答能力。

v2.0增强:
- 选区问答支持 (text selection, bbox, table cell)
- Query Router 意图识别
- citations 支持回跳高亮
- SSE 输出契约
"""

import asyncio
import json
import re
from datetime import datetime
from pathlib import Path
from typing import AsyncGenerator, Optional
import uuid
import numpy as np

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
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        provider_type: Optional[str] = None,
        api_host: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> AsyncGenerator[dict, None]:
        """执行问答（流式输出）(v2.0)

        Args:
            session_id: 会话ID
            message: 用户消息
            selection: 选区上下文
            max_history: 包含的历史消息轮数
            provider_id: LLM提供商ID
            model_id: 模型ID
            provider_type: Provider类型 (openai/anthropic/gemini等)
            api_host: API Host URL
            api_key: API Key

        Yields:
            流式响应块：
            - {"type": "intent", "intent": "..."}
            - {"type": "chunk", "content": "..."}
            - {"type": "citations", "citations": [...]}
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

        # 保存用户消息
        user_message = PDFChatMessage(
            session_id=session_id,
            role="user",
            content=message,
            selection=selection,
            intent=intent,
        )
        self.db.add_pdf_chat_message(user_message.model_dump())

        # 加载索引
        index = await self._get_or_load_index(session_id, session_data)
        chunks = self._session_chunks.get(session_id, [])

        # 构建上下文（考虑选区）
        context, relevant_chunks = self._build_context_with_selection(
            message, selection, index, chunks, intent
        )

        # 获取历史消息
        history = self._get_chat_history(session_id, max_history)

        # 构建提示词
        prompt = self._build_prompt_v2(message, context, history, selection, intent)

        # 生成回复
        assistant_content = ""
        async for chunk in self._generate_response(
            prompt, provider_id, model_id, provider_type, api_host, api_key
        ):
            assistant_content += chunk
            yield {"type": "chunk", "content": chunk}

        # 生成citations
        citations = self._generate_citations(relevant_chunks, assistant_content)
        if citations:
            yield {"type": "citations", "citations": [c.model_dump() for c in citations]}

        # 保存助手消息
        assistant_message = PDFChatMessage(
            session_id=session_id,
            role="assistant",
            content=assistant_content,
            citations=citations,
            references=[c["text"][:200] for c in relevant_chunks],
        )
        self.db.add_pdf_chat_message(assistant_message.model_dump())

        yield {"type": "done", "message_id": assistant_message.id}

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

    def _build_prompt_v2(
        self,
        question: str,
        context: str,
        history: list[dict],
        selection: Optional[SelectionContext],
        intent: QueryIntent,
    ) -> str:
        """构建LLM提示词 (v2.0)"""
        # 根据意图调整系统提示
        intent_prompts = {
            QueryIntent.TABLE_DATA: "对于表格数据问题，请精确引用表格中的数值，说明数据来源。",
            QueryIntent.FIGURE_EXPLAIN: "对于图表问题，请详细解释图表含义，描述关键趋势和发现。",
            QueryIntent.REPRO_DETAIL: "对于复现问题，请提供具体的实现细节、参数设置和代码片段。",
            QueryIntent.CONCEPT: "对于概念问题，请先给出简洁定义，然后提供详细解释和例子。",
            QueryIntent.GENERAL: "",
        }

        system_prompt = f"""你是一个专业的PDF文档问答助手。
你的任务是根据提供的文档内容回答用户的问题。

规则：
1. 只根据提供的文档内容回答，不要编造信息
2. 如果文档中没有相关信息，诚实说明
3. 回答要准确、简洁、有条理
4. 引用文档中的具体内容来支持你的回答
5. 如果涉及数学公式，使用LaTeX格式（$...$或$$...$$）
{intent_prompts.get(intent, '')}"""

        # 选区提示
        selection_hint = ""
        if selection:
            if selection.type == SelectionType.TEXT:
                selection_hint = "\n用户选中了一段文本，请围绕选中内容回答。"
            elif selection.type == SelectionType.TABLE_CELL:
                selection_hint = f"\n用户点击了表格单元格（行{selection.row}, 列{selection.col}），请解释该数据。"
            elif selection.type == SelectionType.BBOX:
                selection_hint = "\n用户框选了PDF中的一个区域，请分析该区域内容。"

        # 构建对话历史
        history_text = ""
        if history:
            history_text = "\n\n### 对话历史\n"
            for msg in history[-10:]:
                role = "用户" if msg["role"] == "user" else "助手"
                history_text += f"{role}: {msg['content']}\n"

        prompt = f"""{system_prompt}
{selection_hint}

### 文档相关内容
{context}
{history_text}
### 当前问题
{question}

请根据文档内容回答用户的问题："""

        return prompt

    async def chat_sync(
        self,
        session_id: str,
        message: str,
        max_history: int = 10
    ) -> dict:
        """同步问答（非流式，用于测试）"""
        result = {
            "content": "",
            "references": [],
            "message_id": "",
        }

        async for chunk in self.chat(session_id, message, max_history):
            if chunk["type"] == "chunk":
                result["content"] += chunk["content"]
            elif chunk["type"] == "references":
                result["references"] = chunk["chunks"]
            elif chunk["type"] == "done":
                result["message_id"] = chunk["message_id"]
            elif chunk["type"] == "error":
                raise ValueError(chunk["content"])

        return result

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

    def _build_context(self, chunks: list[dict]) -> str:
        """构建上下文字符串"""
        if not chunks:
            return "未找到相关内容。"

        context_parts = []
        for i, chunk in enumerate(chunks):
            context_parts.append(f"[片段 {i+1}] (相关度: {chunk.get('score', 0):.2f})\n{chunk['text']}")

        return "\n\n".join(context_parts)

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

    def _build_prompt(
        self,
        question: str,
        context: str,
        history: list[dict]
    ) -> str:
        """构建LLM提示词"""
        system_prompt = """你是一个专业的PDF文档问答助手。
你的任务是根据提供的文档内容回答用户的问题。

规则：
1. 只根据提供的文档内容回答，不要编造信息
2. 如果文档中没有相关信息，诚实说明
3. 回答要准确、简洁、有条理
4. 可以引用文档中的具体内容来支持你的回答
5. 如果涉及数学公式，使用LaTeX格式（$...$或$$...$$）"""

        # 构建对话历史
        history_text = ""
        if history:
            history_text = "\n\n### 对话历史\n"
            for msg in history[-10:]:  # 最多10条
                role = "用户" if msg["role"] == "user" else "助手"
                history_text += f"{role}: {msg['content']}\n"

        prompt = f"""{system_prompt}

### 文档相关内容
{context}
{history_text}
### 当前问题
{question}

请根据文档内容回答用户的问题："""

        return prompt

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
