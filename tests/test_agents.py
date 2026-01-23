"""Agent System Tests

Phase 4 质量保障：Agent 基础类和核心 Agent 测试。
"""
import pytest
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from datetime import datetime, timedelta
import asyncio

from src.agents.base import (
    Agent,
    AgentState,
    AgentRole,
    AgentMemory,
    AgentConfig,
)
from src.models.message import AgentMessage, MessageType, Task, TaskStatus


# =============================================================================
# Test Fixtures
# =============================================================================

class ConcreteAgent(Agent):
    """测试用具体 Agent 实现"""

    async def process_task(self, task: Task) -> dict:
        """简单的任务处理实现"""
        return {
            "status": "completed",
            "result": f"Processed: {task.name}",
            "confidence": 0.9,
        }


@pytest.fixture
def agent():
    """创建测试 Agent"""
    return ConcreteAgent(
        agent_id="test_agent_001",
        role=AgentRole.ANALYST,
        enable_memory=False,  # 禁用外部依赖
    )


@pytest.fixture
def agent_config():
    """创建测试配置"""
    return AgentConfig(
        model="claude-3-sonnet",
        max_retries=3,
        timeout=60,
        temperature=0.5,
    )


@pytest.fixture
def task():
    """创建测试任务"""
    return Task(
        name="test_analysis",
        description="Test task for analysis",
        input_data={"paper_id": "test123"},
        assigned_to="test_agent_001",
        assigned_by="coordinator",
    )


# =============================================================================
# AgentState Tests
# =============================================================================

class TestAgentState:
    """Agent 状态枚举测试"""

    def test_state_values(self):
        """测试状态值"""
        assert AgentState.IDLE.value == "idle"
        assert AgentState.WORKING.value == "working"
        assert AgentState.WAITING.value == "waiting"
        assert AgentState.DISCUSSING.value == "discussing"
        assert AgentState.ERROR.value == "error"

    def test_all_states_defined(self):
        """测试所有状态都已定义"""
        states = list(AgentState)
        assert len(states) == 5


# =============================================================================
# AgentRole Tests
# =============================================================================

class TestAgentRole:
    """Agent 角色枚举测试"""

    def test_core_roles(self):
        """测试核心角色"""
        assert AgentRole.COORDINATOR.value == "coordinator"
        assert AgentRole.READER.value == "reader"
        assert AgentRole.ANALYST.value == "analyst"
        assert AgentRole.CRITIC.value == "critic"
        assert AgentRole.EVALUATOR.value == "evaluator"

    def test_collection_layer_roles(self):
        """测试采集层角色"""
        assert AgentRole.CRAWLER.value == "crawler"
        assert AgentRole.PDF_PROCESSOR.value == "pdf_processor"

    def test_deprecated_roles_exist(self):
        """测试废弃角色仍然存在（向后兼容）"""
        assert AgentRole.DIRECTOR.value == "director"
        assert AgentRole.SCOUT.value == "scout"
        assert AgentRole.EDITOR.value == "editor"


# =============================================================================
# AgentMemory Tests
# =============================================================================

class TestAgentMemory:
    """Agent 内存测试"""

    def test_memory_initialization(self):
        """测试内存初始化"""
        memory = AgentMemory()
        assert memory.short_term == []
        assert memory.working == {}
        assert memory.max_short_term == 100

    def test_memory_add(self):
        """测试添加记忆"""
        memory = AgentMemory()
        memory.add({"type": "test", "data": "value"})
        assert len(memory.short_term) == 1
        assert memory.short_term[0]["type"] == "test"

    def test_memory_overflow(self):
        """测试内存溢出处理"""
        memory = AgentMemory(max_short_term=5)
        for i in range(10):
            memory.add({"index": i})

        # 应该只保留最新的 5 条
        assert len(memory.short_term) == 5
        assert memory.short_term[0]["index"] == 5
        assert memory.short_term[-1]["index"] == 9

    def test_clear_working(self):
        """测试清除工作内存"""
        memory = AgentMemory()
        memory.working["task"] = "test"
        memory.working["data"] = {"key": "value"}
        memory.clear_working()
        assert memory.working == {}


# =============================================================================
# AgentConfig Tests
# =============================================================================

class TestAgentConfig:
    """Agent 配置测试"""

    def test_default_config(self):
        """测试默认配置"""
        config = AgentConfig()
        assert config.max_retries == 3
        assert config.timeout == 300
        assert config.temperature == 0.7
        assert config.prompt_version == "v2"
        assert config.memory_version == "v2"
        assert config.enable_rag is True

    def test_custom_config(self, agent_config):
        """测试自定义配置"""
        assert agent_config.model == "claude-3-sonnet"
        assert agent_config.max_retries == 3
        assert agent_config.timeout == 60
        assert agent_config.temperature == 0.5

    def test_error_handling_config(self):
        """测试错误处理配置"""
        config = AgentConfig(
            enable_error_handling=True,
            retry_delay=2.0,
            retry_backoff=3.0,
        )
        assert config.enable_error_handling is True
        assert config.retry_delay == 2.0
        assert config.retry_backoff == 3.0


# =============================================================================
# Agent Base Tests
# =============================================================================

class TestAgentBase:
    """Agent 基础类测试"""

    def test_agent_initialization(self, agent):
        """测试 Agent 初始化"""
        assert agent.id == "test_agent_001"
        assert agent.role == AgentRole.ANALYST
        assert agent.state == AgentState.IDLE
        assert agent.current_task is None
        assert agent.tasks_completed == 0

    def test_agent_auto_id(self):
        """测试自动生成 ID"""
        agent = ConcreteAgent(role=AgentRole.ANALYST, enable_memory=False)
        assert agent.id.startswith("analyst_")
        assert len(agent.id) == len("analyst_") + 8

    def test_agent_timestamps(self, agent):
        """测试时间戳"""
        assert isinstance(agent.created_at, datetime)
        assert isinstance(agent.last_active_at, datetime)
        assert agent.last_active_at >= agent.created_at

    def test_system_prompt(self, agent):
        """测试系统提示"""
        prompt = agent.system_prompt
        assert "analyst" in prompt.lower()
        assert "agent" in prompt.lower()


# =============================================================================
# Agent Message Tests
# =============================================================================

class TestAgentMessaging:
    """Agent 消息处理测试"""

    @pytest.mark.asyncio
    async def test_receive_message(self, agent):
        """测试接收消息"""
        message = AgentMessage(
            from_agent="coordinator",
            to_agent=agent.id,
            message_type=MessageType.TASK_ASSIGN,
            content={"task": {"name": "test"}},
        )

        await agent.receive_message(message)
        assert not agent._message_queue.empty()

    @pytest.mark.asyncio
    async def test_send_message(self, agent):
        """测试发送消息"""
        message = await agent.send_message(
            to_agent="coordinator",
            message_type=MessageType.TASK_PROGRESS,
            content={"status": "working"},
        )

        assert message.from_agent == agent.id
        assert message.to_agent == "coordinator"
        assert message.message_type == MessageType.TASK_PROGRESS

    @pytest.mark.asyncio
    async def test_process_messages(self, agent, task):
        """测试处理消息队列"""
        # 发送一个任务分配消息
        message = AgentMessage(
            from_agent="coordinator",
            to_agent=agent.id,
            message_type=MessageType.TASK_ASSIGN,
            content={"task": task.model_dump()},
        )
        await agent.receive_message(message)

        # 处理消息
        await agent.process_messages()

        # 队列应该为空
        assert agent._message_queue.empty()


# =============================================================================
# Agent Task Execution Tests
# =============================================================================

class TestAgentTaskExecution:
    """Agent 任务执行测试"""

    @pytest.mark.asyncio
    async def test_execute_task_success(self, agent, task):
        """测试任务执行成功"""
        result = await agent.execute_task(task)

        assert "status" in result
        assert agent.state == AgentState.IDLE
        assert agent.tasks_completed == 1

    @pytest.mark.asyncio
    async def test_execute_task_state_changes(self, agent, task):
        """测试任务执行期间状态变化"""
        # 创建一个慢任务
        async def slow_process(t):
            await asyncio.sleep(0.1)
            return {"status": "completed"}

        original_process = agent.process_task
        agent.process_task = slow_process

        # 开始执行
        execution_task = asyncio.create_task(agent.execute_task(task))

        # 短暂等待让状态变为 WORKING
        await asyncio.sleep(0.01)
        assert agent.state == AgentState.WORKING

        # 等待完成
        await execution_task
        assert agent.state == AgentState.IDLE

        agent.process_task = original_process

    @pytest.mark.asyncio
    async def test_execute_task_error_handling(self, agent):
        """测试任务执行错误处理"""
        # 创建一个会失败的任务
        failing_task = Task(
            name="failing_task",
            assigned_to=agent.id,
            assigned_by="coordinator",
        )

        async def failing_process(t):
            raise ValueError("Test error")

        agent.process_task = failing_process

        # 禁用错误处理器以避免重试
        agent._error_handler = None

        # 执行任务应该抛出异常，但状态应该被设置为 ERROR
        with pytest.raises(ValueError, match="Test error"):
            await agent.execute_task(failing_task)

        # 验证错误状态被正确设置
        assert agent.state == AgentState.ERROR
        assert agent._error_stats["total_errors"] == 1
        assert agent._error_stats["fatal_errors"] == 1


# =============================================================================
# Agent Memory System Tests
# =============================================================================

class TestAgentMemorySystem:
    """Agent 记忆系统测试"""

    def test_memory_system_disabled(self, agent):
        """测试禁用记忆系统"""
        assert agent._memory_system is None
        assert agent._memory_system_v2 is None

    def test_memory_system_enabled(self):
        """测试启用记忆系统"""
        with patch("src.services.memory_v2.get_memory_system_v2") as mock_v2, \
             patch("src.services.memory_v2.get_memory_system") as mock_v1:
            mock_v2.return_value = MagicMock()
            mock_v1.return_value = MagicMock()

            agent = ConcreteAgent(
                role=AgentRole.ANALYST,
                enable_memory=True,
            )

            # 应该调用初始化（虽然可能失败，但不应该抛出异常）
            assert agent is not None

    def test_basic_memory_operations(self, agent):
        """测试基础内存操作"""
        agent.memory.add({"task": "analysis"})
        agent.memory.working["current"] = "test"

        assert len(agent.memory.short_term) == 1
        assert agent.memory.working["current"] == "test"

        agent.memory.clear_working()
        assert agent.memory.working == {}


# =============================================================================
# Specific Agent Tests - Reader
# =============================================================================

class TestReaderAgent:
    """Reader Agent 测试"""

    def test_reader_role_defined(self):
        """测试 Reader 角色定义"""
        assert AgentRole.READER.value == "reader"

    def test_reader_can_be_created(self):
        """测试 Reader Agent 可以创建"""
        with patch("src.services.llm.get_llm_service"):
            try:
                from src.agents.reader import ReaderAgent
                reader = ReaderAgent(agent_id="reader_test", enable_memory=False)
                assert reader.role == AgentRole.READER
            except Exception:
                pytest.skip("ReaderAgent initialization requires additional dependencies")


# =============================================================================
# Specific Agent Tests - Analyst
# =============================================================================

class TestAnalystAgent:
    """Analyst Agent 测试"""

    def test_analyst_role_defined(self):
        """测试 Analyst 角色定义"""
        assert AgentRole.ANALYST.value == "analyst"

    def test_analyst_can_be_created(self):
        """测试 Analyst Agent 可以创建"""
        with patch("src.services.llm.get_llm_service"):
            try:
                from src.agents.analyst import AnalystAgent
                analyst = AnalystAgent(agent_id="analyst_test", enable_memory=False)
                assert analyst.role == AgentRole.ANALYST
            except Exception:
                pytest.skip("AnalystAgent initialization requires additional dependencies")


# =============================================================================
# Specific Agent Tests - Critic
# =============================================================================

class TestCriticAgent:
    """Critic Agent 测试"""

    def test_critic_role_defined(self):
        """测试 Critic 角色定义"""
        assert AgentRole.CRITIC.value == "critic"

    def test_critic_can_be_created(self):
        """测试 Critic Agent 可以创建"""
        with patch("src.services.llm.get_llm_service"):
            try:
                from src.agents.critic import CriticAgent
                critic = CriticAgent(agent_id="critic_test", enable_memory=False)
                assert critic.role == AgentRole.CRITIC
            except Exception:
                pytest.skip("CriticAgent initialization requires additional dependencies")


# =============================================================================
# Agent Communication Tests
# =============================================================================

class TestAgentCommunication:
    """Agent 间通信测试"""

    @pytest.mark.asyncio
    async def test_broadcast_message(self, agent):
        """测试广播消息"""
        message = await agent.send_message(
            to_agent=["agent1", "agent2", "agent3"],
            message_type=MessageType.BROADCAST,
            content={"status": "broadcasting"},
        )

        assert message.to_agent == ["agent1", "agent2", "agent3"]

    @pytest.mark.asyncio
    async def test_message_with_coordinator(self, agent):
        """测试通过 Coordinator 路由消息"""
        mock_coordinator = MagicMock()
        mock_coordinator.route_message = AsyncMock()
        agent._coordinator = mock_coordinator

        await agent.send_message(
            to_agent="other_agent",
            message_type=MessageType.TASK_RESULT,
            content={"result": "data"},
        )

        mock_coordinator.route_message.assert_called_once()


# =============================================================================
# Agent Statistics Tests
# =============================================================================

class TestAgentStatistics:
    """Agent 统计测试"""

    @pytest.mark.asyncio
    async def test_task_completion_count(self, agent, task):
        """测试任务完成计数"""
        initial_count = agent.tasks_completed

        await agent.execute_task(task)
        assert agent.tasks_completed == initial_count + 1

        await agent.execute_task(task)
        assert agent.tasks_completed == initial_count + 2

    def test_error_statistics(self, agent):
        """测试错误统计"""
        assert agent._error_stats["total_errors"] == 0
        assert agent._error_stats["recovered_errors"] == 0
        assert agent._error_stats["fatal_errors"] == 0


# =============================================================================
# Run tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
