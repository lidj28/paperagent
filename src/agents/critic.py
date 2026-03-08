"""Critic Agent - 评论家，负责批判性评估和质量检验"""
import json
import re
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole, QualityControlMixin
from src.models.message import Task
from src.models.paper import Paper
from src.models.analysis import CriticReview
from src.services.llm import get_llm_service, ModelTier, ANALYSIS_PROMPTS

# 导入v2专业化提示词
from src.prompts.system_prompts_v2 import CRITIC_SYSTEM_PROMPT_V2

# 导入v3契约模型
from src.models.contracts import (
    TechnicalAnalysis,
    CriticReport,
    CriticIssue,
    ClaimVerification,
    ScoreAdjustment,
    IssueSeverity,
    ClaimStatus,
    # v2.1 新增：统一证据结构
    Evidence,
    EvidenceLocation,
    EvidenceCollection,
    EvidenceType,
)


# 保留v1提示词用于向后兼容
CRITIC_SYSTEM_PROMPT_V1 = """你是一位严谨的学术评论家(Critic Agent)。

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

# 默认使用v2提示词
CRITIC_SYSTEM_PROMPT = CRITIC_SYSTEM_PROMPT_V2


class CriticAgent(Agent, QualityControlMixin):
    """
    Critic Agent - 评论家（质量检验核心）(v2.0)

    职责：
    - 批判性评估论文质量
    - 审核其他Agent的分析结果
    - 识别问题和存疑之处
    - 提供改进建议

    v2.0增强：
    - 问题严重程度分级（CRITICAL/MAJOR/MINOR）
    - 结构化问题报告
    - 可复现性检查清单
    - 声称验证（VERIFIED/PARTIALLY_VERIFIED/UNVERIFIED/CONTRADICTED）
    """

    # 问题严重程度定义
    SEVERITY_LEVELS = {
        "CRITICAL": "致命问题，结论不可信（数据泄露、实验作假嫌疑）",
        "MAJOR": "重要问题，显著影响结论（基线不公平、缺少关键消融）",
        "MINOR": "小问题，不影响主要结论（图表不清晰、相关工作不完整）",
    }

    def __init__(self, config: AgentConfig | None = None, prompt_version: str = "v2"):
        super().__init__(
            agent_id="critic_main",
            role=AgentRole.CRITIC,
            config=config,
        )
        self.llm = get_llm_service()
        self.prompt_version = prompt_version

    @property
    def system_prompt(self) -> str:
        if self.prompt_version == "v1":
            return CRITIC_SYSTEM_PROMPT_V1
        return CRITIC_SYSTEM_PROMPT_V2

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

        review_quality = self._calculate_review_quality(
            response=response,
            review=review,
            has_analyst_result=bool(analyst_result),
        )

        return {
            "paper_id": paper_id,
            "action": "review_paper",
            "review": review.model_dump(),
            "raw_response": response,
            "confidence": review.confidence,
            "needs_human_review": review.needs_human_review,
            "review_quality": review_quality,  # 评审完整性和深度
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

        review_quality = self._calculate_review_quality(
            response=response,
            approved=approved,
        )

        return {
            "action": "review_analysis",
            "source_agent": analysis_source,
            "approved": approved,
            "review_comments": response,
            "confidence": confidence,
            "needs_human_review": confidence < 0.5,
            "review_quality": review_quality,  # 评审完整性和深度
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
            "review_quality": 0.8 if is_valid else 0.5,  # 验证结果质量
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

    def _calculate_review_quality(
        self,
        response: str = "",
        review: Optional[CriticReview] = None,
        has_analyst_result: bool = False,
        approved: Optional[bool] = None,
    ) -> float:
        """计算评审质量分数

        评估标准：
        1. 响应内容的丰富度
        2. 评审结构的完整性
        3. 批评与建议的平衡性

        Args:
            response: LLM响应内容
            review: 解析后的评审对象
            has_analyst_result: 是否有Analyst结果作为参考
            approved: 审核通过状态（用于review_analysis）

        Returns:
            质量分数 0.0-1.0
        """
        score = 0.5  # 基础分

        # 1. 响应长度评估
        if response:
            if len(response) > 1500:
                score += 0.15
            elif len(response) > 800:
                score += 0.10
            elif len(response) > 400:
                score += 0.05

        # 2. 评审结构完整性
        if review:
            # 优点和不足都有提取
            if review.strengths and review.strengths[0] != "未能提取优点":
                score += 0.10
            if review.weaknesses and review.weaknesses[0] != "未能提取不足":
                score += 0.10
            if review.questions:
                score += 0.05
            # 评审置信度高
            if review.confidence >= 0.7:
                score += 0.10

        # 3. 批评关键词覆盖
        critic_keywords = [
            "假设", "基线", "实验", "可复现", "统计", "显著", "公平", "泛化",
            "assumption", "baseline", "experiment", "reproducibility", "significant"
        ]
        if response:
            keyword_count = sum(1 for kw in critic_keywords if kw.lower() in response.lower())
            score += min(0.10, keyword_count * 0.015)

        # 4. 上下文加成
        if has_analyst_result:
            score += 0.05  # 有分析结果作为参考

        # 5. 明确决策加成
        if approved is not None:
            score += 0.05  # 有明确的审核决策

        return min(1.0, max(0.3, score))

    async def review(
        self,
        paper: Paper,
        reader_result: dict | None = None,
        analyst_result: dict | None = None,
    ) -> dict[str, Any]:
        """Review a paper (convenience method)

        .. deprecated::
            Use `review_analysis_v2()` instead for type-safe contract output.
            This method is kept for legacy compatibility (PDF mode).
        """
        import warnings
        warnings.warn(
            "review() is deprecated, use review_analysis_v2() instead",
            DeprecationWarning,
            stacklevel=2
        )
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

    # ========== V3 契约接口 ==========

    async def review_analysis_v2(
        self, analysis: TechnicalAnalysis
    ) -> CriticReport:
        """
        审核技术分析并返回结构化的CriticReport (v3契约接口)

        这是Pipeline期望调用的方法，当Analyst置信度 < 0.7时触发。

        工具调用支持：
        - verify_citation: 验证论文声称的引用和数据
        - get_citations_s2: 获取引用信息评估影响力
        - get_impact_metrics: 获取学术影响力指标
        - get_fwci_score: 获取FWCI评分
        - query_knowledge: 查询知识库验证分析质量
        - search_analyzed_papers: 对比已分析过的论文

        Args:
            analysis: Analyst产生的技术分析

        Returns:
            CriticReport: 结构化的批评报告
        """
        # 构建审核提示
        prompt = self._build_review_v2_prompt(analysis)

        # 使用工具增强的 LLM 调用
        # Critic 可以用 verify_citation, get_impact_metrics 等验证 Analyst 的声称
        response, tool_calls = await self.call_with_tools(
            prompt=prompt,
            system_prompt=self._get_review_v2_system_prompt(),
            max_tool_rounds=3,
        )

        # 解析响应为CriticReport
        report = self._parse_critic_report(response, analysis)

        # 如果工具调用中有验证结果，补充到 claim_verifications
        if tool_calls:
            report = self._enrich_report_from_tools(report, tool_calls)

        # 记忆这次评审
        if self._memory_system:
            tools_used = [c.get("name", "") for c in tool_calls] if tool_calls else []
            try:
                self._memory_system.remember(
                    type="feedback",
                    content={
                        "paper_id": analysis.paper_id,
                        "issues_count": len(report.issues),
                        "score_adjustments_count": len(report.score_adjustments),
                        "analysis_quality": report.analysis_quality,
                        "tools_used": tools_used,
                    },
                    importance=0.8,
                    tags=["critic", "review", "v3"],
                )
            except Exception:
                pass  # 记忆系统错误不影响主流程

        return report

    def _enrich_report_from_tools(
        self, report: CriticReport, tool_calls: list[dict]
    ) -> CriticReport:
        """将工具验证结果补充到 CriticReport

        Args:
            report: 原始报告
            tool_calls: 工具调用历史

        Returns:
            增强后的报告
        """
        extra_verifications = []

        for call in tool_calls:
            name = call.get("name", "")
            result = call.get("result", "")

            if name == "verify_citation":
                # 将引用验证结果添加到 claim_verifications
                if isinstance(result, str):
                    try:
                        data = json.loads(result)
                    except (json.JSONDecodeError, TypeError):
                        data = {"result": result}
                else:
                    data = result if isinstance(result, dict) else {"result": str(result)}

                verified = data.get("verified", data.get("valid", None))
                if verified is not None:
                    status = ClaimStatus.VERIFIED if verified else ClaimStatus.CONTRADICTED
                    extra_verifications.append(ClaimVerification(
                        claim=call.get("input", {}).get("citation", f"Citation via {name}"),
                        status=status,
                        verification_notes=f"Tool verification: {str(data)[:200]}",
                    ))

            elif name in ("get_impact_metrics", "get_fwci_score", "get_citations_s2"):
                # 影响力指标作为验证附注
                notes = str(result)[:300] if result else "No data returned"
                extra_verifications.append(ClaimVerification(
                    claim=f"Impact assessment via {name}",
                    status=ClaimStatus.VERIFIED,
                    verification_notes=notes,
                ))

        if extra_verifications:
            # 合并到现有的 claim_verifications
            report_dict = report.model_dump()
            existing = report_dict.get("claim_verifications", [])
            for v in extra_verifications:
                existing.append(v.model_dump())
            report_dict["claim_verifications"] = existing

            # 工具验证提升了置信度
            report_dict["review_confidence"] = min(0.95, report.review_confidence + 0.05)

            return CriticReport(**report_dict)

        return report

    def _get_review_v2_system_prompt(self) -> str:
        """获取v3契约审核的系统提示词"""
        return """你是一位严谨的学术评论家，专注于审核技术分析的质量。

## 你的职责
1. 识别分析中的问题（CRITICAL/MAJOR/MINOR）
2. 验证论文中的声称是否有充分依据
3. 建议评分调整（如果分析有偏差）
4. 评估整体分析质量

## 工具使用指南
你可以使用以下工具来验证 Analyst 的分析：

- **verify_citation**: 验证论文中的引用声称是否准确
- **get_citations_s2**: 获取论文的引用数据，评估学术影响力
- **get_impact_metrics**: 获取期刊/会议的影响力指标
- **get_fwci_score**: 获取FWCI评分，衡量论文影响力
- **query_knowledge**: 查询知识库中已有的分析，对比检验
- **search_analyzed_papers**: 查找已分析过的类似论文，横向对比评分

**何时使用工具：**
- 当 Analyst 的评分看起来偏高或偏低时 → 搜索类似论文对比评分
- 当论文声称了显著的性能提升时 → verify_citation 验证
- 当你需要评估论文影响力时 → get_impact_metrics / get_fwci_score
- 不必每次都用工具 — 如果分析质量明显良好或明显有问题，可以直接评审

## 问题严重程度标准
- CRITICAL: 致命问题，结论不可信（如数据泄露、实验设计根本性错误）
- MAJOR: 重要问题，显著影响结论可靠性（如基线不公平、缺少关键消融）
- MINOR: 小问题，不影响主要结论（如图表不清晰、细节遗漏）

## 声称验证标准
- VERIFIED: 有充分实验证据支持
- PARTIALLY_VERIFIED: 部分证据支持，但不完整
- UNVERIFIED: 没有足够证据
- CONTRADICTED: 证据与声称矛盾

## 评分调整原则
- 只在发现明显偏差时建议调整
- 调整幅度通常不超过±1.5分
- 必须说明调整理由
- 如果工具验证了某项声称，可据此支持或反对调整

## 输出要求
请以JSON格式输出，包含以下字段：
```json
{
    "issues": [
        {
            "severity": "CRITICAL|MAJOR|MINOR",
            "category": "methodology|experimental|claim|reproducibility|other",
            "description": "问题描述",
            "evidence": "支持证据",
            "suggestion": "改进建议"
        }
    ],
    "claim_verifications": [
        {
            "claim": "原始声称",
            "status": "VERIFIED|PARTIALLY_VERIFIED|UNVERIFIED|CONTRADICTED",
            "evidence": "验证依据",
            "notes": "备注"
        }
    ],
    "score_adjustments": [
        {
            "dimension": "innovation|rigor|clarity|impact|practicality",
            "original_score": 7.0,
            "adjusted_score": 6.5,
            "reason": "调整理由"
        }
    ],
    "analysis_quality": "excellent|good|acceptable|poor",
    "summary": "整体评审总结",
    "recommendation": "建议（如需要修改、需要更多实验等）"
}
```"""

    def _build_review_v2_prompt(self, analysis: TechnicalAnalysis) -> str:
        """构建v3审核提示"""
        # 提取评分信息
        scores_text = "\n".join([
            f"  - {dim}: {score.score:.1f} ({score.reasoning})"
            for dim, score in analysis.scores.items()
        ])

        return f"""请审核以下技术分析：

## 论文信息
- 论文ID: {analysis.paper_id}
- 论文类型: {analysis.paper_type.value}

## 创新性分析
- 创新类型: {analysis.innovation.innovation_type.value}
- 创新描述: {analysis.innovation.novelty_description}
- 技术创新点: {', '.join(analysis.innovation.technical_novelty or [])}

## 严谨性分析
- 实验设计质量: {analysis.rigor.experimental_design_quality}
- 基线公平性: {'是' if analysis.rigor.baseline_fairness else '否'}
- 消融完整性: {'是' if analysis.rigor.ablation_completeness else '否'}
- 统计有效性: {'是' if analysis.rigor.statistical_validity else '否'}
- 可复现性评估: {analysis.rigor.reproducibility_assessment}

## 技术深度分析
{analysis.technical_depth[:500]}...

## 当前评分
{scores_text}

## 分析置信度
{analysis.analysis_confidence}

---
请仔细审核以上分析，识别问题、验证声称、并在必要时建议评分调整。
以JSON格式输出审核结果。"""

    def _parse_critic_report(
        self, response: str, analysis: TechnicalAnalysis
    ) -> CriticReport:
        """解析LLM响应为CriticReport"""
        # 尝试提取JSON
        json_data = self._extract_json(response)

        if json_data:
            return self._build_report_from_json(json_data, analysis)
        else:
            # 降级：基于文本解析
            return self._build_report_from_text(response, analysis)

    def _extract_json(self, response: str) -> Optional[dict]:
        """从响应中提取JSON"""
        # 尝试直接解析
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            pass

        # 尝试从markdown代码块提取
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass

        # 尝试找到JSON对象
        json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(0))
            except json.JSONDecodeError:
                pass

        return None

    def _build_report_from_json(
        self, data: dict, analysis: TechnicalAnalysis
    ) -> CriticReport:
        """从JSON构建CriticReport"""
        # 解析issues
        issues = []
        for issue_data in data.get("issues", []):
            severity_str = issue_data.get("severity", "MINOR").upper()
            try:
                severity = IssueSeverity(severity_str.lower())
            except ValueError:
                severity = IssueSeverity.MINOR

            issues.append(CriticIssue(
                severity=severity,
                dimension=issue_data.get("category", issue_data.get("dimension", "other")),
                description=issue_data.get("description", "No description provided."),
                evidence=issue_data.get("evidence", ""),
                suggestion=issue_data.get("suggestion"),
            ))

        # 解析claim_verifications
        verifications = []
        # Map LLM output to ClaimStatus enum values
        claim_status_map = {
            "verified": ClaimStatus.VERIFIED,
            "partially_verified": ClaimStatus.PARTIALLY_VERIFIED,
            "partially": ClaimStatus.PARTIALLY_VERIFIED,
            "unverified": ClaimStatus.UNVERIFIED,
            "contradicted": ClaimStatus.CONTRADICTED,
        }
        for ver_data in data.get("claim_verifications", []):
            status_str = ver_data.get("status", "UNVERIFIED").lower()
            status = claim_status_map.get(status_str, ClaimStatus.UNVERIFIED)

            verifications.append(ClaimVerification(
                claim=ver_data.get("claim", ""),
                status=status,
                verification_notes=ver_data.get("notes", ver_data.get("evidence", "")),
            ))

        # 解析score_adjustments
        adjustments = []
        for adj_data in data.get("score_adjustments", []):
            reason = adj_data.get("reason", adj_data.get("adjustment_reason", ""))
            # adjustment_reason requires min_length=20
            if len(reason) < 20:
                reason = reason + " " * (20 - len(reason)) if reason else "Adjustment based on review findings."
            adjustments.append(ScoreAdjustment(
                dimension=adj_data.get("dimension", "innovation"),
                original_score=float(adj_data.get("original_score", 5.0)),
                suggested_score=float(adj_data.get("adjusted_score", adj_data.get("suggested_score", 5.0))),
                adjustment_reason=reason,
            ))

        # 解析analysis_quality
        quality_str = data.get("analysis_quality", "acceptable").lower()
        valid_qualities = ["excellent", "good", "acceptable", "poor"]
        analysis_quality = quality_str if quality_str in valid_qualities else "acceptable"

        # 从 summary 中提取 major/minor concerns
        summary_text = data.get("summary", "审核完成")
        recommendation_text = data.get("recommendation", "")
        major_concerns = []
        minor_concerns = []
        for issue in issues:
            if issue.severity == IssueSeverity.CRITICAL or issue.severity == IssueSeverity.MAJOR:
                major_concerns.append(issue.description[:200])
            elif issue.severity == IssueSeverity.MINOR:
                minor_concerns.append(issue.description[:200])

        return CriticReport(
            paper_id=analysis.paper_id,
            analysis_id=f"{analysis.paper_id}_analysis",
            issues=issues,
            claim_verifications=verifications,
            score_adjustments=adjustments,
            analysis_quality=analysis_quality,
            major_concerns=major_concerns,
            minor_concerns=minor_concerns,
            reproducibility_notes=recommendation_text or summary_text,
            review_confidence=0.8 if issues or verifications else 0.6,
        )

    def _build_report_from_text(
        self, response: str, analysis: TechnicalAnalysis
    ) -> CriticReport:
        """从文本构建CriticReport（降级方案）"""
        # 简单的文本解析
        issues = []
        lines = response.split("\n")

        for line in lines:
            line_lower = line.lower()
            if any(kw in line_lower for kw in ["critical", "致命", "严重问题"]):
                issues.append(CriticIssue(
                    severity=IssueSeverity.CRITICAL,
                    dimension="methodology",
                    description=line.strip() if len(line.strip()) >= 20 else line.strip() + " — needs investigation",
                ))
            elif any(kw in line_lower for kw in ["major", "重要问题", "主要问题"]):
                issues.append(CriticIssue(
                    severity=IssueSeverity.MAJOR,
                    dimension="methodology",
                    description=line.strip() if len(line.strip()) >= 20 else line.strip() + " — needs attention",
                ))
            elif any(kw in line_lower for kw in ["minor", "小问题", "细节"]):
                issues.append(CriticIssue(
                    severity=IssueSeverity.MINOR,
                    dimension="clarity",
                    description=line.strip() if len(line.strip()) >= 20 else line.strip() + " — minor concern",
                ))

        # 确定分析质量
        if any(issue.severity == IssueSeverity.CRITICAL for issue in issues):
            quality = "poor"
        elif len([i for i in issues if i.severity == IssueSeverity.MAJOR]) >= 2:
            quality = "acceptable"
        elif issues:
            quality = "good"
        else:
            quality = "excellent"

        # 从 issues 中提取 concerns
        major_concerns = [i.description[:200] for i in issues if i.severity in (IssueSeverity.CRITICAL, IssueSeverity.MAJOR)]
        minor_concerns = [i.description[:200] for i in issues if i.severity == IssueSeverity.MINOR]

        return CriticReport(
            paper_id=analysis.paper_id,
            analysis_id=f"{analysis.paper_id}_analysis",
            issues=issues,
            claim_verifications=[],
            score_adjustments=[],
            analysis_quality=quality,
            major_concerns=major_concerns,
            minor_concerns=minor_concerns,
            reproducibility_notes=response[:500] if len(response) > 500 else response,
            review_confidence=0.5,  # 降级解析置信度较低
        )

    async def review_paper_v2(
        self,
        paper: Paper,
        reading_note: Optional[Any] = None,
        analysis: Optional[TechnicalAnalysis] = None,
    ) -> CriticReport:
        """
        便捷方法：审核论文（v3接口）

        可以直接传入Paper对象，如果有TechnicalAnalysis则使用review_analysis_v2。
        """
        if analysis:
            return await self.review_analysis_v2(analysis)

        # 如果没有TechnicalAnalysis，先进行简化审核
        # 构建一个临时的简化分析
        from src.models.contracts import (
            InnovationAnalysis,
            RigorAnalysis,
            DimensionScore,
            InnovationType,
            PaperType,
        )

        # 创建一个临时的TechnicalAnalysis用于审核
        temp_analysis = TechnicalAnalysis(
            paper_id=paper.id,
            paper_type=PaperType.METHOD,  # 默认
            reading_note_id=f"{paper.id}_note",
            innovation=InnovationAnalysis(
                innovation_type=InnovationType.INCREMENTAL,
                novelty_description=f"基于论文《{paper.title}》的初步分析，待详细审核确定创新程度。",
            ),
            rigor=RigorAnalysis(
                experimental_design_quality="待评估",
                baseline_fairness=True,
                ablation_completeness=True,
                statistical_validity=True,
                reproducibility_assessment="待评估",
            ),
            technical_depth=f"论文摘要: {paper.abstract[:200]}..." if paper.abstract else "待分析",
            scores={
                "innovation": DimensionScore(
                    dimension="innovation",
                    score=5.0,
                    reasoning="初步评估，待详细分析",
                ),
            },
            analysis_confidence=0.5,  # 低置信度表示需要审核
        )

        return await self.review_analysis_v2(temp_analysis)

    def to_unified_output(self, report: CriticReport) -> dict[str, Any]:
        """生成符合CLAUDE.md 6.4契约的统一输出格式

        所有 subagent 必须提供：
        - summary: 结论摘要
        - evidence: 证据引用（章节/图表/引文）
        - confidence: 0-1
        - open_questions: 待验证问题

        Args:
            report: Critic 的审查报告

        Returns:
            统一格式的输出字典
        """
        # 构建 summary: 审查核心结论
        critical_count = sum(1 for i in report.issues if i.severity == IssueSeverity.CRITICAL)
        major_count = sum(1 for i in report.issues if i.severity == IssueSeverity.MAJOR)
        minor_count = sum(1 for i in report.issues if i.severity == IssueSeverity.MINOR)

        adj_summary = ""
        if report.score_adjustments:
            adj_texts = [
                f"{a.dimension}:{a.original_score:.1f}→{a.suggested_score:.1f}"
                for a in report.score_adjustments[:3]
            ]
            adj_summary = f" 评分调整建议: {', '.join(adj_texts)}"

        summary = (
            f"分析质量: {report.analysis_quality}. "
            f"发现问题 {len(report.issues)} 个 "
            f"(CRITICAL={critical_count}, MAJOR={major_count}, MINOR={minor_count}). "
            f"可复现性: {report.reproducibility_score:.2f}.{adj_summary}"
        )

        # 构建 evidence: 使用新的 Evidence 结构
        evidence_collection = EvidenceCollection()

        # 从 issues 中收集证据 (v2.1: 支持 Evidence | str)
        for issue in report.issues:
            # 获取证据片段
            if isinstance(issue.evidence, Evidence):
                snippet = issue.evidence.snippet
            elif isinstance(issue.evidence, str):
                snippet = issue.evidence[:200] if issue.evidence else None
            else:
                snippet = None

            evidence_collection.add(Evidence(
                content=f"[{issue.severity.value.upper()}] {issue.description}",
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section=f"Issue-{issue.dimension}"),
                confidence=report.review_confidence,
                snippet=snippet,
                source="critic",
            ))

        # 从 claim_verifications 中收集证据
        for ver in report.claim_verifications:
            evidence_collection.add(Evidence(
                content=f"声称验证 [{ver.status.value}]: {ver.claim[:150]}",
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section="Claim Verification"),
                confidence=0.9 if ver.status == ClaimStatus.VERIFIED else 0.6,
                snippet=ver.verification_notes[:200] if ver.verification_notes else None,
                source="critic",
            ))

        # 构建 open_questions: 待验证问题
        open_questions = []

        # 从 major_concerns 提取
        for concern in report.major_concerns:
            open_questions.append(f"重要关注: {concern}")

        # 从 CRITICAL issues 中提取
        for issue in report.issues:
            if issue.severity == IssueSeverity.CRITICAL:
                open_questions.append(f"致命问题待解决: {issue.description[:100]}")

        # 未验证的声称
        for ver in report.claim_verifications:
            if ver.status in (ClaimStatus.UNVERIFIED, ClaimStatus.CONTRADICTED):
                open_questions.append(f"声称需验证 [{ver.status.value}]: {ver.claim[:100]}")

        # 可复现性问题
        if report.reproducibility_score < 0.5:
            open_questions.append(
                f"可复现性较低 ({report.reproducibility_score:.2f}): {report.reproducibility_notes[:100]}"
            )

        return {
            "summary": summary,
            "evidence": evidence_collection.model_dump(),
            "evidence_list": evidence_collection.to_string_list(),  # 向后兼容
            "confidence": report.review_confidence,
            "open_questions": open_questions,
        }
