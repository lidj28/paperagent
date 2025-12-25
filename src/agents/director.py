"""Director Agent - 总监，负责全局决策与资源调配

.. deprecated::
    DirectorAgent 已废弃。其功能已迁移到 Coordinator：
    - 报告审批: Coordinator.approve_report()
    - 异常处理: Coordinator.handle_escalation()
    - 任务优先级: Coordinator.assign_task() 的 priority 参数

    请使用 Coordinator 代替本类。
"""
import warnings
from datetime import datetime
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole, AgentState
from src.models.message import Task, TaskStatus

# 发出废弃警告
warnings.warn(
    "DirectorAgent 已废弃，功能已迁移到 Coordinator。"
    "请改用 Coordinator.approve_report() 和 Coordinator.handle_escalation()。",
    DeprecationWarning,
    stacklevel=2,
)


class DirectorAgent(Agent):
    """
    Director Agent - 系统总监

    职责：
    1. 接收用户指令，进行高层任务分解
    2. 根据任务紧急度和复杂度分配资源
    3. 监控整体进度，处理异常升级
    4. 最终报告的审批发布
    5. 全局策略决策

    类比：研究所所长
    """

    def __init__(self, config: Optional[AgentConfig] = None):
        super().__init__(
            agent_id="director_main",
            role=AgentRole.DIRECTOR,
            config=config,
        )
        self._pending_approvals: list[dict] = []
        self._decisions_made: list[dict] = []

    @property
    def system_prompt(self) -> str:
        return """你是PaperAgent系统的总监(Director)。

你的职责：
1. 战略决策：决定系统的整体方向和优先级
2. 资源调配：根据任务重要性分配计算资源
3. 质量把控：审批重要报告的发布
4. 异常处理：处理需要升级的问题
5. 用户沟通：理解用户需求，转化为系统任务

决策原则：
- 质量优先：宁可慢一点，也要保证分析质量
- 用户价值：始终以用户获取有价值信息为目标
- 资源效率：合理分配有限的API调用资源
- 风险控制：对不确定的结论要明确标注

你需要做出以下类型的决策：
- 任务优先级排序
- 资源分配策略
- 报告发布审批
- 异常情况处理
- 策略调整建议
"""

    async def process_task(self, task: Task) -> dict[str, Any]:
        """处理总监级任务"""
        task_type = task.input_data.get("type", "unknown")

        handlers = {
            "approve_report": self._approve_report,
            "prioritize_tasks": self._prioritize_tasks,
            "allocate_resources": self._allocate_resources,
            "handle_escalation": self._handle_escalation,
            "make_decision": self._make_decision,
            "review_quality": self._review_quality,
        }

        handler = handlers.get(task_type, self._handle_unknown)
        return await handler(task)

    async def _approve_report(self, task: Task) -> dict[str, Any]:
        """审批报告发布"""
        report = task.input_data.get("report", {})
        report_type = report.get("type", "daily")
        quality_score = report.get("quality_score", 0.0)

        # 审批标准
        approval_thresholds = {
            "daily": 0.6,
            "weekly": 0.7,
            "monthly": 0.8,
            "special": 0.85,
        }

        threshold = approval_thresholds.get(report_type, 0.7)
        approved = quality_score >= threshold

        decision = {
            "approved": approved,
            "report_type": report_type,
            "quality_score": quality_score,
            "threshold": threshold,
            "decision_time": datetime.now().isoformat(),
            "notes": self._generate_approval_notes(report, approved),
        }

        self._decisions_made.append({
            "type": "report_approval",
            "decision": decision,
            "timestamp": datetime.now().isoformat(),
        })

        return {
            "status": "approved" if approved else "rejected",
            "decision": decision,
            "confidence": 0.9 if abs(quality_score - threshold) > 0.1 else 0.7,
        }

    def _generate_approval_notes(self, report: dict, approved: bool) -> str:
        """生成审批备注"""
        if approved:
            return "报告质量符合发布标准，批准发布。"
        else:
            return "报告质量未达标准，请修改后重新提交。建议关注：内容完整性、分析深度、表达清晰度。"

    async def _prioritize_tasks(self, task: Task) -> dict[str, Any]:
        """任务优先级排序"""
        tasks_to_prioritize = task.input_data.get("tasks", [])

        prioritized = []
        for t in tasks_to_prioritize:
            priority_score = self._calculate_priority(t)
            prioritized.append({
                "task_id": t.get("id"),
                "original_priority": t.get("priority", 0),
                "calculated_priority": priority_score,
                "factors": self._get_priority_factors(t),
            })

        # 按优先级排序
        prioritized.sort(key=lambda x: x["calculated_priority"], reverse=True)

        return {
            "prioritized_tasks": prioritized,
            "strategy": "quality_first",
            "confidence": 0.85,
        }

    def _calculate_priority(self, task_info: dict) -> float:
        """计算任务优先级分数"""
        base_priority = task_info.get("priority", 5) / 10

        # 紧急度因子
        urgency = task_info.get("urgency", 0.5)

        # 重要性因子
        importance = task_info.get("importance", 0.5)

        # 依赖因子（被其他任务依赖的优先）
        dependents = len(task_info.get("dependents", []))
        dependency_factor = min(dependents * 0.1, 0.3)

        return base_priority * 0.3 + urgency * 0.3 + importance * 0.3 + dependency_factor

    def _get_priority_factors(self, task_info: dict) -> dict:
        """获取影响优先级的因素"""
        return {
            "urgency": task_info.get("urgency", 0.5),
            "importance": task_info.get("importance", 0.5),
            "dependents_count": len(task_info.get("dependents", [])),
            "resource_requirement": task_info.get("resource_requirement", "normal"),
        }

    async def _allocate_resources(self, task: Task) -> dict[str, Any]:
        """资源分配决策"""
        available_resources = task.input_data.get("available_resources", {})
        resource_requests = task.input_data.get("requests", [])

        allocations = []
        remaining = available_resources.copy()

        # 按优先级分配资源
        sorted_requests = sorted(
            resource_requests,
            key=lambda x: x.get("priority", 0),
            reverse=True
        )

        for request in sorted_requests:
            resource_type = request.get("resource_type", "api_calls")
            amount_needed = request.get("amount", 1)

            available = remaining.get(resource_type, 0)
            allocated = min(amount_needed, available)

            allocations.append({
                "request_id": request.get("id"),
                "resource_type": resource_type,
                "requested": amount_needed,
                "allocated": allocated,
                "fulfilled": allocated >= amount_needed,
            })

            remaining[resource_type] = available - allocated

        return {
            "allocations": allocations,
            "remaining_resources": remaining,
            "strategy": "priority_based",
            "confidence": 0.9,
        }

    async def _handle_escalation(self, task: Task) -> dict[str, Any]:
        """处理升级的异常情况"""
        issue = task.input_data.get("issue", {})
        issue_type = issue.get("type", "unknown")
        severity = issue.get("severity", "medium")

        # 根据问题类型决定处理方式
        resolution_strategies = {
            "quality_failure": self._resolve_quality_failure,
            "resource_exhausted": self._resolve_resource_exhaustion,
            "agent_error": self._resolve_agent_error,
            "conflict": self._resolve_conflict,
        }

        resolver = resolution_strategies.get(issue_type, self._default_resolution)
        resolution = await resolver(issue)

        return {
            "issue_type": issue_type,
            "severity": severity,
            "resolution": resolution,
            "escalation_handled": True,
            "confidence": resolution.get("confidence", 0.7),
        }

    async def _resolve_quality_failure(self, issue: dict) -> dict:
        """处理质量问题"""
        return {
            "action": "request_reanalysis",
            "instructions": "请重新分析，提高分析深度和准确性",
            "confidence": 0.8,
        }

    async def _resolve_resource_exhaustion(self, issue: dict) -> dict:
        """处理资源耗尽"""
        return {
            "action": "reduce_scope",
            "instructions": "降低分析深度或减少处理数量",
            "confidence": 0.85,
        }

    async def _resolve_agent_error(self, issue: dict) -> dict:
        """处理Agent错误"""
        return {
            "action": "retry_with_fallback",
            "instructions": "使用备用Agent或简化处理流程重试",
            "confidence": 0.75,
        }

    async def _resolve_conflict(self, issue: dict) -> dict:
        """处理Agent间冲突"""
        return {
            "action": "initiate_discussion",
            "instructions": "启动讨论模式，让相关Agent达成共识",
            "confidence": 0.7,
        }

    async def _default_resolution(self, issue: dict) -> dict:
        """默认处理方式"""
        return {
            "action": "log_and_continue",
            "instructions": "记录问题，继续执行",
            "confidence": 0.6,
        }

    async def _make_decision(self, task: Task) -> dict[str, Any]:
        """通用决策"""
        decision_context = task.input_data.get("context", {})
        options = task.input_data.get("options", [])

        if not options:
            return {
                "decision": None,
                "reason": "无可选项",
                "confidence": 0.0,
            }

        # 评估每个选项
        evaluated_options = []
        for option in options:
            score = self._evaluate_option(option, decision_context)
            evaluated_options.append({
                "option": option,
                "score": score,
            })

        # 选择最高分选项
        best = max(evaluated_options, key=lambda x: x["score"])

        decision = {
            "selected_option": best["option"],
            "score": best["score"],
            "alternatives": [o for o in evaluated_options if o != best],
            "reasoning": self._generate_decision_reasoning(best, decision_context),
        }

        self._decisions_made.append({
            "type": "general_decision",
            "decision": decision,
            "timestamp": datetime.now().isoformat(),
        })

        return {
            "decision": decision,
            "confidence": min(best["score"], 0.95),
        }

    def _evaluate_option(self, option: dict, context: dict) -> float:
        """评估选项"""
        base_score = option.get("estimated_value", 0.5)
        risk = option.get("risk", 0.3)
        cost = option.get("cost", 0.3)

        # 综合评分：价值高、风险低、成本低的选项得分高
        return base_score * 0.5 + (1 - risk) * 0.3 + (1 - cost) * 0.2

    def _generate_decision_reasoning(self, best: dict, context: dict) -> str:
        """生成决策理由"""
        option = best["option"]
        return f"选择「{option.get('name', '未命名')}」，综合评分 {best['score']:.2f}，" \
               f"预期价值较高且风险可控。"

    async def _review_quality(self, task: Task) -> dict[str, Any]:
        """质量抽检"""
        items_to_review = task.input_data.get("items", [])
        sample_size = task.input_data.get("sample_size", 5)

        # 随机抽样
        import random
        sample = random.sample(items_to_review, min(sample_size, len(items_to_review)))

        review_results = []
        for item in sample:
            quality_score = self._assess_quality(item)
            review_results.append({
                "item_id": item.get("id"),
                "quality_score": quality_score,
                "passed": quality_score >= 0.7,
            })

        pass_rate = sum(1 for r in review_results if r["passed"]) / len(review_results) if review_results else 0

        return {
            "review_results": review_results,
            "pass_rate": pass_rate,
            "overall_quality": "acceptable" if pass_rate >= 0.8 else "needs_improvement",
            "confidence": 0.85,
        }

    def _assess_quality(self, item: dict) -> float:
        """评估单项质量"""
        # 基于多个维度评估
        completeness = item.get("completeness", 0.7)
        accuracy = item.get("accuracy", 0.7)
        clarity = item.get("clarity", 0.7)

        return completeness * 0.4 + accuracy * 0.4 + clarity * 0.2

    async def _handle_unknown(self, task: Task) -> dict[str, Any]:
        """处理未知任务类型"""
        return {
            "status": "unknown_task_type",
            "task_type": task.input_data.get("type"),
            "message": "Director无法处理此类任务",
            "confidence": 0.0,
        }

    def get_decisions_history(self, limit: int = 10) -> list[dict]:
        """获取决策历史"""
        return self._decisions_made[-limit:]

    def get_pending_approvals(self) -> list[dict]:
        """获取待审批项"""
        return self._pending_approvals
