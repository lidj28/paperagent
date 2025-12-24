"""Evaluator Agent - 评估师，负责论文多维度评分"""
from datetime import datetime
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole, QualityControlMixin
from src.models.message import Task


class EvaluatorAgent(Agent, QualityControlMixin):
    """
    Evaluator Agent - 论文价值评估师

    职责：
    1. 多维度评估论文价值
    2. 生成综合推荐指数
    3. 结合Critic意见调整评分
    4. 论文排序和筛选

    评估维度：
    - 创新性 (0-10): 方法是否新颖
    - 影响力 (0-10): 潜在引用和应用
    - 可靠性 (0-10): 实验是否扎实
    - 实用性 (0-10): 能否落地应用
    - 时效性 (0-10): 是否紧跟前沿

    类比：投资分析师
    """

    # 评估维度定义
    DIMENSIONS = {
        "innovation": {
            "name": "创新性",
            "description": "方法是否新颖，是否有原创贡献",
            "weight": 0.25,
        },
        "impact": {
            "name": "影响力",
            "description": "潜在的学术引用和实际应用价值",
            "weight": 0.20,
        },
        "reliability": {
            "name": "可靠性",
            "description": "实验设计是否严谨，结论是否可信",
            "weight": 0.25,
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

    def __init__(self, config: Optional[AgentConfig] = None):
        super().__init__(
            agent_id="evaluator_main",
            role=AgentRole.EVALUATOR,
            config=config,
        )
        self._evaluation_history: list[dict] = []

    @property
    def system_prompt(self) -> str:
        return """你是PaperAgent系统的论文评估师(Evaluator)。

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
        """评估单篇论文"""
        paper = task.input_data.get("paper", {})
        analysis = task.input_data.get("analysis", {})
        critic_review = task.input_data.get("critic_review", {})

        # 计算各维度分数
        dimension_scores = {}
        for dim_key, dim_info in self.DIMENSIONS.items():
            score = self._calculate_dimension_score(
                dim_key, paper, analysis, critic_review
            )
            dimension_scores[dim_key] = {
                "score": score,
                "name": dim_info["name"],
                "weight": dim_info["weight"],
                "reasoning": self._get_score_reasoning(dim_key, score, paper, analysis),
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

        # 记录评估历史
        self._evaluation_history.append(evaluation)

        return {
            "evaluation": evaluation,
            "confidence": self._calculate_confidence(dimension_scores),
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
        elif dimension == "reliability":
            return self._score_reliability(paper, analysis, critic_review)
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

    def _score_reliability(
        self, paper: dict, analysis: dict, critic_review: dict
    ) -> float:
        """评估可靠性"""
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

        return {
            "filtered_papers": filtered,
            "total_input": len(papers),
            "total_output": len(filtered),
            "filter_rate": len(filtered) / len(papers) if papers else 0,
            "confidence": 0.9,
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
