"""Triage Agent - 论文快速筛选

职责：
- 快速判断论文是否值得深入分析
- 基于用户偏好 + SPECTER2 相似度双信号决策
- 使用 HAIKU 模型（快速、低成本）
- 无工具调用，必须快速（<2s/篇）

输出：TriageResult
"""

import json
import logging
from datetime import datetime
from typing import Optional

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.contracts import TriageResult
from src.services.llm import get_llm_service, ModelTier

logger = logging.getLogger(__name__)

TRIAGE_SYSTEM_PROMPT = """You are a paper triage specialist. Your job is to quickly assess whether a paper is relevant and worth deeper analysis based on the user's research interests.

You must respond with a JSON object containing:
- "passed": boolean - whether the paper should proceed to full analysis
- "confidence": float 0-1 - how confident you are in this decision
- "relevance_score": float 0-1 - how relevant this paper is to the user's interests
- "reason": string - brief explanation (1-2 sentences)
- "preference_match": object - which preference dimensions matched (e.g. {"topic": 0.8, "method": 0.6})

Be decisive. When in doubt, let the paper through (passed=true) — it's better to analyze an irrelevant paper than miss an important one.

Respond ONLY with valid JSON, no other text."""


class TriageAgent(Agent):
    """Triage Agent - 快速筛选论文

    使用 HAIKU 模型 + SPECTER2 相似度双信号。
    LLM 判断语义相关性，SPECTER2 提供向量距离硬指标。
    """

    def __init__(self, config: Optional[AgentConfig] = None):
        cfg = config or AgentConfig(temperature=0.1)
        super().__init__(role=AgentRole.TRIAGE, config=cfg)

    async def triage_paper(
        self,
        title: str,
        abstract: str,
        preference_context: str = "",
        specter_similarity: Optional[float] = None,
        specter_weight: float = 0.4,
        threshold: float = 0.4,
    ) -> TriageResult:
        """快速筛选论文

        Args:
            title: 论文标题
            abstract: 论文摘要
            preference_context: 用户偏好上下文（注入 prompt）
            specter_similarity: SPECTER2 与用户兴趣论文的相似度 (0-1)
            specter_weight: SPECTER 相似度在最终决策中的权重
            threshold: 通过阈值

        Returns:
            TriageResult
        """
        llm = get_llm_service()

        user_prompt = f"""## Paper to Triage

**Title**: {title}

**Abstract**: {abstract[:1500]}

{f"## User Research Preferences\\n{preference_context}" if preference_context else "No user preference data available."}

{f"## SPECTER2 Similarity Score: {specter_similarity:.3f}" if specter_similarity is not None else ""}

Assess this paper's relevance and decide if it should proceed to full analysis."""

        try:
            response = await llm.generate(
                prompt=user_prompt,
                system_prompt=TRIAGE_SYSTEM_PROMPT,
                tier=ModelTier.HAIKU,
                max_tokens=500,
            )

            result_data = self._parse_response(response)

            # 双信号融合：LLM 判断 + SPECTER2 相似度
            llm_score = result_data.get("relevance_score", 0.5)
            if specter_similarity is not None:
                final_score = (1 - specter_weight) * llm_score + specter_weight * specter_similarity
            else:
                final_score = llm_score

            passed = final_score >= threshold or result_data.get("passed", True)

            return TriageResult(
                paper_id="",  # 由调用方设置
                passed=passed,
                confidence=result_data.get("confidence", 0.5),
                relevance_score=final_score,
                reason=result_data.get("reason", "No reason provided"),
                preference_match=result_data.get("preference_match", {}),
                specter_similarity=specter_similarity,
            )

        except Exception as e:
            logger.error(f"Triage failed: {e}")
            # 失败时默认通过（宁可多分析，不可漏掉）
            return TriageResult(
                paper_id="",
                passed=True,
                confidence=0.1,
                relevance_score=0.5,
                reason=f"Triage error, defaulting to pass: {str(e)[:100]}",
                preference_match={},
                specter_similarity=specter_similarity,
            )

    def _parse_response(self, response: str) -> dict:
        """解析 LLM JSON 响应"""
        try:
            # 尝试直接解析
            return json.loads(response)
        except json.JSONDecodeError:
            pass

        # 尝试提取 JSON 块
        import re
        json_match = re.search(r'\{[^{}]*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        logger.warning(f"Failed to parse triage response: {response[:200]}")
        return {"passed": True, "confidence": 0.3, "relevance_score": 0.5, "reason": "Parse error, defaulting to pass"}

    async def process_task(self, task) -> dict:
        """Agent 基类要求的 process_task 实现"""
        paper_data = task.data if hasattr(task, 'data') else {}
        result = await self.triage_paper(
            title=paper_data.get("title", ""),
            abstract=paper_data.get("abstract", ""),
            preference_context=paper_data.get("preference_context", ""),
            specter_similarity=paper_data.get("specter_similarity"),
        )
        return result.model_dump()
