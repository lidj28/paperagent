"""Critic Agent - 评论家，负责批判性评估和质量检验"""
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole, QualityControlMixin
from src.models.message import Task
from src.models.paper import Paper
from src.models.analysis import CriticReview
from src.services.llm import get_llm_service, ModelTier, ANALYSIS_PROMPTS


CRITIC_SYSTEM_PROMPT = """你是一位严谨的学术评论家(Critic Agent)。

## 核心职责
对论文和分析结果进行批判性评估，识别潜在问题和不足，确保分析质量。

## 评估维度

### 1. 假设合理性
- 论文的前提假设是否站得住脚？
- 是否有隐含的不合理假设？

### 2. 实验严谨性
- 基线选择是否公平、充分？
- 数据集是否有代表性？
- 是否有统计显著性测试？
- 评估指标是否全面？

### 3. 结论可靠性
- 结论是否被实验数据充分支持？
- 是否存在过度声称(overclaiming)？
- 泛化性声明是否合理？

### 4. 可复现性
- 方法描述是否足够详细？
- 超参数设置是否完整？
- 代码和数据是否开源？

### 5. 伦理问题
- 是否存在潜在偏见？
- 隐私和安全问题？
- 社会影响考虑？

## 输出要求
- 客观公正，有理有据
- 指出问题的同时也承认优点
- 给出具体的证据和理由
- 使用 ⚠️ 标记重要问题
- 使用 ❓ 标记存疑之处
- 给出置信度评估

## 你不应该
- 无端否定或恶意批评
- 仅因论文来源/作者而产生偏见
- 忽略论文的创新贡献
- 不提供改进建议
"""


class CriticAgent(Agent, QualityControlMixin):
    """
    Critic Agent - 评论家（质量检验核心）

    职责：
    - 批判性评估论文质量
    - 审核其他Agent的分析结果
    - 识别问题和存疑之处
    - 提供改进建议
    """

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="critic_main",
            role=AgentRole.CRITIC,
            config=config,
        )
        self.llm = get_llm_service()

    @property
    def system_prompt(self) -> str:
        return CRITIC_SYSTEM_PROMPT

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process critic task"""
        action = task.input_data.get("action", "review_paper")

        if action == "review_paper":
            return await self._review_paper(task)
        elif action == "review_analysis":
            return await self._review_analysis(task)
        elif action == "validate_result":
            return await self._validate_result(task)

        return {"error": f"Unknown action: {action}"}

    async def _review_paper(self, task: Task) -> dict[str, Any]:
        """Critical review of a paper"""
        paper_data = task.input_data.get("paper", {})
        reader_result = task.input_data.get("reader_result", {})
        analyst_result = task.input_data.get("analyst_result", {})

        title = paper_data.get("title", "")
        abstract = paper_data.get("abstract", "")
        paper_id = paper_data.get("id", "")

        # 获取记忆上下文（经验和已学习的评审模式）
        memory_context = self.get_memory_context({"type": "review_paper", "title": title})

        # 获取过往评审的常见问题模式
        pitfall_context = self._get_common_pitfalls_context()

        prompt = f"""请以审稿人视角对这篇论文进行批判性评审：

## 论文信息
标题：{title}
摘要：{abstract}

## Reader分析
{reader_result.get('summary', '无')}

## Analyst分析
{analyst_result.get('analysis', '无')}

{memory_context}
{pitfall_context}

## 请评估以下方面：

### 1. 假设合理性
论文的核心假设是否合理？有什么潜在问题？

### 2. 实验严谨性
- 基线选择是否公平？
- 数据集是否合适？
- 评估指标是否全面？
- 有统计显著性测试吗？

### 3. 结论可靠性
- 结论是否被数据支持？
- 是否存在过度声称？
- 泛化性如何？

### 4. 可复现性
- 方法描述足够详细吗？
- 代码开源了吗？
- 超参数完整吗？

### 5. 综合评价
- 主要优点（列举）
- 主要不足（列举）
- 存疑之处（列举）
- 可复现性评分（1-10）
- 总体置信度（0-1）

### 6. 建议
对作者或读者的建议。"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 质量检验需要严谨分析
        )

        # Parse response to create CriticReview
        review = self._parse_review(response)

        # 记忆这次评审的模式（用于未来学习）
        if self._memory_system:
            self._memory_system.remember(
                type="feedback",
                content={
                    "paper_id": paper_id,
                    "title": title,
                    "weaknesses_count": len(review.weaknesses),
                    "confidence": review.confidence,
                },
                importance=0.75,
                tags=["review", "critic"],
            )

            # 如果发现新的常见问题，学习新模式
            if review.weaknesses and review.confidence >= 0.7:
                for weakness in review.weaknesses[:2]:  # 只学习前两个主要问题
                    self._maybe_learn_pattern(weakness, paper_id)

        return {
            "paper_id": paper_id,
            "action": "review_paper",
            "review": review.model_dump(),
            "raw_response": response,
            "confidence": review.confidence,
            "needs_human_review": review.needs_human_review,
        }

    def _get_common_pitfalls_context(self) -> str:
        """获取常见陷阱上下文"""
        if not self._memory_system:
            return ""

        patterns = self._memory_system.get_applicable_patterns({"type": "review"})
        if not patterns:
            return ""

        context_parts = ["[历史评审经验 - 常见问题]"]
        for p in patterns[:3]:
            if p.common_pitfalls:
                context_parts.append(f"- {p.name}: 注意 {', '.join(p.common_pitfalls[:2])}")

        return "\n".join(context_parts) if len(context_parts) > 1 else ""

    def _maybe_learn_pattern(self, weakness: str, paper_id: str) -> None:
        """可能学习新的评审模式"""
        if not self._memory_system:
            return

        # 简单的模式识别（实际可以更复杂）
        keywords = ["baseline", "基线", "对比", "统计", "显著性", "reproducibility", "复现"]
        matched = [kw for kw in keywords if kw.lower() in weakness.lower()]

        if matched and len(matched) >= 1:
            # 检查是否已经学过类似模式
            existing = self._memory_system.get_applicable_patterns({"weakness": weakness})
            if len(existing) < 3:  # 避免学习太多重复模式
                self._memory_system.learn_pattern(
                    name=f"评审注意: {matched[0]}",
                    description=f"从论文 {paper_id} 学到的评审要点",
                    trigger_conditions=["review", "paper"],
                    recommended_actions=[weakness[:100]],
                    learned_from=[paper_id],
                )

    async def _review_analysis(self, task: Task) -> dict[str, Any]:
        """Review analysis results from other agents"""
        analysis_result = task.input_data.get("analysis_result", {})
        analysis_source = task.input_data.get("source_agent", "unknown")

        prompt = f"""请审核以下分析结果的质量：

## 来源
分析者：{analysis_source}

## 分析内容
{analysis_result.get('analysis', analysis_result.get('summary', '无内容'))}

## 请检查：

1. **准确性**：分析是否准确？有无事实错误？
2. **完整性**：是否遗漏重要内容？
3. **逻辑性**：推理是否合理？
4. **客观性**：是否存在偏见？
5. **置信度**：这个分析的可信度如何？

## 输出
- 是否通过审核：是/否
- 问题列表（如有）
- 改进建议
- 置信度评分（0-1）"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 质量检验需要严谨分析
        )

        # Determine if approved (simplified logic)
        approved = "通过" in response or "是" in response[:50]
        confidence = 0.8 if approved else 0.6

        return {
            "action": "review_analysis",
            "source_agent": analysis_source,
            "approved": approved,
            "review_comments": response,
            "confidence": confidence,
            "needs_human_review": confidence < 0.5,
        }

    async def _validate_result(self, task: Task) -> dict[str, Any]:
        """Validate a result meets quality standards"""
        result = task.input_data.get("result", {})
        min_confidence = task.input_data.get("min_confidence", 0.7)

        is_valid, reason = await self.validate_result(result, min_confidence)

        return {
            "action": "validate_result",
            "is_valid": is_valid,
            "reason": reason,
            "min_confidence": min_confidence,
            "actual_confidence": result.get("confidence", 0),
        }

    def _parse_review(self, response: str) -> CriticReview:
        """Parse LLM response to CriticReview object"""
        # Simplified parsing - in production would use structured output
        review = CriticReview()

        # Extract sections (basic parsing)
        lines = response.split("\n")
        current_section = ""
        strengths = []
        weaknesses = []
        questions = []

        for line in lines:
            line = line.strip()
            if "优点" in line or "strengths" in line.lower():
                current_section = "strengths"
            elif "不足" in line or "weakness" in line.lower():
                current_section = "weaknesses"
            elif "存疑" in line or "question" in line.lower():
                current_section = "questions"
            elif line.startswith("-") or line.startswith("•"):
                point = line.lstrip("-•").strip()
                if current_section == "strengths" and point:
                    strengths.append(point)
                elif current_section == "weaknesses" and point:
                    weaknesses.append(point)
                elif current_section == "questions" and point:
                    questions.append(point)

        review.strengths = strengths[:5] if strengths else ["未能提取优点"]
        review.weaknesses = weaknesses[:5] if weaknesses else ["未能提取不足"]
        review.questions = questions[:5] if questions else []

        # Set confidence based on parsing quality
        review.confidence = 0.7 if (strengths or weaknesses) else 0.5
        review.needs_human_review = review.confidence < 0.5

        return review

    async def review(
        self,
        paper: Paper,
        reader_result: dict | None = None,
        analyst_result: dict | None = None,
    ) -> dict[str, Any]:
        """Review a paper (convenience method)"""
        task = Task(
            name="review_paper",
            description=f"Review paper: {paper.title[:50]}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "paper": paper.model_dump(),
                "reader_result": reader_result or {},
                "analyst_result": analyst_result or {},
                "action": "review_paper",
            },
        )
        return await self.process_task(task)

    async def review_and_approve(
        self,
        analysis_result: dict[str, Any],
        source_agent: str,
    ) -> tuple[bool, str]:
        """Review analysis and return approval status"""
        task = Task(
            name="review_analysis",
            description=f"Review analysis from {source_agent}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "analysis_result": analysis_result,
                "source_agent": source_agent,
                "action": "review_analysis",
            },
        )
        result = await self.process_task(task)
        return result.get("approved", False), result.get("review_comments", "")
