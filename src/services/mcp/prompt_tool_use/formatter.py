"""Tool Use Result Formatter

Formats tool execution results as XML for injection into conversation.
"""

import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


def format_tool_result(
    name: str,
    result: Any,
    summary: Optional[str] = None,
    truncate_at: int = 50000,
) -> str:
    """Format a successful tool result as XML

    Args:
        name: Tool name
        result: Tool execution result
        summary: Optional summary for large results
        truncate_at: Maximum result length before truncation

    Returns:
        XML formatted result string
    """
    # Convert result to string
    if isinstance(result, str):
        result_str = result
    else:
        try:
            result_str = json.dumps(result, ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            result_str = str(result)

    # Truncate if too long
    if len(result_str) > truncate_at:
        result_str = result_str[:truncate_at] + f"\n... (truncated, {len(result_str)} chars total)"
        if summary:
            result_str = f"{summary}\n\n{result_str}"

    # Escape XML special characters in result
    result_str = _escape_xml(result_str)

    return f"""<tool_use_result>
  <name>{name}</name>
  <result>{result_str}</result>
</tool_use_result>"""


def format_tool_error(name: str, error: str) -> str:
    """Format a tool error as XML

    Args:
        name: Tool name
        error: Error message

    Returns:
        XML formatted error string
    """
    error_escaped = _escape_xml(error)

    return f"""<tool_use_result>
  <name>{name}</name>
  <error>{error_escaped}</error>
</tool_use_result>"""


def format_tools_prompt(tools: list[dict]) -> str:
    """Format tool definitions for system prompt injection

    This generates a description of available tools that can be
    injected into the system prompt for LLMs that don't support
    native tool calling.

    Args:
        tools: List of tool definitions with name, description, input_schema

    Returns:
        Formatted tools description for system prompt
    """
    if not tools:
        return ""

    lines = [
        "You have access to the following tools. To use a tool, respond with XML in this format:",
        "",
        "<tool_use>",
        "  <name>tool_name</name>",
        "  <arguments>{\"param1\": \"value1\"}</arguments>",
        "</tool_use>",
        "",
        "Available tools:",
        "",
    ]

    for tool in tools:
        name = tool.get("name", "unknown")
        description = tool.get("description", "No description")
        schema = tool.get("input_schema", {})

        lines.append(f"### {name}")
        lines.append(f"{description}")
        lines.append("")

        # Add parameters
        properties = schema.get("properties", {})
        required = set(schema.get("required", []))

        if properties:
            lines.append("Parameters:")
            for param_name, param_info in properties.items():
                param_type = param_info.get("type", "any")
                param_desc = param_info.get("description", "")
                is_required = param_name in required
                req_str = " (required)" if is_required else ""

                lines.append(f"- {param_name} ({param_type}){req_str}: {param_desc}")
            lines.append("")

    lines.append(
        "Important: After using a tool, wait for the result before responding. "
        "The result will be provided in <tool_use_result> tags."
    )

    return "\n".join(lines)


def format_multi_tool_results(results: list[tuple[str, Any, Optional[str]]]) -> str:
    """Format multiple tool results

    Args:
        results: List of (name, result, error) tuples.
                 If error is not None, formats as error.

    Returns:
        Combined XML results
    """
    formatted = []

    for name, result, error in results:
        if error:
            formatted.append(format_tool_error(name, error))
        else:
            formatted.append(format_tool_result(name, result))

    return "\n\n".join(formatted)


def _escape_xml(text: str) -> str:
    """Escape XML special characters

    Args:
        text: Text to escape

    Returns:
        XML-safe text
    """
    return (
        text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _unescape_xml(text: str) -> str:
    """Unescape XML special characters

    Args:
        text: XML-escaped text

    Returns:
        Original text
    """
    return (
        text
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&apos;", "'")
        .replace("&amp;", "&")
    )
