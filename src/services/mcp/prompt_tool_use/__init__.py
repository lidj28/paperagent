"""Prompt Tool Use Plugin

For LLMs that don't support native function/tool calling,
this module provides XML-based tool invocation parsing.

XML Format:
-----------
Request:
<tool_use>
  <name>mcp__playwright__browserSnapshot</name>
  <arguments>{"random": "123"}</arguments>
</tool_use>

Response:
<tool_use_result>
  <name>mcp__playwright__browserSnapshot</name>
  <result>...</result>
</tool_use_result>

Error Response:
<tool_use_result>
  <name>mcp__playwright__browserSnapshot</name>
  <error>Error message here</error>
</tool_use_result>

Usage:
------
from src.services.mcp.prompt_tool_use import (
    parse_tool_use,
    format_tool_result,
    StreamingTagExtractor,
    ToolUseCall,
)

# Parse tool calls from LLM response
calls = parse_tool_use(llm_response_text)
for call in calls:
    result = await execute_tool(call.name, call.arguments)
    formatted = format_tool_result(call.name, result)

# Streaming extraction
extractor = StreamingTagExtractor()
for chunk in llm_stream:
    extractor.feed(chunk)
    for call in extractor.get_completed_calls():
        # Handle completed tool calls
        pass
"""

from src.services.mcp.prompt_tool_use.parser import (
    ToolUseCall,
    parse_tool_use,
    parse_single_tool_use,
)
from src.services.mcp.prompt_tool_use.formatter import (
    format_tool_result,
    format_tool_error,
    format_tools_prompt,
)
from src.services.mcp.prompt_tool_use.extractor import (
    StreamingTagExtractor,
    TagExtractionState,
)

__all__ = [
    # Parser
    "ToolUseCall",
    "parse_tool_use",
    "parse_single_tool_use",
    # Formatter
    "format_tool_result",
    "format_tool_error",
    "format_tools_prompt",
    # Extractor
    "StreamingTagExtractor",
    "TagExtractionState",
]
