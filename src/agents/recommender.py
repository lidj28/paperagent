"""Recommender Agent - 论文推荐生成

职责：
- 基于完整分析结果生成个性化推荐
- 结合知识库关联、S2 推荐、引用图谱
- 使用 HAIKU 模型（推荐不需要深度推理）

输出：Recommendation
"""

import json
import logging
import re
from datetime import datetime
from typing import Optional

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.contracts import Recommendation, RecommendationLevel
from src.services.llm import get_llm_service, ModelTier

logger = logging.getLogger(__name__)

RECOMMENDER_SYSTEM_PROMPT = """You are a paper recommendation specialist. Based on the analysis results and user preferences, generate a personalized recommendation.

You must respond with a JSON object containing:
- "level": one of "must_read", "recommended", "optional", "skip"
- "reasoning": string - why this recommendation level (2-3 sentences)
- "research_directions": array of strings - suggested follow-up research directions (1-3 items)
- "personalization_factors": object - which factors influenced the recommendation (e.g. {"topic_match": "high", "novelty": "medium"})
- "novelty_assessment": string - brief novelty assessment based on available data

Decision criteria:
- must_read: Score >= 8.0, highly relevant to user interests, novel contribution
- recommended: Score >= 6.5, relevant, solid work
- optional: Score >= 5.0, somewhat relevant or average quality
- skip: Score < 5.0 or not relevant

Respond ONLY with valid JSON, no other text."""


class RecommenderAgent(Agent):
    """Recommender Agent - 推荐生成

    基于 FinalEvaluation + 偏好上下文 + 知识库 + S2 推荐生成个性化推荐。
    """

    def __init__(self, config: Optional[AgentConfig] = None):
        cfg = config or AgentConfig(temperature=0.3)
        super().__init__(role=AgentRole.RECOMMENDER, config=cfg)

    async def generate_recommendation(
        self,
        paper_id: str,
        paper_title: str,
        final_score: float,
        analysis_summary: str,
        preference_context: str = "",
        related_papers: Optional[list[dict]] = None,
        citation_context: Optional[dict] = None,
    ) -> Recommendation:
        """生成论文推荐

        Args:
            paper_id: 论文 ID
            paper_title: 论文标题
            final_score: 综合评分 (1-10)
            analysis_summary: 分析摘要
            preference_context: 用户偏好上下文
            related_papers: 知识库/S2 相关论文
            citation_context: 引用图谱上下文

        Returns:
            Recommendation
        """
        llm = get_llm_service()

        related_text = ""
        if related_papers:
            related_text = "\n## Related Papers from Knowledge Base / S2\n"
            for p in related_papers[:5]:
                related_text += f"- {p.get('title', 'Unknown')} (score: {p.get('score', 'N/A')}, similarity: {p.get('similarity', 'N/A')})\n"

        citation_text = ""
        if citation_context:
            citation_text = f"\n## Citation Context\n"
            citation_text += f"- Citation count: {citation_context.get('citationCount', 'N/A')}\n"
            citation_text += f"- Influential citations: {citation_context.get('influentialCitationCount', 'N/A')}\n"
            if citation_context.get('fwci') is not None:
                citation_text += f"- FWCI: {citation_context['fwci']:.2f}\n"

        user_prompt = f"""## Paper to Recommend

**Title**: {paper_title}
**Final Score**: {final_score:.1f} / 10.0

## Analysis Summary
{analysis_summary[:2000]}

{f"## User Preferences\\n{preference_context}" if preference_context else ""}
{related_text}
{citation_text}

Generate a personalized recommendation for this paper."""

        try:
            response = await llm.generate(
                prompt=user_prompt,
                system_prompt=RECOMMENDER_SYSTEM_PROMPT,
                tier=ModelTier.HAIKU,
                max_tokens=800,
            )

            result_data = self._parse_response(response)

            # 解析推荐级别
            level_str = result_data.get("level", "optional")
            try:
                level = RecommendationLevel(level_str)
            except ValueError:
                level = self._score_to_level(final_score)

            return Recommendation(
                paper_id=paper_id,
                level=level,
                reasoning=result_data.get("reasoning", f"Score: {final_score:.1f}"),
                related_paper_ids=[p.get("id", "") for p in (related_papers or [])[:5] if p.get("id")],
                research_directions=result_data.get("research_directions", []),
                personalization_factors=result_data.get("personalization_factors", {}),
                citation_context=citation_context,
                novelty_assessment=result_data.get("novelty_assessment"),
            )

        except Exception as e:
            logger.error(f"Recommendation generation failed: {e}")
            return Recommendation(
                paper_id=paper_id,
                level=self._score_to_level(final_score),
                reasoning=f"Auto-recommendation based on score {final_score:.1f}: {str(e)[:100]}",
            )

    def _score_to_level(self, score: float) -> RecommendationLevel:
        """基于分数的降级推荐"""
        if score >= 8.0:
            return RecommendationLevel.MUST_READ
        elif score >= 6.5:
            return RecommendationLevel.RECOMMENDED
        elif score >= 5.0:
            return RecommendationLevel.OPTIONAL
        else:
            return RecommendationLevel.SKIP

    def _parse_response(self, response: str) -> dict:
        """解析 LLM JSON 响应"""
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            pass

        json_match = re.search(r'\{[^{}]*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        logger.warning(f"Failed to parse recommender response: {response[:200]}")
        return {}

    async def process_task(self, task) -> dict:
        """Agent 基类要求的 process_task 实现"""
        data = task.data if hasattr(task, 'data') else {}
        result = await self.generate_recommendation(
            paper_id=data.get("paper_id", ""),
            paper_title=data.get("paper_title", ""),
            final_score=data.get("final_score", 5.0),
            analysis_summary=data.get("analysis_summary", ""),
            preference_context=data.get("preference_context", ""),
        )
        return result.model_dump()
