"""Collaboration Modes - Agent协作模式实现"""
import asyncio
from datetime import datetime
from enum import Enum
from typing import Any, Optional, TYPE_CHECKING
from pydantic import BaseModel, Field
import uuid

from src.models.message import AgentMessage, MessageType, Task

if TYPE_CHECKING:
    from src.agents.base import Agent


class CollaborationMode(str, Enum):
    """协作模式"""
    PIPELINE = "pipeline"       # 流水线模式
    DISCUSSION = "discussion"   # 讨论模式
    REVIEW = "review"           # 评审模式
    VOTING = "voting"           # 投票模式


class DiscussionMessage(BaseModel):
    """讨论消息"""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    from_agent: str
    message_type: str  # opinion, question, answer, challenge, agreement, summary
    content: str
    references: list[str] = Field(default_factory=list)  # 引用的消息ID
    timestamp: datetime = Field(default_factory=datetime.now)


class DiscussionRoom(BaseModel):
    """讨论室"""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    topic: str
    participants: list[str]  # Agent IDs
    messages: list[DiscussionMessage] = Field(default_factory=list)
    status: str = "active"  # active, concluded, timeout
    max_rounds: int = 5
    current_round: int = 0
    consensus: Optional[dict] = None
    created_at: datetime = Field(default_factory=datetime.now)


class ReviewSession(BaseModel):
    """评审会话"""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    subject: dict  # 被评审的内容
    subject_type: str  # paper_analysis, report, etc.
    reviewers: list[str]  # Agent IDs
    reviews: list[dict] = Field(default_factory=list)
    status: str = "pending"  # pending, in_review, completed
    decision: Optional[str] = None  # accept, revise, reject
    created_at: datetime = Field(default_factory=datetime.now)


class VotingSession(BaseModel):
    """投票会话"""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    topic: str
    options: list[dict]
    voters: list[str]  # Agent IDs
    votes: dict[str, dict] = Field(default_factory=dict)  # agent_id -> vote
    weights: dict[str, float] = Field(default_factory=dict)  # agent_id -> weight
    status: str = "open"  # open, closed
    result: Optional[dict] = None
    created_at: datetime = Field(default_factory=datetime.now)


class DiscussionManager:
    """
    讨论模式管理器

    用于有争议或复杂论文的深度分析：
    - 多个Agent参与讨论
    - 每个Agent发表观点、质疑、回应
    - Coordinator监控进度
    - 最终形成多角度分析报告
    """

    def __init__(self):
        self._rooms: dict[str, DiscussionRoom] = {}
        self._agents: dict[str, "Agent"] = {}

    def register_agent(self, agent: "Agent") -> None:
        """注册可参与讨论的Agent"""
        self._agents[agent.id] = agent

    async def create_discussion(
        self,
        topic: str,
        participants: list[str],
        initial_content: dict,
        max_rounds: int = 5,
    ) -> DiscussionRoom:
        """创建讨论室"""
        room = DiscussionRoom(
            topic=topic,
            participants=participants,
            max_rounds=max_rounds,
        )

        # 添加初始内容作为讨论起点
        initial_message = DiscussionMessage(
            from_agent="system",
            message_type="topic",
            content=f"讨论主题：{topic}\n\n{initial_content.get('description', '')}",
        )
        room.messages.append(initial_message)

        self._rooms[room.id] = room
        return room

    async def conduct_discussion(
        self,
        room_id: str,
        get_agent_response: callable,
    ) -> dict[str, Any]:
        """
        进行讨论

        Args:
            room_id: 讨论室ID
            get_agent_response: 获取Agent响应的回调函数
        """
        room = self._rooms.get(room_id)
        if not room:
            return {"error": "讨论室不存在"}

        while room.current_round < room.max_rounds and room.status == "active":
            room.current_round += 1

            # 每轮让每个参与者发言
            for participant_id in room.participants:
                if participant_id not in self._agents:
                    continue

                agent = self._agents[participant_id]

                # 构建讨论上下文
                context = self._build_discussion_context(room)

                # 获取Agent的响应
                response = await get_agent_response(agent, room.topic, context)

                if response:
                    message = DiscussionMessage(
                        from_agent=participant_id,
                        message_type=response.get("type", "opinion"),
                        content=response.get("content", ""),
                        references=response.get("references", []),
                    )
                    room.messages.append(message)

            # 检查是否达成共识
            consensus = await self._check_consensus(room)
            if consensus.get("reached"):
                room.status = "concluded"
                room.consensus = consensus
                break

        # 生成讨论总结
        summary = await self._generate_discussion_summary(room)

        return {
            "room_id": room.id,
            "topic": room.topic,
            "rounds": room.current_round,
            "message_count": len(room.messages),
            "status": room.status,
            "consensus": room.consensus,
            "summary": summary,
        }

    def _build_discussion_context(self, room: DiscussionRoom) -> str:
        """构建讨论上下文"""
        context_parts = [f"讨论主题：{room.topic}\n"]

        # 最近的讨论消息
        recent_messages = room.messages[-10:]  # 最近10条
        for msg in recent_messages:
            context_parts.append(f"[{msg.from_agent}] ({msg.message_type}): {msg.content}")

        return "\n".join(context_parts)

    async def _check_consensus(self, room: DiscussionRoom) -> dict[str, Any]:
        """检查是否达成共识"""
        # 分析最近的消息，查找agreement类型的消息
        recent_messages = room.messages[-len(room.participants) * 2:]

        agreement_count = sum(
            1 for msg in recent_messages
            if msg.message_type == "agreement"
        )

        # 如果大多数参与者表示同意，则达成共识
        threshold = len(room.participants) * 0.6
        reached = agreement_count >= threshold

        return {
            "reached": reached,
            "agreement_count": agreement_count,
            "threshold": threshold,
            "round": room.current_round,
        }

    async def _generate_discussion_summary(self, room: DiscussionRoom) -> dict[str, Any]:
        """生成讨论总结"""
        # 收集各参与者的观点
        opinions_by_agent = {}
        for msg in room.messages:
            if msg.from_agent != "system":
                if msg.from_agent not in opinions_by_agent:
                    opinions_by_agent[msg.from_agent] = []
                opinions_by_agent[msg.from_agent].append({
                    "type": msg.message_type,
                    "content": msg.content[:200],  # 截断
                })

        # 识别主要观点和分歧
        key_points = []
        disagreements = []

        for msg in room.messages:
            if msg.message_type == "opinion" and len(msg.content) > 50:
                key_points.append(msg.content[:100])
            elif msg.message_type == "challenge":
                disagreements.append(msg.content[:100])

        return {
            "participant_count": len(opinions_by_agent),
            "total_messages": len(room.messages),
            "key_points": key_points[:5],
            "disagreements": disagreements[:3],
            "opinions_by_agent": opinions_by_agent,
            "consensus_reached": room.consensus is not None,
        }

    def get_room(self, room_id: str) -> Optional[DiscussionRoom]:
        """获取讨论室"""
        return self._rooms.get(room_id)


class ReviewManager:
    """
    评审模式管理器

    模拟学术同行评审：
    - 多个评审者独立评审
    - 给出评审意见
    - 汇总决定是否通过
    """

    def __init__(self):
        self._sessions: dict[str, ReviewSession] = {}
        self._agents: dict[str, "Agent"] = {}

    def register_agent(self, agent: "Agent") -> None:
        """注册评审Agent"""
        self._agents[agent.id] = agent

    async def create_review_session(
        self,
        subject: dict,
        subject_type: str,
        reviewers: list[str],
    ) -> ReviewSession:
        """创建评审会话"""
        session = ReviewSession(
            subject=subject,
            subject_type=subject_type,
            reviewers=reviewers,
        )
        self._sessions[session.id] = session
        return session

    async def conduct_review(
        self,
        session_id: str,
        get_review: callable,
    ) -> dict[str, Any]:
        """
        进行评审

        Args:
            session_id: 评审会话ID
            get_review: 获取评审意见的回调函数
        """
        session = self._sessions.get(session_id)
        if not session:
            return {"error": "评审会话不存在"}

        session.status = "in_review"

        # 收集所有评审者的意见
        for reviewer_id in session.reviewers:
            if reviewer_id not in self._agents:
                continue

            agent = self._agents[reviewer_id]

            # 获取评审意见
            review = await get_review(agent, session.subject, session.subject_type)

            session.reviews.append({
                "reviewer_id": reviewer_id,
                "reviewer_role": agent.role.value if hasattr(agent, "role") else "unknown",
                "decision": review.get("decision", "neutral"),
                "score": review.get("score", 5.0),
                "strengths": review.get("strengths", []),
                "weaknesses": review.get("weaknesses", []),
                "comments": review.get("comments", ""),
                "confidence": review.get("confidence", 0.5),
                "reviewed_at": datetime.now().isoformat(),
            })

        # 汇总评审结果
        final_decision = self._aggregate_reviews(session)

        session.status = "completed"
        session.decision = final_decision["decision"]

        return {
            "session_id": session.id,
            "subject_type": session.subject_type,
            "reviewer_count": len(session.reviews),
            "reviews": session.reviews,
            "final_decision": final_decision,
        }

    def _aggregate_reviews(self, session: ReviewSession) -> dict[str, Any]:
        """汇总评审结果"""
        if not session.reviews:
            return {
                "decision": "pending",
                "reason": "没有评审意见",
            }

        # 统计各决定的数量
        decisions = [r.get("decision", "neutral") for r in session.reviews]
        decision_counts = {}
        for d in decisions:
            decision_counts[d] = decision_counts.get(d, 0) + 1

        # 计算平均分
        scores = [r.get("score", 5.0) for r in session.reviews]
        avg_score = sum(scores) / len(scores) if scores else 5.0

        # 计算加权置信度
        confidences = [r.get("confidence", 0.5) for r in session.reviews]
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.5

        # 决策逻辑
        accept_count = decision_counts.get("accept", 0)
        reject_count = decision_counts.get("reject", 0)
        revise_count = decision_counts.get("revise", 0)

        total = len(session.reviews)

        if reject_count > total / 2:
            final_decision = "reject"
            reason = "多数评审者认为不通过"
        elif accept_count > total / 2:
            final_decision = "accept"
            reason = "多数评审者认为通过"
        elif avg_score >= 7.0:
            final_decision = "accept"
            reason = f"平均分 {avg_score:.1f} 达到通过标准"
        elif avg_score < 5.0:
            final_decision = "reject"
            reason = f"平均分 {avg_score:.1f} 未达标准"
        else:
            final_decision = "revise"
            reason = "建议修改后重新评审"

        return {
            "decision": final_decision,
            "reason": reason,
            "average_score": round(avg_score, 2),
            "decision_distribution": decision_counts,
            "average_confidence": round(avg_confidence, 2),
        }

    def get_session(self, session_id: str) -> Optional[ReviewSession]:
        """获取评审会话"""
        return self._sessions.get(session_id)


class VotingManager:
    """
    投票模式管理器

    用于决策和排序：
    - 多个Agent投票
    - 支持加权投票
    - 汇总得出结果
    """

    def __init__(self):
        self._sessions: dict[str, VotingSession] = {}
        self._agents: dict[str, "Agent"] = {}

    def register_agent(self, agent: "Agent", weight: float = 1.0) -> None:
        """注册投票Agent"""
        self._agents[agent.id] = agent

    async def create_voting_session(
        self,
        topic: str,
        options: list[dict],
        voters: list[str],
        weights: Optional[dict[str, float]] = None,
    ) -> VotingSession:
        """创建投票会话"""
        session = VotingSession(
            topic=topic,
            options=options,
            voters=voters,
            weights=weights or {v: 1.0 for v in voters},
        )
        self._sessions[session.id] = session
        return session

    async def conduct_voting(
        self,
        session_id: str,
        get_vote: callable,
    ) -> dict[str, Any]:
        """
        进行投票

        Args:
            session_id: 投票会话ID
            get_vote: 获取投票的回调函数
        """
        session = self._sessions.get(session_id)
        if not session:
            return {"error": "投票会话不存在"}

        # 收集投票
        for voter_id in session.voters:
            if voter_id not in self._agents:
                continue

            agent = self._agents[voter_id]

            # 获取投票
            vote = await get_vote(agent, session.topic, session.options)

            session.votes[voter_id] = {
                "selected": vote.get("selected", []),
                "rankings": vote.get("rankings", {}),  # option_id -> rank
                "reasoning": vote.get("reasoning", ""),
                "voted_at": datetime.now().isoformat(),
            }

        # 计算结果
        result = self._tally_votes(session)

        session.status = "closed"
        session.result = result

        return {
            "session_id": session.id,
            "topic": session.topic,
            "voter_count": len(session.votes),
            "result": result,
        }

    def _tally_votes(self, session: VotingSession) -> dict[str, Any]:
        """统计投票"""
        option_scores = {opt.get("id", str(i)): 0.0 for i, opt in enumerate(session.options)}

        for voter_id, vote in session.votes.items():
            weight = session.weights.get(voter_id, 1.0)

            # 统计选择
            for selected_id in vote.get("selected", []):
                if selected_id in option_scores:
                    option_scores[selected_id] += weight

            # 统计排名（排名越高分数越高）
            rankings = vote.get("rankings", {})
            total_options = len(session.options)
            for option_id, rank in rankings.items():
                if option_id in option_scores:
                    # 第1名得分最高
                    rank_score = (total_options - rank + 1) * weight * 0.5
                    option_scores[option_id] += rank_score

        # 排序
        sorted_options = sorted(
            option_scores.items(),
            key=lambda x: x[1],
            reverse=True
        )

        return {
            "scores": option_scores,
            "ranking": [{"option_id": oid, "score": score} for oid, score in sorted_options],
            "winner": sorted_options[0][0] if sorted_options else None,
            "winner_score": sorted_options[0][1] if sorted_options else 0,
        }

    def get_session(self, session_id: str) -> Optional[VotingSession]:
        """获取投票会话"""
        return self._sessions.get(session_id)


class CollaborationOrchestrator:
    """
    协作编排器 - 统一管理所有协作模式
    """

    def __init__(self):
        self.discussion_manager = DiscussionManager()
        self.review_manager = ReviewManager()
        self.voting_manager = VotingManager()

    def register_agent(self, agent: "Agent", voting_weight: float = 1.0) -> None:
        """注册Agent到所有管理器"""
        self.discussion_manager.register_agent(agent)
        self.review_manager.register_agent(agent)
        self.voting_manager.register_agent(agent, voting_weight)

    async def start_collaboration(
        self,
        mode: CollaborationMode,
        config: dict[str, Any],
    ) -> dict[str, Any]:
        """
        启动协作

        Args:
            mode: 协作模式
            config: 配置参数

        Returns:
            协作结果
        """
        if mode == CollaborationMode.DISCUSSION:
            return await self._start_discussion(config)
        elif mode == CollaborationMode.REVIEW:
            return await self._start_review(config)
        elif mode == CollaborationMode.VOTING:
            return await self._start_voting(config)
        else:
            return {"error": f"不支持的协作模式: {mode}"}

    async def _start_discussion(self, config: dict) -> dict[str, Any]:
        """启动讨论"""
        room = await self.discussion_manager.create_discussion(
            topic=config.get("topic", ""),
            participants=config.get("participants", []),
            initial_content=config.get("initial_content", {}),
            max_rounds=config.get("max_rounds", 5),
        )

        # 实际讨论需要通过回调获取响应
        # 这里返回讨论室信息，由Coordinator负责驱动讨论
        return {
            "mode": "discussion",
            "room_id": room.id,
            "status": "created",
            "participants": room.participants,
        }

    async def _start_review(self, config: dict) -> dict[str, Any]:
        """启动评审"""
        session = await self.review_manager.create_review_session(
            subject=config.get("subject", {}),
            subject_type=config.get("subject_type", "general"),
            reviewers=config.get("reviewers", []),
        )

        return {
            "mode": "review",
            "session_id": session.id,
            "status": "created",
            "reviewers": session.reviewers,
        }

    async def _start_voting(self, config: dict) -> dict[str, Any]:
        """启动投票"""
        session = await self.voting_manager.create_voting_session(
            topic=config.get("topic", ""),
            options=config.get("options", []),
            voters=config.get("voters", []),
            weights=config.get("weights"),
        )

        return {
            "mode": "voting",
            "session_id": session.id,
            "status": "created",
            "voters": session.voters,
        }


# 全局协作编排器实例
_collaboration_orchestrator: Optional[CollaborationOrchestrator] = None


def get_collaboration_orchestrator() -> CollaborationOrchestrator:
    """获取全局协作编排器"""
    global _collaboration_orchestrator
    if _collaboration_orchestrator is None:
        _collaboration_orchestrator = CollaborationOrchestrator()
    return _collaboration_orchestrator
