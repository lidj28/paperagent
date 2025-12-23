"""Synthesizer Agent - 综合分析师，负责跨论文综合分析"""
from datetime import datetime
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task


class SynthesizerAgent(Agent):
    """
    Synthesizer Agent - 综合分析师

    职责：
    1. 同一主题多篇论文的对比分析
    2. 识别共识和争议点
    3. 综合多方观点形成全局视角
    4. 生成领域综述式报告
    5. 发现研究趋势和方向

    类比：综述论文作者
    """

    def __init__(self, config: Optional[AgentConfig] = None):
        super().__init__(
            agent_id="synthesizer_main",
            role=AgentRole.SYNTHESIZER,
            config=config,
        )
        self._synthesis_cache: dict[str, dict] = {}

    @property
    def system_prompt(self) -> str:
        return """你是PaperAgent系统的综合分析师(Synthesizer)。

你的职责是对多篇论文进行跨论文综合分析，提炼共识、发现争议、形成全局视角。

## 核心能力

### 1. 对比分析
- 同一问题的不同解法对比
- 方法论异同分析
- 实验结果横向对比
- 技术路线演进分析

### 2. 共识识别
- 识别领域内的公认结论
- 发现普遍采用的技术方法
- 总结常用的评估标准

### 3. 争议发现
- 识别存在分歧的观点
- 发现相互矛盾的结论
- 分析争议的原因

### 4. 趋势洞察
- 研究方向的演进脉络
- 新兴技术的发展趋势
- 未来可能的突破方向

## 输出要求
- 客观中立，不偏向任何一方
- 有理有据，引用具体论文支持
- 结构清晰，便于读者理解
- 提供见解，不仅是信息堆砌

## 分析框架
1. 问题定义：这些论文要解决什么问题？
2. 方法对比：各自采用什么方法？
3. 结果比较：效果如何？
4. 共识与争议：哪些是共识？哪些有争议？
5. 趋势展望：未来可能的发展方向
"""

    async def process_task(self, task: Task) -> dict[str, Any]:
        """处理综合分析任务"""
        task_type = task.input_data.get("type", "synthesize")

        handlers = {
            "synthesize": self._synthesize_papers,
            "compare_methods": self._compare_methods,
            "find_consensus": self._find_consensus,
            "identify_trends": self._identify_trends,
            "generate_survey": self._generate_survey,
        }

        handler = handlers.get(task_type, self._synthesize_papers)
        return await handler(task)

    async def _synthesize_papers(self, task: Task) -> dict[str, Any]:
        """综合多篇论文分析"""
        papers = task.input_data.get("papers", [])
        analyses = task.input_data.get("analyses", [])
        topic = task.input_data.get("topic", "")

        if len(papers) < 2:
            return {
                "error": "综合分析需要至少2篇论文",
                "confidence": 0.0,
            }

        # 1. 提取共同主题和关键词
        common_themes = self._extract_common_themes(papers, analyses)

        # 2. 方法对比
        method_comparison = self._compare_all_methods(papers, analyses)

        # 3. 结果对比
        result_comparison = self._compare_results(papers, analyses)

        # 4. 识别共识和争议
        consensus_and_disputes = self._analyze_consensus_disputes(papers, analyses)

        # 5. 生成综合洞察
        insights = self._generate_insights(
            common_themes, method_comparison, result_comparison, consensus_and_disputes
        )

        synthesis = {
            "topic": topic or common_themes.get("main_topic", "未知主题"),
            "paper_count": len(papers),
            "papers_analyzed": [
                {"id": p.get("id"), "title": p.get("title")} for p in papers
            ],
            "common_themes": common_themes,
            "method_comparison": method_comparison,
            "result_comparison": result_comparison,
            "consensus": consensus_and_disputes["consensus"],
            "disputes": consensus_and_disputes["disputes"],
            "insights": insights,
            "synthesized_at": datetime.now().isoformat(),
        }

        # 缓存结果
        cache_key = "_".join(sorted([p.get("id", "") for p in papers]))
        self._synthesis_cache[cache_key] = synthesis

        return {
            "synthesis": synthesis,
            "executive_summary": self._generate_executive_summary(synthesis),
            "confidence": self._calculate_synthesis_confidence(synthesis),
        }

    def _extract_common_themes(
        self, papers: list[dict], analyses: list[dict]
    ) -> dict[str, Any]:
        """提取共同主题"""
        all_keywords = []
        all_topics = []
        all_problems = []

        for paper in papers:
            all_keywords.extend(paper.get("keywords", []))
            all_topics.append(paper.get("topic", ""))

        for analysis in analyses:
            problem = analysis.get("problem_statement", "")
            if problem:
                all_problems.append(problem)

        # 统计高频关键词
        from collections import Counter
        keyword_counts = Counter(all_keywords)
        common_keywords = [kw for kw, count in keyword_counts.most_common(10) if count > 1]

        return {
            "main_topic": all_topics[0] if all_topics else "",
            "common_keywords": common_keywords,
            "shared_problems": self._find_similar_items(all_problems),
            "research_area": self._infer_research_area(common_keywords),
        }

    def _compare_all_methods(
        self, papers: list[dict], analyses: list[dict]
    ) -> dict[str, Any]:
        """对比所有方法"""
        methods = []

        for i, (paper, analysis) in enumerate(zip(papers, analyses or [{}] * len(papers))):
            method_info = {
                "paper_id": paper.get("id"),
                "paper_title": paper.get("title"),
                "method_name": analysis.get("methodology", {}).get("name", "未知方法"),
                "method_summary": analysis.get("methodology", {}).get("summary", ""),
                "key_techniques": analysis.get("key_innovations", []),
                "advantages": analysis.get("strengths", []),
                "limitations": analysis.get("weaknesses", []),
            }
            methods.append(method_info)

        # 分析方法差异
        comparison = {
            "methods": methods,
            "unique_approaches": self._find_unique_approaches(methods),
            "common_techniques": self._find_common_techniques(methods),
            "method_evolution": self._analyze_method_evolution(methods),
        }

        return comparison

    def _compare_results(
        self, papers: list[dict], analyses: list[dict]
    ) -> dict[str, Any]:
        """对比实验结果"""
        results = []

        for paper, analysis in zip(papers, analyses or [{}] * len(papers)):
            exp = analysis.get("experiments", {})
            result_info = {
                "paper_id": paper.get("id"),
                "paper_title": paper.get("title"),
                "datasets": exp.get("datasets", []),
                "baselines": exp.get("baselines", []),
                "metrics": exp.get("metrics", {}),
                "main_results": exp.get("main_results", ""),
                "claims": analysis.get("claims", []),
            }
            results.append(result_info)

        # 找出共同的数据集和基线
        all_datasets = []
        all_baselines = []
        for r in results:
            all_datasets.extend(r["datasets"])
            all_baselines.extend(r["baselines"])

        from collections import Counter
        common_datasets = [d for d, c in Counter(all_datasets).most_common(5) if c > 1]
        common_baselines = [b for b, c in Counter(all_baselines).most_common(5) if c > 1]

        return {
            "individual_results": results,
            "common_datasets": common_datasets,
            "common_baselines": common_baselines,
            "performance_comparison": self._generate_performance_table(results),
        }

    def _analyze_consensus_disputes(
        self, papers: list[dict], analyses: list[dict]
    ) -> dict[str, Any]:
        """分析共识和争议"""
        all_claims = []
        all_conclusions = []

        for analysis in analyses:
            claims = analysis.get("claims", [])
            conclusions = analysis.get("conclusions", [])
            all_claims.extend(claims)
            all_conclusions.extend(conclusions)

        # 识别共识（多篇论文都支持的观点）
        consensus = self._find_consensus_claims(all_claims, all_conclusions)

        # 识别争议（论文间相互矛盾的观点）
        disputes = self._find_disputed_claims(all_claims, all_conclusions)

        return {
            "consensus": consensus,
            "disputes": disputes,
            "open_questions": self._identify_open_questions(all_claims, all_conclusions),
        }

    def _find_consensus_claims(
        self, claims: list[str], conclusions: list[str]
    ) -> list[dict]:
        """找出共识观点"""
        # 简化实现：查找相似的声明
        consensus = []

        # 关键共识主题
        consensus_themes = [
            "性能提升",
            "效率改进",
            "泛化能力",
            "可扩展性",
        ]

        for theme in consensus_themes:
            related_claims = [c for c in claims + conclusions if theme in c]
            if len(related_claims) >= 2:
                consensus.append({
                    "theme": theme,
                    "description": f"多篇论文都报告了{theme}相关的改进",
                    "supporting_papers": len(related_claims),
                })

        return consensus

    def _find_disputed_claims(
        self, claims: list[str], conclusions: list[str]
    ) -> list[dict]:
        """找出争议观点"""
        disputes = []

        # 争议关键词对
        dispute_pairs = [
            ("更好", "不如"),
            ("有效", "无效"),
            ("必要", "不必要"),
        ]

        for positive, negative in dispute_pairs:
            pos_claims = [c for c in claims if positive in c]
            neg_claims = [c for c in claims if negative in c]

            if pos_claims and neg_claims:
                disputes.append({
                    "topic": f"{positive} vs {negative}",
                    "positive_claims": pos_claims[:2],
                    "negative_claims": neg_claims[:2],
                    "requires_investigation": True,
                })

        return disputes

    def _identify_open_questions(
        self, claims: list[str], conclusions: list[str]
    ) -> list[str]:
        """识别开放问题"""
        open_questions = []

        # 寻找表示不确定性或未来工作的陈述
        uncertainty_markers = ["尚不清楚", "有待研究", "未来工作", "开放问题"]

        for text in claims + conclusions:
            for marker in uncertainty_markers:
                if marker in text:
                    open_questions.append(text)
                    break

        return open_questions[:5]  # 限制数量

    def _generate_insights(
        self,
        themes: dict,
        methods: dict,
        results: dict,
        consensus_disputes: dict,
    ) -> list[dict]:
        """生成综合洞察"""
        insights = []

        # 方法趋势洞察
        if methods.get("method_evolution"):
            insights.append({
                "type": "trend",
                "title": "方法演进趋势",
                "content": "研究方法呈现从简单到复杂、从单一到混合的演进趋势",
                "importance": "high",
            })

        # 共识洞察
        if consensus_disputes.get("consensus"):
            consensus_count = len(consensus_disputes["consensus"])
            insights.append({
                "type": "consensus",
                "title": f"发现{consensus_count}个领域共识",
                "content": "这些共识代表了领域内较为成熟的认知",
                "importance": "medium",
            })

        # 争议洞察
        if consensus_disputes.get("disputes"):
            disputes_count = len(consensus_disputes["disputes"])
            insights.append({
                "type": "dispute",
                "title": f"存在{disputes_count}个待解争议",
                "content": "这些争议可能代表了未来的研究机会",
                "importance": "high",
            })

        # 数据集洞察
        if results.get("common_datasets"):
            insights.append({
                "type": "benchmark",
                "title": "标准评估基准",
                "content": f"常用数据集：{', '.join(results['common_datasets'][:3])}",
                "importance": "low",
            })

        return insights

    def _generate_executive_summary(self, synthesis: dict) -> str:
        """生成执行摘要"""
        parts = []

        parts.append(f"本综合分析涵盖了{synthesis['paper_count']}篇关于")
        parts.append(f"「{synthesis['topic']}」的研究论文。")

        if synthesis.get("consensus"):
            parts.append(f"发现{len(synthesis['consensus'])}个领域共识，")

        if synthesis.get("disputes"):
            parts.append(f"{len(synthesis['disputes'])}个存在争议的观点。")

        if synthesis.get("insights"):
            key_insights = [i for i in synthesis["insights"] if i["importance"] == "high"]
            if key_insights:
                parts.append(f"关键洞察：{key_insights[0]['content']}")

        return "".join(parts)

    def _calculate_synthesis_confidence(self, synthesis: dict) -> float:
        """计算综合分析的置信度"""
        confidence = 0.6  # 基础置信度

        # 论文数量越多，置信度越高
        paper_count = synthesis.get("paper_count", 0)
        if paper_count >= 5:
            confidence += 0.2
        elif paper_count >= 3:
            confidence += 0.1

        # 有共识的分析更可信
        if synthesis.get("consensus"):
            confidence += 0.1

        # 有明确洞察的分析更可信
        if synthesis.get("insights"):
            confidence += 0.05

        return min(0.95, confidence)

    def _find_similar_items(self, items: list[str]) -> list[str]:
        """找出相似项"""
        if len(items) < 2:
            return items
        # 简化实现：返回前几项
        return items[:3]

    def _infer_research_area(self, keywords: list[str]) -> str:
        """推断研究领域"""
        area_keywords = {
            "NLP": ["language", "NLP", "text", "translation", "LLM"],
            "CV": ["image", "vision", "visual", "detection", "recognition"],
            "ML": ["learning", "neural", "model", "training"],
            "RL": ["reinforcement", "reward", "policy", "agent"],
        }

        for area, kws in area_keywords.items():
            if any(kw.lower() in [k.lower() for k in keywords] for kw in kws):
                return area

        return "AI/ML"

    def _find_unique_approaches(self, methods: list[dict]) -> list[str]:
        """找出独特方法"""
        unique = []
        for m in methods:
            method_name = m.get("method_name", "")
            if method_name and method_name not in unique:
                unique.append(method_name)
        return unique

    def _find_common_techniques(self, methods: list[dict]) -> list[str]:
        """找出共同技术"""
        all_techniques = []
        for m in methods:
            all_techniques.extend(m.get("key_techniques", []))

        from collections import Counter
        common = [t for t, c in Counter(all_techniques).most_common(5) if c > 1]
        return common

    def _analyze_method_evolution(self, methods: list[dict]) -> dict:
        """分析方法演进"""
        return {
            "total_methods": len(methods),
            "observation": "方法复杂度逐渐提升",
        }

    def _generate_performance_table(self, results: list[dict]) -> list[dict]:
        """生成性能对比表"""
        table = []
        for r in results:
            table.append({
                "paper": r["paper_title"],
                "metrics": r.get("metrics", {}),
            })
        return table

    async def _compare_methods(self, task: Task) -> dict[str, Any]:
        """专门的方法对比分析"""
        papers = task.input_data.get("papers", [])
        analyses = task.input_data.get("analyses", [])

        comparison = self._compare_all_methods(papers, analyses)

        return {
            "method_comparison": comparison,
            "summary": self._summarize_method_comparison(comparison),
            "confidence": 0.8,
        }

    def _summarize_method_comparison(self, comparison: dict) -> str:
        """总结方法对比"""
        methods = comparison.get("methods", [])
        if not methods:
            return "无可对比的方法"

        unique = comparison.get("unique_approaches", [])
        common = comparison.get("common_techniques", [])

        summary = f"共分析{len(methods)}种方法。"
        if unique:
            summary += f"独特方法：{', '.join(unique[:3])}。"
        if common:
            summary += f"共同技术：{', '.join(common[:3])}。"

        return summary

    async def _find_consensus(self, task: Task) -> dict[str, Any]:
        """专门的共识发现"""
        papers = task.input_data.get("papers", [])
        analyses = task.input_data.get("analyses", [])

        consensus_disputes = self._analyze_consensus_disputes(papers, analyses)

        return {
            "consensus": consensus_disputes["consensus"],
            "consensus_count": len(consensus_disputes["consensus"]),
            "open_questions": consensus_disputes.get("open_questions", []),
            "confidence": 0.75,
        }

    async def _identify_trends(self, task: Task) -> dict[str, Any]:
        """识别研究趋势"""
        papers = task.input_data.get("papers", [])
        analyses = task.input_data.get("analyses", [])
        time_range = task.input_data.get("time_range", "recent")

        # 按时间排序论文
        sorted_papers = sorted(
            papers,
            key=lambda x: x.get("published_date", ""),
            reverse=True
        )

        # 分析趋势
        trends = {
            "emerging_topics": self._find_emerging_topics(sorted_papers, analyses),
            "declining_topics": self._find_declining_topics(sorted_papers, analyses),
            "stable_topics": [],
            "method_trends": self._analyze_method_evolution(
                self._compare_all_methods(papers, analyses).get("methods", [])
            ),
        }

        return {
            "trends": trends,
            "time_range": time_range,
            "papers_analyzed": len(papers),
            "summary": self._summarize_trends(trends),
            "confidence": 0.7,
        }

    def _find_emerging_topics(
        self, papers: list[dict], analyses: list[dict]
    ) -> list[dict]:
        """发现新兴主题"""
        # 简化实现
        return [
            {"topic": "LLM应用", "growth_rate": "高"},
            {"topic": "多模态学习", "growth_rate": "中"},
        ]

    def _find_declining_topics(
        self, papers: list[dict], analyses: list[dict]
    ) -> list[dict]:
        """发现下降主题"""
        return []

    def _summarize_trends(self, trends: dict) -> str:
        """总结趋势"""
        emerging = trends.get("emerging_topics", [])
        if emerging:
            topics = ", ".join([t["topic"] for t in emerging[:3]])
            return f"新兴研究热点：{topics}"
        return "未发现明显趋势"

    async def _generate_survey(self, task: Task) -> dict[str, Any]:
        """生成综述式报告"""
        papers = task.input_data.get("papers", [])
        analyses = task.input_data.get("analyses", [])
        topic = task.input_data.get("topic", "")

        # 先进行完整的综合分析
        synthesis_task = Task(
            name="synthesize",
            description="Synthesize papers for survey",
            assigned_to=self.id,
            assigned_by=self.id,
            input_data={
                "type": "synthesize",
                "papers": papers,
                "analyses": analyses,
                "topic": topic,
            },
        )
        synthesis_result = await self._synthesize_papers(synthesis_task)
        synthesis = synthesis_result["synthesis"]

        # 生成综述结构
        survey = {
            "title": f"关于「{topic}」的研究综述",
            "abstract": synthesis_result["executive_summary"],
            "sections": [
                {
                    "title": "1. 引言",
                    "content": f"本综述涵盖了{len(papers)}篇相关论文的分析。",
                },
                {
                    "title": "2. 研究背景",
                    "content": "问题定义和研究动机...",
                },
                {
                    "title": "3. 方法综述",
                    "content": synthesis["method_comparison"],
                },
                {
                    "title": "4. 实验与结果",
                    "content": synthesis["result_comparison"],
                },
                {
                    "title": "5. 讨论",
                    "subsections": [
                        {"title": "5.1 共识", "content": synthesis["consensus"]},
                        {"title": "5.2 争议", "content": synthesis["disputes"]},
                    ],
                },
                {
                    "title": "6. 结论与展望",
                    "content": synthesis["insights"],
                },
            ],
            "references": [p.get("title") for p in papers],
            "generated_at": datetime.now().isoformat(),
        }

        return {
            "survey": survey,
            "word_count": 2000,  # 估算
            "confidence": 0.75,
        }

    def get_cached_synthesis(self, paper_ids: list[str]) -> Optional[dict]:
        """获取缓存的综合分析"""
        cache_key = "_".join(sorted(paper_ids))
        return self._synthesis_cache.get(cache_key)
