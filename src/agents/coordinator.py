"""Coordinator Agent - 协调者，负责任务调度和Agent管理"""
import asyncio
from datetime import datetime
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole, AgentState
from src.models.message import AgentMessage, MessageType, Task, TaskStatus


class Coordinator(Agent):
    """
    Coordinator Agent - 系统协调中心

    职责：
    1. 管理所有Agent的生命周期
    2. 分配和调度任务
    3. 路由Agent之间的消息
    4. 监控系统状态
    5. 处理错误和异常
    """

    def __init__(self, config: Optional[AgentConfig] = None):
        super().__init__(
            agent_id="coordinator_main",
            role=AgentRole.COORDINATOR,
            config=config,
        )
        self._agents: dict[str, Agent] = {}
        self._task_queue: asyncio.Queue[Task] = asyncio.Queue()
        self._active_tasks: dict[str, Task] = {}
        self._completed_tasks: list[Task] = []

    @property
    def system_prompt(self) -> str:
        return """你是PaperAgent系统的协调者(Coordinator)。

你的职责：
1. 接收用户请求，分解为子任务
2. 将任务分配给合适的Agent
3. 监控任务执行进度
4. 协调Agent之间的协作
5. 汇总结果返回给用户

原则：
- 确保任务分配合理，发挥每个Agent的专长
- 质量优先：重要结果需要经过Critic审核
- 及时响应：异常情况快速处理
"""

    def register_agent(self, agent: Agent) -> None:
        """Register an agent with the coordinator"""
        self._agents[agent.id] = agent
        agent.set_coordinator(self)

    def unregister_agent(self, agent_id: str) -> None:
        """Unregister an agent"""
        if agent_id in self._agents:
            del self._agents[agent_id]

    def get_agent(self, agent_id: str) -> Optional[Agent]:
        """Get agent by ID"""
        return self._agents.get(agent_id)

    def get_agents_by_role(self, role: AgentRole) -> list[Agent]:
        """Get all agents with a specific role"""
        return [a for a in self._agents.values() if a.role == role]

    async def route_message(self, message: AgentMessage) -> None:
        """Route a message to target agent(s)"""
        targets = message.to_agent if isinstance(message.to_agent, list) else [message.to_agent]

        for target in targets:
            # Handle role-based routing
            if target in [r.value for r in AgentRole]:
                role = AgentRole(target)
                agents = self.get_agents_by_role(role)
                if agents:
                    # Send to first available agent of that role
                    await agents[0].receive_message(message)
            elif target in self._agents:
                await self._agents[target].receive_message(message)

    async def assign_task(
        self,
        task: Task,
        agent_id: Optional[str] = None,
        agent_role: Optional[AgentRole] = None,
    ) -> str:
        """Assign a task to an agent"""
        target_agent = None

        if agent_id:
            target_agent = self.get_agent(agent_id)
        elif agent_role:
            agents = self.get_agents_by_role(agent_role)
            # Select idle agent or one with smallest queue
            idle_agents = [a for a in agents if a.state == AgentState.IDLE]
            target_agent = idle_agents[0] if idle_agents else (agents[0] if agents else None)

        if not target_agent:
            raise ValueError(f"No available agent for task {task.id}")

        task.assigned_to = target_agent.id
        task.assigned_by = self.id
        task.assigned_at = datetime.now()

        self._active_tasks[task.id] = task

        # Send task assignment message
        await target_agent.receive_message(AgentMessage(
            from_agent=self.id,
            to_agent=target_agent.id,
            message_type=MessageType.TASK_ASSIGN,
            content={"task": task.model_dump()},
            task_id=task.id,
        ))

        return task.id

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process a coordination task"""
        # Coordinator handles meta-tasks like workflow orchestration
        task_type = task.input_data.get("type", "unknown")

        if task_type == "daily_crawl":
            return await self._run_daily_crawl(task)
        elif task_type == "analyze_paper":
            return await self._run_paper_analysis(task)
        elif task_type == "generate_report":
            return await self._run_report_generation(task)

        return {"status": "unknown_task_type", "type": task_type}

    async def _run_daily_crawl(self, task: Task) -> dict[str, Any]:
        """Orchestrate daily paper crawl workflow"""
        results = {"papers_found": 0, "sources_checked": []}

        # 1. Dispatch to all crawler agents
        crawlers = self.get_agents_by_role(AgentRole.SCOUT)
        for crawler in crawlers:
            crawl_task = Task(
                name="crawl_source",
                description=f"Crawl papers from source",
                assigned_to=crawler.id,
                assigned_by=self.id,
                input_data={"action": "crawl"},
            )
            await self.assign_task(crawl_task, agent_id=crawler.id)

        return results

    async def _run_paper_analysis(self, task: Task) -> dict[str, Any]:
        """Orchestrate paper analysis workflow with quality checks"""
        paper_id = task.input_data.get("paper_id")
        depth = task.input_data.get("depth", "standard")

        # Analysis pipeline with quality control
        pipeline = [
            (AgentRole.READER, "read_paper"),
            (AgentRole.ANALYST, "analyze_technical"),
            (AgentRole.CRITIC, "review_analysis"),   # 质量检验
            (AgentRole.EVALUATOR, "score_paper"),    # 质量检验
        ]

        results = {}
        for role, action in pipeline:
            sub_task = Task(
                name=action,
                description=f"{action} for paper {paper_id}",
                assigned_to="",
                assigned_by=self.id,
                input_data={
                    "paper_id": paper_id,
                    "depth": depth,
                    "previous_results": results,
                },
            )
            await self.assign_task(sub_task, agent_role=role)

        return results

    async def _run_report_generation(self, task: Task) -> dict[str, Any]:
        """Orchestrate report generation with editor review"""
        # Writer generates report, Editor reviews for quality
        pipeline = [
            (AgentRole.WRITER, "generate_report"),
            (AgentRole.EDITOR, "review_report"),    # 质量检验
        ]

        return {"pipeline": [p[0].value for p in pipeline]}

    def get_system_status(self) -> dict[str, Any]:
        """Get overall system status"""
        return {
            "agents": {
                agent_id: agent.get_status()
                for agent_id, agent in self._agents.items()
            },
            "active_tasks": len(self._active_tasks),
            "completed_tasks": len(self._completed_tasks),
            "task_queue_size": self._task_queue.qsize(),
        }

    async def run(self) -> None:
        """Main coordinator loop"""
        while True:
            # Process own message queue
            await self.process_messages()

            # Check for completed tasks
            for task_id, task in list(self._active_tasks.items()):
                if task.status in [TaskStatus.COMPLETED, TaskStatus.FAILED]:
                    self._completed_tasks.append(task)
                    del self._active_tasks[task_id]

            await asyncio.sleep(0.1)
