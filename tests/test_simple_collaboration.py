"""SimpleCollaboration 简化协作接口测试"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.collaboration import (
    SimpleCollaboration,
    CollaborationTrigger,
    COLLABORATION_TRIGGERS,
    get_simple_collaboration,
    CollaborationOrchestrator,
)


class TestCollaborationTrigger:
    """协作触发条件测试"""

    def test_trigger_model(self):
        """测试触发条件模型"""
        trigger = CollaborationTrigger(
            condition="low_confidence",
            threshold=0.7,
            participants=["critic"],
            max_rounds=1,
        )
        assert trigger.condition == "low_confidence"
        assert trigger.threshold == 0.7
        assert trigger.participants == ["critic"]
        assert trigger.max_rounds == 1

    def test_default_values(self):
        """测试默认值"""
        trigger = CollaborationTrigger(condition="test")
        assert trigger.threshold == 0.7
        assert trigger.participants == []
        assert trigger.max_rounds == 2

    def test_predefined_triggers(self):
        """测试预定义触发条件"""
        assert "peer_review" in COLLABORATION_TRIGGERS
        assert "quick_discussion" in COLLABORATION_TRIGGERS

        peer_review = COLLABORATION_TRIGGERS["peer_review"]
        assert peer_review.condition == "low_confidence"
        assert peer_review.threshold == 0.7

        quick_discussion = COLLABORATION_TRIGGERS["quick_discussion"]
        assert quick_discussion.condition == "disagreement"
        assert quick_discussion.threshold == 0.3


class TestSimpleCollaboration:
    """SimpleCollaboration 简化协作接口测试"""

    @pytest.fixture
    def collaboration(self):
        """创建简化协作实例"""
        return SimpleCollaboration()

    def test_should_trigger_review_low_confidence(self, collaboration):
        """测试低置信度触发评审"""
        # 置信度低于阈值，应触发
        assert collaboration.should_trigger_review(0.5) is True
        assert collaboration.should_trigger_review(0.6) is True

        # 置信度高于或等于阈值，不触发
        assert collaboration.should_trigger_review(0.7) is False
        assert collaboration.should_trigger_review(0.8) is False
        assert collaboration.should_trigger_review(0.9) is False

    def test_should_trigger_review_custom_threshold(self, collaboration):
        """测试自定义阈值"""
        # 使用自定义阈值 0.5
        assert collaboration.should_trigger_review(0.4, threshold=0.5) is True
        assert collaboration.should_trigger_review(0.5, threshold=0.5) is False
        assert collaboration.should_trigger_review(0.6, threshold=0.5) is False

    def test_should_trigger_discussion_low_importance(self, collaboration):
        """测试低重要性不触发讨论"""
        # 即使方差大，低重要性也不触发
        assert collaboration.should_trigger_discussion(0.5, importance=0.5) is False
        assert collaboration.should_trigger_discussion(0.5, importance=0.7) is False

    def test_should_trigger_discussion_high_importance(self, collaboration):
        """测试高重要性+高方差触发讨论"""
        # 高重要性且方差大，触发讨论
        assert collaboration.should_trigger_discussion(0.5, importance=0.8) is True
        assert collaboration.should_trigger_discussion(0.4, importance=0.9) is True

        # 高重要性但方差小，不触发
        assert collaboration.should_trigger_discussion(0.2, importance=0.9) is False

    def test_should_trigger_discussion_custom_threshold(self, collaboration):
        """测试自定义讨论阈值"""
        # 自定义阈值 0.2
        assert collaboration.should_trigger_discussion(
            0.3, importance=0.8, threshold=0.2
        ) is True
        assert collaboration.should_trigger_discussion(
            0.1, importance=0.8, threshold=0.2
        ) is False

    @pytest.mark.asyncio
    async def test_peer_review_without_callback(self, collaboration):
        """测试无回调的评审创建"""
        result = await collaboration.peer_review(
            subject={"analysis": "test"},
            reviewer_id="critic_001",
        )

        assert result["mode"] == "peer_review"
        assert result["status"] == "pending"
        assert result["reviewer"] == "critic_001"
        assert "session_id" in result

    @pytest.mark.asyncio
    async def test_peer_review_with_callback(self, collaboration):
        """测试带回调的评审执行"""
        # Mock评审回调
        mock_review_fn = AsyncMock(return_value={
            "decision": "accept",
            "score": 8.0,
            "comments": "Good analysis",
            "confidence": 0.9,
        })

        # 注册一个mock agent到review manager
        mock_agent = MagicMock()
        mock_agent.id = "critic_001"
        mock_agent.role = MagicMock()
        mock_agent.role.value = "critic"
        collaboration._orchestrator.review_manager.register_agent(mock_agent)

        result = await collaboration.peer_review(
            subject={"analysis": "test"},
            reviewer_id="critic_001",
            get_review_fn=mock_review_fn,
        )

        assert "session_id" in result
        # 回调应该被调用
        mock_review_fn.assert_called()

    @pytest.mark.asyncio
    async def test_quick_discussion_without_callback(self, collaboration):
        """测试无回调的讨论创建"""
        result = await collaboration.quick_discussion(
            topic="测试讨论",
            participants=["analyst_001", "critic_001"],
            initial_context={"description": "测试上下文"},
        )

        assert result["mode"] == "quick_discussion"
        assert result["status"] == "pending"
        assert result["participants"] == ["analyst_001", "critic_001"]
        assert result["max_rounds"] == 2
        assert "room_id" in result

    @pytest.mark.asyncio
    async def test_quick_discussion_max_rounds_limit(self, collaboration):
        """测试讨论最大轮数限制"""
        # 即使请求更多轮数，也会被限制为2
        result = await collaboration.quick_discussion(
            topic="测试",
            participants=["a", "b"],
            initial_context={},
            max_rounds=10,  # 请求10轮
        )

        assert result["max_rounds"] == 2  # 被限制为2

    @pytest.mark.asyncio
    async def test_resolve_disagreement(self, collaboration):
        """测试解决分歧"""
        analysis_results = [
            {"score": 8.0, "analysis": "positive"},
            {"score": 4.0, "analysis": "negative"},
        ]

        result = await collaboration.resolve_disagreement(
            analysis_results=analysis_results,
            participants=["analyst_001", "critic_001"],
        )

        # 应该创建讨论
        assert "room_id" in result or "mode" in result

    def test_summarize_disagreements(self, collaboration):
        """测试分歧总结"""
        analyses = [
            {"score": 9.0},
            {"score": 5.0},
            {"score": 7.0},
        ]

        summary = collaboration._summarize_disagreements(analyses)

        assert "main_issue" in summary
        assert "score_range" in summary
        assert summary["score_range"] == [5.0, 9.0]
        assert "average" in summary
        assert summary["average"] == 7.0
        assert "variance" in summary
        assert "max_difference" in summary
        assert summary["max_difference"] == 4.0

    def test_summarize_disagreements_empty(self, collaboration):
        """测试空分析列表的分歧总结"""
        summary = collaboration._summarize_disagreements([])
        assert summary["main_issue"] == "评分缺失"
        assert summary["variance"] == 0

    def test_summarize_disagreements_no_scores(self, collaboration):
        """测试无评分的分歧总结"""
        analyses = [{"analysis": "a"}, {"analysis": "b"}]
        summary = collaboration._summarize_disagreements(analyses)
        assert summary["main_issue"] == "评分缺失"


class TestGetSimpleCollaboration:
    """测试全局简化协作接口获取"""

    def test_get_simple_collaboration_singleton(self):
        """测试单例模式"""
        collab1 = get_simple_collaboration()
        collab2 = get_simple_collaboration()
        assert collab1 is collab2

    def test_get_simple_collaboration_type(self):
        """测试返回类型"""
        collab = get_simple_collaboration()
        assert isinstance(collab, SimpleCollaboration)


class TestCoordinatorCollaborationIntegration:
    """Coordinator 协作集成测试"""

    @pytest.fixture
    def coordinator(self):
        """创建Coordinator实例"""
        from src.agents.coordinator import Coordinator
        return Coordinator()

    def test_should_trigger_critic(self, coordinator):
        """测试Critic触发判断"""
        # 低置信度应触发
        assert coordinator.should_trigger_critic(0.5) is True
        assert coordinator.should_trigger_critic(0.6) is True

        # 高置信度不触发
        assert coordinator.should_trigger_critic(0.8) is False

    def test_should_trigger_discussion(self, coordinator):
        """测试讨论触发判断"""
        # 高方差+高重要性触发
        assert coordinator.should_trigger_discussion(0.5, importance=0.9) is True

        # 低方差或低重要性不触发
        assert coordinator.should_trigger_discussion(0.1, importance=0.9) is False
        assert coordinator.should_trigger_discussion(0.5, importance=0.5) is False

    def test_get_collaboration_stats(self, coordinator):
        """测试获取协作统计"""
        stats = coordinator.get_collaboration_stats()

        assert "triggers" in stats
        assert "peer_review" in stats["triggers"]
        assert "quick_discussion" in stats["triggers"]
        assert "discussion_rooms" in stats
        assert "review_sessions" in stats
        assert "voting_sessions" in stats

    @pytest.mark.asyncio
    async def test_trigger_peer_review_no_critic(self, coordinator):
        """测试没有Critic时的评审触发"""
        # 没有注册Critic Agent
        result = await coordinator.trigger_peer_review({"analysis": "test"})

        assert result.get("error") == "没有可用的Critic Agent"
        assert result.get("skipped") is True

    @pytest.mark.asyncio
    async def test_trigger_quick_discussion_insufficient_participants(self, coordinator):
        """测试参与者不足时的讨论触发"""
        # 没有注册足够的Agent
        result = await coordinator.trigger_quick_discussion(
            topic="测试",
            analysis_results=[{"score": 8.0}, {"score": 4.0}],
        )

        assert "error" in result or result.get("skipped") is True

    @pytest.mark.asyncio
    async def test_resolve_analysis_disagreement_insufficient_results(self, coordinator):
        """测试分析结果不足时的分歧解决"""
        # 只有一个分析结果
        result = await coordinator.resolve_analysis_disagreement([{"score": 8.0}])

        assert result.get("error") == "需要至少2个分析结果"
        assert result.get("skipped") is True

    @pytest.mark.asyncio
    async def test_resolve_analysis_disagreement_no_discussion_needed(self, coordinator):
        """测试不需要讨论的分歧解决"""
        # 方差小，不需要讨论
        result = await coordinator.resolve_analysis_disagreement([
            {"score": 7.0, "importance": 0.5},
            {"score": 7.2, "importance": 0.5},
        ])

        assert result.get("status") == "no_discussion_needed"
        assert "variance" in result
        assert "consensus" in result


class TestCollaborationTriggerConditions:
    """协作触发条件边界测试"""

    @pytest.fixture
    def collaboration(self):
        return SimpleCollaboration()

    def test_peer_review_boundary(self, collaboration):
        """测试评审触发边界值"""
        # 正好在阈值
        assert collaboration.should_trigger_review(0.7) is False
        # 略低于阈值
        assert collaboration.should_trigger_review(0.699) is True
        # 略高于阈值
        assert collaboration.should_trigger_review(0.701) is False

    def test_discussion_importance_boundary(self, collaboration):
        """测试讨论重要性边界值"""
        # 重要性正好在阈值
        assert collaboration.should_trigger_discussion(0.5, importance=0.8) is True
        # 略低于阈值
        assert collaboration.should_trigger_discussion(0.5, importance=0.79) is False

    def test_discussion_variance_boundary(self, collaboration):
        """测试讨论方差边界值"""
        # 方差正好在阈值
        assert collaboration.should_trigger_discussion(0.3, importance=0.9) is False
        # 略高于阈值
        assert collaboration.should_trigger_discussion(0.31, importance=0.9) is True
