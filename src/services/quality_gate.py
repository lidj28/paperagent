"""Quality Gate Service - 统一质量门控服务

整合 Editor Agent 和 QualityControlMixin 的功能，提供统一的质量控制接口。

质量门控点：
- G1 数据质量：Crawler 输出后
- G2 分析质量：Analyst 输出后
- G3 报告质量：Reporter 输出后
- G4 发布审批：Publisher 执行前
"""
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from dataclasses import dataclass, field
from pydantic import BaseModel


class GateType(str, Enum):
    """质量门控类型"""
    DATA = "data"           # G1 数据质量
    ANALYSIS = "analysis"   # G2 分析质量
    REPORT = "report"       # G3 报告质量
    PUBLISH = "publish"     # G4 发布审批


class GateResult(str, Enum):
    """门控结果"""
    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    REVIEW = "review"       # 需要人工审核


@dataclass
class QualityIssue:
    """质量问题"""
    dimension: str
    issue_type: str
    description: str
    severity: str = "minor"  # critical, major, minor
    suggestion: str = ""


@dataclass
class GateCheckResult:
    """门控检查结果"""
    gate_type: GateType
    result: GateResult
    score: float
    issues: list[QualityIssue] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    checked_at: str = field(default_factory=lambda: datetime.now().isoformat())
    details: dict = field(default_factory=dict)


class QualityConfig(BaseModel):
    """质量配置"""
    # 各门控的阈值
    data_quality_threshold: float = 0.6
    analysis_quality_threshold: float = 0.7
    report_quality_threshold: float = 0.7
    publish_quality_threshold: float = 0.8

    # 是否启用各门控
    enable_data_gate: bool = True
    enable_analysis_gate: bool = True
    enable_report_gate: bool = True
    enable_publish_gate: bool = True

    # 低置信度时是否自动触发 Critic
    auto_trigger_critic: bool = True
    critic_trigger_threshold: float = 0.7


class QualityGateService:
    """
    质量门控服务

    统一管理所有质量检查，提供以下功能：
    1. 数据质量检查（完整性、去重）
    2. 分析质量检查（置信度、关键字段）
    3. 报告质量检查（格式、内容完整性）
    4. 发布审批（重要报告审核）
    """

    # 质量检查维度（从 Editor 移植）
    QUALITY_DIMENSIONS = {
        "accuracy": {"name": "准确性", "weight": 0.30},
        "coherence": {"name": "连贯性", "weight": 0.25},
        "clarity": {"name": "清晰度", "weight": 0.20},
        "completeness": {"name": "完整性", "weight": 0.15},
        "style": {"name": "风格一致性", "weight": 0.10},
    }

    # 术语规范（从 Editor 移植）
    TERMINOLOGY = {
        "LLM": "大语言模型",
        "transformer": "Transformer",
        "fine-tuning": "微调",
        "pre-training": "预训练",
        "SOTA": "最先进",
        "benchmark": "基准测试",
    }

    def __init__(self, config: Optional[QualityConfig] = None):
        self.config = config or QualityConfig()
        self._check_history: list[GateCheckResult] = []

    # ==================== 门控检查入口 ====================

    def check(
        self,
        gate_type: GateType,
        data: dict[str, Any],
        context: Optional[dict] = None,
    ) -> GateCheckResult:
        """
        统一门控检查入口

        Args:
            gate_type: 门控类型
            data: 待检查数据
            context: 上下文信息

        Returns:
            GateCheckResult: 检查结果
        """
        context = context or {}

        handlers = {
            GateType.DATA: self._check_data_quality,
            GateType.ANALYSIS: self._check_analysis_quality,
            GateType.REPORT: self._check_report_quality,
            GateType.PUBLISH: self._check_publish_quality,
        }

        handler = handlers.get(gate_type)
        if not handler:
            return GateCheckResult(
                gate_type=gate_type,
                result=GateResult.FAIL,
                score=0.0,
                issues=[QualityIssue(
                    dimension="system",
                    issue_type="unknown_gate",
                    description=f"未知的门控类型: {gate_type}",
                    severity="critical",
                )],
            )

        result = handler(data, context)
        self._check_history.append(result)
        return result

    # ==================== G1 数据质量门控 ====================

    def _check_data_quality(
        self,
        data: dict[str, Any],
        context: dict,
    ) -> GateCheckResult:
        """
        G1: 数据质量检查

        检查项：
        - 数据完整性
        - 去重
        - 格式规范
        """
        issues = []
        score = 10.0

        papers = data.get("papers", [])

        # 检查数据完整性
        for i, paper in enumerate(papers):
            if not paper.get("title"):
                issues.append(QualityIssue(
                    dimension="completeness",
                    issue_type="missing_title",
                    description=f"论文 #{i+1} 缺少标题",
                    severity="critical",
                ))
                score -= 2.0

            if not paper.get("abstract"):
                issues.append(QualityIssue(
                    dimension="completeness",
                    issue_type="missing_abstract",
                    description=f"论文 #{i+1} 缺少摘要",
                    severity="major",
                ))
                score -= 1.0

        # 检查重复
        titles = [p.get("title", "") for p in papers if p.get("title")]
        duplicates = len(titles) - len(set(titles))
        if duplicates > 0:
            issues.append(QualityIssue(
                dimension="accuracy",
                issue_type="duplicates",
                description=f"发现 {duplicates} 篇重复论文",
                severity="minor",
            ))
            score -= duplicates * 0.5

        score = max(0, min(10, score))
        threshold = self.config.data_quality_threshold * 10

        return GateCheckResult(
            gate_type=GateType.DATA,
            result=GateResult.PASS if score >= threshold else GateResult.FAIL,
            score=score / 10,
            issues=issues,
            suggestions=["过滤不完整数据", "去重处理"] if issues else [],
            details={
                "total_papers": len(papers),
                "duplicates": duplicates,
                "threshold": threshold / 10,
            },
        )

    # ==================== G2 分析质量门控 ====================

    def _check_analysis_quality(
        self,
        data: dict[str, Any],
        context: dict,
    ) -> GateCheckResult:
        """
        G2: 分析质量检查

        检查项：
        - 置信度 >= 阈值
        - 关键字段非空
        - 分析深度
        """
        issues = []
        suggestions = []

        confidence = data.get("confidence", 0.0)
        threshold = self.config.analysis_quality_threshold

        # 检查置信度
        if confidence < threshold:
            issues.append(QualityIssue(
                dimension="accuracy",
                issue_type="low_confidence",
                description=f"置信度 {confidence:.2f} 低于阈值 {threshold}",
                severity="major",
            ))

            if self.config.auto_trigger_critic:
                suggestions.append("建议触发 Critic 进行评审")

        # 检查关键字段
        required_fields = ["summary", "methodology", "key_findings"]
        for field_name in required_fields:
            if not data.get(field_name):
                issues.append(QualityIssue(
                    dimension="completeness",
                    issue_type="missing_field",
                    description=f"缺少关键字段: {field_name}",
                    severity="major",
                ))

        # 检查分析深度
        analysis_text = str(data.get("analysis", ""))
        if len(analysis_text) < 200:
            issues.append(QualityIssue(
                dimension="completeness",
                issue_type="shallow_analysis",
                description="分析内容过短，可能不够深入",
                severity="minor",
            ))
            suggestions.append("建议增加分析深度")

        # 计算分数
        score = confidence
        score -= len([i for i in issues if i.severity == "critical"]) * 0.2
        score -= len([i for i in issues if i.severity == "major"]) * 0.1
        score -= len([i for i in issues if i.severity == "minor"]) * 0.05
        score = max(0, min(1, score))

        # 决定结果
        if confidence < self.config.critic_trigger_threshold:
            result = GateResult.REVIEW
        elif score >= threshold:
            result = GateResult.PASS
        else:
            result = GateResult.FAIL

        return GateCheckResult(
            gate_type=GateType.ANALYSIS,
            result=result,
            score=score,
            issues=issues,
            suggestions=suggestions,
            details={
                "confidence": confidence,
                "threshold": threshold,
                "needs_critic": confidence < self.config.critic_trigger_threshold,
            },
        )

    # ==================== G3 报告质量门控 ====================

    def _check_report_quality(
        self,
        data: dict[str, Any],
        context: dict,
    ) -> GateCheckResult:
        """
        G3: 报告质量检查

        检查项：
        - 格式正确
        - 内容完整
        - 表达清晰
        """
        content = data.get("content", "")
        report_type = data.get("report_type", "general")

        issues = []
        suggestions = []
        dimension_scores = {}

        # 各维度检查
        for dim_key, dim_info in self.QUALITY_DIMENSIONS.items():
            dim_score, dim_issues, dim_suggestions = self._check_dimension(
                dim_key, content, report_type
            )
            dimension_scores[dim_key] = dim_score
            issues.extend(dim_issues)
            suggestions.extend(dim_suggestions)

        # 计算加权总分
        total_score = sum(
            dimension_scores[k] * v["weight"]
            for k, v in self.QUALITY_DIMENSIONS.items()
        )

        threshold = self.config.report_quality_threshold
        passed = total_score >= threshold and not any(
            i.severity == "critical" for i in issues
        )

        return GateCheckResult(
            gate_type=GateType.REPORT,
            result=GateResult.PASS if passed else GateResult.FAIL,
            score=total_score,
            issues=issues,
            suggestions=suggestions,
            details={
                "dimension_scores": dimension_scores,
                "report_type": report_type,
                "threshold": threshold,
            },
        )

    def _check_dimension(
        self,
        dimension: str,
        content: str,
        content_type: str,
    ) -> tuple[float, list[QualityIssue], list[str]]:
        """检查单个维度"""
        score = 0.8
        issues = []
        suggestions = []

        if dimension == "accuracy":
            # 检查不确定性表述
            uncertain_markers = ["可能", "大概", "也许", "似乎"]
            for marker in uncertain_markers:
                if marker in content:
                    issues.append(QualityIssue(
                        dimension="accuracy",
                        issue_type="uncertain_statement",
                        description=f"发现不确定性表述：'{marker}'",
                        severity="minor",
                    ))
                    score -= 0.05

        elif dimension == "coherence":
            # 检查段落长度
            paragraphs = content.split("\n\n")
            long_paragraphs = [p for p in paragraphs if len(p) > 500]
            if long_paragraphs:
                issues.append(QualityIssue(
                    dimension="coherence",
                    issue_type="long_paragraph",
                    description=f"发现 {len(long_paragraphs)} 个过长段落",
                    severity="minor",
                ))
                suggestions.append("建议拆分过长段落")
                score -= 0.1

        elif dimension == "clarity":
            # 检查句子长度
            sentences = content.replace("\n", " ").split("。")
            long_sentences = [s for s in sentences if len(s) > 100]
            if long_sentences:
                issues.append(QualityIssue(
                    dimension="clarity",
                    issue_type="long_sentence",
                    description=f"发现 {len(long_sentences)} 个过长句子",
                    severity="minor",
                ))
                score -= 0.05

        elif dimension == "completeness":
            # 检查必要元素
            required_elements = {
                "report": ["摘要", "方法", "结果", "结论"],
                "daily": ["今日", "推荐"],
                "summary": ["问题", "方法", "结果"],
            }
            elements = required_elements.get(content_type, [])
            missing = [e for e in elements if e not in content]
            if missing:
                issues.append(QualityIssue(
                    dimension="completeness",
                    issue_type="missing_elements",
                    description=f"缺少必要元素：{', '.join(missing)}",
                    severity="major" if len(missing) > 2 else "minor",
                ))
                score -= len(missing) * 0.1

            if len(content) < 200:
                issues.append(QualityIssue(
                    dimension="completeness",
                    issue_type="too_short",
                    description="内容过短",
                    severity="major",
                ))
                score -= 0.2

        elif dimension == "style":
            # 检查术语一致性
            for en_term, cn_term in self.TERMINOLOGY.items():
                if en_term.lower() in content.lower() and cn_term not in content:
                    suggestions.append(f"建议统一术语：'{en_term}' → '{cn_term}'")

        return max(0, min(1, score)), issues, suggestions

    # ==================== G4 发布审批门控 ====================

    def _check_publish_quality(
        self,
        data: dict[str, Any],
        context: dict,
    ) -> GateCheckResult:
        """
        G4: 发布审批检查

        检查项：
        - 报告质量分数
        - 是否需要人工审核
        """
        quality_score = data.get("quality_score", 0.0)
        report_type = data.get("report_type", "daily")
        is_important = data.get("is_important", False)

        issues = []
        threshold = self.config.publish_quality_threshold

        # 重要报告的阈值更高
        if is_important:
            threshold = min(threshold + 0.1, 0.95)

        # 检查质量分数
        if quality_score < threshold:
            issues.append(QualityIssue(
                dimension="overall",
                issue_type="below_threshold",
                description=f"质量分数 {quality_score:.2f} 低于发布阈值 {threshold}",
                severity="major",
            ))

        # 决定是否需要人工审核
        needs_review = is_important or report_type in ["special", "research"]

        if needs_review and quality_score >= threshold:
            result = GateResult.REVIEW
        elif quality_score >= threshold:
            result = GateResult.PASS
        else:
            result = GateResult.FAIL

        return GateCheckResult(
            gate_type=GateType.PUBLISH,
            result=result,
            score=quality_score,
            issues=issues,
            suggestions=["建议修改后重新生成"] if issues else [],
            details={
                "quality_score": quality_score,
                "threshold": threshold,
                "report_type": report_type,
                "is_important": is_important,
                "needs_review": needs_review,
            },
        )

    # ==================== 工具方法 ====================

    def get_check_history(self, limit: int = 10) -> list[GateCheckResult]:
        """获取检查历史"""
        return self._check_history[-limit:]

    def get_statistics(self) -> dict[str, Any]:
        """获取统计信息"""
        if not self._check_history:
            return {"total_checks": 0}

        pass_count = sum(1 for r in self._check_history if r.result == GateResult.PASS)
        fail_count = sum(1 for r in self._check_history if r.result == GateResult.FAIL)

        return {
            "total_checks": len(self._check_history),
            "pass_count": pass_count,
            "fail_count": fail_count,
            "pass_rate": pass_count / len(self._check_history),
            "by_gate_type": {
                gt.value: sum(1 for r in self._check_history if r.gate_type == gt)
                for gt in GateType
            },
        }


# 全局服务实例
_quality_gate_service: Optional[QualityGateService] = None


def get_quality_gate_service(config: Optional[QualityConfig] = None) -> QualityGateService:
    """获取全局质量门控服务"""
    global _quality_gate_service
    if _quality_gate_service is None:
        _quality_gate_service = QualityGateService(config)
    return _quality_gate_service
