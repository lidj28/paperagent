"""Skill 数据模型

对齐前端 types/skill.ts 的 Skill 接口，
提供 CRUD 请求模型和 ID 生成。
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
import uuid


def generate_skill_id() -> str:
    return f"skill_{uuid.uuid4().hex[:12]}"


# ==================== Sub-models ====================


class PromptVariable(BaseModel):
    """提示词变量定义"""
    name: str = Field(..., description="变量名 (用于 {{name}} 占位符)")
    label: str = Field(..., description="显示标签")
    type: str = Field("text", description="变量类型: text/number/select/multiline/file/date")
    default: Optional[str] = Field(None, description="默认值")
    description: Optional[str] = Field(None, description="描述/提示")
    required: Optional[bool] = Field(None, description="是否必填")
    options: Optional[list[str]] = Field(None, description="select 类型的选项列表")
    min: Optional[float] = Field(None, description="number 类型的最小值")
    max: Optional[float] = Field(None, description="number 类型的最大值")


# ==================== Skill ====================


class Skill(BaseModel):
    """完整的 Skill 配置"""
    id: str = Field(default_factory=generate_skill_id)
    name: str = Field(..., description="Skill 名称")
    description: str = Field("", description="描述")
    emoji: str = Field("🤖", description="图标 emoji")
    avatar: Optional[str] = Field(None, description="图标标识")
    color: Optional[str] = Field(None, description="自定义颜色")

    # Prompt
    system_prompt: str = Field("", description="系统提示词 (可含 {{variable}})")
    prompt_variables: list[PromptVariable] = Field(default_factory=list, description="提示词变量定义")
    hide_context: bool = Field(False, description="隐藏 Skill 上下文")

    # Model override
    default_model_id: Optional[str] = Field(None, description="默认模型 ID")
    default_provider_id: Optional[str] = Field(None, description="默认提供商 ID")
    temperature: Optional[float] = Field(None, description="温度覆盖")
    max_tokens: Optional[int] = Field(None, description="最大 token 覆盖")
    top_p: Optional[float] = Field(None, description="Top-P 覆盖")
    frequency_penalty: Optional[float] = Field(None, description="频率惩罚")
    presence_penalty: Optional[float] = Field(None, description="存在惩罚")

    # Integration bindings
    tool_ids: list[str] = Field(default_factory=list, description="关联的工具 ID")
    knowledge_base_ids: list[str] = Field(default_factory=list, description="关联的知识库 ID")
    mcp_server_ids: list[str] = Field(default_factory=list, description="MCP 服务器 ID 列表")
    mcp_mode: str = Field("off", description="MCP 模式: off/auto/manual")
    web_search_enabled: bool = Field(False, description="是否启用网页搜索")

    # Context config
    max_context_messages: Optional[int] = Field(None, description="最大上下文消息数")
    context_strategy: str = Field("none", description="上下文策略: none/summarize/sliding_window")
    include_date_time: bool = Field(False, description="是否注入日期时间")
    include_summary: bool = Field(False, description="是否注入摘要")
    context_instructions: Optional[str] = Field(None, description="自定义上下文指令")

    # Output config
    output_format: Optional[str] = Field(None, description="输出格式: text/markdown/json/code")
    output_language: Optional[str] = Field(None, description="输出语言偏好")
    stream_enabled: bool = Field(True, description="是否流式输出")
    show_thinking: bool = Field(False, description="是否展示思考过程")

    # Metadata
    is_system: bool = Field(False, description="是否为系统内置")
    enabled: bool = Field(True, description="是否启用")
    category: str = Field("custom", description="分类")
    tags: list[str] = Field(default_factory=list, description="标签")
    sort_order: int = Field(0, description="排序序号")
    usage_count: int = Field(0, description="使用次数")
    last_used_at: Optional[str] = Field(None, description="最后使用时间")
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: Optional[str] = None

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


# ==================== Request Models ====================


class SkillCreateRequest(BaseModel):
    """创建 Skill 请求"""
    name: str = Field(..., min_length=1, description="名称")
    description: str = Field("", description="描述")
    emoji: str = Field("🤖")
    avatar: Optional[str] = None
    color: Optional[str] = None
    system_prompt: str = Field("")
    prompt_variables: list[PromptVariable] = Field(default_factory=list)
    hide_context: bool = False
    default_model_id: Optional[str] = None
    default_provider_id: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    top_p: Optional[float] = None
    frequency_penalty: Optional[float] = None
    presence_penalty: Optional[float] = None
    tool_ids: list[str] = Field(default_factory=list)
    knowledge_base_ids: list[str] = Field(default_factory=list)
    mcp_server_ids: list[str] = Field(default_factory=list)
    mcp_mode: str = Field("off")
    web_search_enabled: bool = False
    max_context_messages: Optional[int] = None
    context_strategy: str = Field("none")
    include_date_time: bool = False
    include_summary: bool = False
    context_instructions: Optional[str] = None
    output_format: Optional[str] = None
    output_language: Optional[str] = None
    stream_enabled: bool = True
    show_thinking: bool = False
    category: str = Field("custom")
    tags: list[str] = Field(default_factory=list)


class SkillUpdateRequest(BaseModel):
    """更新 Skill 请求（所有字段 Optional）"""
    name: Optional[str] = None
    description: Optional[str] = None
    emoji: Optional[str] = None
    avatar: Optional[str] = None
    color: Optional[str] = None
    system_prompt: Optional[str] = None
    prompt_variables: Optional[list[PromptVariable]] = None
    hide_context: Optional[bool] = None
    default_model_id: Optional[str] = None
    default_provider_id: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    top_p: Optional[float] = None
    frequency_penalty: Optional[float] = None
    presence_penalty: Optional[float] = None
    tool_ids: Optional[list[str]] = None
    knowledge_base_ids: Optional[list[str]] = None
    mcp_server_ids: Optional[list[str]] = None
    mcp_mode: Optional[str] = None
    web_search_enabled: Optional[bool] = None
    max_context_messages: Optional[int] = None
    context_strategy: Optional[str] = None
    include_date_time: Optional[bool] = None
    include_summary: Optional[bool] = None
    context_instructions: Optional[str] = None
    output_format: Optional[str] = None
    output_language: Optional[str] = None
    stream_enabled: Optional[bool] = None
    show_thinking: Optional[bool] = None
    enabled: Optional[bool] = None
    category: Optional[str] = None
    tags: Optional[list[str]] = None
    sort_order: Optional[int] = None
