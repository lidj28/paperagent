"""MCP Hub 工具搜索

基于关键词的工具搜索，支持逗号分隔的 OR 查询。
参考 Cherry Studio 的 search.ts 实现。
"""

import re
from typing import Optional

from .types import HubTool, SearchResult
from .generator import generate_tools_code


DEFAULT_LIMIT = 10
MAX_LIMIT = 50


def search_tools(
    tools: list[HubTool],
    query: str,
    limit: int = DEFAULT_LIMIT,
) -> SearchResult:
    """搜索工具

    使用逗号分隔的关键词进行 OR 搜索。
    工具按相关性排序返回。

    Args:
        tools: 所有可用的 HubTool 列表
        query: 搜索查询（逗号分隔的关键词）
        limit: 返回结果数量限制

    Returns:
        SearchResult 包含匹配的工具代码和总数

    Examples:
        >>> result = search_tools(tools, "browser,click", limit=5)
        >>> print(result.total)  # 匹配的工具总数
        3
    """
    effective_limit = min(max(1, limit), MAX_LIMIT)

    # 解析关键词
    keywords = [
        k.strip().lower()
        for k in query.split(",")
        if k.strip()
    ]

    # 如果没有关键词，返回前 N 个工具
    if not keywords:
        sliced = tools[:effective_limit]
        return SearchResult(
            tools=generate_tools_code(sliced),
            total=len(tools),
        )

    # 过滤匹配的工具
    matched_tools = [
        tool for tool in tools
        if _matches_any_keyword(tool, keywords)
    ]

    # 按相关性排序
    ranked_tools = _rank_tools(matched_tools, keywords)

    # 截取限制数量
    sliced = ranked_tools[:effective_limit]

    return SearchResult(
        tools=generate_tools_code(sliced),
        total=len(matched_tools),
    )


def _build_search_text(tool: HubTool) -> str:
    """构建搜索文本

    合并工具的各种名称和描述用于搜索匹配。
    """
    combined_name = f"{tool.server_name}_{tool.tool_name}" if tool.server_name else tool.tool_name

    parts = [
        tool.tool_name,
        tool.function_name,
        tool.server_name,
        combined_name,
        tool.description or "",
        tool.signature,
    ]

    return " ".join(parts)


def _matches_any_keyword(tool: HubTool, keywords: list[str]) -> bool:
    """检查工具是否匹配任意关键词"""
    search_text = _build_search_text(tool).lower()
    return any(keyword in search_text for keyword in keywords)


def _rank_tools(tools: list[HubTool], keywords: list[str]) -> list[HubTool]:
    """按相关性排序工具"""
    scored = [
        (tool, _calculate_score(tool, keywords))
        for tool in tools
    ]

    # 按分数降序排序
    scored.sort(key=lambda x: x[1], reverse=True)

    return [tool for tool, score in scored]


def _calculate_score(tool: HubTool, keywords: list[str]) -> int:
    """计算工具的相关性分数

    评分规则：
    - 工具名完全匹配: +10
    - 工具名前缀匹配: +5
    - 工具名包含: +3
    - server 名完全匹配: +8
    - server 名前缀匹配: +4
    - server 名包含: +2
    - 函数名完全匹配: +10
    - 函数名前缀匹配: +5
    - 函数名包含: +3
    - 描述包含（每次出现）: +1（最多 +3）
    """
    score = 0

    tool_name = tool.tool_name.lower()
    server_name = (tool.server_name or "").lower()
    function_name = tool.function_name.lower()
    description = (tool.description or "").lower()

    for keyword in keywords:
        # 工具名匹配
        if tool_name == keyword:
            score += 10
        elif tool_name.startswith(keyword):
            score += 5
        elif keyword in tool_name:
            score += 3

        # server 名匹配
        if server_name == keyword:
            score += 8
        elif server_name.startswith(keyword):
            score += 4
        elif keyword in server_name:
            score += 2

        # 函数名匹配
        if function_name == keyword:
            score += 10
        elif function_name.startswith(keyword):
            score += 5
        elif keyword in function_name:
            score += 3

        # 描述匹配
        if keyword in description:
            escaped = re.escape(keyword)
            count = len(re.findall(escaped, description))
            score += min(count, 3)

    return score


__all__ = [
    "search_tools",
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
]
