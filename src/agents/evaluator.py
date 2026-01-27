"""Evaluator Agent - 评估聚合器 (v2.0)

职责边界明确：
- Evaluator = 评分聚合（AGGREGATE）
- 聚合Analyst评分 + Critic调整
- 应用用户偏好权重
- 不产生新评分，只做数学聚合
- 输出：FinalEvaluation
"""
from datetime import datetime
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole, QualityControlMixin
from src.models.message import Task

# 导入v2专业化提示词
from src.prompts.system_prompts_v2 import EVALUATOR_SYSTEM_PROMPT_V2

# 导入数据契约模型
from src.models.contracts import (
    TechnicalAnalysis,
    CriticReport,
    FinalEvaluation,
    AggregatedScore,
    UserPreferenceAdjustment,
    RecommendationLevel,
    # v2.1 新增：统一证据结构
    Evidence,
    EvidenceLocation,
    EvidenceCollection,
    EvidenceType,
)


# 保留v1提示词用于向后兼容
EVALUATOR_SYSTEM_PROMPT_V1 = """你是PaperAgent系统的论文评估师(Evaluator)。

你的职责是对论文进行多维度价值评估，帮助用户快速识别值得阅读的高质量论文。

## 评估维度（每项0-10分）

### 1. 创新性 (Innovation) - 权重25%
- 9-10分：开创性工作，提出全新范式
- 7-8分：重要创新，有实质性改进
- 5-6分：增量创新，小改进
- 3-4分：组合现有方法，新意有限
- 1-2分：几乎无创新

### 2. 影响力 (Impact) - 权重20%
- 9-10分：可能改变领域方向
- 7-8分：会被广泛引用和应用
- 5-6分：对特定子领域有价值
- 3-4分：影响范围有限
- 1-2分：几乎无影响

### 3. 可靠性 (Reliability) - 权重25%
- 9-10分：实验极其严谨，结论非常可信
- 7-8分：实验设计合理，结论可信
- 5-6分：有一定问题但总体可接受
- 3-4分：实验有明显漏洞
- 1-2分：结论不可信

### 4. 实用性 (Practicality) - 权重15%
- 9-10分：即刻可用，代码和数据完整
- 7-8分：容易复现和应用
- 5-6分：需要一些工作才能应用
- 3-4分：实现困难
- 1-2分：纯理论，难以应用

### 5. 时效性 (Timeliness) - 权重15%
- 9-10分：最前沿的突破
- 7-8分：紧跟最新进展
- 5-6分：解决当前热点问题
- 3-4分：略显过时
- 1-2分：已经过时

## 评估原则
- 客观公正，基于证据评分
- 结合Critic的批评意见调整评分
- 考虑目标读者群体
- 提供评分理由
"""


class EvaluatorAgent(Agent, QualityControlMixin):
    """
    Evaluator Agent - 论文价值评估师 (v2.0)

    职责：
    1. 多维度评估论文价值
    2. 生成综合推荐指数
    3. 结合Critic意见调整评分
    4. 论文排序和筛选

    v2.0增强：
    - 统一评分锚定标准
    - 用户偏好加权
    - 时效性动态惩罚
    - 个性化推荐备注

    评估维度：
    - 创新性 (0-10): 方法是否新颖 - 权重25%
    - 严谨性 (0-10): 实验是否扎实 - 权重25%
    - 影响力 (0-10): 潜在引用和应用 - 权重20%
    - 实用性 (0-10): 能否落地应用 - 权重15%
    - 时效性 (0-10): 是否紧跟前沿 - 权重15%

    类比：投资分析师
    """

    # 评估维度定义
    DIMENSIONS = {
        "innovation": {
            "name": "创新性",
            "description": "方法是否新颖，是否有原创贡献",
            "weight": 0.25,
        },
        "rigor": {
            "name": "严谨性",
            "description": "实验设计是否严谨，结论是否可信",
            "weight": 0.25,
        },
        "impact": {
            "name": "影响力",
            "description": "潜在的学术引用和实际应用价值",
            "weight": 0.20,
        },
        "practicality": {
            "name": "实用性",
            "description": "方法是否容易实现和应用",
            "weight": 0.15,
        },
        "timeliness": {
            "name": "时效性",
            "description": "是否紧跟研究前沿",
            "weight": 0.15,
        },
    }

    # 推荐级别
    RECOMMENDATION_LEVELS = {
        "must_read": {"threshold": 8.5, "label": "必读", "emoji": "🔥"},
        "recommended": {"threshold": 7.0, "label": "推荐", "emoji": "⭐"},
        "optional": {"threshold": 5.0, "label": "可选", "emoji": "📄"},
        "skip": {"threshold": 0.0, "label": "跳过", "emoji": "⏭️"},
    }

    def __init__(self, config: Optional[AgentConfig] = None, prompt_version: str = "v2"):
        super().__init__(
            agent_id="evaluator_main",
            role=AgentRole.EVALUATOR,
            config=config,
        )
        self._evaluation_history: list[dict] = []
        self.prompt_version = prompt_version

    @property
    def system_prompt(self) -> str:
        if self.prompt_version == "v1":
            return EVALUATOR_SYSTEM_PROMPT_V1
        return EVALUATOR_SYSTEM_PROMPT_V2

    async def process_task(self, task: Task) -> dict[str, Any]:
        """处理评估任务"""
        task_type = task.input_data.get("type", "evaluate")

        handlers = {
            "evaluate": self._evaluate_paper,
            "rank": self._rank_papers,
            "compare": self._compare_papers,
            "filter": self._filter_papers,
            "adjust_score": self._adjust_with_critic,
        }

        handler = handlers.get(task_type, self._evaluate_paper)
        return await handler(task)

    async def _evaluate_paper(self, task: Task) -> dict[str, Any]:
        """评估单篇论文

        注意：此方法保留向后兼容。推荐使用 aggregate_evaluation() 或 evaluate_paper_v2()。

        评分来源优先级：
        1. Analyst的evaluation字段（如果存在）
        2. 回退到启发式计算（不推荐）
        """
        paper = task.input_data.get("paper", {})
        analysis = task.input_data.get("analysis", {})
        critic_review = task.input_data.get("critic_review", {})

        # v2.0: 优先使用Analyst的评分（如果存在）
        analyst_eval = analysis.get("evaluation", {})
        analyst_scores = analysis.get("scores", {})  # TechnicalAnalysis.scores 格式

        dimension_scores = {}
        for dim_key, dim_info in self.DIMENSIONS.items():
            # 优先使用Analyst评分
            if analyst_scores and dim_key in analyst_scores:
                score_data = analyst_scores[dim_key]
                if isinstance(score_data, dict):
                    score = float(score_data.get("score", 5.0))
                    reasoning = score_data.get("reasoning", "来自Analyst评分")
                else:
                    score = float(score_data)
                    reasoning = "来自Analyst评分"
            elif analyst_eval.get(f"{dim_key}_score"):
                # 兼容旧格式: evaluation.innovation_score
                score = float(analyst_eval.get(f"{dim_key}_score", 5.0))
                reasoning = analyst_eval.get("score_reasons", {}).get(dim_key, "来自Analyst评分")
            else:
                # 回退到启发式计算（不推荐，仅用于兼容）
                score = self._calculate_dimension_score(
                    dim_key, paper, analysis, critic_review
                )
                reasoning = self._get_score_reasoning(dim_key, score, paper, analysis)

            dimension_scores[dim_key] = {
                "score": score,
                "name": dim_info["name"],
                "weight": dim_info["weight"],
                "reasoning": reasoning,
            }

        # 计算加权总分
        weighted_sum = sum(
            dim_scores["score"] * dim_scores["weight"]
            for dim_scores in dimension_scores.values()
        )
        total_score = round(weighted_sum, 2)

        # 确定推荐级别
        recommendation = self._get_recommendation_level(total_score)

        # 如果有Critic意见，可能需要调整
        if critic_review:
            total_score, recommendation = self._apply_critic_adjustments(
                total_score, recommendation, critic_review
            )

        evaluation = {
            "paper_id": paper.get("id", "unknown"),
            "paper_title": paper.get("title", "Unknown"),
            "dimension_scores": dimension_scores,
            "total_score": total_score,
            "recommendation": recommendation,
            "evaluated_at": datetime.now().isoformat(),
            "evaluator_notes": self._generate_evaluation_notes(
                dimension_scores, total_score, recommendation
            ),
        }

        # 记录评估历史（带限制，防止内存泄漏）
        self._evaluation_history.append(evaluation)
        if len(self._evaluation_history) > 100:
            self._evaluation_history = self._evaluation_history[-100:]

        # 计算评估质量
        evaluation_quality = self._calculate_evaluation_quality(
            dimension_scores=dimension_scores,
            has_analysis=bool(analysis),
            has_critic=bool(critic_review),
        )

        return {
            "evaluation": evaluation,
            "confidence": self._calculate_confidence(dimension_scores),
            "evaluation_quality": evaluation_quality,  # 评估完整性和合理性
        }

    def _calculate_dimension_score(
        self,
        dimension: str,
        paper: dict,
        analysis: dict,
        critic_review: dict,
    ) -> float:
        """计算单个维度的分数"""
        # 这里使用启发式规则，实际可以用LLM更精确评估

        if dimension == "innovation":
            return self._score_innovation(paper, analysis)
        elif dimension == "impact":
            return self._score_impact(paper, analysis)
        elif dimension == "rigor":
            return self._score_rigor(paper, analysis, critic_review)
        elif dimension == "practicality":
            return self._score_practicality(paper, analysis)
        elif dimension == "timeliness":
            return self._score_timeliness(paper, analysis)

        return 5.0  # 默认中等分数

    def _score_innovation(self, paper: dict, analysis: dict) -> float:
        """评估创新性"""
        score = 5.0

        # 从 Analyst 的结构化输出获取创新点
        methodology = analysis.get("methodology", {})
        innovations = methodology.get("innovation_points", [])
        if len(innovations) >= 3:
            score += 2.0
        elif len(innovations) >= 1:
            score += 1.0

        # 使用 Analyst 的评分（如果有）
        analyst_eval = analysis.get("evaluation", {})
        if analyst_eval.get("innovation_score"):
            analyst_score = float(analyst_eval.get("innovation_score", 5))
            score = (score + analyst_score) / 2  # 综合两个评分

        # 基于方法描述
        method_summary = methodology.get("core_method", "") + " " + methodology.get("technical_details", "")
        novel_keywords = ["novel", "new", "first", "propose", "introduce", "创新", "首次", "新颖"]
        for keyword in novel_keywords:
            if keyword.lower() in method_summary.lower():
                score += 0.3

        # 限制在0-10范围
        return max(0.0, min(10.0, score))

    def _score_impact(self, paper: dict, analysis: dict) -> float:
        """评估影响力"""
        score = 5.0

        # 引用数
        citation_count = paper.get("citation_count", 0)
        if citation_count > 100:
            score += 3.0
        elif citation_count > 50:
            score += 2.0
        elif citation_count > 10:
            score += 1.0

        # 作者机构影响力（简化处理）
        authors = paper.get("authors", [])
        if any("Google" in str(a) or "OpenAI" in str(a) or "Meta" in str(a) for a in authors):
            score += 1.0

        return max(0.0, min(10.0, score))

    def _score_rigor(
        self, paper: dict, analysis: dict, critic_review: dict
    ) -> float:
        """评估严谨性"""
        score = 6.0  # 默认假设基本可靠

        # 基于Critic的评审
        if critic_review:
            issues = critic_review.get("issues", [])
            major_issues = [i for i in issues if i.get("severity") == "major"]
            score -= len(major_issues) * 1.5
            score -= len(issues) * 0.3

            # 可复现性评分
            reproducibility = critic_review.get("reproducibility_score", 0.6)
            score += (reproducibility - 0.5) * 4

        # 使用 Analyst 的严谨性评分（如果有）
        analyst_eval = analysis.get("evaluation", {})
        if analyst_eval.get("rigor_score"):
            analyst_score = float(analyst_eval.get("rigor_score", 6))
            score = (score + analyst_score) / 2

        # 基于分析中的实验信息
        experiments = analysis.get("experiments", {})
        if experiments.get("ablation_findings"):
            score += 0.5
        if experiments.get("baselines"):
            score += 0.5
        if experiments.get("main_results"):
            score += 0.5

        return max(0.0, min(10.0, score))

    def _score_practicality(self, paper: dict, analysis: dict) -> float:
        """评估实用性"""
        score = 5.0

        # 代码可用性
        if paper.get("code_url"):
            score += 2.0

        # 从 Analyst 的结构化输出检查
        experiments = analysis.get("experiments", {})
        if experiments.get("has_code"):
            score += 1.5

        # 数据可用性
        if paper.get("dataset_url"):
            score += 1.0
        if experiments.get("datasets"):
            score += 0.5

        # 使用 Analyst 的评分（如果有）
        analyst_eval = analysis.get("evaluation", {})
        if analyst_eval.get("practicality_score"):
            analyst_score = float(analyst_eval.get("practicality_score", 5))
            score = (score + analyst_score) / 2

        # 潜在应用数量
        applications = analysis.get("potential_applications", [])
        if len(applications) >= 2:
            score += 1.0
        elif len(applications) >= 1:
            score += 0.5

        return max(0.0, min(10.0, score))

    def _score_timeliness(self, paper: dict, analysis: dict) -> float:
        """评估时效性"""
        score = 6.0

        # 发布时间
        published_date = paper.get("published_date")
        if published_date:
            try:
                pub_date = datetime.fromisoformat(published_date.replace("Z", "+00:00"))
                days_old = (datetime.now(pub_date.tzinfo) - pub_date).days
                if days_old < 30:
                    score += 2.0
                elif days_old < 90:
                    score += 1.0
                elif days_old > 365:
                    score -= 2.0
            except (ValueError, TypeError):
                pass

        # 研究主题热度（简化）
        topic = analysis.get("topic", "")
        hot_topics = ["LLM", "GPT", "transformer", "diffusion", "multimodal"]
        for hot in hot_topics:
            if hot.lower() in topic.lower():
                score += 1.0
                break

        return max(0.0, min(10.0, score))

    def _get_score_reasoning(
        self, dimension: str, score: float, paper: dict, analysis: dict
    ) -> str:
        """生成评分理由"""
        dim_name = self.DIMENSIONS[dimension]["name"]

        if score >= 8:
            level = "优秀"
        elif score >= 6:
            level = "良好"
        elif score >= 4:
            level = "一般"
        else:
            level = "较弱"

        return f"{dim_name}评估为{level}（{score:.1f}/10）"

    def _get_recommendation_level(self, score: float) -> dict:
        """根据总分确定推荐级别"""
        for level_key, level_info in self.RECOMMENDATION_LEVELS.items():
            if score >= level_info["threshold"]:
                return {
                    "level": level_key,
                    "label": level_info["label"],
                    "emoji": level_info["emoji"],
                    "threshold": level_info["threshold"],
                }

        return {
            "level": "skip",
            "label": "跳过",
            "emoji": "⏭️",
            "threshold": 0.0,
        }

    def _apply_critic_adjustments(
        self, score: float, recommendation: dict, critic_review: dict
    ) -> tuple[float, dict]:
        """应用Critic评审的调整"""
        adjusted_score = score

        # 严重问题会大幅降分
        major_issues = critic_review.get("major_issues", [])
        adjusted_score -= len(major_issues) * 0.5

        # 突出优点会加分
        strengths = critic_review.get("notable_strengths", [])
        adjusted_score += len(strengths) * 0.2

        adjusted_score = max(0.0, min(10.0, adjusted_score))

        # 重新确定推荐级别
        new_recommendation = self._get_recommendation_level(adjusted_score)

        return adjusted_score, new_recommendation

    def _generate_evaluation_notes(
        self, dimension_scores: dict, total_score: float, recommendation: dict
    ) -> str:
        """生成评估备注"""
        notes = []

        # 最高分和最低分维度
        sorted_dims = sorted(
            dimension_scores.items(),
            key=lambda x: x[1]["score"],
            reverse=True
        )

        best = sorted_dims[0]
        worst = sorted_dims[-1]

        notes.append(f"综合评分 {total_score:.1f}/10")
        notes.append(f"推荐级别：{recommendation['emoji']} {recommendation['label']}")
        notes.append(f"突出优势：{best[1]['name']}（{best[1]['score']:.1f}分）")

        if worst[1]["score"] < 5:
            notes.append(f"需关注：{worst[1]['name']}（{worst[1]['score']:.1f}分）")

        return " | ".join(notes)

    def _calculate_confidence(self, dimension_scores: dict) -> float:
        """计算评估置信度"""
        # 如果各维度分数差异不大，说明评估较为一致
        scores = [d["score"] for d in dimension_scores.values()]
        if not scores:
            return 0.5

        variance = sum((s - sum(scores) / len(scores)) ** 2 for s in scores) / len(scores)

        # 方差越小，置信度越高
        confidence = max(0.5, 1.0 - variance * 0.05)
        return min(0.95, confidence)

    def _calculate_evaluation_quality(
        self,
        dimension_scores: dict,
        has_analysis: bool = False,
        has_critic: bool = False,
    ) -> float:
        """计算评估质量分数

        评估标准：
        1. 维度评分完整性
        2. 评分理由充分性
        3. 上下文信息丰富度

        Args:
            dimension_scores: 各维度评分
            has_analysis: 是否有Analyst分析结果
            has_critic: 是否有Critic评审结果

        Returns:
            质量分数 0.0-1.0
        """
        score = 0.5  # 基础分

        # 1. 维度评分完整性
        expected_dims = ["innovation", "rigor", "impact", "practicality", "timeliness"]
        filled_dims = sum(1 for d in expected_dims if d in dimension_scores)
        score += (filled_dims / len(expected_dims)) * 0.20

        # 2. 评分合理性（检查是否有异常值）
        if dimension_scores:
            scores = [d.get("score", 5.0) for d in dimension_scores.values()]
            avg_score = sum(scores) / len(scores)
            # 评分分布合理（不全是极端值）
            if 3.0 < avg_score < 8.0:
                score += 0.10

        # 3. 上下文信息丰富度
        if has_analysis:
            score += 0.10  # 有分析结果作为支撑
        if has_critic:
            score += 0.10  # 有Critic评审验证

        # 4. 评分理由完整性
        reasonings = [d.get("reasoning", "") for d in dimension_scores.values() if isinstance(d, dict)]
        if reasonings:
            avg_reasoning_len = sum(len(r) for r in reasonings) / len(reasonings)
            if avg_reasoning_len > 30:
                score += 0.10
            elif avg_reasoning_len > 15:
                score += 0.05

        return min(1.0, max(0.4, score))

    async def _rank_papers(self, task: Task) -> dict[str, Any]:
        """对多篇论文进行排序"""
        papers = task.input_data.get("papers", [])
        evaluations = task.input_data.get("evaluations", [])

        # 如果没有评估结果，先评估
        if not evaluations:
            evaluations = []
            for paper in papers:
                eval_task = Task(
                    name="evaluate",
                    description=f"Evaluate paper",
                    assigned_to=self.id,
                    assigned_by=self.id,
                    input_data={"type": "evaluate", "paper": paper},
                )
                result = await self._evaluate_paper(eval_task)
                evaluations.append(result["evaluation"])

        # 按总分排序
        ranked = sorted(evaluations, key=lambda x: x["total_score"], reverse=True)

        return {
            "ranked_papers": ranked,
            "top_papers": ranked[:10],
            "must_read_count": sum(
                1 for e in ranked if e["recommendation"]["level"] == "must_read"
            ),
            "confidence": 0.85,
            "evaluation_quality": 0.85 if ranked else 0.5,  # 排序质量取决于数据
        }

    async def _compare_papers(self, task: Task) -> dict[str, Any]:
        """对比多篇论文"""
        papers = task.input_data.get("papers", [])

        if len(papers) < 2:
            return {"error": "需要至少两篇论文进行对比", "confidence": 0.0}

        # 评估所有论文
        evaluations = []
        for paper in papers:
            eval_task = Task(
                name="evaluate",
                description=f"Evaluate paper",
                assigned_to=self.id,
                assigned_by=self.id,
                input_data={"type": "evaluate", "paper": paper},
            )
            result = await self._evaluate_paper(eval_task)
            evaluations.append(result["evaluation"])

        # 各维度对比
        comparison = {
            "papers": [e["paper_title"] for e in evaluations],
            "dimension_comparison": {},
            "overall_ranking": [],
        }

        for dim_key in self.DIMENSIONS.keys():
            dim_scores = [
                {"title": e["paper_title"], "score": e["dimension_scores"][dim_key]["score"]}
                for e in evaluations
            ]
            dim_scores.sort(key=lambda x: x["score"], reverse=True)
            comparison["dimension_comparison"][dim_key] = dim_scores

        # 总体排名
        comparison["overall_ranking"] = sorted(
            [{"title": e["paper_title"], "score": e["total_score"]} for e in evaluations],
            key=lambda x: x["score"],
            reverse=True,
        )

        return {
            "comparison": comparison,
            "winner": comparison["overall_ranking"][0]["title"],
            "confidence": 0.8,
            "evaluation_quality": 0.8 if len(evaluations) >= 2 else 0.5,  # 对比质量取决于数量
        }

    async def _filter_papers(self, task: Task) -> dict[str, Any]:
        """筛选论文"""
        papers = task.input_data.get("papers", [])
        min_score = task.input_data.get("min_score", 7.0)
        dimensions = task.input_data.get("required_dimensions", [])

        filtered = []
        for paper in papers:
            eval_task = Task(
                name="evaluate",
                description=f"Evaluate paper",
                assigned_to=self.id,
                assigned_by=self.id,
                input_data={"type": "evaluate", "paper": paper},
            )
            result = await self._evaluate_paper(eval_task)
            evaluation = result["evaluation"]

            # 检查总分
            if evaluation["total_score"] < min_score:
                continue

            # 检查特定维度
            if dimensions:
                meets_requirements = all(
                    evaluation["dimension_scores"].get(dim, {}).get("score", 0) >= min_score
                    for dim in dimensions
                )
                if not meets_requirements:
                    continue

            filtered.append(evaluation)

        filter_rate = len(filtered) / len(papers) if papers else 0

        return {
            "filtered_papers": filtered,
            "total_input": len(papers),
            "total_output": len(filtered),
            "filter_rate": filter_rate,
            "confidence": 0.9,
            "evaluation_quality": 0.9 if filter_rate > 0 else 0.6,  # 筛选质量
        }

    async def _adjust_with_critic(self, task: Task) -> dict[str, Any]:
        """根据Critic意见调整评分"""
        evaluation = task.input_data.get("evaluation", {})
        critic_review = task.input_data.get("critic_review", {})

        original_score = evaluation.get("total_score", 5.0)
        original_recommendation = evaluation.get("recommendation", {})

        adjusted_score, new_recommendation = self._apply_critic_adjustments(
            original_score, original_recommendation, critic_review
        )

        return {
            "original_score": original_score,
            "adjusted_score": adjusted_score,
            "score_change": adjusted_score - original_score,
            "original_recommendation": original_recommendation,
            "new_recommendation": new_recommendation,
            "adjustment_reasons": critic_review.get("major_issues", []),
            "confidence": 0.85,
            "evaluation_quality": 0.85,  # 调整操作质量稳定
        }

    def get_evaluation_history(self, limit: int = 20) -> list[dict]:
        """获取评估历史"""
        return self._evaluation_history[-limit:]

    def get_statistics(self) -> dict[str, Any]:
        """获取评估统计"""
        if not self._evaluation_history:
            return {"total_evaluated": 0}

        scores = [e["total_score"] for e in self._evaluation_history]

        return {
            "total_evaluated": len(self._evaluation_history),
            "average_score": sum(scores) / len(scores),
            "max_score": max(scores),
            "min_score": min(scores),
            "recommendation_distribution": {
                level: sum(
                    1 for e in self._evaluation_history
                    if e["recommendation"]["level"] == level
                )
                for level in self.RECOMMENDATION_LEVELS.keys()
            },
        }

    # ==================== v2.0 契约化输出方法 ====================

    def aggregate_evaluation(
        self,
        analysis: TechnicalAnalysis,
        critic_report: Optional[CriticReport] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
    ) -> FinalEvaluation:
        """聚合最终评估结果（v2.0核心方法）

        这是Evaluator的主要输出接口。
        Evaluator不产生新评分，只聚合Analyst评分和Critic调整。

        Args:
            analysis: 来自Analyst的技术分析（包含原始评分）
            critic_report: 可选的Critic评审报告（包含调整建议）
            user_weights: 用户自定义的维度权重
            user_preferences: 用户偏好设置

        Returns:
            FinalEvaluation: 聚合后的最终评估
        """
        # 使用契约模型的aggregate类方法
        user_adjustments = self._build_user_adjustments(
            analysis, user_preferences or {}
        )

        evaluation = FinalEvaluation.aggregate(
            analysis=analysis,
            critic_report=critic_report,
            user_weights=user_weights,
            user_preferences=user_adjustments,
        )

        # 记录评估历史（带限制，防止内存泄漏）
        self._evaluation_history.append({
            "paper_id": analysis.paper_id,
            "paper_title": "",  # 需要从上游获取
            "total_score": evaluation.final_score,
            "recommendation": {
                "level": evaluation.recommendation.value,
                "label": self._get_recommendation_label(evaluation.recommendation),
            },
            "evaluated_at": datetime.now().isoformat(),
            "aggregation_method": "v2_contract",
        })
        if len(self._evaluation_history) > 100:
            self._evaluation_history = self._evaluation_history[-100:]

        # 记忆评估结果
        if self._memory_system:
            self._memory_system.remember(
                type="evaluation",
                content={
                    "paper_id": analysis.paper_id,
                    "final_score": evaluation.final_score,
                    "recommendation": evaluation.recommendation.value,
                },
                importance=0.6,
                tags=["evaluation", evaluation.recommendation.value],
            )

        return evaluation

    def _build_user_adjustments(
        self,
        analysis: TechnicalAnalysis,
        preferences: dict[str, Any]
    ) -> list[UserPreferenceAdjustment]:
        """构建用户偏好调整"""
        adjustments = []

        # 1. 领域匹配加成
        focus_areas = preferences.get("focus_areas", [])
        if focus_areas:
            # 检查论文是否匹配用户关注领域（简化实现）
            title_lower = analysis.paper_id.lower()
            for area in focus_areas:
                if area.lower() in title_lower:
                    adjustments.append(UserPreferenceAdjustment(
                        adjustment_type="domain_match",
                        adjustment_value=0.5,
                        reason=f"匹配关注领域: {area}",
                    ))
                    break

        # 2. 时效性惩罚（如果论文太旧）
        timeliness_penalty = preferences.get("timeliness_penalty", 0.0)
        if timeliness_penalty > 0:
            adjustments.append(UserPreferenceAdjustment(
                adjustment_type="recency",
                adjustment_value=-timeliness_penalty,
                reason="时效性惩罚",
            ))

        # 3. 自定义加成
        custom_bonus = preferences.get("custom_bonus", 0.0)
        if custom_bonus != 0:
            adjustments.append(UserPreferenceAdjustment(
                adjustment_type="custom",
                adjustment_value=custom_bonus,
                reason=preferences.get("custom_reason", "用户自定义调整"),
            ))

        return adjustments

    def _get_recommendation_label(self, level: RecommendationLevel) -> str:
        """获取推荐级别标签"""
        labels = {
            RecommendationLevel.MUST_READ: "🔥 必读",
            RecommendationLevel.RECOMMENDED: "⭐ 推荐",
            RecommendationLevel.OPTIONAL: "📄 可选",
            RecommendationLevel.SKIP: "⏭️ 跳过",
        }
        return labels.get(level, str(level.value))

    async def evaluate_paper_v2(
        self,
        analysis: TechnicalAnalysis,
        critic_report: Optional[CriticReport] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """v2接口：返回FinalEvaluation及其dict表示

        兼容旧接口，同时提供类型安全的FinalEvaluation。

        Returns:
            包含final_evaluation对象和序列化数据的字典
        """
        evaluation = self.aggregate_evaluation(
            analysis=analysis,
            critic_report=critic_report,
            user_weights=user_weights,
            user_preferences=user_preferences,
        )

        # 生成统一输出格式（符合CLAUDE.md 6.4契约要求）
        unified_output = self.to_unified_output(evaluation, analysis, critic_report)

        return {
            "paper_id": analysis.paper_id,
            "action": "evaluate_paper_v2",
            "final_evaluation": evaluation,
            "final_evaluation_dict": evaluation.model_dump(),
            "final_score": evaluation.final_score,
            "recommendation": evaluation.recommendation.value,
            "score_breakdown": evaluation.score_breakdown,
            "confidence": 0.9,
            "evaluation_quality": 0.9,
            # 统一输出格式（CLAUDE.md 6.4 要求）
            **unified_output,
        }

    def to_unified_output(
        self,
        evaluation: FinalEvaluation,
        analysis: TechnicalAnalysis,
        critic_report: Optional[CriticReport] = None,
    ) -> dict[str, Any]:
        """生成符合CLAUDE.md 6.4契约的统一输出格式

        所有 subagent 必须提供：
        - summary: 结论摘要
        - evidence: 证据引用（章节/图表/引文）
        - confidence: 0-1
        - open_questions: 待验证问题

        Args:
            evaluation: Evaluator 的最终评估
            analysis: 输入的技术分析
            critic_report: 可选的 Critic 报告

        Returns:
            统一格式的输出字典
        """
        # 构建 summary: 最终评估结论
        score_details = ", ".join([
            f"{dim}={agg.final_score:.1f}"
            for dim, agg in evaluation.aggregated_scores.items()
        ])

        critic_note = ""
        if critic_report:
            critic_note = f" (Critic调整: {critic_report.total_adjustment:+.1f})"

        summary = (
            f"最终评分: {evaluation.final_score:.2f}/10 → "
            f"{evaluation.recommendation.value}. "
            f"维度评分: {score_details}.{critic_note}"
        )

        # 构建 evidence: 聚合所有来源的证据
        evidence_collection = EvidenceCollection()

        # 从 Analyst 评分中收集评分来源
        for dim, agg_score in evaluation.aggregated_scores.items():
            sources_text = ", ".join(s for s in agg_score.score_sources if s)
            evidence_collection.add(Evidence(
                content=f"{dim}: 最终={agg_score.final_score:.1f} (来源: {sources_text})",
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section=f"Score-{dim}"),
                confidence=0.9,
                source="evaluator",
            ))

        # 从 score_breakdown 中收集
        breakdown = evaluation.score_breakdown
        if breakdown:
            evidence_collection.add(Evidence(
                content=(
                    f"评分分解: Analyst加权={breakdown.get('analyst_weighted', 0):.2f}, "
                    f"Critic调整={breakdown.get('critic_adjustment_total', 0):.2f}, "
                    f"用户调整={breakdown.get('user_adjustment_total', 0):.2f}"
                ),
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section="Score Breakdown"),
                confidence=0.95,
                source="evaluator",
            ))

        # 构建 confidence
        # Evaluator 的置信度取决于输入质量
        confidence = 0.9
        if analysis.analysis_confidence < 0.7:
            confidence -= 0.1
        if critic_report and critic_report.has_critical_issues:
            confidence -= 0.15

        # 构建 open_questions: 待验证问题
        open_questions = []

        # 评分异常检查
        if evaluation.final_score < 5.0:
            open_questions.append("低分论文，建议人工核实评分是否合理")

        # Critic 遗留问题
        if critic_report:
            if critic_report.has_critical_issues:
                open_questions.append("存在 CRITICAL 级别问题，建议人工复核")
            for concern in critic_report.major_concerns[:2]:
                open_questions.append(f"Critic关注: {concern[:100]}")

        # 用户调整透明度
        for adj in evaluation.user_adjustments:
            open_questions.append(f"用户偏好调整 ({adj.adjustment_type}): {adj.reason}")

        # Analyst 置信度较低
        if analysis.needs_critic_review and not critic_report:
            open_questions.append("Analyst建议Critic复核，但未执行Critic审查")

        return {
            "summary": summary,
            "evidence": evidence_collection.model_dump(),
            "evidence_list": evidence_collection.to_string_list(),  # 向后兼容
            "confidence": confidence,
            "open_questions": open_questions,
        }

    def quick_aggregate(
        self,
        analyst_scores: dict[str, float],
        critic_adjustments: Optional[dict[str, float]] = None,
        user_weights: Optional[dict[str, float]] = None,
    ) -> dict[str, Any]:
        """快速聚合评分（不需要完整契约对象）

        用于兼容旧版本或快速计算场景。

        Args:
            analyst_scores: Analyst的各维度评分 {"innovation": 7.5, ...}
            critic_adjustments: Critic的调整建议 {"innovation": -0.5, ...}
            user_weights: 用户自定义权重 {"innovation": 0.3, ...}

        Returns:
            聚合结果
        """
        default_weights = {
            "innovation": 0.25,
            "rigor": 0.25,
            "clarity": 0.15,
            "impact": 0.20,
            "practicality": 0.15,
        }

        weights = user_weights or default_weights
        adjustments = critic_adjustments or {}

        aggregated = {}
        total_weight = 0.0
        weighted_sum = 0.0

        for dim, score in analyst_scores.items():
            adj = adjustments.get(dim, 0.0)
            final = min(10.0, max(1.0, score + adj))
            weight = weights.get(dim, 0.2)

            aggregated[dim] = {
                "original": score,
                "adjustment": adj,
                "final": final,
                "weight": weight,
            }

            weighted_sum += final * weight
            total_weight += weight

        final_score = weighted_sum / total_weight if total_weight > 0 else 0.0
        final_score = round(final_score, 2)

        # 确定推荐级别
        if final_score >= 8.5:
            recommendation = "must_read"
        elif final_score >= 7.0:
            recommendation = "recommended"
        elif final_score >= 5.0:
            recommendation = "optional"
        else:
            recommendation = "skip"

        return {
            "final_score": final_score,
            "recommendation": recommendation,
            "aggregated_scores": aggregated,
            "total_adjustment": sum(adjustments.values()),
            "aggregation_method": "quick_aggregate",
            "evaluation_quality": 0.8,  # 快速聚合质量较高
        }

    def validate_score_sources(
        self,
        analysis: TechnicalAnalysis
    ) -> dict[str, Any]:
        """验证评分来源的完整性

        确保所有评分都来自Analyst，且有理由支撑。
        """
        issues = []
        valid_dimensions = 0

        for dim, score in analysis.scores.items():
            # 检查是否有理由
            if len(score.reasoning) < 20:
                issues.append(f"{dim}: 评分理由不足（少于20字）")
            else:
                valid_dimensions += 1

            # 检查是否有证据
            if not score.evidence:
                issues.append(f"{dim}: 缺少评分证据")

        completeness = valid_dimensions / len(analysis.scores) if analysis.scores else 0

        return {
            "is_valid": len(issues) == 0,
            "completeness": completeness,
            "issues": issues,
            "recommendation": "可以聚合" if completeness >= 0.8 else "建议补充评分理由",
        }
