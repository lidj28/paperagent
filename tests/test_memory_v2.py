"""MemorySystemV2 测试

测试覆盖:
1. 加速学习 (5x)
2. 自动最佳实践提取
3. 语义模式匹配
4. 记忆衰减和强化
5. 经验积累
"""
import pytest
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import shutil

from src.services.memory_v2 import (
    MemorySystemV2,
    MemoryItemV2,
    AnalysisPatternV2,
    BestPractice,
    AgentExperienceV2,
    LearningConfig,
    get_memory_system_v2,
)


class TestMemoryItemV2:
    """记忆项测试"""

    def test_memory_item_creation(self):
        """测试记忆项创建"""
        item = MemoryItemV2(
            id="test_001",
            type="observation",
            content={"key": "value"},
            importance=0.8,
        )
        assert item.id == "test_001"
        assert item.type == "observation"
        assert item.importance == 0.8

    def test_memory_item_effective_importance_decay(self):
        """测试记忆重要性衰减"""
        item = MemoryItemV2(
            id="test_001",
            type="observation",
            content={"key": "value"},
            importance=0.8,
            decay_rate=0.01,
        )
        # 模拟10天前的记忆
        item.timestamp = datetime.now() - timedelta(days=10)

        # 衰减后重要性应该降低
        effective = item.get_effective_importance()
        assert effective < 0.8
        assert effective >= 0.1  # 不低于最小值

    def test_memory_item_boost(self):
        """测试记忆强化"""
        item = MemoryItemV2(
            id="test_001",
            type="lesson",
            content={"key": "value"},
            importance=0.6,
            boosted_until=datetime.now() + timedelta(days=7),
        )

        # 强化期内重要性提升1.5x
        effective = item.get_effective_importance()
        assert effective == pytest.approx(0.9, rel=0.01)  # 0.6 * 1.5


class TestAnalysisPatternV2:
    """分析模式测试"""

    def test_pattern_confidence_calculation(self):
        """测试模式置信度计算"""
        pattern = AnalysisPatternV2(
            id="pattern_001",
            name="测试模式",
            description="用于测试",
        )

        # 初始置信度为0.5
        assert pattern.confidence == 0.5

        # 添加成功记录
        pattern.success_count = 8
        pattern.failure_count = 2
        # 成功率80%，应该高于0.5
        assert pattern.confidence > 0.5

    def test_pattern_confidence_with_low_samples(self):
        """测试低样本量的置信度"""
        pattern = AnalysisPatternV2(
            id="pattern_001",
            name="测试模式",
            description="用于测试",
            success_count=2,
            failure_count=0,
        )

        # 样本量低时，置信度调整幅度小
        confidence = pattern.confidence
        # 即使100%成功率，因为样本少，不会达到1.0
        assert 0.5 < confidence < 1.0


class TestLearningConfig:
    """学习配置测试"""

    def test_default_config(self):
        """测试默认配置"""
        config = LearningConfig()
        assert config.base_success_rate == 0.10  # 5x加速
        assert config.momentum_bonus == 0.02
        assert config.user_feedback_bonus == 0.15

    def test_custom_config(self):
        """测试自定义配置"""
        config = LearningConfig(
            base_success_rate=0.15,
            momentum_bonus=0.05,
        )
        assert config.base_success_rate == 0.15
        assert config.momentum_bonus == 0.05


class TestMemorySystemV2:
    """增强版记忆系统测试"""

    @pytest.fixture
    def temp_storage(self):
        """创建临时存储目录"""
        temp_dir = Path(tempfile.mkdtemp())
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def memory_system(self, temp_storage):
        """创建记忆系统实例"""
        return MemorySystemV2(
            agent_id="test_agent",
            storage_path=temp_storage / "test_agent",
        )

    def test_remember_and_recall(self, memory_system):
        """测试记忆和回忆"""
        item_id = memory_system.remember(
            type="observation",
            content={"test": "data"},
            importance=0.5,
            tags=["test"],
        )

        assert item_id is not None

        # 回忆最近记忆
        recent = memory_system.recall_recent(limit=5)
        assert len(recent) >= 1
        assert recent[0].content == {"test": "data"}

    def test_remember_important_to_long_term(self, memory_system):
        """测试高重要性记忆存入长期"""
        item_id = memory_system.remember(
            type="insight",
            content={"important": "insight"},
            importance=0.8,  # 高重要性
        )

        # 应该存入长期记忆
        assert item_id in memory_system._long_term

    def test_recall_by_tags(self, memory_system):
        """测试按标签回忆"""
        memory_system.remember(
            type="lesson",
            content={"lesson": "1"},
            importance=0.8,
            tags=["error", "timeout"],
        )
        memory_system.remember(
            type="observation",
            content={"obs": "2"},
            importance=0.5,
            tags=["success"],
        )

        # 按标签检索
        results = memory_system.recall_by_tags(["error"])
        assert len(results) >= 1
        assert results[0].content.get("lesson") == "1"

    def test_accelerated_learning_success(self, memory_system):
        """测试加速学习 - 成功任务"""
        initial_expertise = memory_system.get_expertise_level("analysis")

        # 记录成功任务
        memory_system.record_task_result(
            task_type="analysis",
            success=True,
            quality_score=0.9,
            user_feedback="positive",
        )

        new_expertise = memory_system.get_expertise_level("analysis")

        # 应该有显著提升（5x加速）
        assert new_expertise > initial_expertise
        improvement = new_expertise - initial_expertise
        assert improvement >= 0.10  # 至少基础学习率

    def test_learning_momentum(self, memory_system):
        """测试学习动量（连续成功加速）"""
        # 连续5次成功
        for i in range(5):
            memory_system.record_task_result(
                task_type="read",
                success=True,
                quality_score=0.8,
            )

        exp = memory_system._experience
        # 动量应该增加
        assert exp.learning_momentum > 1.0
        # 连续成功记录
        assert exp.last_success_streak == 5

    def test_learning_momentum_reset_on_failure(self, memory_system):
        """测试失败重置动量"""
        # 先连续成功
        for i in range(3):
            memory_system.record_task_result("task", success=True)

        # 然后失败
        memory_system.record_task_result(
            task_type="task",
            success=False,
            details={"error": "test error"},
        )

        exp = memory_system._experience
        # 连续成功应该重置
        assert exp.last_success_streak == 0

    def test_auto_best_practice_generation(self, memory_system):
        """测试自动最佳实践生成"""
        # 制造3次相同类型的失败
        for i in range(3):
            memory_system.record_task_result(
                task_type="parse",
                success=False,
                details={
                    "error": "timeout error",
                    "context": {"attempt": i},
                },
            )

        exp = memory_system._experience
        # 应该生成最佳实践
        assert len(exp.best_practices) >= 1

    def test_get_best_practices(self, memory_system):
        """测试获取最佳实践"""
        # 手动添加最佳实践
        memory_system._experience.best_practices["test_practice"] = BestPractice(
            id="test_practice",
            task_type="analysis",
            practice="在分析时检查输入完整性",
        )

        practices = memory_system.get_best_practices("analysis")
        assert len(practices) >= 1
        assert "检查输入完整性" in practices[0]

    def test_learn_pattern(self, memory_system):
        """测试学习分析模式"""
        pattern_id = memory_system.learn_pattern(
            name="长文本分析",
            description="处理超过5000字的论文",
            trigger_conditions=["长文本", "full_text"],
            recommended_actions=["先提取摘要", "分段处理"],
            common_pitfalls=["超时风险"],
        )

        assert pattern_id is not None
        assert pattern_id in memory_system._patterns

    def test_get_applicable_patterns_keyword(self, memory_system):
        """测试关键词模式匹配"""
        memory_system.learn_pattern(
            name="长文本分析",
            description="处理长文本",
            trigger_conditions=["长文本", "全文"],
            recommended_actions=["分段处理"],
        )

        # 匹配上下文
        patterns = memory_system.get_applicable_patterns(
            {"content": "这是一个长文本需要分析", "type": "全文分析"},
            use_semantic=False,  # 只用关键词
        )

        assert len(patterns) >= 1
        assert patterns[0].name == "长文本分析"

    def test_update_pattern_feedback(self, memory_system):
        """测试更新模式反馈"""
        pattern_id = memory_system.learn_pattern(
            name="测试模式",
            description="测试",
            trigger_conditions=["test"],
            recommended_actions=["action"],
        )

        # 更新反馈
        memory_system.update_pattern_feedback(pattern_id, success=True)
        memory_system.update_pattern_feedback(pattern_id, success=True)
        memory_system.update_pattern_feedback(pattern_id, success=False)

        pattern = memory_system._patterns[pattern_id]
        assert pattern.success_count == 2
        assert pattern.failure_count == 1

    def test_get_context_for_task(self, memory_system):
        """测试为任务生成上下文"""
        # 先积累一些经验
        for i in range(5):
            memory_system.record_task_result("analysis", success=True, quality_score=0.8)

        memory_system.learn_pattern(
            name="论文分析",
            description="分析论文",
            trigger_conditions=["论文", "paper"],
            recommended_actions=["提取核心观点"],
        )

        context = memory_system.get_context_for_task({
            "type": "analysis",
            "title": "论文标题",
        })

        # 应该包含经验水平和模式建议
        assert "经验" in context or "analysis" in context

    def test_experience_summary(self, memory_system):
        """测试经验摘要"""
        # 记录一些任务
        memory_system.record_task_result("task1", success=True)
        memory_system.record_task_result("task2", success=True)
        memory_system.record_task_result("task3", success=False, details={"error": "test"})

        summary = memory_system.get_experience_summary()

        assert summary["total_tasks"] == 3
        assert "66" in summary["success_rate"]  # 2/3 ≈ 66%
        assert summary["agent_id"] == "test_agent"

    def test_persistence(self, temp_storage):
        """测试持久化"""
        # 创建并记录数据
        mem1 = MemorySystemV2("persist_test", storage_path=temp_storage / "persist_test")
        mem1.remember("insight", {"test": "data"}, importance=0.9)
        mem1.record_task_result("task", success=True)
        mem1._save()  # 强制保存

        # 重新加载
        mem2 = MemorySystemV2("persist_test", storage_path=temp_storage / "persist_test")

        # 长期记忆应该保留
        assert len(mem2._long_term) >= 1
        # 经验应该保留
        assert mem2._experience.total_tasks == 1


class TestGlobalMemorySystem:
    """全局记忆系统测试"""

    def test_get_memory_system_v2_singleton(self):
        """测试单例模式"""
        mem1 = get_memory_system_v2("singleton_test")
        mem2 = get_memory_system_v2("singleton_test")
        assert mem1 is mem2

    def test_different_agents_different_memory(self):
        """测试不同Agent有不同记忆"""
        mem1 = get_memory_system_v2("agent_a")
        mem2 = get_memory_system_v2("agent_b")
        assert mem1 is not mem2


class TestAgentExperienceV2:
    """Agent经验模型测试"""

    def test_success_rate_calculation(self):
        """测试成功率计算"""
        exp = AgentExperienceV2(
            agent_id="test",
            agent_role="analyst",
            total_tasks=10,
            successful_tasks=7,
            failed_tasks=3,
        )

        assert exp.success_rate == 0.7

    def test_success_rate_zero_tasks(self):
        """测试零任务时的成功率"""
        exp = AgentExperienceV2(
            agent_id="test",
            agent_role="analyst",
        )

        assert exp.success_rate == 0.0


class TestBestPractice:
    """最佳实践模型测试"""

    def test_best_practice_creation(self):
        """测试最佳实践创建"""
        practice = BestPractice(
            id="bp_001",
            task_type="analysis",
            practice="检查输入数据完整性",
            source_lessons=["lesson_001", "lesson_002"],
            effectiveness_score=0.8,
        )

        assert practice.id == "bp_001"
        assert practice.task_type == "analysis"
        assert len(practice.source_lessons) == 2
