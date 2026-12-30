"""集成测试套件

测试内容：
1. 深读调度（Coordinator → src.services.analysis 的自主 harness）
2. Agent错误处理机制
3. Agent记忆学习增强（quality metrics）
4. 端到端流程

质量指标命名规范（v2.0）：
- 各 agent 在 execute_task 里回填自己的 *_quality 分数，
  供 base.Agent 的记忆学习使用（与深读 harness 无关）
"""
import pytest
import asyncio
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from datetime import datetime

from src.agents.base import Agent, AgentConfig, AgentRole, AgentState
from src.agents.coordinator import Coordinator
from src.agents.coordinator_types import TaskComplexity
from src.models.message import Task, TaskStatus
from src.models.paper import Paper, PaperSource


# =============================================================================
# 测试用Agent实现
# =============================================================================

class TestAgent(Agent):
    """测试用Agent实现

    模拟Analyst角色，返回analysis_quality作为质量指标。
    """

    def __init__(self, should_fail: bool = False, delay: float = 0.0, **kwargs):
        super().__init__(**kwargs)
        self.should_fail = should_fail
        self.delay = delay
        self.process_count = 0

    @property
    def system_prompt(self) -> str:
        return "Test agent for integration testing"

    async def process_task(self, task: Task) -> dict:
        self.process_count += 1

        if self.delay > 0:
            await asyncio.sleep(self.delay)

        if self.should_fail:
            raise Exception("Intentional test failure")

        return {
            "result": "success",
            "confidence": 0.85,
            "analysis_quality": 0.9,  # 模拟Analyst的质量指标
            "task_name": task.name,
        }


# =============================================================================
# 深读调度集成测试
# =============================================================================

class TestDeepReadIntegration:
    """测试 Coordinator 把深读转交给 src.services.analysis 的自主 harness

    旧的五阶段管线（Reader→Analyst→Critic→Evaluator）连同
    _get_pipeline / configure_pipeline / determine_complexity 一起删了，
    这里测的是它的替代物：任务落点、复杂度换算、批量串行。
    """

    def setup_method(self):
        self.coordinator = Coordinator()

    def test_pipeline_workflows_removed(self):
        """按阶段编排的两条旧工作流应已移除"""
        assert "paper_analysis" not in self.coordinator._workflows
        assert "deep_analysis" not in self.coordinator._workflows
        assert "daily_digest" in self.coordinator._workflows

    def test_complexity_maps_to_round_budget(self):
        """四档复杂度现在只剩「轮次预算起点」这一个含义"""
        from src.services.agent_profile import budget_for_complexity

        assert budget_for_complexity(TaskComplexity.QUICK.value) == 12
        assert budget_for_complexity(TaskComplexity.RESEARCH.value) == 100
        # 不认识的档位走调用方给的兜底，不要静默返回 None
        assert budget_for_complexity("nonsense", 30) == 30

    @pytest.mark.asyncio
    async def test_process_task_deep_read(self):
        """三个任务名都应落到 analyze_paper_deep"""
        for task_type in ("analyze_paper", "deep_analyze_paper", "deep_read"):
            task = Task(
                name=task_type,
                description="Deep read",
                assigned_to="coordinator",
                assigned_by="test",
                input_data={
                    "type": task_type,
                    "paper_id": "test:001",
                    "budget": 5,
                },
            )
            with patch.object(self.coordinator, "analyze_paper_deep") as mock:
                mock.return_value = {"run_id": "r1", "findings": [], "report": ""}
                result = await self.coordinator.process_task(task)
                assert result["status"] == "success"
                assert result["paper_id"] == "test:001"
                mock.assert_awaited_once_with("test:001", profile_id=None, budget=5)

    @pytest.mark.asyncio
    async def test_process_task_deep_read_missing_paper_id(self):
        """没有 paper_id 时应报错，而不是拿空 id 去跑一轮"""
        task = Task(
            name="deep_read",
            description="Deep read",
            assigned_to="coordinator",
            assigned_by="test",
            input_data={"type": "deep_read"},
        )
        result = await self.coordinator.process_task(task)
        assert result["status"] == "error"

    @pytest.mark.asyncio
    async def test_process_task_deep_read_batch(self):
        """批量深读逐篇串行，汇总成功/失败数"""
        task = Task(
            name="deep_read_batch",
            description="Batch deep read",
            assigned_to="coordinator",
            assigned_by="test",
            input_data={
                "type": "deep_read_batch",
                "papers": [{"id": "p1"}, {"id": "p2"}],
            },
        )
        with patch.object(self.coordinator, "analyze_paper_deep") as mock:
            mock.side_effect = [
                {"findings": [{"id": "f1"}]},
                {"error": "no text layer"},
            ]
            result = await self.coordinator.process_task(task)
            assert result["total"] == 2
            assert result["successful"] == 1
            assert result["failed"] == 1


# =============================================================================
# Agent错误处理测试
# =============================================================================

class TestAgentErrorHandling:
    """测试Agent错误处理机制"""

    def test_error_handler_initialization(self):
        """错误处理器应该正确初始化"""
        config = AgentConfig(enable_error_handling=True)
        agent = TestAgent(config=config, role=AgentRole.ANALYST)
        assert agent._error_handler is not None

    def test_error_handler_disabled(self):
        """应该能禁用错误处理器"""
        config = AgentConfig(enable_error_handling=False)
        agent = TestAgent(config=config, role=AgentRole.ANALYST)
        assert agent._error_handler is None

    def test_error_stats_initialization(self):
        """错误统计应该正确初始化"""
        agent = TestAgent(role=AgentRole.ANALYST)
        stats = agent.get_error_stats()
        assert stats["total_errors"] == 0
        assert stats["recovered_errors"] == 0
        assert stats["fatal_errors"] == 0

    @pytest.mark.asyncio
    async def test_successful_task_execution(self):
        """成功任务应该正确执行"""
        agent = TestAgent(role=AgentRole.ANALYST)
        task = Task(
            name="test_task",
            description="Test",
            assigned_to=agent.id,
            assigned_by="test",
            input_data={},
        )

        result = await agent.execute_task(task)
        assert result["result"] == "success"
        assert task.status == TaskStatus.COMPLETED
        assert agent.state == AgentState.IDLE

    @pytest.mark.asyncio
    async def test_failed_task_execution(self):
        """失败任务应该正确处理"""
        agent = TestAgent(should_fail=True, role=AgentRole.ANALYST)
        task = Task(
            name="test_task",
            description="Test",
            assigned_to=agent.id,
            assigned_by="test",
            input_data={},
        )

        with pytest.raises(Exception, match="Intentional test failure"):
            await agent.execute_task(task)

        assert task.status == TaskStatus.FAILED
        assert agent.state == AgentState.ERROR
        assert agent._error_stats["fatal_errors"] == 1

    @pytest.mark.asyncio
    async def test_error_categorization(self):
        """应该正确分类错误"""
        agent = TestAgent(role=AgentRole.ANALYST)

        from src.services.error_handling import ErrorCategory

        # 测试各种错误分类
        assert agent._categorize_error(Exception("timeout error")) == ErrorCategory.TIMEOUT_ERROR
        assert agent._categorize_error(Exception("json parse error")) == ErrorCategory.PARSE_ERROR
        assert agent._categorize_error(Exception("validation failed")) == ErrorCategory.VALIDATION_ERROR
        assert agent._categorize_error(Exception("api request failed")) == ErrorCategory.API_ERROR
        assert agent._categorize_error(Exception("llm model error")) == ErrorCategory.LLM_ERROR
        assert agent._categorize_error(Exception("unknown error")) == ErrorCategory.AGENT_ERROR

    @pytest.mark.asyncio
    async def test_retry_mechanism(self):
        """应该正确重试"""
        # 创建一个在第二次调用时成功的agent
        call_count = 0

        class RetryAgent(TestAgent):
            async def process_task(self, task: Task) -> dict:
                nonlocal call_count
                call_count += 1
                if call_count < 2:
                    raise Exception("Timeout error")  # Use timeout to trigger retry
                return {"result": "success", "confidence": 0.9}

        config = AgentConfig(max_retries=3, enable_error_handling=True)
        agent = RetryAgent(config=config, role=AgentRole.ANALYST)

        task = Task(
            name="retry_test",
            description="Test",
            assigned_to=agent.id,
            assigned_by="test",
            input_data={},
        )

        result = await agent.execute_task(task)
        assert result["result"] == "success"
        assert call_count == 2  # 第一次失败，第二次成功
        # recovered_errors 统计在错误成功恢复后增加
        assert agent._error_stats["recovered_errors"] == 1

    def test_get_status_includes_error_stats(self):
        """状态应该包含错误统计"""
        agent = TestAgent(role=AgentRole.ANALYST)
        agent._error_stats["total_errors"] = 5
        agent._error_stats["recovered_errors"] = 3

        status = agent.get_status()
        assert "error_stats" in status
        assert status["error_stats"]["total_errors"] == 5
        assert status["error_stats"]["recovered_errors"] == 3


# =============================================================================
# Agent记忆学习测试
# =============================================================================

class TestAgentMemoryLearning:
    """测试Agent记忆学习增强"""

    def test_memory_system_v2_initialization(self):
        """应该初始化v2记忆系统"""
        config = AgentConfig(memory_version="v2")
        agent = TestAgent(config=config, role=AgentRole.ANALYST, enable_memory=True)
        # 注意：v2记忆系统可能因为依赖未安装而不可用
        # 所以只检查初始化不会出错

    @pytest.mark.asyncio
    async def test_quality_metric_extraction(self):
        """应该正确提取quality metric（各Agent类型不同）"""
        agent = TestAgent(role=AgentRole.ANALYST, enable_memory=False)
        task = Task(
            name="test_task",
            description="Test",
            assigned_to=agent.id,
            assigned_by="test",
            input_data={},
        )

        result = await agent.execute_task(task)
        # TestAgent模拟Analyst，返回 analysis_quality: 0.9
        assert result.get("analysis_quality") == 0.9

    @pytest.mark.asyncio
    async def test_fallback_to_confidence(self):
        """没有quality metric时应该使用confidence"""
        class NoQualityScoreAgent(TestAgent):
            async def process_task(self, task: Task) -> dict:
                return {"result": "success", "confidence": 0.75}

        agent = NoQualityScoreAgent(role=AgentRole.ANALYST, enable_memory=False)
        task = Task(
            name="test_task",
            description="Test",
            assigned_to=agent.id,
            assigned_by="test",
            input_data={},
        )

        result = await agent.execute_task(task)
        # 应该回退到confidence
        assert result.get("confidence") == 0.75

    def test_user_feedback_learning(self):
        """应该能从用户反馈中学习"""
        agent = TestAgent(role=AgentRole.ANALYST, enable_memory=False)

        # 调用学习方法不应该出错
        agent.learn_from_user_feedback(
            task_type="analysis",
            quality_score=0.9,
            feedback_type="positive",
            feedback_details={"what_worked": "Good analysis depth"},
        )

        agent.learn_from_user_feedback(
            task_type="analysis",
            quality_score=0.3,
            feedback_type="negative",
            feedback_details={
                "what_failed": "Missing key insights",
                "suggestion": "Include more comparisons",
            },
        )

    def test_memory_context_generation(self):
        """应该能生成记忆上下文"""
        agent = TestAgent(role=AgentRole.ANALYST, enable_memory=False)
        context = agent.get_memory_context({"type": "analysis"})
        # 没有记忆系统时应该返回空字符串
        assert context == ""

    def test_rag_context_generation(self):
        """应该能生成RAG上下文"""
        agent = TestAgent(role=AgentRole.ANALYST, enable_memory=False)
        # RAG服务不可用时应该返回空字符串
        context = agent.get_rag_context("test query")
        assert context == ""

    def test_best_practices_retrieval(self):
        """应该能获取最佳实践"""
        agent = TestAgent(role=AgentRole.ANALYST, enable_memory=False)
        practices = agent.get_best_practices("analysis")
        # 没有记忆系统时应该返回空列表
        assert practices == []

    def test_expertise_level_retrieval(self):
        """应该能获取专业度"""
        agent = TestAgent(role=AgentRole.ANALYST, enable_memory=False)
        level = agent.get_expertise_level("analysis")
        # 默认返回0.5
        assert level == 0.5


# =============================================================================
# 端到端流程测试
# =============================================================================

class TestEndToEndFlows:
    """端到端流程测试"""

    def setup_method(self):
        self.coordinator = Coordinator()

    @staticmethod
    def _fake_run(events, status):
        """伪造一个 AnalysisRun：只需要 follow() / status() / decline_budget()"""
        run = MagicMock()
        run.run_id = "run-1"

        async def _follow(from_index=0):
            for i, e in enumerate(events[from_index:], start=from_index):
                yield i, e

        run.follow = _follow
        run.status = lambda: status
        return run

    @pytest.mark.asyncio
    async def test_deep_read_streams_events_and_returns_status(self):
        """深读应把 harness 的事件逐条回调出去，并返回收尾时的 status"""
        paper = Paper(
            id="test:e2e:001",
            title="End-to-End Test Paper",
            abstract="This is a test abstract for end-to-end testing." * 100,
            authors=["Test Author"],
            source=PaperSource.ARXIV,
            source_id="2401.00001",
        )

        events = [
            {"type": "stage", "stage": "plan"},
            {"type": "tool_call", "name": "read_pages"},
            {"type": "finding", "finding": {"id": "f1", "claim": "c", "anchors": ["[p.3]"]}},
        ]
        final = {
            "run_id": "run-1",
            "paper_id": paper.id,
            "done": True,
            "rounds_used": 7,
            "findings": [{"id": "f1", "anchors": ["[p.3]"]}],
            "report": "# 报告",
        }
        run = self._fake_run(events, final)

        seen = []
        with patch("src.services.analysis.intervention.start_run", return_value=run):
            result = await self.coordinator.analyze_paper_deep(
                paper.id, on_event=seen.append
            )

        assert result["run_id"] == "run-1"
        assert result["report"]
        assert [e["type"] for e in seen] == ["stage", "tool_call", "finding"]

    @pytest.mark.asyncio
    async def test_deep_read_declines_budget_when_unattended(self):
        """命令行/后台没人回答「要不要加轮次」，撞上限时应自动用现有结论收尾"""
        run = self._fake_run(
            [{"type": "budget_exhausted", "rounds_used": 30}],
            {"run_id": "run-1", "done": True, "findings": [], "report": ""},
        )

        with patch("src.services.analysis.intervention.start_run", return_value=run):
            await self.coordinator.analyze_paper_deep("test:budget:001")

        run.decline_budget.assert_called_once()

    @pytest.mark.asyncio
    async def test_batch_deep_read_survives_one_failure(self):
        """一篇炸了不应带塌整批，失败的那篇记 error 继续下一篇"""
        with patch.object(self.coordinator, "analyze_paper_deep") as mock:
            mock.side_effect = [
                {"run_id": "r1", "findings": [{"id": "f1"}]},
                RuntimeError("PDF 无文本层"),
                {"run_id": "r3", "findings": []},
            ]
            results = await self.coordinator.analyze_papers_deep(["p1", "p2", "p3"])

        assert len(results) == 3
        assert results[1]["error"] == "PDF 无文本层"
        assert results[1]["paper_id"] == "p2"
        assert not results[0].get("error")


# =============================================================================
# 配置测试
# =============================================================================

class TestAgentConfiguration:
    """测试Agent配置"""

    def test_default_config(self):
        """应该有合理的默认配置"""
        config = AgentConfig()
        assert config.max_retries == 3
        assert config.timeout == 300
        assert config.enable_error_handling is True
        assert config.enable_rag is True
        assert config.memory_version == "v2"
        assert config.prompt_version == "v2"

    def test_custom_config(self):
        """应该能自定义配置"""
        config = AgentConfig(
            max_retries=5,
            timeout=600,
            enable_error_handling=False,
            retry_delay=2.0,
            retry_backoff=3.0,
        )
        assert config.max_retries == 5
        assert config.timeout == 600
        assert config.enable_error_handling is False
        assert config.retry_delay == 2.0
        assert config.retry_backoff == 3.0

    def test_agent_inherits_config(self):
        """Agent应该继承配置"""
        config = AgentConfig(max_retries=10)
        agent = TestAgent(config=config, role=AgentRole.ANALYST)
        assert agent.config.max_retries == 10


# =============================================================================
# 并发测试
# =============================================================================

class TestConcurrency:
    """并发测试"""

    @pytest.mark.asyncio
    async def test_concurrent_task_execution(self):
        """应该能并发执行任务"""
        agents = [
            TestAgent(role=AgentRole.ANALYST, delay=0.1)
            for _ in range(3)
        ]

        tasks = [
            Task(
                name=f"concurrent_task_{i}",
                description="Test",
                assigned_to=agents[i].id,
                assigned_by="test",
                input_data={},
            )
            for i in range(3)
        ]

        # 并发执行
        start_time = asyncio.get_event_loop().time()
        results = await asyncio.gather(*[
            agent.execute_task(task)
            for agent, task in zip(agents, tasks)
        ])
        elapsed = asyncio.get_event_loop().time() - start_time

        # 所有任务应该成功
        assert all(r["result"] == "success" for r in results)
        # 并发执行应该比串行快
        assert elapsed < 0.3  # 3个0.1秒任务串行需要0.3秒

    @pytest.mark.asyncio
    async def test_message_queue_handling(self):
        """应该正确处理消息队列"""
        agent = TestAgent(role=AgentRole.ANALYST)

        from src.models.message import AgentMessage, MessageType

        # 添加多个消息
        for i in range(5):
            await agent.receive_message(AgentMessage(
                from_agent="test",
                to_agent=agent.id,
                message_type=MessageType.TASK_PROGRESS,
                content={"index": i},
            ))

        assert agent._message_queue.qsize() == 5

        # 处理所有消息
        await agent.process_messages()
        assert agent._message_queue.qsize() == 0
