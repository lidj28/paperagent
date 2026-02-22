"""查询改写服务 — LLM 驱动的查询分析、改写与多查询分解

参考 Cherry Studio 的 searchOrchestrationPlugin:
1. 分析用户意图
2. 改写查询为更适合检索的形式
3. 将复杂查询分解为多个子查询
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# 查询改写 Prompt（参考 Cherry Studio SEARCH_SUMMARY_PROMPT_KNOWLEDGE_ONLY）
QUERY_REWRITE_PROMPT = """你是一个知识库检索查询优化助手。用户正在使用知识库检索系统。

请分析用户的问题，并执行以下操作：
1. 判断是否需要检索知识库（如果用户只是闲聊或问候，不需要检索）
2. 如果需要检索，将用户问题改写为更适合向量检索的形式
3. 如果问题涉及多个独立子话题，将其分解为多个子查询

请按以下 XML 格式输出：

<knowledge>
<need_search>true 或 false</need_search>
<rewrite>改写后的查询（更适合语义检索的表述）</rewrite>
<question>子查询1</question>
<question>子查询2（如果有多个独立子话题）</question>
</knowledge>

规则：
- 如果问题简单且已经很清晰，rewrite 保持原文即可
- 每个 <question> 应该是一个独立的、可以单独检索的问题
- 大多数情况下只需要 1 个 question
- 只有当用户问题明确包含多个不同话题时才分解为多个 question（如"A的定义和B的公式"）
- 不要过度分解，2-3 个子查询已经足够

示例：
用户："Transformer 中 Scaled Dot-Product Attention 和 Multi-Head Attention 的公式分别是什么？"
<knowledge>
<need_search>true</need_search>
<rewrite>Transformer attention mechanism formulas</rewrite>
<question>Scaled Dot-Product Attention 的公式</question>
<question>Multi-Head Attention 的公式</question>
</knowledge>

用户："RAG 系统的基本架构"
<knowledge>
<need_search>true</need_search>
<rewrite>RAG 检索增强生成系统架构</rewrite>
<question>RAG 系统的基本架构</question>
</knowledge>

用户："你好"
<knowledge>
<need_search>false</need_search>
<rewrite></rewrite>
</knowledge>"""


@dataclass
class QueryRewriteResult:
    """查询改写结果"""
    need_search: bool = True
    rewrite: str = ""
    questions: list[str] = field(default_factory=list)
    raw_response: str = ""


def parse_rewrite_response(response: str) -> QueryRewriteResult:
    """解析 LLM 返回的 XML 格式查询改写结果"""
    result = QueryRewriteResult(raw_response=response)

    # 解析 need_search
    need_match = re.search(r'<need_search>\s*(true|false)\s*</need_search>', response, re.IGNORECASE)
    if need_match:
        result.need_search = need_match.group(1).lower() == 'true'

    if not result.need_search:
        return result

    # 解析 rewrite
    rewrite_match = re.search(r'<rewrite>(.*?)</rewrite>', response, re.DOTALL)
    if rewrite_match:
        result.rewrite = rewrite_match.group(1).strip()

    # 解析 questions
    questions = re.findall(r'<question>(.*?)</question>', response, re.DOTALL)
    result.questions = [q.strip() for q in questions if q.strip()]

    return result


class QueryRewriter:
    """LLM 驱动的查询改写服务"""

    def __init__(self):
        self._llm = None

    def _get_llm(self):
        if self._llm is None:
            from src.services.llm import get_llm_service
            self._llm = get_llm_service()
        return self._llm

    async def rewrite(
        self,
        query: str,
        conversation_history: Optional[list[dict]] = None,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
    ) -> QueryRewriteResult:
        """调用 LLM 对查询进行改写和分解

        Args:
            query: 用户原始查询
            conversation_history: 对话历史（可选，帮助理解上下文）
            provider_id: LLM 提供商 ID
            model_id: LLM 模型 ID

        Returns:
            QueryRewriteResult 包含改写后的查询和子查询列表
        """
        # 构建 prompt
        user_prompt = f"用户问题：{query}"

        if conversation_history:
            # 取最近 3 轮对话作为上下文
            recent = conversation_history[-6:]  # 3 轮 = 6 条消息
            context_parts = []
            for msg in recent:
                role = msg.get('role', 'user')
                content = msg.get('content', '')
                if isinstance(content, str) and content.strip():
                    context_parts.append(f"{role}: {content[:200]}")
            if context_parts:
                user_prompt = "对话历史：\n" + "\n".join(context_parts) + f"\n\n当前问题：{query}"

        try:
            from src.services.llm import ModelTier
            llm = self._get_llm()
            response = await llm.generate(
                prompt=user_prompt,
                system_prompt=QUERY_REWRITE_PROMPT,
                tier=ModelTier.HAIKU,  # 用轻量模型，速度优先
                max_tokens=500,
                provider_id=provider_id,
                model_id=model_id,
            )

            result = parse_rewrite_response(response)

            # Fallback: 如果解析失败，使用原始查询
            if result.need_search and not result.questions:
                result.questions = [query]
            if result.need_search and not result.rewrite:
                result.rewrite = query

            logger.info(
                f"[QueryRewriter] query='{query[:50]}' -> "
                f"need_search={result.need_search}, "
                f"rewrite='{result.rewrite[:50]}', "
                f"questions={len(result.questions)}"
            )
            return result

        except Exception as e:
            logger.error(f"[QueryRewriter] 查询改写失败, 回退到原始查询: {e}")
            return QueryRewriteResult(
                need_search=True,
                rewrite=query,
                questions=[query],
                raw_response=str(e),
            )


# Singleton
_query_rewriter: Optional[QueryRewriter] = None


def get_query_rewriter() -> QueryRewriter:
    global _query_rewriter
    if _query_rewriter is None:
        _query_rewriter = QueryRewriter()
    return _query_rewriter
