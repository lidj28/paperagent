"""
Workflow Engine Module

提供 YAML 配置化的工作流引擎，支持：
- 声明式工作流定义
- 自动协作模式触发
- 质量门控集成
- 条件分支和错误处理
"""
from pathlib import Path

from src.workflows.engine import (
    WorkflowEngine,
    WorkflowDefinition,
    WorkflowStep,
    WorkflowContext,
    StepType,
    CollaborationType,
    TriggerCondition,
    CollaborationTrigger,
    get_workflow_engine,
)

# 工作流目录
WORKFLOWS_DIR = Path(__file__).parent


def load_builtin_workflows(engine: WorkflowEngine | None = None) -> list[WorkflowDefinition]:
    """
    加载内置工作流

    Args:
        engine: 工作流引擎实例，不传则使用全局实例

    Returns:
        加载的工作流定义列表
    """
    engine = engine or get_workflow_engine()
    return engine.load_workflows_from_dir(WORKFLOWS_DIR)


__all__ = [
    # Engine
    "WorkflowEngine",
    "get_workflow_engine",
    # Definitions
    "WorkflowDefinition",
    "WorkflowStep",
    "WorkflowContext",
    # Enums
    "StepType",
    "CollaborationType",
    "TriggerCondition",
    "CollaborationTrigger",
    # Helpers
    "load_builtin_workflows",
    "WORKFLOWS_DIR",
]
