"""Editor Agent - 编辑，负责报告内容质量把控

.. deprecated::
    EditorAgent 已废弃。其功能已迁移到 QualityGateService：
    - 质量检查: QualityGateService.check()
    - 维度评分: QualityGateService._check_dimension()
    - 术语规范: QualityGateService.TERMINOLOGY

    请使用 src.services.quality_gate.QualityGateService 代替本类。
"""
import warnings
from datetime import datetime
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole, QualityControlMixin
from src.models.message import Task

# 发出废弃警告
warnings.warn(
    "EditorAgent 已废弃，功能已迁移到 QualityGateService。"
    "请改用 src.services.quality_gate.QualityGateService。",
    DeprecationWarning,
    stacklevel=2,
)


class EditorAgent(Agent, QualityControlMixin):
    """
    Editor Agent - 内容编辑

    职责：
    1. 审核报告的准确性
    2. 检查逻辑连贯性
    3. 优化表达和排版
    4. 确保术语一致性
    5. 与Writer协作修改

    类比：编辑审稿人
    """

    # 质量检查维度
    QUALITY_DIMENSIONS = {
        "accuracy": {
            "name": "准确性",
            "description": "信息是否准确无误",
            "weight": 0.30,
        },
        "coherence": {
            "name": "连贯性",
            "description": "逻辑是否通顺",
            "weight": 0.25,
        },
        "clarity": {
            "name": "清晰度",
            "description": "表达是否清晰易懂",
            "weight": 0.20,
        },
        "completeness": {
            "name": "完整性",
            "description": "内容是否完整",
            "weight": 0.15,
        },
        "style": {
            "name": "风格一致性",
            "description": "术语和格式是否统一",
            "weight": 0.10,
        },
    }

    def __init__(self, config: Optional[AgentConfig] = None):
        super().__init__(
            agent_id="editor_main",
            role=AgentRole.EDITOR,
            config=config,
        )
        self._review_history: list[dict] = []
        self._style_guide: dict = self._load_style_guide()

    def _load_style_guide(self) -> dict:
        """加载风格指南"""
        return {
            "terminology": {
                "LLM": "大语言模型",
                "transformer": "Transformer",
                "fine-tuning": "微调",
                "pre-training": "预训练",
                "SOTA": "最先进",
                "benchmark": "基准测试",
            },
            "formatting": {
                "use_bullet_points": True,
                "max_paragraph_length": 300,
                "use_headers": True,
                "code_style": "markdown",
            },
            "tone": {
                "style": "professional",
                "avoid_superlatives": True,
                "cite_sources": True,
            },
        }

    @property
    def system_prompt(self) -> str:
        return """你是PaperAgent系统的内容编辑(Editor)。

你的职责是确保所有输出内容的质量，包括准确性、连贯性、清晰度和风格一致性。

## 审核维度

### 1. 准确性 (30%)
- 事实是否正确
- 数据是否准确
- 引用是否恰当
- 技术描述是否正确

### 2. 连贯性 (25%)
- 逻辑是否通顺
- 段落衔接是否自然
- 论证是否有理有据
- 结构是否清晰

### 3. 清晰度 (20%)
- 表达是否易懂
- 专业术语是否解释
- 句子是否简洁
- 要点是否突出

### 4. 完整性 (15%)
- 关键信息是否齐全
- 是否有遗漏
- 结论是否完整
- 参考是否充分

### 5. 风格一致性 (10%)
- 术语使用是否统一
- 格式是否规范
- 语气是否一致
- 排版是否美观

## 编辑原则
- 保持原意，优化表达
- 指出问题，给出建议
- 与作者协作，而非对抗
- 读者视角，确保可读性
"""

    async def process_task(self, task: Task) -> dict[str, Any]:
        """处理编辑任务"""
        task_type = task.input_data.get("type", "review")

        handlers = {
            "review": self._review_content,
            "edit": self._edit_content,
            "proofread": self._proofread,
            "check_style": self._check_style,
            "suggest_improvements": self._suggest_improvements,
        }

        handler = handlers.get(task_type, self._review_content)
        return await handler(task)

    async def _review_content(self, task: Task) -> dict[str, Any]:
        """审核内容"""
        content = task.input_data.get("content", "")
        content_type = task.input_data.get("content_type", "report")

        # 各维度评分
        dimension_scores = {}
        issues = []
        suggestions = []

        for dim_key, dim_info in self.QUALITY_DIMENSIONS.items():
            score, dim_issues, dim_suggestions = self._evaluate_dimension(
                dim_key, content, content_type
            )
            dimension_scores[dim_key] = {
                "score": score,
                "name": dim_info["name"],
                "weight": dim_info["weight"],
            }
            issues.extend(dim_issues)
            suggestions.extend(dim_suggestions)

        # 计算总分
        total_score = sum(
            d["score"] * d["weight"] for d in dimension_scores.values()
        )

        # 判断是否通过
        passed = total_score >= 7.0 and not any(
            i.get("severity") == "critical" for i in issues
        )

        review = {
            "content_type": content_type,
            "dimension_scores": dimension_scores,
            "total_score": round(total_score, 2),
            "passed": passed,
            "issues": issues,
            "suggestions": suggestions,
            "reviewed_at": datetime.now().isoformat(),
        }

        self._review_history.append(review)

        return {
            "review": review,
            "decision": "approve" if passed else "revise",
            "confidence": self._calculate_review_confidence(dimension_scores),
        }

    def _evaluate_dimension(
        self, dimension: str, content: str, content_type: str
    ) -> tuple[float, list[dict], list[dict]]:
        """评估单个维度"""
        score = 7.0  # 基础分
        issues = []
        suggestions = []

        if dimension == "accuracy":
            score, issues, suggestions = self._check_accuracy(content)
        elif dimension == "coherence":
            score, issues, suggestions = self._check_coherence(content)
        elif dimension == "clarity":
            score, issues, suggestions = self._check_clarity(content)
        elif dimension == "completeness":
            score, issues, suggestions = self._check_completeness(content, content_type)
        elif dimension == "style":
            score, issues, suggestions = self._check_style_dimension(content)

        return score, issues, suggestions

    def _check_accuracy(self, content: str) -> tuple[float, list[dict], list[dict]]:
        """检查准确性"""
        score = 8.0
        issues = []
        suggestions = []

        # 检查可能的事实错误标记
        uncertain_markers = ["可能", "大概", "也许", "似乎"]
        for marker in uncertain_markers:
            if marker in content:
                issues.append({
                    "dimension": "accuracy",
                    "type": "uncertain_statement",
                    "description": f"发现不确定性表述：'{marker}'",
                    "severity": "minor",
                })
                score -= 0.3

        # 检查数字格式
        import re
        numbers = re.findall(r"\d+\.?\d*%?", content)
        if numbers and len(numbers) > 10:
            suggestions.append({
                "type": "data_verification",
                "content": "内容包含较多数字，建议核实数据准确性",
            })

        return max(0, min(10, score)), issues, suggestions

    def _check_coherence(self, content: str) -> tuple[float, list[dict], list[dict]]:
        """检查连贯性"""
        score = 7.5
        issues = []
        suggestions = []

        # 检查段落长度
        paragraphs = content.split("\n\n")
        long_paragraphs = [p for p in paragraphs if len(p) > 500]
        if long_paragraphs:
            issues.append({
                "dimension": "coherence",
                "type": "long_paragraph",
                "description": f"发现{len(long_paragraphs)}个过长段落",
                "severity": "minor",
            })
            suggestions.append({
                "type": "split_paragraphs",
                "content": "建议拆分过长段落，提高可读性",
            })
            score -= 0.5

        # 检查转折词使用
        transition_words = ["但是", "然而", "因此", "所以", "首先", "其次", "最后"]
        has_transitions = any(tw in content for tw in transition_words)
        if not has_transitions and len(paragraphs) > 3:
            suggestions.append({
                "type": "add_transitions",
                "content": "建议添加转折词和连接词，增强逻辑衔接",
            })
            score -= 0.3

        return max(0, min(10, score)), issues, suggestions

    def _check_clarity(self, content: str) -> tuple[float, list[dict], list[dict]]:
        """检查清晰度"""
        score = 7.5
        issues = []
        suggestions = []

        # 检查句子长度
        sentences = content.replace("\n", " ").split("。")
        long_sentences = [s for s in sentences if len(s) > 100]
        if long_sentences:
            issues.append({
                "dimension": "clarity",
                "type": "long_sentence",
                "description": f"发现{len(long_sentences)}个过长句子",
                "severity": "minor",
            })
            score -= 0.3

        # 检查专业术语密度
        technical_terms = ["transformer", "attention", "embedding", "encoder", "decoder"]
        term_count = sum(content.lower().count(term) for term in technical_terms)
        if term_count > 20:
            suggestions.append({
                "type": "explain_terms",
                "content": "专业术语较多，建议添加必要解释",
            })

        return max(0, min(10, score)), issues, suggestions

    def _check_completeness(
        self, content: str, content_type: str
    ) -> tuple[float, list[dict], list[dict]]:
        """检查完整性"""
        score = 8.0
        issues = []
        suggestions = []

        # 根据内容类型检查必要元素
        required_elements = {
            "report": ["摘要", "方法", "结果", "结论"],
            "summary": ["问题", "方法", "结果"],
            "analysis": ["背景", "分析", "结论"],
            "daily": ["今日", "推荐", "总结"],
        }

        elements = required_elements.get(content_type, [])
        missing = [e for e in elements if e not in content]

        if missing:
            issues.append({
                "dimension": "completeness",
                "type": "missing_elements",
                "description": f"缺少必要元素：{', '.join(missing)}",
                "severity": "major" if len(missing) > 2 else "minor",
            })
            score -= len(missing) * 0.5

        # 检查内容长度
        if len(content) < 200:
            issues.append({
                "dimension": "completeness",
                "type": "too_short",
                "description": "内容过短，可能不够完整",
                "severity": "major",
            })
            score -= 2.0

        return max(0, min(10, score)), issues, suggestions

    def _check_style_dimension(
        self, content: str
    ) -> tuple[float, list[dict], list[dict]]:
        """检查风格一致性"""
        score = 8.0
        issues = []
        suggestions = []

        # 检查术语一致性
        terminology = self._style_guide.get("terminology", {})
        for en_term, cn_term in terminology.items():
            if en_term.lower() in content.lower() and cn_term not in content:
                suggestions.append({
                    "type": "terminology",
                    "content": f"建议统一术语：'{en_term}' → '{cn_term}'",
                })

        # 检查格式规范
        if "# " not in content and len(content) > 500:
            suggestions.append({
                "type": "formatting",
                "content": "长内容建议使用标题分隔",
            })

        return max(0, min(10, score)), issues, suggestions

    def _calculate_review_confidence(self, dimension_scores: dict) -> float:
        """计算审核置信度"""
        scores = [d["score"] for d in dimension_scores.values()]
        if not scores:
            return 0.5

        # 分数越一致，置信度越高
        avg = sum(scores) / len(scores)
        variance = sum((s - avg) ** 2 for s in scores) / len(scores)

        confidence = max(0.6, 1.0 - variance * 0.03)
        return min(0.95, confidence)

    async def _edit_content(self, task: Task) -> dict[str, Any]:
        """编辑内容"""
        content = task.input_data.get("content", "")
        review = task.input_data.get("review", {})
        edit_level = task.input_data.get("edit_level", "standard")

        # 根据审核结果进行编辑
        edits = []
        edited_content = content

        # 应用术语规范化
        for en_term, cn_term in self._style_guide.get("terminology", {}).items():
            if en_term in edited_content:
                edited_content = edited_content.replace(en_term, cn_term)
                edits.append({
                    "type": "terminology",
                    "original": en_term,
                    "replacement": cn_term,
                })

        # 处理审核发现的问题
        issues = review.get("issues", [])
        for issue in issues:
            if issue.get("type") == "long_paragraph":
                # 简化处理：标记需要拆分的段落
                edits.append({
                    "type": "structure",
                    "action": "split_paragraphs",
                    "note": "建议人工拆分长段落",
                })

        return {
            "original_content": content,
            "edited_content": edited_content,
            "edits": edits,
            "edit_count": len(edits),
            "edit_level": edit_level,
            "confidence": 0.85,
        }

    async def _proofread(self, task: Task) -> dict[str, Any]:
        """校对"""
        content = task.input_data.get("content", "")

        errors = []
        warnings = []

        # 检查常见错误
        common_errors = [
            ("的的", "的"),
            ("。。", "。"),
            ("，，", "，"),
            ("  ", " "),
        ]

        for error, fix in common_errors:
            if error in content:
                errors.append({
                    "type": "typo",
                    "error": error,
                    "suggestion": fix,
                    "count": content.count(error),
                })

        # 检查标点符号
        import re
        if re.search(r"[a-zA-Z]。", content):
            warnings.append({
                "type": "punctuation",
                "message": "英文后面使用了中文句号",
            })

        return {
            "errors": errors,
            "warnings": warnings,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "passed": len(errors) == 0,
            "confidence": 0.9,
        }

    async def _check_style(self, task: Task) -> dict[str, Any]:
        """检查风格"""
        content = task.input_data.get("content", "")
        target_style = task.input_data.get("target_style", "professional")

        style_issues = []
        style_score = 8.0

        # 根据目标风格检查
        if target_style == "professional":
            # 检查是否有过于口语化的表达
            casual_markers = ["超级", "特别棒", "太厉害了", "牛"]
            for marker in casual_markers:
                if marker in content:
                    style_issues.append({
                        "type": "too_casual",
                        "found": marker,
                        "suggestion": "建议使用更正式的表达",
                    })
                    style_score -= 0.5

        elif target_style == "casual":
            # 检查是否过于正式
            formal_markers = ["综上所述", "鉴于此", "据此"]
            for marker in formal_markers:
                if marker in content:
                    style_issues.append({
                        "type": "too_formal",
                        "found": marker,
                        "suggestion": "可以使用更轻松的表达",
                    })

        return {
            "target_style": target_style,
            "style_score": max(0, min(10, style_score)),
            "issues": style_issues,
            "matches_style": style_score >= 7.0,
            "confidence": 0.8,
        }

    async def _suggest_improvements(self, task: Task) -> dict[str, Any]:
        """建议改进"""
        content = task.input_data.get("content", "")
        review = task.input_data.get("review", {})

        improvements = []

        # 基于审核结果建议
        for issue in review.get("issues", []):
            severity = issue.get("severity", "minor")
            improvement = {
                "priority": "high" if severity == "critical" else "medium" if severity == "major" else "low",
                "issue": issue.get("description", ""),
                "suggestion": self._generate_improvement_suggestion(issue),
            }
            improvements.append(improvement)

        # 添加通用改进建议
        if len(content) > 2000:
            improvements.append({
                "priority": "low",
                "issue": "内容较长",
                "suggestion": "考虑添加目录或摘要便于快速浏览",
            })

        # 按优先级排序
        priority_order = {"high": 0, "medium": 1, "low": 2}
        improvements.sort(key=lambda x: priority_order.get(x["priority"], 2))

        return {
            "improvements": improvements,
            "improvement_count": len(improvements),
            "high_priority_count": sum(1 for i in improvements if i["priority"] == "high"),
            "confidence": 0.8,
        }

    def _generate_improvement_suggestion(self, issue: dict) -> str:
        """生成改进建议"""
        issue_type = issue.get("type", "")

        suggestions = {
            "long_paragraph": "拆分为2-3个较短的段落，每段聚焦一个主题",
            "long_sentence": "将长句拆分为多个短句，使用连接词保持连贯",
            "missing_elements": "补充缺失的章节内容",
            "too_short": "扩展内容，添加更多细节和论证",
            "uncertain_statement": "提供更确切的信息或标注信息来源",
            "terminology": "统一使用规范术语",
        }

        return suggestions.get(issue_type, "请根据具体问题进行修改")

    def get_review_history(self, limit: int = 10) -> list[dict]:
        """获取审核历史"""
        return self._review_history[-limit:]

    def get_style_guide(self) -> dict:
        """获取风格指南"""
        return self._style_guide

    def update_style_guide(self, updates: dict) -> None:
        """更新风格指南"""
        for key, value in updates.items():
            if key in self._style_guide:
                if isinstance(self._style_guide[key], dict):
                    self._style_guide[key].update(value)
                else:
                    self._style_guide[key] = value
