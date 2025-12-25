"""
Workflow Engine (v2.0)

YAML 配置化的工作流引擎，支持：
- 声明式工作流定义
- 自动协作模式触发
- 条件分支
- 错误处理
- 质量门控
"""
import asyncio
import yaml
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional, TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from src.agents.base import Agent
    from src.agents.coordinator import Coordinator


class StepType(str, Enum):
    """步骤类型"""
    TASK = "task"                    # 普通任务
    QUALITY_GATE = "quality_gate"    # 质量门控
    COLLABORATION = "collaboration"  # 协作模式
    CONDITION = "condition"          # 条件分支
    PARALLEL = "parallel"            # 并行组


class CollaborationType(str, Enum):
    """协作类型"""
    DISCUSSION = "discussion"
    REVIEW = "review"
    VOTING = "voting"


class TriggerCondition(str, Enum):
    """协作触发条件"""
    LOW_CONFIDENCE = "low_confidence"      # 置信度低于阈值
    DISAGREEMENT = "disagreement"          # Agent 间存在分歧
    IMPORTANT = "important"                # 重要内容
    EXPLICIT = "explicit"                  # 明确指定


class WorkflowStep(BaseModel):
    """工作流步骤"""
    id: str
    name: str
    type: StepType = StepType.TASK
    agent_role: Optional[str] = None
    action: str = ""
    depends_on: list[str] = Field(default_factory=list)

    # 协作模式配置
    collaboration: Optional[dict] = None

    # 质量门控配置
    quality_gate: Optional[dict] = None

    # 条件配置
    condition: Optional[dict] = None

    # 并行步骤
    parallel_steps: Optional[list[str]] = None

    # 错误处理
    on_error: str = "fail"  # fail, skip, retry, fallback
    retry_count: int = 1
    fallback_step: Optional[str] = None

    # 超时
    timeout_seconds: int = 300

    # 运行时状态
    status: str = "pending"
    result: Optional[dict] = None
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class CollaborationTrigger(BaseModel):
    """协作触发器配置"""
    condition: TriggerCondition
    threshold: float = 0.7
    collaboration_type: CollaborationType
    participants: list[str] = Field(default_factory=list)
    max_rounds: int = 3

    # 触发后的行为
    on_consensus: str = "continue"  # continue, branch
    on_no_consensus: str = "fallback"  # fallback, fail, human_review


class WorkflowDefinition(BaseModel):
    """工作流定义"""
    id: str
    name: str
    description: str = ""
    version: str = "1.0"

    # 触发条件
    trigger: Optional[dict] = None

    # 输入参数定义
    inputs: dict[str, dict] = Field(default_factory=dict)

    # 步骤
    steps: list[WorkflowStep]

    # 协作触发器
    collaboration_triggers: list[CollaborationTrigger] = Field(default_factory=list)

    # 全局错误处理
    on_error: str = "fail"

    # 输出定义
    outputs: list[str] = Field(default_factory=list)


class WorkflowContext(BaseModel):
    """工作流执行上下文"""
    workflow_id: str
    execution_id: str = Field(default_factory=lambda: datetime.now().strftime("%Y%m%d%H%M%S"))
    inputs: dict[str, Any] = Field(default_factory=dict)
    step_results: dict[str, Any] = Field(default_factory=dict)
    variables: dict[str, Any] = Field(default_factory=dict)
    errors: list[dict] = Field(default_factory=list)
    started_at: datetime = Field(default_factory=datetime.now)
    status: str = "running"


class WorkflowEngine:
    """
    工作流引擎

    支持从 YAML 加载工作流定义，执行工作流，自动触发协作模式。
    """

    def __init__(self, coordinator: Optional["Coordinator"] = None):
        self._coordinator = coordinator
        self._workflows: dict[str, WorkflowDefinition] = {}
        self._step_handlers: dict[str, Callable] = {}
        self._running_contexts: dict[str, WorkflowContext] = {}

        # 可观测性服务
        self._observability = None

        # 注册默认步骤处理器
        self._register_default_handlers()

    def _get_observability(self):
        """获取可观测性服务（延迟加载）"""
        if self._observability is None:
            try:
                from src.services.observability import get_observability_service
                self._observability = get_observability_service()
            except ImportError:
                pass
        return self._observability

    def _register_default_handlers(self):
        """注册默认步骤处理器"""
        self._step_handlers = {
            "quality_gate": self._handle_quality_gate,
            "collaboration": self._handle_collaboration,
            "condition": self._handle_condition,
        }

    def set_coordinator(self, coordinator: "Coordinator"):
        """设置协调者"""
        self._coordinator = coordinator

    def register_handler(self, action: str, handler: Callable):
        """注册自定义步骤处理器"""
        self._step_handlers[action] = handler

    def load_workflow(self, path: Path | str) -> WorkflowDefinition:
        """从 YAML 文件加载工作流"""
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"工作流文件不存在: {path}")

        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        workflow = self._parse_workflow(data)
        self._workflows[workflow.id] = workflow
        return workflow

    def load_workflows_from_dir(self, dir_path: Path | str) -> list[WorkflowDefinition]:
        """从目录加载所有工作流"""
        dir_path = Path(dir_path)
        workflows = []

        for yaml_file in dir_path.glob("*.yaml"):
            try:
                workflow = self.load_workflow(yaml_file)
                workflows.append(workflow)
            except Exception as e:
                print(f"加载工作流失败 {yaml_file}: {e}")

        return workflows

    def _parse_workflow(self, data: dict) -> WorkflowDefinition:
        """解析工作流定义"""
        steps = []
        for step_data in data.get("steps", []):
            step = WorkflowStep(
                id=step_data.get("id", step_data.get("name", "")),
                name=step_data.get("name", ""),
                type=StepType(step_data.get("type", "task")),
                agent_role=step_data.get("agent_role"),
                action=step_data.get("action", ""),
                depends_on=step_data.get("depends_on", []),
                collaboration=step_data.get("collaboration"),
                quality_gate=step_data.get("quality_gate"),
                condition=step_data.get("condition"),
                parallel_steps=step_data.get("parallel_steps"),
                on_error=step_data.get("on_error", "fail"),
                retry_count=step_data.get("retry_count", 1),
                fallback_step=step_data.get("fallback_step"),
                timeout_seconds=step_data.get("timeout_seconds", 300),
            )
            steps.append(step)

        # 解析协作触发器
        triggers = []
        for trigger_data in data.get("collaboration_triggers", []):
            trigger = CollaborationTrigger(
                condition=TriggerCondition(trigger_data.get("condition", "explicit")),
                threshold=trigger_data.get("threshold", 0.7),
                collaboration_type=CollaborationType(trigger_data.get("type", "discussion")),
                participants=trigger_data.get("participants", []),
                max_rounds=trigger_data.get("max_rounds", 3),
                on_consensus=trigger_data.get("on_consensus", "continue"),
                on_no_consensus=trigger_data.get("on_no_consensus", "fallback"),
            )
            triggers.append(trigger)

        return WorkflowDefinition(
            id=data.get("id", ""),
            name=data.get("name", ""),
            description=data.get("description", ""),
            version=data.get("version", "1.0"),
            trigger=data.get("trigger"),
            inputs=data.get("inputs", {}),
            steps=steps,
            collaboration_triggers=triggers,
            on_error=data.get("on_error", "fail"),
            outputs=data.get("outputs", []),
        )

    def get_workflow(self, workflow_id: str) -> Optional[WorkflowDefinition]:
        """获取工作流定义"""
        return self._workflows.get(workflow_id)

    def list_workflows(self) -> list[str]:
        """列出所有工作流"""
        return list(self._workflows.keys())

    async def execute(
        self,
        workflow_id: str,
        inputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        执行工作流

        Args:
            workflow_id: 工作流 ID
            inputs: 输入参数

        Returns:
            执行结果
        """
        workflow = self._workflows.get(workflow_id)
        if not workflow:
            return {"error": f"工作流不存在: {workflow_id}"}

        # 创建执行上下文
        context = WorkflowContext(
            workflow_id=workflow_id,
            inputs=inputs or {},
        )
        self._running_contexts[context.execution_id] = context

        # 开始工作流追踪
        obs = self._get_observability()
        if obs:
            obs.start_workflow_trace(
                execution_id=context.execution_id,
                workflow_id=workflow_id,
                workflow_name=workflow.name,
                inputs=inputs or {},
            )

        try:
            # 执行步骤
            result = await self._execute_steps(workflow, context)

            context.status = "completed" if not context.errors else "failed"

            # 完成工作流追踪
            if obs:
                obs.complete_workflow_trace(
                    execution_id=context.execution_id,
                    success=context.status == "completed",
                    outputs=self._collect_outputs(workflow, context),
                )

            return {
                "execution_id": context.execution_id,
                "workflow_id": workflow_id,
                "status": context.status,
                "step_results": context.step_results,
                "errors": context.errors,
                "outputs": self._collect_outputs(workflow, context),
            }

        except Exception as e:
            context.status = "failed"
            context.errors.append({
                "step": "workflow",
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
            })

            # 记录工作流失败
            if obs:
                obs.complete_workflow_trace(
                    execution_id=context.execution_id,
                    success=False,
                    error=str(e),
                )

            return {
                "execution_id": context.execution_id,
                "workflow_id": workflow_id,
                "status": "failed",
                "error": str(e),
                "errors": context.errors,
            }
        finally:
            del self._running_contexts[context.execution_id]

    async def _execute_steps(
        self,
        workflow: WorkflowDefinition,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """执行工作流步骤"""
        pending_steps = {step.id: step for step in workflow.steps}
        completed_steps: set[str] = set()

        while pending_steps:
            # 找出可执行的步骤
            executable = []
            for step_id, step in pending_steps.items():
                if all(dep in completed_steps for dep in step.depends_on):
                    executable.append(step)

            if not executable:
                # 检测循环依赖或无法执行
                remaining = list(pending_steps.keys())
                raise RuntimeError(f"工作流卡住，剩余步骤: {remaining}")

            # 分离并行和串行步骤
            parallel_steps = [s for s in executable if s.parallel_steps]
            serial_steps = [s for s in executable if not s.parallel_steps]

            # 执行并行步骤
            if parallel_steps:
                await asyncio.gather(*[
                    self._execute_step(step, workflow, context)
                    for step in parallel_steps
                ])
                for step in parallel_steps:
                    completed_steps.add(step.id)
                    del pending_steps[step.id]

            # 执行串行步骤
            for step in serial_steps:
                await self._execute_step(step, workflow, context)
                completed_steps.add(step.id)
                del pending_steps[step.id]

                # 检查是否需要触发协作
                await self._check_collaboration_triggers(step, workflow, context)

        return context.step_results

    async def _execute_step(
        self,
        step: WorkflowStep,
        workflow: WorkflowDefinition,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """执行单个步骤"""
        step.status = "running"
        step.started_at = datetime.now()

        # 追踪步骤开始
        obs = self._get_observability()
        if obs:
            obs.track_workflow_step(
                execution_id=context.execution_id,
                step_id=step.id,
                step_name=step.name,
                status="started",
            )

        try:
            # 根据步骤类型选择处理器
            if step.type == StepType.QUALITY_GATE:
                result = await self._handle_quality_gate(step, context)
            elif step.type == StepType.COLLABORATION:
                result = await self._handle_collaboration(step, context)
            elif step.type == StepType.CONDITION:
                result = await self._handle_condition(step, context)
            else:
                result = await self._handle_task(step, context)

            step.status = "completed"
            step.result = result
            context.step_results[step.id] = result

            # 追踪步骤完成
            duration_ms = (datetime.now() - step.started_at).total_seconds() * 1000 if step.started_at else 0
            if obs:
                obs.track_workflow_step(
                    execution_id=context.execution_id,
                    step_id=step.id,
                    step_name=step.name,
                    status="completed",
                    result=result,
                    duration_ms=duration_ms,
                )

            return result

        except Exception as e:
            step.status = "failed"
            step.error = str(e)

            # 追踪步骤失败
            duration_ms = (datetime.now() - step.started_at).total_seconds() * 1000 if step.started_at else 0
            if obs:
                obs.track_workflow_step(
                    execution_id=context.execution_id,
                    step_id=step.id,
                    step_name=step.name,
                    status="failed",
                    error=str(e),
                    duration_ms=duration_ms,
                )

            # 错误处理
            if step.on_error == "skip":
                context.step_results[step.id] = {"skipped": True, "error": str(e)}
                return {"skipped": True}
            elif step.on_error == "retry" and step.retry_count > 0:
                step.retry_count -= 1
                return await self._execute_step(step, workflow, context)
            elif step.on_error == "fallback" and step.fallback_step:
                fallback = next(
                    (s for s in workflow.steps if s.id == step.fallback_step),
                    None
                )
                if fallback:
                    return await self._execute_step(fallback, workflow, context)

            context.errors.append({
                "step": step.id,
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
            })
            raise

        finally:
            step.completed_at = datetime.now()

    async def _handle_task(
        self,
        step: WorkflowStep,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """处理普通任务步骤"""
        if not self._coordinator:
            return {"error": "未设置协调者", "step": step.id}

        # 查找处理该 action 的 Agent
        from src.agents.base import AgentRole

        role = None
        if step.agent_role:
            try:
                role = AgentRole(step.agent_role)
            except ValueError:
                pass

        if role:
            agents = self._coordinator.get_agents_by_role(role)
            if agents:
                # 创建任务
                from src.models.message import Task
                task = Task(
                    name=step.action,
                    description=step.name,
                    assigned_to=agents[0].id,
                    assigned_by=self._coordinator.id,
                    input_data={
                        **context.inputs,
                        "previous_results": context.step_results,
                    },
                )

                # 执行任务
                result = await agents[0].process_task(task)
                return result

        # 检查自定义处理器
        if step.action in self._step_handlers:
            handler = self._step_handlers[step.action]
            return await handler(step, context)

        return {"error": f"未找到步骤处理器: {step.action}"}

    async def _handle_quality_gate(
        self,
        step: WorkflowStep,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """处理质量门控步骤"""
        if not self._coordinator:
            return {"passed": True, "reason": "未设置协调者，跳过质量门控"}

        gate_config = step.quality_gate or {}
        gate_type = gate_config.get("type", "analysis")

        # 收集待检查数据
        data = {}
        for source_step in gate_config.get("data_from", []):
            if source_step in context.step_results:
                data.update(context.step_results[source_step])

        # 执行质量门控
        result = await self._coordinator.run_quality_gate(
            gate_type,
            data,
            context.inputs,
        )

        return result

    async def _handle_collaboration(
        self,
        step: WorkflowStep,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """处理协作模式步骤"""
        if not self._coordinator:
            return {"error": "未设置协调者"}

        collab_config = step.collaboration or {}
        collab_type = collab_config.get("type", "discussion")

        # 构建协作配置
        from src.agents.collaboration import CollaborationMode

        mode = CollaborationMode(collab_type)

        config = {
            "topic": collab_config.get("topic", step.name),
            "participants": collab_config.get("participants", []),
            "max_rounds": collab_config.get("max_rounds", 3),
            "initial_content": {
                "description": f"基于工作流步骤 {step.id} 的协作",
                "previous_results": context.step_results,
            },
        }

        # 如果未指定参与者，自动选择
        if not config["participants"]:
            config["participants"] = self._auto_select_participants(collab_type)

        # 启动协作
        result = await self._coordinator._collaboration.start_collaboration(mode, config)

        # 驱动协作完成
        if collab_type == "discussion" and result.get("room_id"):
            result = await self._coordinator._drive_discussion(result["room_id"])

        return result

    async def _handle_condition(
        self,
        step: WorkflowStep,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """处理条件分支步骤"""
        condition_config = step.condition or {}

        # 获取条件表达式
        expr = condition_config.get("expression", "")

        # 简单的条件评估
        result = self._evaluate_condition(expr, context)

        return {
            "condition": expr,
            "result": result,
            "branch": "then" if result else "else",
        }

    def _evaluate_condition(self, expr: str, context: WorkflowContext) -> bool:
        """评估条件表达式"""
        # 简单的条件评估器
        # 支持: confidence < 0.7, step.result.passed == false, etc.

        try:
            # 构建评估上下文
            eval_ctx = {
                "inputs": context.inputs,
                "results": context.step_results,
                "variables": context.variables,
            }

            # 提取变量引用
            for step_id, result in context.step_results.items():
                if isinstance(result, dict):
                    eval_ctx[step_id] = result

            # 简单条件解析
            if "<" in expr:
                parts = expr.split("<")
                left = self._resolve_value(parts[0].strip(), eval_ctx)
                right = self._resolve_value(parts[1].strip(), eval_ctx)
                return float(left) < float(right)
            elif ">" in expr:
                parts = expr.split(">")
                left = self._resolve_value(parts[0].strip(), eval_ctx)
                right = self._resolve_value(parts[1].strip(), eval_ctx)
                return float(left) > float(right)
            elif "==" in expr:
                parts = expr.split("==")
                left = self._resolve_value(parts[0].strip(), eval_ctx)
                right = self._resolve_value(parts[1].strip(), eval_ctx)
                return str(left).lower() == str(right).lower()

            return bool(self._resolve_value(expr, eval_ctx))

        except Exception:
            return False

    def _resolve_value(self, path: str, ctx: dict) -> Any:
        """解析变量路径"""
        if path.startswith('"') or path.startswith("'"):
            return path.strip('"').strip("'")

        # 处理布尔字面量
        if path.lower() == "true":
            return True
        if path.lower() == "false":
            return False

        try:
            return float(path)
        except ValueError:
            pass

        # 解析点分路径
        parts = path.split(".")
        value = ctx
        for part in parts:
            if isinstance(value, dict) and part in value:
                value = value[part]
            else:
                # 如果路径不包含点且不是上下文中的键，则视为字符串字面量
                if "." not in path:
                    return path
                return None
        return value

    async def _check_collaboration_triggers(
        self,
        step: WorkflowStep,
        workflow: WorkflowDefinition,
        context: WorkflowContext,
    ) -> None:
        """检查是否需要触发协作"""
        if not workflow.collaboration_triggers:
            return

        step_result = context.step_results.get(step.id, {})

        for trigger in workflow.collaboration_triggers:
            should_trigger = False

            if trigger.condition == TriggerCondition.LOW_CONFIDENCE:
                confidence = step_result.get("confidence", 1.0)
                should_trigger = confidence < trigger.threshold

            elif trigger.condition == TriggerCondition.DISAGREEMENT:
                # 检查是否存在分歧
                issues = step_result.get("issues", [])
                should_trigger = any(
                    i.get("type") == "disagreement" for i in issues
                )

            elif trigger.condition == TriggerCondition.IMPORTANT:
                is_important = (
                    context.inputs.get("is_important", False) or
                    step_result.get("is_important", False)
                )
                should_trigger = is_important

            if should_trigger:
                await self._trigger_collaboration(trigger, context)

    async def _trigger_collaboration(
        self,
        trigger: CollaborationTrigger,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """触发协作模式"""
        if not self._coordinator:
            return {"error": "未设置协调者"}

        from src.agents.collaboration import CollaborationMode

        mode = CollaborationMode(trigger.collaboration_type.value)

        config = {
            "topic": f"工作流 {context.workflow_id} 触发的协作",
            "participants": trigger.participants or self._auto_select_participants(
                trigger.collaboration_type.value
            ),
            "max_rounds": trigger.max_rounds,
            "initial_content": {
                "trigger": trigger.condition.value,
                "threshold": trigger.threshold,
                "context": context.step_results,
            },
        }

        result = await self._coordinator._collaboration.start_collaboration(mode, config)

        # 记录到上下文
        context.variables["last_collaboration"] = result

        return result

    def _auto_select_participants(self, collab_type: str) -> list[str]:
        """自动选择协作参与者"""
        if not self._coordinator:
            return []

        from src.agents.base import AgentRole

        # 根据协作类型选择合适的角色
        role_map = {
            "discussion": [AgentRole.READER, AgentRole.ANALYST, AgentRole.CRITIC],
            "review": [AgentRole.CRITIC, AgentRole.ANALYST, AgentRole.EVALUATOR],
            "voting": [AgentRole.ANALYST, AgentRole.CRITIC, AgentRole.EVALUATOR, AgentRole.READER],
        }

        roles = role_map.get(collab_type, [AgentRole.ANALYST, AgentRole.CRITIC])
        participants = []

        for role in roles:
            agents = self._coordinator.get_agents_by_role(role)
            if agents:
                participants.append(agents[0].id)

        return participants

    def _collect_outputs(
        self,
        workflow: WorkflowDefinition,
        context: WorkflowContext,
    ) -> dict[str, Any]:
        """收集工作流输出"""
        outputs = {}

        for output_path in workflow.outputs:
            value = self._resolve_value(output_path, {
                "inputs": context.inputs,
                "results": context.step_results,
                "variables": context.variables,
            })
            if value is not None:
                outputs[output_path] = value

        return outputs


# 全局工作流引擎实例
_workflow_engine: Optional[WorkflowEngine] = None


def get_workflow_engine() -> WorkflowEngine:
    """获取全局工作流引擎"""
    global _workflow_engine
    if _workflow_engine is None:
        _workflow_engine = WorkflowEngine()
    return _workflow_engine
