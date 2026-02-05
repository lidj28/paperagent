"""MCP 工具命名规范

对齐 Cherry Studio 的工具命名规范:
- 格式: mcp__{server}__{tool}
- 双下划线分隔
- 服务器名和工具名使用 camelCase
- 最大长度 63 字符 (JS 标识符安全)
- 碰撞检测自动追加数字后缀
"""

import re
from typing import Optional, Set, Tuple

# 最大工具名长度（JS 标识符安全）
MAX_TOOL_NAME_LENGTH = 63

# MCP 工具名前缀和分隔符
MCP_PREFIX = "mcp__"
MCP_DELIMITER = "__"


def to_camel_case(s: str) -> str:
    """将字符串转换为 camelCase（对齐 Cherry Studio）

    - 先转小写，再按非字母数字分隔并进行首字母大写
    - 移除所有非 ASCII 字符
    - 如果结果不是合法 JS 标识符开头，自动加下划线

    Args:
        s: 输入字符串

    Returns:
        camelCase 格式字符串
    """
    if not s:
        return ""

    result = s.strip().lower()
    result = re.sub(r"[^a-z0-9]+(.)", lambda m: m.group(1).upper(), result)
    result = re.sub(r"[^a-zA-Z0-9]", "", result)

    if result and not re.match(r"^[a-zA-Z_]", result):
        result = "_" + result

    return result


def _truncate_to_length(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    return value[:max_length].rstrip("_")


def build_mcp_tool_name(
    server_name: Optional[str],
    tool_name: str,
    *,
    prefix: str = "",
    delimiter: str = "_",
    max_length: Optional[int] = None,
    existing_names: Optional[Set[str]] = None,
) -> str:
    """构建工具名称（对齐 Cherry Studio 的 buildMcpToolName）

    Args:
        server_name: 服务器名称（可选）
        tool_name: 工具名称
        prefix: 前缀（如 mcp__）
        delimiter: 分隔符（如 _ 或 __）
        max_length: 最大长度（可选）
        existing_names: 已存在名称集合（用于碰撞检测）

    Returns:
        唯一的工具名称
    """
    server_part = to_camel_case(server_name) if server_name else ""
    tool_part = to_camel_case(tool_name)
    base_name = (
        f"{prefix}{server_part}{delimiter}{tool_part}"
        if server_part
        else f"{prefix}{tool_part}"
    )

    if max_length:
        base_name = _truncate_to_length(base_name, max_length)

    if existing_names is None:
        return base_name

    name = base_name
    counter = 1
    while name in existing_names:
        suffix = str(counter)
        if max_length:
            truncated_base = _truncate_to_length(base_name, max_length - len(suffix))
        else:
            truncated_base = base_name
        name = f"{truncated_base}{suffix}"
        counter += 1

    existing_names.add(name)
    return name


def generate_mcp_tool_name(
    server_name: str,
    tool_name: str,
    existing_names: Optional[Set[str]] = None,
) -> str:
    """生成 MCP 工具名称（mcp__{server}__{tool}）"""
    return build_mcp_tool_name(
        server_name,
        tool_name,
        prefix=MCP_PREFIX,
        delimiter=MCP_DELIMITER,
        max_length=MAX_TOOL_NAME_LENGTH,
        existing_names=existing_names,
    )


def parse_mcp_tool_name(full_name: str) -> Tuple[str, str]:
    """解析 MCP 工具名称

    Args:
        full_name: 完整工具名称 (mcp__{server}__{tool})

    Returns:
        (server_camel, tool_camel) 元组

    Raises:
        ValueError: 如果格式无效

    Examples:
        >>> parse_mcp_tool_name("mcp__playwright__browserSnapshot")
        ('playwright', 'browserSnapshot')
    """
    if not full_name.startswith(MCP_PREFIX):
        raise ValueError(f"Invalid MCP tool name (missing prefix): {full_name}")

    rest = full_name[len(MCP_PREFIX) :]
    parts = rest.split(MCP_DELIMITER, 1)

    if len(parts) != 2:
        raise ValueError(f"Invalid MCP tool name format: {full_name}")

    server_part, tool_part = parts
    if not server_part or not tool_part:
        raise ValueError(f"Empty server or tool name: {full_name}")

    return server_part, tool_part


def is_mcp_tool_name(name: str) -> bool:
    """检查名称是否为 MCP 工具名格式

    Args:
        name: 工具名称

    Returns:
        True 如果是 mcp__{server}__{tool} 格式
    """
    if not name.startswith(MCP_PREFIX):
        return False

    rest = name[len(MCP_PREFIX) :]
    parts = rest.split(MCP_DELIMITER, 1)

    return len(parts) == 2 and all(parts)


__all__ = [
    "MAX_TOOL_NAME_LENGTH",
    "MCP_PREFIX",
    "MCP_DELIMITER",
    "to_camel_case",
    "build_mcp_tool_name",
    "generate_mcp_tool_name",
    "parse_mcp_tool_name",
    "is_mcp_tool_name",
]
