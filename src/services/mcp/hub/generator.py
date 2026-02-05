"""MCP 工具 → JavaScript 函数生成器

将 MCP 工具的 JSON Schema 转换为带 JSDoc 的 JavaScript async 函数。
参考 Cherry Studio 的 generator.ts 实现。
"""

from typing import Optional

from .types import HubTool
from ..naming import build_mcp_tool_name


def schema_type_to_ts(prop: dict) -> str:
    """将 JSON Schema 类型转换为 TypeScript 类型

    Args:
        prop: JSON Schema 属性定义

    Returns:
        TypeScript 类型字符串

    Examples:
        >>> schema_type_to_ts({"type": "string"})
        'string'
        >>> schema_type_to_ts({"type": "array", "items": {"type": "number"}})
        'number[]'
        >>> schema_type_to_ts({"enum": ["a", "b"]})
        '"a" | "b"'
    """
    t = prop.get("type")
    enum_values = prop.get("enum")

    # 枚举类型
    if enum_values and isinstance(enum_values, list):
        return " | ".join(
            f'"{v}"' if isinstance(v, str) else str(v)
            for v in enum_values
        )

    # 联合类型
    if isinstance(t, list):
        return " | ".join(_primitive_type_to_ts(x) for x in t)

    # 数组类型
    if t == "array":
        items = prop.get("items", {})
        if items:
            return f"{schema_type_to_ts(items)}[]"
        return "unknown[]"

    # 对象类型
    if t == "object":
        return "object"

    # 基本类型
    return _primitive_type_to_ts(t)


def _primitive_type_to_ts(t: Optional[str]) -> str:
    """基本类型映射"""
    mapping = {
        "string": "string",
        "number": "number",
        "integer": "number",
        "boolean": "boolean",
        "null": "null",
    }
    return mapping.get(t, "unknown") if t else "unknown"


def json_schema_to_signature(schema: Optional[dict]) -> str:
    """将 JSON Schema 转换为 TypeScript 风格的参数签名

    Args:
        schema: JSON Schema 对象

    Returns:
        TypeScript 参数签名字符串

    Examples:
        >>> json_schema_to_signature({"properties": {"name": {"type": "string"}}, "required": ["name"]})
        '{ name: string }'
    """
    if not schema or not isinstance(schema, dict):
        return "{}"

    props = schema.get("properties", {})
    if not props:
        return "{}"

    required = schema.get("required", [])
    parts = []

    for key, prop in props.items():
        optional = "" if key in required else "?"
        ts_type = schema_type_to_ts(prop)
        parts.append(f"{key}{optional}: {ts_type}")

    return "{ " + ", ".join(parts) + " }"


def generate_jsdoc(tool: dict, input_schema: Optional[dict], returns: str) -> str:
    """生成 JSDoc 注释

    Args:
        tool: 工具定义（需要 description 字段）
        input_schema: 输入参数的 JSON Schema

    Returns:
        JSDoc 注释字符串
    """
    lines = ["/**"]

    # 描述（只取第一行）
    description = tool.get("description", "")
    if description:
        first_line = description.split("\n")[0].strip()
        if first_line:
            lines.append(f" * {first_line}")

    # 参数
    if input_schema:
        props = input_schema.get("properties", {})
        required = input_schema.get("required", [])

        if props:
            lines.append(" * @param {Object} params")
            for name, prop in props.items():
                is_req = name in required
                ts_type = schema_type_to_ts(prop)
                param_name = f"params.{name}" if is_req else f"[params.{name}]"
                desc = prop.get("description", "").split("\n")[0] if prop.get("description") else ""
                lines.append(f" * @param {{{ts_type}}} {param_name} {desc}")

    lines.append(f" * @returns {{Promise<{returns}>}}")
    lines.append(" */")

    return "\n".join(lines)


def generate_mcp_tool_function_name(
    server_name: Optional[str],
    tool_name: str,
    existing_names: set[str],
) -> str:
    """生成 Hub 工具函数名（对齐 Cherry Studio）"""
    return build_mcp_tool_name(
        server_name,
        tool_name,
        delimiter="_",
        existing_names=existing_names,
    )


def generate_tool_function(tool: dict, existing_names: set[str]) -> HubTool:
    """为单个 MCP 工具生成 HubTool 对象

    Args:
        tool: MCP 工具定义，需要以下字段：
            - server_id: server 唯一标识
            - server_name: server 名称
            - name: 工具名称
            - description: 工具描述
            - input_schema: 输入参数 JSON Schema
        existing_names: 已存在的函数名集合（用于避免冲突）

    Returns:
        HubTool 对象
    """
    server_id = tool.get("server_id", "")
    server_name = tool.get("server_name", "")
    tool_name = tool.get("name", "")
    description = tool.get("description", "")
    input_schema = tool.get("input_schema", {})

    # 生成唯一函数名: serverName_toolName (camelCase)
    function_name = generate_mcp_tool_function_name(server_name, tool_name, existing_names)

    # 生成签名
    signature = json_schema_to_signature(input_schema)

    # 输出 schema
    output_schema = tool.get("output_schema")
    returns = json_schema_to_signature(output_schema) if output_schema is not None else "unknown"

    # 生成 JSDoc
    jsdoc = generate_jsdoc(tool, input_schema, returns)

    # 生成完整的 JS 函数代码
    js_code = f'''{jsdoc}
async function {function_name}(params) {{
  return await __callTool("{function_name}", params);
}}'''

    return HubTool(
        server_id=server_id,
        server_name=server_name,
        tool_name=tool_name,
        function_name=function_name,
        js_code=js_code,
        signature=signature,
        description=description,
        input_schema=input_schema,
        output_schema=output_schema,
        returns=returns,
    )


def generate_tools_code(tools: list[HubTool]) -> str:
    """将多个 HubTool 合并为完整的 JS 代码

    Args:
        tools: HubTool 对象列表

    Returns:
        合并后的 JS 代码字符串
    """
    if not tools:
        return "// No tools available"

    header = f"// {len(tools)} tool(s). ALWAYS use: const r = await ToolName({{...}}); return r;"
    code = "\n\n".join(t.js_code for t in tools)

    return header + "\n\n" + code


__all__ = [
    "schema_type_to_ts",
    "json_schema_to_signature",
    "generate_jsdoc",
    "generate_mcp_tool_function_name",
    "generate_tool_function",
    "generate_tools_code",
]
