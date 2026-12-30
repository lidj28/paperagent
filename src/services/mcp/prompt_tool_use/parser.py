"""Tool Use XML Parser

Parses <tool_use> XML blocks from LLM responses.
"""

import json
import logging
import re
from dataclasses import dataclass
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

# 宽松兜底：<arguments> 没有闭合就直接 </tool_use>（模型常见笔误），
# 或 arguments 里嵌了未转义的换行 —— 严格模式一律解析失败，
# 结果是这次工具调用凭空消失。
TOOL_USE_LOOSE_PATTERN = re.compile(
    r'<tool_use>\s*'
    r'<name>(.*?)</name>\s*'
    r'<arguments>\s*(.*?)\s*(?:</arguments>\s*)?'
    r'</tool_use>',
    re.DOTALL | re.IGNORECASE
)


#: JSON 里合法的转义只有 \" \\ \/ \b \f \n \r \t \uXXXX；别的反斜杠都是模型
#: 直接写了 LaTeX（\alpha、\sum、\mathbb），严格解析会整块失败。
_INVALID_JSON_ESCAPE = re.compile(r'\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})')

#: 反过来的坑：\tau \times \beta \rho 在 JSON 里是**合法**转义，json.loads
#: 会把它们变成控制符 + 残词（"3.3\times" → "3.3<TAB>imes"），解析不报错、
#: 文本却已经坏了。实测库里 58 条 finding 有 4 条中招。
#: 还原时要把转义字母一起补回去（TAB → "\t"），只补反斜杠会丢掉那个 t。
_ESCAPE_LETTER = {'\t': 't', '\r': 'r', '\x08': 'b', '\x0c': 'f', '\x0b': 'v'}

#: TAB / CR 有正当用途，只在「紧跟字母、且不在行首」时才判定为坏掉的 LaTeX ——
#: 代码参数里的缩进 TAB 总是跟在换行或另一个 TAB 后面，因此不会被动到。
#: 已知代价：模型真拿 TAB 当行内分隔符时会被误判，这比 LaTeX 罕见得多。
_MANGLED_AMBIGUOUS = re.compile(r'(?<![\n\r\t\x0b\x0c])[\t\r](?=[a-zA-Z])')
#: BS / VT / FF 在模型写的文本里没有任何正当用途，位置不限一律还原
_MANGLED_ALWAYS = re.compile(r'[\x08\x0b\x0c](?=[a-zA-Z])')


def _unmangle(match: re.Match) -> str:
    ch = match.group(0)
    return '\\' + _ESCAPE_LETTER.get(ch, '')


def _restore_latex_escapes(value: Any) -> Any:
    """把 json.loads 吃掉的 LaTeX 反斜杠还原回去（递归处理容器）"""
    if isinstance(value, str):
        fixed = _MANGLED_ALWAYS.sub(_unmangle, value)
        # 行首的缩进 TAB 要保住，所以先掐掉字符串开头那一个再交给正则
        if fixed[:1] in ('\t', '\r'):
            return fixed[:1] + _MANGLED_AMBIGUOUS.sub(_unmangle, fixed[1:])
        return _MANGLED_AMBIGUOUS.sub(_unmangle, fixed)
    if isinstance(value, dict):
        return {k: _restore_latex_escapes(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_restore_latex_escapes(v) for v in value]
    return value


def _loads_lenient(raw: str) -> Optional[dict]:
    """尽力把模型写的 JSON 读出来

    依次尝试：原样 → 去掉围栏/尾随逗号 → 修 LaTeX 反斜杠 → 截取最外层 {...}。
    还是不行就返回 None，让调用方如实报错，不要静默当成空参数。
    """
    if not raw:
        return {}
    candidates = [raw]

    fenced = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip(), flags=re.I)
    if fenced != raw:
        candidates.append(fenced)

    start, end = raw.find('{'), raw.rfind('}')
    if start >= 0 and end > start:
        candidates.append(raw[start:end + 1])

    for cand in list(candidates):
        candidates.append(re.sub(r',\s*([}\]])', r'\1', cand))

    # 论文分析里模型常在参数里直接写 LaTeX（\alpha、\sum），这在 JSON 里是非法
    # 转义，严格解析会整个调用失败 → 参数全丢。补一遍反斜杠再试。
    for cand in list(candidates):
        repaired = _INVALID_JSON_ESCAPE.sub(r'\\\\', cand)
        if repaired != cand:
            candidates.append(repaired)

    for cand in candidates:
        try:
            parsed = json.loads(cand)
            if isinstance(parsed, dict):
                return _restore_latex_escapes(parsed)
        except json.JSONDecodeError:
            continue
    return None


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

        arguments = _loads_lenient(args_str)
        if arguments is None:
            logger.warning(
                f"Failed to parse tool_use arguments for {name!r}: {args_str[:300]}"
            )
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

    # 宽松兜底：上面三种严格格式都没匹配上时才用，避免把已解析的重复收一遍
    if not calls:
        for match in TOOL_USE_LOOSE_PATTERN.finditer(text):
            name = match.group(1).strip()
            arguments = _loads_lenient(match.group(2).strip())
            if arguments is None:
                logger.warning(
                    f"Loose parse also failed for {name!r}: {match.group(2)[:300]}"
                )
                continue
            logger.info(f"Recovered malformed tool_use block via loose parse: {name}")
            calls.append(ToolUseCall(
                name=name,
                arguments=arguments,
                raw_xml=match.group(0),
                start_index=match.start(),
                end_index=match.end(),
            ))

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
