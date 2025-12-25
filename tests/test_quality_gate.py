"""QualityGateService 单元测试"""
import pytest
from src.services.quality_gate import (
    QualityGateService,
    QualityConfig,
    GateType,
    GateResult,
    GateCheckResult,
    QualityIssue,
    get_quality_gate_service,
)


class TestQualityConfig:
    """测试质量配置"""

    def test_default_config(self):
        """测试默认配置值"""
        config = QualityConfig()
        assert config.data_quality_threshold == 0.6
        assert config.analysis_quality_threshold == 0.7
        assert config.report_quality_threshold == 0.7
        assert config.publish_quality_threshold == 0.8
        assert config.auto_trigger_critic is True

    def test_custom_config(self):
        """测试自定义配置"""
        config = QualityConfig(
            data_quality_threshold=0.8,
            auto_trigger_critic=False,
        )
        assert config.data_quality_threshold == 0.8
        assert config.auto_trigger_critic is False


class TestDataQualityGate:
    """测试G1数据质量门控"""

    def setup_method(self):
        self.service = QualityGateService()

    def test_complete_papers_pass(self):
        """完整论文数据应该通过"""
        result = self.service.check(
            GateType.DATA,
            {"papers": [
                {"title": "Test Paper 1", "abstract": "Abstract 1"},
                {"title": "Test Paper 2", "abstract": "Abstract 2"},
            ]}
        )
        assert result.result == GateResult.PASS
        assert result.score == 1.0
        assert len(result.issues) == 0

    def test_missing_title_fails(self):
        """缺少标题应该降低分数"""
        result = self.service.check(
            GateType.DATA,
            {"papers": [
                {"title": "", "abstract": "Abstract 1"},
                {"title": "Test Paper 2", "abstract": "Abstract 2"},
            ]}
        )
        assert result.score < 1.0
        assert any(i.issue_type == "missing_title" for i in result.issues)

    def test_missing_abstract(self):
        """缺少摘要应该产生问题"""
        result = self.service.check(
            GateType.DATA,
            {"papers": [
                {"title": "Test Paper", "abstract": ""},
            ]}
        )
        assert any(i.issue_type == "missing_abstract" for i in result.issues)

    def test_duplicate_detection(self):
        """应该检测重复论文"""
        result = self.service.check(
            GateType.DATA,
            {"papers": [
                {"title": "Same Title", "abstract": "Abstract 1"},
                {"title": "Same Title", "abstract": "Abstract 2"},
            ]}
        )
        assert any(i.issue_type == "duplicates" for i in result.issues)
        assert result.details["duplicates"] == 1

    def test_empty_papers_pass(self):
        """空论文列表应该通过（无数据检查）"""
        result = self.service.check(GateType.DATA, {"papers": []})
        assert result.result == GateResult.PASS


class TestAnalysisQualityGate:
    """测试G2分析质量门控"""

    def setup_method(self):
        self.service = QualityGateService()

    def test_high_confidence_pass(self):
        """高置信度应该通过"""
        result = self.service.check(
            GateType.ANALYSIS,
            {
                "confidence": 0.85,
                "summary": "Test summary",
                "methodology": "Test method",
                "key_findings": "Test findings",
                "analysis": "This is a detailed analysis with sufficient content.",
            }
        )
        assert result.result == GateResult.PASS
        assert result.score >= 0.7

    def test_low_confidence_needs_review(self):
        """低置信度应该需要评审"""
        result = self.service.check(
            GateType.ANALYSIS,
            {
                "confidence": 0.5,
                "summary": "Test",
                "methodology": "Test",
                "key_findings": "Test",
            }
        )
        assert result.result == GateResult.REVIEW
        assert result.details["needs_critic"] is True

    def test_missing_fields(self):
        """缺少必要字段应该产生问题"""
        result = self.service.check(
            GateType.ANALYSIS,
            {
                "confidence": 0.8,
                "summary": "Test",
                # missing methodology and key_findings
            }
        )
        missing_field_issues = [i for i in result.issues if i.issue_type == "missing_field"]
        assert len(missing_field_issues) >= 2

    def test_shallow_analysis(self):
        """分析内容过短应该产生问题"""
        result = self.service.check(
            GateType.ANALYSIS,
            {
                "confidence": 0.8,
                "summary": "Test",
                "methodology": "Test",
                "key_findings": "Test",
                "analysis": "Short",  # 过短
            }
        )
        assert any(i.issue_type == "shallow_analysis" for i in result.issues)


class TestReportQualityGate:
    """测试G3报告质量门控"""

    def setup_method(self):
        self.service = QualityGateService()

    def test_complete_report_pass(self):
        """完整报告应该通过"""
        content = """
        # 研究报告

        ## 摘要
        这是一篇关于测试的报告。

        ## 方法
        我们使用了系统性的测试方法。

        ## 结果
        测试结果表明系统正常工作。

        ## 结论
        本研究证明了测试的有效性。
        """
        result = self.service.check(
            GateType.REPORT,
            {"content": content, "report_type": "report"}
        )
        assert result.result == GateResult.PASS

    def test_short_content_fails(self):
        """过短内容应该失败"""
        result = self.service.check(
            GateType.REPORT,
            {"content": "太短了", "report_type": "report"}
        )
        assert any(i.issue_type == "too_short" for i in result.issues)

    def test_missing_elements(self):
        """缺少必要元素应该产生问题"""
        result = self.service.check(
            GateType.REPORT,
            {"content": "这是一个不完整的报告，没有包含必要的章节。" * 10, "report_type": "report"}
        )
        assert any(i.issue_type == "missing_elements" for i in result.issues)

    def test_long_paragraphs(self):
        """过长段落应该产生建议"""
        long_paragraph = "这是一个非常长的段落。" * 100
        result = self.service.check(
            GateType.REPORT,
            {"content": long_paragraph, "report_type": "general"}
        )
        assert any(i.issue_type == "long_paragraph" for i in result.issues)

    def test_uncertain_statements(self):
        """不确定性表述应该产生问题"""
        result = self.service.check(
            GateType.REPORT,
            {"content": "这个结果可能是正确的，也许需要进一步验证。大概是因为样本量太小。" * 10, "report_type": "general"}
        )
        assert any(i.issue_type == "uncertain_statement" for i in result.issues)


class TestPublishQualityGate:
    """测试G4发布审批门控"""

    def setup_method(self):
        self.service = QualityGateService()

    def test_high_quality_pass(self):
        """高质量分数应该通过"""
        result = self.service.check(
            GateType.PUBLISH,
            {"quality_score": 0.9, "report_type": "daily", "is_important": False}
        )
        assert result.result == GateResult.PASS

    def test_low_quality_fails(self):
        """低质量分数应该失败"""
        result = self.service.check(
            GateType.PUBLISH,
            {"quality_score": 0.5, "report_type": "daily", "is_important": False}
        )
        assert result.result == GateResult.FAIL
        assert any(i.issue_type == "below_threshold" for i in result.issues)

    def test_important_report_needs_review(self):
        """重要报告即使通过也需要人工审核"""
        result = self.service.check(
            GateType.PUBLISH,
            {"quality_score": 0.9, "report_type": "special", "is_important": True}
        )
        assert result.result == GateResult.REVIEW
        assert result.details["needs_review"] is True

    def test_higher_threshold_for_important(self):
        """重要报告应该有更高的阈值"""
        result = self.service.check(
            GateType.PUBLISH,
            {"quality_score": 0.85, "report_type": "daily", "is_important": True}
        )
        # 0.85 低于重要报告的阈值 (0.8 + 0.1 = 0.9)
        assert result.result == GateResult.FAIL


class TestServiceSingleton:
    """测试服务单例"""

    def test_get_service(self):
        """测试获取全局服务"""
        service1 = get_quality_gate_service()
        service2 = get_quality_gate_service()
        assert service1 is service2

    def test_statistics(self):
        """测试统计功能"""
        service = QualityGateService()
        service.check(GateType.DATA, {"papers": [{"title": "T", "abstract": "A"}]})
        service.check(GateType.ANALYSIS, {"confidence": 0.8})

        stats = service.get_statistics()
        assert stats["total_checks"] == 2
        assert stats["by_gate_type"]["data"] == 1
        assert stats["by_gate_type"]["analysis"] == 1

    def test_check_history(self):
        """测试检查历史"""
        service = QualityGateService()
        service.check(GateType.DATA, {"papers": []})
        service.check(GateType.DATA, {"papers": []})

        history = service.get_check_history(limit=1)
        assert len(history) == 1


class TestQualityDimensions:
    """测试质量维度权重"""

    def test_dimension_weights_sum_to_one(self):
        """维度权重应该合计为1"""
        total_weight = sum(
            d["weight"] for d in QualityGateService.QUALITY_DIMENSIONS.values()
        )
        assert abs(total_weight - 1.0) < 0.01

    def test_terminology_exists(self):
        """应该有术语规范"""
        assert "LLM" in QualityGateService.TERMINOLOGY
        assert "transformer" in QualityGateService.TERMINOLOGY
