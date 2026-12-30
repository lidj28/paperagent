"""Skill Tools — .claude/skills/ 技能包的渐进式加载

按 Agent Skills 的三级渐进披露组织：

1. **元数据常驻**：`load_skill` 的工具描述里带一份实时技能目录（名字 + 用途）。
   原生 function calling 走 tools 数组，Prompt Tool Use(XML) 由
   `mcp/prompt_tool_use/formatter.py` 原样渲染进 <description>，两条路都能看到。
2. **按需拉正文**：模型判断某个技能有用时调 `load_skill(name)` 取 SKILL.md 正文。
3. **按需拉参考**：正文指到哪个 references/assets/scripts 文件，就用
   `read_skill_file(skill, path)` 取哪个。

不写死任何任务提示词 —— 用不用、什么时候用，由模型自己判断。

执行出口是 GovernedToolExecutor（见 tools.py `_register_default_tools`），
因此原生工具调用、XML 工具调用（pipeline `_is_builtin_tool` 分支）和论文分析
agent 管道（llm.generate_with_tools）三处共用同一份实现。
"""

import logging
import time
from typing import Optional

from src.services.skills_registry import SkillResourceError, get_skills_registry
from src.services.tools import (
    Tool,
    ToolCategory,
    ToolParameter,
    ToolResult,
    ToolSecurityLevel,
)

logger = logging.getLogger(__name__)

LOAD_SKILL_TOOL_NAME = "load_skill"
READ_SKILL_FILE_TOOL_NAME = "read_skill_file"

# SKILL.md 正文单次上限；XML 侧 format_tool_result 在 50000 字符截断，留出余量
MAX_BODY_CHARS = 40000
# 包内文件单次读取上限
MAX_FILE_CHARS = 30000
# 目录里每个技能的用途摘要长度
CATALOG_DESC_CHARS = 240

# 技能包正文是按 Claude Code 的 Read/Write/Edit/Bash 写的，本系统没有这些工具。
# 这段只说明「怎么在本环境里用这个技能包」，不含任何任务指令。
ENV_NOTE = (
    "本系统的执行环境说明："
    f"包内文件请用 {READ_SKILL_FILE_TOOL_NAME}(skill, path) 读取；"
    "scripts/*.py 可以用 run_skill_script(skill, script, args) 在隔离沙箱中执行"
    "（沙箱有 numpy/scipy/pandas/matplotlib/seaborn，默认禁网，每次执行需用户批准）；"
    "技能正文中提到的 Read/Write/Edit/Bash 等工具本系统没有，"
    "请改用当前可用的工具完成等价步骤。"
)

_LOAD_SKILL_BASE_DESC = (
    "加载一个技能包的完整操作指南（SKILL.md 正文）。"
    "当用户的任务与下列某个技能的适用场景吻合时调用它，"
    "拿到正文后按其中的方法执行；正文会列出可继续读取的参考文件。"
)

_READ_SKILL_FILE_DESC = (
    "读取技能包内的一个文件（references/ 参考资料、assets/ 模板、scripts/ 脚本源码）。"
    f"path 用 {LOAD_SKILL_TOOL_NAME} 返回的资源清单里的相对路径，如 "
    "'references/citation_styles.md'。只有在正文指向某个文件、确实需要其中细节时才调用。"
    "文件过长时会截断并给出 next_offset，用 offset 参数继续读。"
)


def build_catalog_text(names: Optional[list[str]] = None) -> str:
    """渲染技能目录（渐进披露第一级）

    Args:
        names: 限定范围；None = 全部技能

    Returns:
        形如 "\n\n可用技能：\n- name: 用途…" 的文本；无技能时返回空串
    """
    try:
        catalog = get_skills_registry().catalog(names)
    except Exception as e:
        logger.warning(f"[Skill Tool] 读取技能目录失败: {e}")
        return ""

    if not catalog:
        return ""

    lines = ["", "", "可用技能："]
    for item in catalog:
        desc = " ".join((item.get("description") or "").split())
        if len(desc) > CATALOG_DESC_CHARS:
            desc = desc[:CATALOG_DESC_CHARS].rstrip() + "…"
        lines.append(f"- {item['name']}: {desc}")
    return "\n".join(lines)


class LoadSkillTool(Tool):
    """加载技能包正文（渐进披露第二级）"""

    def __init__(self):
        super().__init__(
            name=LOAD_SKILL_TOOL_NAME,
            description=_LOAD_SKILL_BASE_DESC,
            category=ToolCategory.KNOWLEDGE,
            security_level=ToolSecurityLevel.SAFE,
            parameters=[
                ToolParameter(
                    name="name",
                    type="string",
                    description="技能名称，取自工具描述中的可用技能列表，如 'literature-review'",
                ),
            ],
        )

    def to_claude_tool_schema(self) -> dict:
        """描述里附上实时技能目录，让模型知道有哪些技能可选"""
        schema = super().to_claude_tool_schema()
        schema["description"] = _LOAD_SKILL_BASE_DESC + build_catalog_text()
        return schema

    async def execute(self, **kwargs) -> ToolResult:
        start = time.time()
        self._call_count += 1

        name = (kwargs.get("name") or "").strip()
        registry = get_skills_registry()

        if not name:
            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=False, data=None, error="缺少参数 name", execution_time=elapsed
            )

        skill = registry.get_skill(name)
        if not skill:
            available = [s.name for s in registry.list_skills()]
            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=False,
                data=None,
                error=f"技能不存在: {name}。可用技能: {', '.join(available)}",
                execution_time=elapsed,
            )

        body = skill.body or ""
        truncated = len(body) > MAX_BODY_CHARS
        if truncated:
            body = body[:MAX_BODY_CHARS]

        elapsed = time.time() - start
        self._total_time += elapsed
        logger.info(f"[Skill Tool] load_skill: {name} ({len(body)} chars, truncated={truncated})")

        return ToolResult(
            success=True,
            data={
                "skill": skill.name,
                "content": body,
                "truncated": truncated,
                "resources": registry.resource_list(name),
                "usage": ENV_NOTE,
            },
            execution_time=elapsed,
            metadata={"skill": skill.name},
        )


class ReadSkillFileTool(Tool):
    """读取技能包内文件（渐进披露第三级）"""

    def __init__(self):
        super().__init__(
            name=READ_SKILL_FILE_TOOL_NAME,
            description=_READ_SKILL_FILE_DESC,
            category=ToolCategory.KNOWLEDGE,
            security_level=ToolSecurityLevel.SAFE,
            parameters=[
                ToolParameter(
                    name="skill",
                    type="string",
                    description="技能名称，如 'literature-review'",
                ),
                ToolParameter(
                    name="path",
                    type="string",
                    description="技能包内的相对路径，如 'references/database_strategies.md'",
                ),
                ToolParameter(
                    name="offset",
                    type="number",
                    description="起始字符偏移，用于续读被截断的长文件（默认 0）",
                    required=False,
                    default=0,
                ),
            ],
        )

    async def execute(self, **kwargs) -> ToolResult:
        start = time.time()
        self._call_count += 1

        skill_name = (kwargs.get("skill") or "").strip()
        path = (kwargs.get("path") or "").strip()
        try:
            offset = max(0, int(kwargs.get("offset") or 0))
        except (TypeError, ValueError):
            offset = 0

        if not skill_name or not path:
            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=False, data=None, error="缺少参数 skill 或 path", execution_time=elapsed
            )

        registry = get_skills_registry()
        try:
            content, truncated = registry.read_resource(
                skill_name, path, offset=offset, limit=MAX_FILE_CHARS
            )
        except SkillResourceError as e:
            available = registry.resource_list(skill_name)
            elapsed = time.time() - start
            self._total_time += elapsed
            hint = f" 该技能可读文件: {', '.join(available)}" if available else ""
            return ToolResult(
                success=False, data=None, error=f"{e}.{hint}", execution_time=elapsed
            )

        elapsed = time.time() - start
        self._total_time += elapsed
        logger.info(
            f"[Skill Tool] read_skill_file: {skill_name}/{path} "
            f"(offset={offset}, {len(content)} chars, truncated={truncated})"
        )

        return ToolResult(
            success=True,
            data={
                "skill": skill_name,
                "path": path,
                "content": content,
                "truncated": truncated,
                "next_offset": offset + len(content) if truncated else None,
            },
            execution_time=elapsed,
            metadata={"skill": skill_name, "path": path},
        )


def get_skill_tool_definitions(names: Optional[list[str]] = None) -> list[dict]:
    """产出两个技能工具的 Claude 格式定义，供聊天入口注入

    与 `kb_tool.get_kb_tool_definition(kb_names)` 同一角色：只负责"告诉模型有什么"，
    执行仍走 GovernedToolExecutor 里注册的同名工具。

    Args:
        names: 限定目录范围（会话级开关）；None = 全部技能

    Returns:
        [load_skill 定义, read_skill_file 定义]；无可用技能时返回 []

    注意：names 是**目录过滤**而非权限闸门 —— 模型仍可 load_skill 一个不在
    范围内的技能名。会话级开关的定位是"少给点噪音"，不是安全边界。
    """
    catalog_text = build_catalog_text(names)
    if not catalog_text:
        return []

    load_def = LoadSkillTool().to_claude_tool_schema()
    load_def["description"] = _LOAD_SKILL_BASE_DESC + catalog_text
    return [load_def, ReadSkillFileTool().to_claude_tool_schema()]
