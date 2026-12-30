"""Knowledge Base Tool for LLM Tool Calling Integration.

Provides a tool definition that LLMs can call to search knowledge bases,
and an execution function that runs the search and formats results.
"""

import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

# Tool name constant
KB_TOOL_NAME = "knowledge_search"

def get_kb_tool_definition(kb_names: Optional[list[str]] = None) -> dict:
    """Return the Claude API format tool definition for knowledge base search.
    
    Args:
        kb_names: Optional list of knowledge base names for the description.
    
    Returns:
        Tool definition dict in Claude API format.
    """
    kb_desc = ""
    if kb_names:
        kb_desc = f" Available knowledge bases: {', '.join(kb_names)}."
    
    return {
        "name": KB_TOOL_NAME,
        "description": (
            f"Search the user's knowledge bases for relevant information.{kb_desc} "
            "Use this tool when the user's question may benefit from knowledge base content, "
            "such as specific facts, references, or domain knowledge. "
            "You can call this tool multiple times with different queries if needed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query to find relevant information in the knowledge bases.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (default: 5, max: 10).",
                },
            },
            "required": ["query"],
        },
    }


async def execute_kb_search(
    knowledge_base_ids: list[str],
    query: str,
    top_k: int = 5,
) -> str:
    """Execute a knowledge base search and return formatted results.
    
    Args:
        knowledge_base_ids: List of KB IDs to search.
        query: Search query string.
        top_k: Number of results per KB.
    
    Returns:
        Formatted string with search results and citations.
    """
    from src.services.knowledge_base import get_knowledge_base_service
    
    kb_service = get_knowledge_base_service()
    top_k = min(max(top_k, 1), 10)
    
    all_results = []
    for kb_id in knowledge_base_ids:
        try:
            # 使用查询改写的多查询检索（如果 KB 启用了 query_rewrite）
            kb_info = kb_service.get_knowledge_base(kb_id)
            kb_name = kb_info.get("name", "Unknown KB") if kb_info else "Unknown KB"
            use_rewrite = kb_info.get("query_rewrite_enabled", True) if kb_info else False

            if use_rewrite:
                results = await kb_service.search_with_rewrite(kb_id, query, top_k=top_k)
            else:
                results = await kb_service.search(kb_id, query, top_k=top_k)
            for r in results:
                item = kb_service.get_item(r.get("item_id", ""))
                source_name = item.get("filename", "未知来源") if item else "未知来源"
                all_results.append({
                    "kb_name": kb_name,
                    "source": source_name,
                    "page": r.get("page"),
                    "content": r["content"],
                    "score": r.get("score", 0),
                })
        except Exception as e:
            logger.warning(f"[KB Tool] Search failed for KB {kb_id}: {e}")
            all_results.append({
                "kb_name": kb_id,
                "source": "error",
                "page": None,
                "content": f"Search error: {str(e)}",
                "score": 0,
            })
    
    if not all_results:
        return "No results found in the knowledge bases for this query."
    
    # Sort by score descending
    all_results.sort(key=lambda x: x.get("score", 0), reverse=True)
    
    # Format results
    parts = []
    for i, r in enumerate(all_results, 1):
        page_info = f", Page {r['page']}" if r.get("page") is not None else ""
        parts.append(
            f"[{i}] Source: {r['source']} (KB: {r['kb_name']}{page_info})\n"
            f"Score: {r['score']:.3f}\n"
            f"{r['content']}"
        )
    
    return "\n\n---\n\n".join(parts)


def is_kb_tool(name: str) -> bool:
    """Check if a tool name is the knowledge base search tool."""
    return name == KB_TOOL_NAME


# 解析 execute_kb_search 的文本结果：
#   [1] Source: xxx (KB: yyy, Page 3)
#   Score: 0.812
#   <正文...>
_CITATION_RE = re.compile(
    r"\[(\d+)\]\s*Source:\s*(?P<source>.*?)\s*\(KB:\s*(?P<kb>[^),]*?)(?:,\s*Page\s*(?P<page>\d+))?\)\s*\n"
    r"Score:\s*(?P<score>[\d.]+)\s*\n"
    r"(?P<content>.*?)(?=\n\n---\n\n\[\d+\]\s*Source:|\Z)",
    re.S,
)


def parse_kb_citations(formatted: str, max_snippet: int = 400) -> list[dict]:
    """把 execute_kb_search / inject_kb_context 的文本结果还原为引用列表。

    供前端"参考来源"面板渲染（source / page / score / snippet）。
    """
    if not formatted:
        return []
    citations: list[dict] = []
    for m in _CITATION_RE.finditer(formatted):
        try:
            score = float(m.group('score'))
        except ValueError:
            score = 0.0
        citations.append({
            "source": (m.group('source') or '').strip() or '未知来源',
            "kb_name": (m.group('kb') or '').strip(),
            "page": int(m.group('page')) if m.group('page') else None,
            "score": score,
            "snippet": (m.group('content') or '').strip()[:max_snippet],
        })
    return citations


# ==================== Prompt Injection Mode ====================

REFERENCE_PROMPT = """请基于以下参考资料回答用户问题。在回答中使用 [1] [2] 等标注引用来源。
如果参考资料不足以回答问题，请说明并基于你的知识补充。

{references}"""


async def inject_kb_context(query: str, base_ids: list[str], top_k: int = 5) -> str:
    """For prompt injection mode: search KB and return formatted context to inject into system prompt.
    
    Args:
        query: User's message to search for.
        base_ids: Knowledge base IDs to search.
        top_k: Max results per KB.
    
    Returns:
        Formatted reference prompt string ready to inject, or empty string if no results.
    """
    results = await execute_kb_search(
        knowledge_base_ids=base_ids,
        query=query,
        top_k=top_k,
    )
    if not results or results == "No results found in the knowledge bases for this query.":
        return ""
    return REFERENCE_PROMPT.format(references=results)
