"""Assistant & Prompt Management 数据模型

提供全局的助手、话题、提示词模板和记忆管理数据模型。
对齐 Cherry Studio 的 Assistant / Topic 概念。
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
import uuid


def generate_assistant_id() -> str:
    return f"asst_{uuid.uuid4().hex[:12]}"


def generate_topic_id() -> str:
    return f"topic_{uuid.uuid4().hex[:12]}"


def generate_template_id() -> str:
    return f"tmpl_{uuid.uuid4().hex[:8]}"


def generate_memory_id() -> str:
    return f"mem_{uuid.uuid4().hex[:8]}"


def generate_topic_message_id() -> str:
    return f"tmsg_{uuid.uuid4().hex[:8]}"


# ==================== Assistant ====================


class AssistantSettings(BaseModel):
    """助手级别设置"""
    context_count: int = Field(5, description="包含的历史消息轮数 (Cherry Studio 默认 5)")
    max_tokens: int = Field(4096, description="最大响应 token 数")
    temperature: float = Field(0.7, description="温度参数")
    stream_output: bool = Field(True, description="是否流式输出")
    reasoning_effort: Optional[str] = Field(None, description="思考强度: off/low/medium/high")


class Assistant(BaseModel):
    """完整角色配置"""
    id: str = Field(default_factory=generate_assistant_id, description="助手ID")
    name: str = Field(..., description="助手名称")
    emoji: str = Field("🤖", description="助手图标 emoji")
    description: str = Field("", description="助手描述")
    skill_id: Optional[str] = Field(None, description="关联的 Skill ID（配置来源）")
    system_prompt: str = Field("", description="系统提示词（覆盖 Skill 的 prompt）")
    model_provider_id: Optional[str] = Field(None, description="覆盖的 LLM 提供商 ID")
    model_id: Optional[str] = Field(None, description="覆盖的模型 ID")
    settings: AssistantSettings = Field(default_factory=AssistantSettings, description="助手设置")
    mcp_mode: str = Field("off", description="MCP 工具模式: off/auto/manual")
    mcp_servers: list[str] = Field(default_factory=list, description="MCP 服务器列表 (manual 模式)")
    tags: list[str] = Field(default_factory=list, description="标签列表")
    is_built_in: bool = Field(False, description="是否为内置助手")
    is_default: bool = Field(False, description="是否为默认助手")
    sort_order: int = Field(0, description="排序序号")
    memory_enabled: bool = Field(False, description="是否启用跨会话记忆")
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: Optional[datetime] = None

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class AssistantCreateRequest(BaseModel):
    """创建助手请求"""
    name: str = Field(..., min_length=1, description="助手名称")
    emoji: str = Field("🤖", description="助手图标")
    description: str = Field("", description="描述")
    skill_id: Optional[str] = None
    system_prompt: str = Field("", description="系统提示词")
    model_provider_id: Optional[str] = None
    model_id: Optional[str] = None
    settings: Optional[AssistantSettings] = None
    mcp_mode: str = Field("off")
    mcp_servers: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    memory_enabled: bool = False


class AssistantUpdateRequest(BaseModel):
    """更新助手请求"""
    name: Optional[str] = None
    emoji: Optional[str] = None
    description: Optional[str] = None
    skill_id: Optional[str] = None
    system_prompt: Optional[str] = None
    model_provider_id: Optional[str] = None
    model_id: Optional[str] = None
    settings: Optional[AssistantSettings] = None
    mcp_mode: Optional[str] = None
    mcp_servers: Optional[list[str]] = None
    tags: Optional[list[str]] = None
    sort_order: Optional[int] = None
    memory_enabled: Optional[bool] = None


# ==================== Topic ====================


class Topic(BaseModel):
    """助手内的对话话题"""
    id: str = Field(default_factory=generate_topic_id, description="话题ID")
    assistant_id: str = Field(..., description="所属助手ID")
    name: str = Field("New Conversation", description="话题名称")
    prompt_override: Optional[str] = Field(None, description="覆盖助手的系统提示词")
    pinned: bool = Field(False, description="是否置顶")
    message_count: int = Field(0, description="消息数量")
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: Optional[datetime] = None

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class TopicCreateRequest(BaseModel):
    """创建话题请求"""
    name: str = Field("New Conversation", description="话题名称")
    prompt_override: Optional[str] = None


class TopicUpdateRequest(BaseModel):
    """更新话题请求"""
    name: Optional[str] = None
    prompt_override: Optional[str] = None
    pinned: Optional[bool] = None


# ==================== Topic Message ====================


class TopicMessage(BaseModel):
    """话题内的消息"""
    id: str = Field(default_factory=generate_topic_message_id, description="消息ID")
    topic_id: str = Field(..., description="所属话题ID")
    role: str = Field(..., description="角色: user/assistant/system")
    content: str = Field(..., description="消息内容")
    blocks: list[dict] = Field(default_factory=list, description="工具调用块")
    timestamp: datetime = Field(default_factory=datetime.now)

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


# ==================== Prompt Template ====================


class PromptTemplate(BaseModel):
    """全局提示词模板"""
    id: str = Field(default_factory=generate_template_id, description="模板ID")
    title: str = Field(..., description="模板标题")
    content: str = Field(..., description="提示词内容")
    category: str = Field("Custom", description="分类")
    icon: str = Field("edit_note", description="图标名称")
    is_built_in: bool = Field(False, description="是否为内置模板")
    sort_order: int = Field(0, description="排序序号")
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: Optional[datetime] = None

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class PromptTemplateCreateRequest(BaseModel):
    """创建提示词模板请求"""
    title: str = Field(..., min_length=1, description="标题")
    content: str = Field(..., min_length=1, description="内容")
    category: str = Field("Custom", description="分类")
    icon: str = Field("edit_note", description="图标")


class PromptTemplateUpdateRequest(BaseModel):
    """更新提示词模板请求"""
    title: Optional[str] = None
    content: Optional[str] = None
    category: Optional[str] = None
    icon: Optional[str] = None
    sort_order: Optional[int] = None


# ==================== Memory ====================


class MemoryFact(BaseModel):
    """跨会话记忆事实"""
    id: str = Field(default_factory=generate_memory_id, description="记忆ID")
    assistant_id: Optional[str] = Field(None, description="所属助手ID (None=全局)")
    category: str = Field("preference", description="分类: preference/fact/instruction/style")
    content: str = Field(..., description="记忆内容")
    source_topic_id: Optional[str] = Field(None, description="来源话题ID")
    source_message_id: Optional[str] = Field(None, description="来源消息ID")
    confidence: float = Field(1.0, description="置信度 0-1")
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: Optional[datetime] = None

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class MemoryFactCreateRequest(BaseModel):
    """创建记忆请求"""
    assistant_id: Optional[str] = None
    category: str = Field("preference", description="分类")
    content: str = Field(..., min_length=1, description="内容")
    confidence: float = Field(1.0)


class MemoryFactUpdateRequest(BaseModel):
    """更新记忆请求"""
    category: Optional[str] = None
    content: Optional[str] = None
    confidence: Optional[float] = None
