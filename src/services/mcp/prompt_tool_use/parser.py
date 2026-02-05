"""Tool Use XML Parser

Parses <tool_use> XML blocks from LLM responses.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class ToolUseCall:
    """Represents a parsed tool_use call"""
    name: str
    arguments: dict[str, Any]
    raw_xml: str = ""
    start_index: int = 0
    end_index: int = 0


# Regex patterns for tool_use XML
# Supports both formats:
# 1. <tool_use><name>...</name><arguments>...</arguments></tool_use>
# 2. <tool_use name="...">...</tool_use>

TOOL_USE_FULL_PATTERN = re.compile(
    r'<tool_use>\s*'
    r'<name>(.*?)</name>\s*'
    r'<arguments>(.*?)</arguments>\s*'
    r'</tool_use>',
    re.DOTALL | re.IGNORECASE
)

TOOL_USE_ATTR_PATTERN = re.compile(
    r'<tool_use\s+name=["\']([^"\']+)["\']\s*>'
    r'(.*?)'
    r'</tool_use>',
    re.DOTALL | re.IGNORECASE
)

# Alternative format with JSON object as content
TOOL_USE_JSON_PATTERN = re.compile(
    r'<tool_use>\s*(\{.*?\})\s*</tool_use>',
    re.DOTALL | re.IGNORECASE
)


def parse_tool_use(text: str) -> list[ToolUseCall]:
    """Parse all tool_use blocks from text

    Args:
        text: LLM response text containing tool_use XML blocks

    Returns:
        List of parsed ToolUseCall objects
    """
    calls: list[ToolUseCall] = []

    # Try full format first: <tool_use><name>...</name><arguments>...</arguments></tool_use>
    for match in TOOL_USE_FULL_PATTERN.finditer(text):
        name = match.group(1).strip()
        args_str = match.group(2).strip()

        try:
            arguments = json.loads(args_str) if args_str else {}
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse tool_use arguments: {e}")
            arguments = {}

        calls.append(ToolUseCall(
            name=name,
            arguments=arguments,
            raw_xml=match.group(0),
            start_index=match.start(),
            end_index=match.end(),
        ))

    # Try attribute format: <tool_use name="...">...</tool_use>
    for match in TOOL_USE_ATTR_PATTERN.finditer(text):
        # Skip if overlaps with already parsed calls
        if any(c.start_index <= match.start() < c.end_index for c in calls):
            continue

        name = match.group(1).strip()
        content = match.group(2).strip()

        try:
            arguments = json.loads(content) if content else {}
        except json.JSONDecodeError:
            # Try parsing as key-value pairs
            arguments = _parse_key_value(content)

        calls.append(ToolUseCall(
            name=name,
            arguments=arguments,
            raw_xml=match.group(0),
            start_index=match.start(),
            end_index=match.end(),
        ))

    # Try JSON object format: <tool_use>{"name": "...", "arguments": {...}}</tool_use>
    for match in TOOL_USE_JSON_PATTERN.finditer(text):
        # Skip if overlaps with already parsed calls
        if any(c.start_index <= match.start() < c.end_index for c in calls):
            continue

        try:
            obj = json.loads(match.group(1))
            if isinstance(obj, dict) and "name" in obj:
                name = obj["name"]
                arguments = obj.get("arguments", {})
                if not isinstance(arguments, dict):
                    arguments = {}

                calls.append(ToolUseCall(
                    name=name,
                    arguments=arguments,
                    raw_xml=match.group(0),
                    start_index=match.start(),
                    end_index=match.end(),
                ))
        except json.JSONDecodeError:
            continue

    # Sort by position
    calls.sort(key=lambda c: c.start_index)

    return calls


def parse_single_tool_use(text: str) -> Optional[ToolUseCall]:
    """Parse a single tool_use block from text

    Args:
        text: Text containing exactly one tool_use block

    Returns:
        Parsed ToolUseCall or None if not found
    """
    calls = parse_tool_use(text)
    return calls[0] if calls else None


def _parse_key_value(content: str) -> dict[str, Any]:
    """Parse key-value content as fallback

    Supports formats like:
    key1: value1
    key2: value2
    """
    result: dict[str, Any] = {}
    lines = content.split('\n')

    for line in lines:
        line = line.strip()
        if not line:
            continue

        colon_idx = line.find(':')
        if colon_idx > 0:
            key = line[:colon_idx].strip()
            value = line[colon_idx + 1:].strip()

            # Try to parse value as JSON
            try:
                result[key] = json.loads(value)
            except json.JSONDecodeError:
                # Keep as string
                result[key] = value

    return result


def has_tool_use(text: str) -> bool:
    """Check if text contains any tool_use blocks

    Args:
        text: Text to check

    Returns:
        True if text contains tool_use XML
    """
    return bool(
        TOOL_USE_FULL_PATTERN.search(text) or
        TOOL_USE_ATTR_PATTERN.search(text) or
        TOOL_USE_JSON_PATTERN.search(text)
    )


def remove_tool_use_blocks(text: str) -> str:
    """Remove all tool_use blocks from text

    Args:
        text: Text containing tool_use blocks

    Returns:
        Text with tool_use blocks removed
    """
    # Remove in order of specificity
    text = TOOL_USE_FULL_PATTERN.sub('', text)
    text = TOOL_USE_ATTR_PATTERN.sub('', text)
    text = TOOL_USE_JSON_PATTERN.sub('', text)

    # Clean up extra whitespace
    text = re.sub(r'\n\s*\n', '\n\n', text)
    return text.strip()
