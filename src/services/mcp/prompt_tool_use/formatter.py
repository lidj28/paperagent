"""Tool Use Result Formatter

Formats tool execution results as XML for injection into conversation.
"""

import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

# === Cherry Studio-aligned Prompt Tool Use templates ===

DEFAULT_SYSTEM_PROMPT = (
    "In this environment you have access to a set of tools you can use to answer the user's question. "
    "You can use one or more tools per message, and will receive the result of that tool use in the user's response. "
    "You use tools step-by-step to accomplish a given task, with each tool use informed by the result of the "
    "previous tool use.\n\n"
    "## Tool Use Formatting\n\n"
    "Tool use is formatted using XML-style tags. The tool name is enclosed in opening and closing tags, and each "
    "parameter is similarly enclosed within its own set of tags. Here's the structure:\n\n"
    "<tool_use>\n"
    "  <name>{tool_name}</name>\n"
    "  <arguments>{json_arguments}</arguments>\n"
    "</tool_use>\n\n"
    "The tool name should be the exact name of the tool you are using, and the arguments should be a JSON object "
    "containing the parameters required by that tool. For example:\n"
    "<tool_use>\n"
    "  <name>search</name>\n"
    "  <arguments>{ \"query\": \"browser,fetch\" }</arguments>\n"
    "</tool_use>\n\n"
    "<tool_use>\n"
    "  <name>exec</name>\n"
    "  <arguments>{ \"code\": \"const page = await CherryBrowser_fetch({ url: \\\"https://example.com\\\" })\\n"
    "return page\" }</arguments>\n"
    "</tool_use>\n\n"
    "The user will respond with the result of the tool use, which should be formatted as follows:\n\n"
    "<tool_use_result>\n"
    "  <name>{tool_name}</name>\n"
    "  <result>{result}</result>\n"
    "</tool_use_result>\n\n"
    "The result should be a string, which can represent a file or any other output type. You can use this result "
    "as input for the next action.\n"
    "For example, if the result of the tool use is an image file, you can use it in the next action like this:\n\n"
    "<tool_use>\n"
    "  <name>image_transformer</name>\n"
    "  <arguments>{\"image\": \"image_1.jpg\"}</arguments>\n"
    "</tool_use>\n\n"
    "Always adhere to this format for the tool use to ensure proper parsing and execution.\n\n"
    "## Tool Use Rules\n"
    "Here are the rules you should always follow to solve your task:\n"
    "1. Always use the right arguments for the tools. Never use variable names as the action arguments, use the value instead.\n"
    "2. Call a tool only when needed: do not call the search agent if you do not need information, try to solve the task yourself.\n"
    "3. If no tool call is needed, just answer the question directly.\n"
    "4. Never re-do a tool call that you previously did with the exact same parameters.\n"
    "5. For tool use, MAKE SURE use XML tag format as shown in the examples above. Do not use any other format.\n\n"
    "{{ TOOLS_INFO }}\n\n"
    "## Response rules\n\n"
    "Respond in the language of the user's query, unless the user instructions specify additional requirements for "
    "the language to be used.\n"
    "Never include tool_use/tool_use_result tags or raw tool outputs (e.g., JSON/code) in your final response unless "
    "the user explicitly asks for them. Use tool results internally and answer concisely in natural language.\n\n"
    "# User Instructions\n"
    "{{ USER_SYSTEM_PROMPT }}\n"
)

DEFAULT_TOOL_USE_EXAMPLES = """
Here are a few examples using notional tools:
---
User: Generate an image of the oldest person in this document.

A: I can use the document_qa tool to find out who the oldest person is in the document.
<tool_use>
  <name>document_qa</name>
  <arguments>{"document": "document.pdf", "question": "Who is the oldest person mentioned?"}</arguments>
</tool_use>

User: <tool_use_result>
  <name>document_qa</name>
  <result>John Doe, a 55 year old lumberjack living in Newfoundland.</result>
</tool_use_result>

A: I can use the image_generator tool to create a portrait of John Doe.
<tool_use>
  <name>image_generator</name>
  <arguments>{"prompt": "A portrait of John Doe, a 55-year-old man living in Canada."}</arguments>
</tool_use>

User: <tool_use_result>
  <name>image_generator</name>
  <result>image.png</result>
</tool_use_result>

A: the image is generated as image.png

---
User: "What is the result of the following operation: 5 + 3 + 1294.678?"

A: I can use the python_interpreter tool to calculate the result of the operation.
<tool_use>
  <name>python_interpreter</name>
  <arguments>{"code": "5 + 3 + 1294.678"}</arguments>
</tool_use>

User: <tool_use_result>
  <name>python_interpreter</name>
  <result>1302.678</result>
</tool_use_result>

A: The result of the operation is 1302.678.

---
User: "Which city has the highest population , Guangzhou or Shanghai?"

A: I can use the search tool to find the population of Guangzhou.
<tool_use>
  <name>search</name>
  <arguments>{"query": "Population Guangzhou"}</arguments>
</tool_use>

User: <tool_use_result>
  <name>search</name>
  <result>Guangzhou has a population of 15 million inhabitants as of 2021.</result>
</tool_use_result>

A: I can use the search tool to find the population of Shanghai.
<tool_use>
  <name>search</name>
  <arguments>{"query": "Population Shanghai"}</arguments>
</tool_use>

User: <tool_use_result>
  <name>search</name>
  <result>26 million (2019)</result>
</tool_use_result>

A: The population of Shanghai is 26 million, while Guangzhou has a population of 15 million. Therefore, Shanghai has the highest population.
""".strip()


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


def format_tools_prompt(
    tools: list[dict],
    user_system_prompt: str = "",
    mcp_mode: Optional[str] = None,
) -> str:
    """Format tool definitions for system prompt injection (Cherry Studio-aligned).

    For Prompt Tool Use (XML format), tool definitions MUST be included in the prompt
    regardless of mcp_mode, since the LLM needs to know what tools are available.
    """
    if not tools:
        return user_system_prompt or ""

    available_tools = _build_available_tools(tools)

    # Always include tool definitions for Prompt Tool Use
    # (mcp_mode distinction only matters for native tool calling)
    tools_info = (
        "\n## Tool Use Examples\n"
        "{{ TOOL_USE_EXAMPLES }}\n\n"
        "## Tool Use Available Tools\n"
        "Above example were using notional tools that might not exist for you. You only have access to these tools:\n"
        "{{ AVAILABLE_TOOLS }}"
    ).replace("{{ TOOL_USE_EXAMPLES }}", DEFAULT_TOOL_USE_EXAMPLES).replace(
        "{{ AVAILABLE_TOOLS }}", available_tools
    )

    return (
        DEFAULT_SYSTEM_PROMPT
        .replace("{{ TOOLS_INFO }}", tools_info)
        .replace("{{ USER_SYSTEM_PROMPT }}", user_system_prompt or "")
    )


def _build_available_tools(tools: list[dict]) -> str:
    available = []
    for tool in tools:
        name = tool.get("name", "unknown")
        description = tool.get("description", "")
        schema = tool.get("input_schema", {})
        schema_json = json.dumps(schema, ensure_ascii=False) if schema else ""
        available.append(
            "\n<tool>\n"
            f"  <name>{name}</name>\n"
            f"  <description>{description}</description>\n"
            "  <arguments>\n"
            f"    {schema_json}\n"
            "  </arguments>\n"
            "</tool>\n"
        )

    return "<tools>\n" + "\n".join(available) + "\n</tools>"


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
