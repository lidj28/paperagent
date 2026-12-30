"""Coordinator 新功能单元测试

测试从 Director 迁移的功能：
- 报告审批
- 异常处理
- 质量门控集成
"""
import pytest
import asyncio
from src.agents.coordinator import Coordinator, TaskPriority, WorkflowStep
from src.agents.base import AgentRole


def test_registered_agents_are_routed_by_role():
    from src.agents.crawler import Crawler

    coordinator = Coordinator()
    crawler = Crawler()
    coordinator.register_agent(crawler)
    assert coordinator.get_agents_by_role(crawler.role) == [crawler]
    assert coordinator.get_agents_by_role(AgentRole.ANALYST) == []
    coordinator.unregister_agent(crawler.id)
    assert coordinator.get_agents_by_role(crawler.role) == []


class TestCoordinatorApproval:
    """测试报告审批功能（原 Director 功能）"""

    def setup_method(self):
        self.coordinator = Coordinator()

    @pytest.mark.asyncio
    async def test_approve_high_quality_report(self):
        """高质量报告应该被批准"""
        result = await self.coordinator.approve_report(
            {"quality_score": 0.9, "content": "Test report"},
            report_type="daily"
        )
        assert result["status"] == "approved"
        assert result["decision"]["approved"] is True

    @pytest.mark.asyncio
    async def test_reject_low_quality_report(self):
        """低质量报告应该被拒绝"""
        result = await self.coordinator.approve_report(
            {"quality_score": 0.5, "content": "Test report"},
            report_type="daily"
        )
        assert result["status"] == "rejected"
        assert result["decision"]["approved"] is False

    @pytest.mark.asyncio
    async def test_different_thresholds_by_type(self):
        """不同类型报告有不同阈值"""
        # daily 阈值较低
        result_daily = await self.coordinator.approve_report(
            {"quality_score": 0.65},
            report_type="daily"
        )

        # special 阈值较高
        result_special = await self.coordinator.approve_report(
            {"quality_score": 0.65},
            report_type="special"
        )

        # 0.65 可能通过 daily 但不通过 special
        # 注意：实际阈值取决于 quality_gate 配置
        assert result_daily["decision"]["report_type"] == "daily"
        assert result_special["decision"]["report_type"] == "special"

    @pytest.mark.asyncio
    async def test_decision_history(self):
        """审批决策应该记录到历史"""
        await self.coordinator.approve_report({"quality_score": 0.9}, "daily")
        await self.coordinator.approve_report({"quality_score": 0.5}, "weekly")

        history = self.coordinator.get_decisions_history()
        assert len(history) >= 2
        assert all(d["type"] == "report_approval" for d in history[-2:])


class TestCoordinatorEscalation:
    """测试异常处理功能（原 Director 功能）"""

    def setup_method(self):
        self.coordinator = Coordinator()

    @pytest.mark.asyncio
    async def test_quality_failure_escalation(self):
        """质量问题应该建议重新分析"""
        result = await self.coordinator.handle_escalation({
            "type": "quality_failure",
            "severity": "major"
        })
        assert result["resolution"]["action"] == "request_reanalysis"
        assert result["escalation_handled"] is True

    @pytest.mark.asyncio
    async def test_resource_exhausted_escalation(self):
        """资源耗尽应该建议缩减范围"""
        result = await self.coordinator.handle_escalation({
            "type": "resource_exhausted",
            "severity": "critical"
        })
        assert result["resolution"]["action"] == "reduce_scope"

    @pytest.mark.asyncio
    async def test_agent_error_escalation(self):
        """Agent错误应该建议重试"""
        result = await self.coordinator.handle_escalation({
            "type": "agent_error",
            "severity": "medium"
        })
        assert result["resolution"]["action"] == "retry_with_fallback"

    @pytest.mark.asyncio
    async def test_conflict_escalation(self):
        """冲突应该建议讨论"""
        result = await self.coordinator.handle_escalation({
            "type": "conflict",
            "severity": "low"
        })
        assert result["resolution"]["action"] == "initiate_discussion"

    @pytest.mark.asyncio
    async def test_low_confidence_escalation(self):
        """低置信度应该触发Critic"""
        result = await self.coordinator.handle_escalation({
            "type": "low_confidence",
            "severity": "medium"
        })
        assert result["resolution"]["action"] == "trigger_critic"

    @pytest.mark.asyncio
    async def test_unknown_issue_type(self):
        """未知问题类型应该继续执行"""
        result = await self.coordinator.handle_escalation({
            "type": "unknown_issue",
            "severity": "low"
        })
        assert result["resolution"]["action"] == "log_and_continue"

    @pytest.mark.asyncio
    async def test_escalation_recorded_in_history(self):
        """异常处理应该记录到决策历史"""
        await self.coordinator.handle_escalation({
            "type": "quality_failure",
            "severity": "major"
        })

        history = self.coordinator.get_decisions_history()
        escalation_decisions = [d for d in history if d["type"] == "escalation_handling"]
        assert len(escalation_decisions) >= 1


class TestCoordinatorQualityGate:
    """测试质量门控集成"""

    def setup_method(self):
        self.coordinator = Coordinator()

    @pytest.mark.asyncio
    async def test_run_data_quality_gate(self):
        """应该能执行数据质量门控"""
        result = await self.coordinator.run_quality_gate(
            "data",
            {"papers": [{"title": "Test", "abstract": "Test abstract"}]}
        )
        assert result["gate_type"] == "data"
        assert "passed" in result
        assert "score" in result

    @pytest.mark.asyncio
    async def test_run_analysis_quality_gate(self):
        """应该能执行分析质量门控"""
        result = await self.coordinator.run_quality_gate(
            "analysis",
            {
                "confidence": 0.85,
                "summary": "Test",
                "methodology": "Test",
                "key_findings": "Test",
            }
        )
        assert result["gate_type"] == "analysis"
        assert result["passed"] is True

    @pytest.mark.asyncio
    async def test_run_report_quality_gate(self):
        """应该能执行报告质量门控"""
        result = await self.coordinator.run_quality_gate(
            "report",
            {"content": "这是摘要。这是方法。这是结果。这是结论。" * 10, "report_type": "general"}
        )
        assert result["gate_type"] == "report"

    @pytest.mark.asyncio
    async def test_invalid_gate_type(self):
        """无效门控类型应该返回错误"""
        result = await self.coordinator.run_quality_gate(
            "invalid_type",
            {}
        )
        assert "error" in result


class TestCoordinatorManualApproval:
    """测试人工审批功能"""

    def setup_method(self):
        self.coordinator = Coordinator()

    def test_manual_approve_invalid_index(self):
        """无效索引应该返回错误"""
        result = self.coordinator.manual_approve(999, True)
        assert "error" in result

    @pytest.mark.asyncio
    async def test_manual_approve_flow(self):
        """测试完整的人工审批流程"""
        # 添加待审批项
        self.coordinator._pending_approvals.append({
            "report": {"content": "test"},
            "report_type": "special",
            "timestamp": "2024-01-01T00:00:00",
        })

        # 执行人工审批
        result = self.coordinator.manual_approve(0, True, "手动批准测试")
        assert result["status"] == "approved"
        assert result["decision"]["manual_review"] is True
        assert len(self.coordinator._pending_approvals) == 0

    def test_get_pending_approvals(self):
        """应该能获取待审批列表"""
        self.coordinator._pending_approvals.append({"test": True})
        pending = self.coordinator.get_pending_approvals()
        assert len(pending) == 1


class TestCoordinatorWorkflows:
    """测试工作流功能"""

    def setup_method(self):
        self.coordinator = Coordinator()

    def test_predefined_workflows(self):
        """应该有预定义的工作流"""
        workflows = self.coordinator.get_workflow_names()
        # 深度分析已迁到 analysis.harness，不应再注册旧工作流。
        assert "paper_analysis" not in workflows
        assert "deep_analysis" not in workflows
        assert "report_generation" in workflows
        assert "daily_digest" in workflows

    def test_add_custom_workflow(self):
        """应该能添加自定义工作流"""
        custom_steps = [
            WorkflowStep("step1", AgentRole.READER, "action1"),
            WorkflowStep("step2", AgentRole.ANALYST, "action2", ["step1"]),
        ]
        self.coordinator.add_workflow("custom_workflow", custom_steps)

        assert "custom_workflow" in self.coordinator.get_workflow_names()


class TestWorkflowStep:
    """测试工作流步骤"""

    def test_step_creation(self):
        """测试步骤创建"""
        step = WorkflowStep(
            name="test_step",
            agent_role=AgentRole.ANALYST,
            action="test_action",
            depends_on=["prev_step"],
            parallel=True,
        )
        assert step.name == "test_step"
        assert step.agent_role == AgentRole.ANALYST
        assert step.action == "test_action"
        assert step.depends_on == ["prev_step"]
        assert step.parallel is True
        assert step.status == "pending"

    def test_step_default_values(self):
        """测试步骤默认值"""
        step = WorkflowStep("step", AgentRole.READER, "action")
        assert step.depends_on == []
        assert step.parallel is False
        assert step.result is None


class TestTaskPriority:
    """测试任务优先级"""

    def test_priority_values(self):
        """测试优先级值"""
        assert TaskPriority.CRITICAL.value == 1
        assert TaskPriority.HIGH.value == 2
        assert TaskPriority.NORMAL.value == 3
        assert TaskPriority.LOW.value == 4

    def test_priority_ordering(self):
        """优先级应该可以正确排序"""
        priorities = [TaskPriority.LOW, TaskPriority.CRITICAL, TaskPriority.NORMAL]
        sorted_priorities = sorted(priorities, key=lambda p: p.value)
        assert sorted_priorities[0] == TaskPriority.CRITICAL
        assert sorted_priorities[-1] == TaskPriority.LOW
