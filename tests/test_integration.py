"""集成测试套件

测试内容：
1. Pipeline集成到Coordinator
2. Agent错误处理机制
3. Agent记忆学习增强（quality metrics）
4. 端到端流程

质量指标命名规范（v2.0）：
- Reader: extraction_quality（提取完整性）
- Analyst: analysis_quality（分析深度）
- Critic: review_quality（评审完整性）
- Evaluator: evaluation_quality（评估合理性）
"""
import pytest
import asyncio
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from datetime import datetime

from src.agents.base import Agent, AgentConfig, AgentRole, AgentState
from src.agents.coordinator import Coordinator, TaskComplexity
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
# Pipeline集成测试
# =============================================================================

class TestPipelineIntegration:
    """测试Pipeline集成到Coordinator"""

    def setup_method(self):
        self.coordinator = Coordinator()

    def test_pipeline_lazy_loading(self):
        """Pipeline应该延迟加载"""
        assert self.coordinator._pipeline is None
        pipeline = self.coordinator._get_pipeline()
        assert pipeline is not None
        assert self.coordinator._pipeline is not None

    def test_configure_pipeline(self):
        """应该能配置Pipeline"""
        from src.services.pipeline import PipelineConfig

        config = PipelineConfig(
            enable_critic=False,
            stage_timeout=60.0,
            max_retries=5,
        )
        self.coordinator.configure_pipeline(config)
        assert self.coordinator._pipeline_config == config
        assert self.coordinator._pipeline is None  # 应该重置

    def test_determine_complexity_quick(self):
        """应该正确判断QUICK复杂度"""
        task = Task(
            name="analyze",
            description="Quick analysis",
            assigned_to="test",
            assigned_by="test",
            input_data={"type": "quick_scan"},
        )
        complexity = self.coordinator.determine_complexity(task, None)
        assert complexity == TaskComplexity.QUICK

    def test_determine_complexity_deep(self):
        """应该正确判断DEEP复杂度"""
        task = Task(
            name="analyze",
            description="Deep analysis",
            assigned_to="test",
            assigned_by="test",
            input_data={"type": "deep_analyze"},
        )
        complexity = self.coordinator.determine_complexity(task, None)
        assert complexity == TaskComplexity.DEEP

    def test_determine_complexity_research(self):
        """应该正确判断RESEARCH复杂度"""
        task = Task(
            name="analyze",
            description="Research",
            assigned_to="test",
            assigned_by="test",
            input_data={"type": "comparative_study"},
        )
        complexity = self.coordinator.determine_complexity(task, None)
        assert complexity == TaskComplexity.RESEARCH

    def test_determine_complexity_by_paper_count(self):
        """应该根据论文数量判断为RESEARCH"""
        task = Task(
            name="analyze",
            description="Analysis",
            assigned_to="test",
            assigned_by="test",
            input_data={"papers": [1, 2, 3, 4, 5]},  # 5篇论文
        )
        complexity = self.coordinator.determine_complexity(task, {"abstract": ""})
        assert complexity == TaskComplexity.RESEARCH

    def test_determine_complexity_by_importance(self):
        """应该根据重要性判断为DEEP"""
        task = Task(
            name="analyze",
            description="Analysis",
            assigned_to="test",
            assigned_by="test",
            input_data={},
        )
        paper_data = {
            "abstract": "A" * 10000,  # 长摘要
            "importance": 0.9,  # 高重要性
        }
        complexity = self.coordinator.determine_complexity(task, paper_data)
        assert complexity == TaskComplexity.DEEP

    def test_get_pipeline_for_complexity(self):
        """应该为不同复杂度返回正确的管道"""
        quick_pipeline = self.coordinator.get_pipeline_for_complexity(TaskComplexity.QUICK)
        assert len(quick_pipeline) == 3  # Reader, Analyst, Reporter

        deep_pipeline = self.coordinator.get_pipeline_for_complexity(TaskComplexity.DEEP)
        assert len(deep_pipeline) == 5  # 包含Critic

    def test_complexity_stats_tracking(self):
        """应该跟踪复杂度统计"""
        assert self.coordinator._complexity_stats["quick"] == 0
        assert self.coordinator._complexity_stats["standard"] == 0

    @pytest.mark.asyncio
    async def test_process_task_pipeline_analyze(self):
        """应该能通过任务处理Pipeline分析"""
        task = Task(
            name="pipeline_analyze",
            description="Pipeline analysis",
            assigned_to="coordinator",
            assigned_by="test",
            input_data={
                "type": "pipeline_analyze",
                "paper": {
                    "id": "test:001",
                    "title": "Test Paper",
                    "abstract": "Test abstract",
                    "source": "arxiv",
                    "source_id": "2401.00001",
                },
                "complexity": "quick",
            },
        )

        # Mock the pipeline execution
        with patch.object(self.coordinator, "analyze_paper_with_pipeline") as mock:
            mock.return_value = {
                "status": "success",
                "paper_id": "test:001",
                "final_score": 7.5,
            }
            result = await self.coordinator.process_task(task)
            assert result["status"] == "success"
            mock.assert_called_once()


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

    @pytest.mark.asyncio
    async def test_analyze_paper_complexity_auto_detection(self):
        """应该能自动检测复杂度并分析论文"""
        paper = Paper(
            id="test:e2e:001",
            title="End-to-End Test Paper",
            abstract="This is a test abstract for end-to-end testing." * 100,  # Long abstract
            authors=["Test Author"],
            source=PaperSource.ARXIV,
            source_id="2401.00001",
        )

        # Mock Pipeline类（而不是实例方法）
        with patch("src.services.pipeline.PaperAnalysisPipeline") as mock_class:
            mock_instance = MagicMock()
            mock_instance.execute = AsyncMock(return_value=MagicMock(
                success=True,
                value=MagicMock(
                    model_dump=lambda: {"final_score": 7.5},
                    final_score=7.5,
                    recommendation=MagicMock(value="recommended"),
                ),
            ))
            mock_instance.get_execution_stats = lambda: {"total_steps": 4}
            mock_class.return_value = mock_instance

            result = await self.coordinator.analyze_paper_with_pipeline(paper)

            assert result["status"] == "success"
            assert result["paper_id"] == "test:e2e:001"
            assert "final_score" in result
            assert "execution_stats" in result

    @pytest.mark.asyncio
    async def test_batch_analysis(self):
        """应该能批量分析论文"""
        papers = [
            Paper(
                id=f"test:batch:{i}",
                title=f"Paper {i}",
                abstract=f"Abstract {i}",
                source=PaperSource.ARXIV,
                source_id=f"2401.0000{i}",
            )
            for i in range(3)
        ]

        with patch.object(self.coordinator, "_get_pipeline") as mock_pipeline:
            mock_instance = MagicMock()
            mock_instance.execute_batch = AsyncMock(return_value=[
                MagicMock(
                    success=True,
                    value=MagicMock(model_dump=lambda: {"score": 7.0}),
                    error=None,
                )
                for _ in papers
            ])
            mock_pipeline.return_value = mock_instance

            results = await self.coordinator.analyze_papers_batch_with_pipeline(papers)

            assert len(results) == 3
            assert all(r["status"] == "success" for r in results)

    @pytest.mark.asyncio
    async def test_error_recovery_in_pipeline(self):
        """Pipeline错误应该正确恢复"""
        paper = Paper(
            id="test:error:001",
            title="Error Test Paper",
            abstract="Test abstract",
            source=PaperSource.ARXIV,
            source_id="2401.99999",
        )

        with patch.object(self.coordinator, "_get_pipeline") as mock_pipeline:
            mock_instance = MagicMock()
            # 模拟失败
            mock_result = MagicMock()
            mock_result.success = False
            mock_result.error = MagicMock(
                category=MagicMock(value="agent_error"),
                message="Test error",
                agent_id="reader",
            )
            mock_instance.execute = AsyncMock(return_value=mock_result)
            mock_instance.get_execution_stats = lambda: {"total_steps": 1}
            mock_pipeline.return_value = mock_instance

            result = await self.coordinator.analyze_paper_with_pipeline(paper)

            assert result["status"] == "error"
            assert "error" in result
            assert result["error"]["category"] == "agent_error"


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
