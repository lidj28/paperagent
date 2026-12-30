"""Assistant & Prompt Management 数据模型

提供全局的助手、话题、提示词模板和记忆管理数据模型。
对齐 Cherry Studio 的 Assistant / Topic 概念。
"""

from typing import Optional
from pydantic import AliasChoices, BaseModel, Field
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
    """助手级别设置

    字段名用 camelCase（与 API/前端及 settings_json 存储保持一致）；
    validation_alias 兼容历史 snake_case 存量数据。
    """
    model_config = {"populate_by_name": True}

    contextCount: int = Field(
        5, validation_alias=AliasChoices("contextCount", "context_count"),
        description="包含的历史消息轮数 (Cherry Studio 默认 5)")
    maxTokens: int = Field(
        4096, validation_alias=AliasChoices("maxTokens", "max_tokens"),
        description="最大响应 token 数")
    temperature: float = Field(0.7, description="温度参数")
    streamOutput: bool = Field(
        True, validation_alias=AliasChoices("streamOutput", "stream_output"),
        description="是否流式输出")
    reasoningEffort: Optional[str] = Field(
        None, validation_alias=AliasChoices("reasoningEffort", "reasoning_effort"),
        description="思考强度: off/low/medium/high")
    webSearchEnabled: bool = Field(
        False, validation_alias=AliasChoices("webSearchEnabled", "web_search_enabled"),
        description="是否启用联网搜索")
    knowledgeBaseIds: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("knowledgeBaseIds", "knowledge_base_ids"),
        description="关联知识库 ID 列表")


class AssistantCreateRequest(BaseModel):
    """创建助手请求

    字段名 camelCase（与 service 层/前端一致）；validation_alias 兼容 snake_case。
    """
    model_config = {"populate_by_name": True}

    name: str = Field(..., min_length=1, description="助手名称")
    emoji: str = Field("🤖", description="助手图标")
    description: str = Field("", description="描述")
    systemPrompt: str = Field(
        "", validation_alias=AliasChoices("systemPrompt", "system_prompt"),
        description="系统提示词")
    modelProviderId: Optional[str] = Field(
        None, validation_alias=AliasChoices("modelProviderId", "model_provider_id"))
    modelId: Optional[str] = Field(
        None, validation_alias=AliasChoices("modelId", "model_id"))
    settings: Optional[AssistantSettings] = None
    mcpMode: str = Field(
        "off", validation_alias=AliasChoices("mcpMode", "mcp_mode"))
    mcpServers: list[str] = Field(
        default_factory=list, validation_alias=AliasChoices("mcpServers", "mcp_servers"))
    tags: list[str] = Field(default_factory=list)
    memoryEnabled: bool = Field(
        False, validation_alias=AliasChoices("memoryEnabled", "memory_enabled"))


class AssistantUpdateRequest(BaseModel):
    """更新助手请求（字段名 camelCase，validation_alias 兼容 snake_case）"""
    model_config = {"populate_by_name": True}

    name: Optional[str] = None
    emoji: Optional[str] = None
    description: Optional[str] = None
    systemPrompt: Optional[str] = Field(
        None, validation_alias=AliasChoices("systemPrompt", "system_prompt"))
    modelProviderId: Optional[str] = Field(
        None, validation_alias=AliasChoices("modelProviderId", "model_provider_id"))
    modelId: Optional[str] = Field(
        None, validation_alias=AliasChoices("modelId", "model_id"))
    settings: Optional[AssistantSettings] = None
    mcpMode: Optional[str] = Field(
        None, validation_alias=AliasChoices("mcpMode", "mcp_mode"))
    mcpServers: Optional[list[str]] = Field(
        None, validation_alias=AliasChoices("mcpServers", "mcp_servers"))
    tags: Optional[list[str]] = None
    sortOrder: Optional[int] = Field(
        None, validation_alias=AliasChoices("sortOrder", "sort_order"))
    memoryEnabled: Optional[bool] = Field(
        None, validation_alias=AliasChoices("memoryEnabled", "memory_enabled"))


# ==================== Topic ====================


class TopicCreateRequest(BaseModel):
    """创建话题请求"""
    name: str = Field("New Conversation", description="话题名称")
    prompt_override: Optional[str] = None


class TopicUpdateRequest(BaseModel):
    """更新话题请求"""
    name: Optional[str] = None
    prompt_override: Optional[str] = None
    pinned: Optional[bool] = None


# ==================== Prompt Template ====================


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


class MemoryFactCreateRequest(BaseModel):
    """创建记忆请求"""
    assistantId: Optional[str] = Field(
        None, min_length=1, validation_alias=AliasChoices("assistantId", "assistant_id")
    )
    category: str = Field("preference", description="分类")
    content: str = Field(..., min_length=1, description="内容")
    confidence: float = Field(1.0)


class MemoryFactUpdateRequest(BaseModel):
    """更新记忆请求"""
    category: Optional[str] = None
    content: Optional[str] = None
    confidence: Optional[float] = None
