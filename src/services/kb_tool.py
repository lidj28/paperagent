"""Knowledge Base Tool for LLM Tool Calling Integration.

Provides a tool definition that LLMs can call to search knowledge bases,
and an execution function that runs the search and formats results.
"""

import logging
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
            results = await kb_service.search(kb_id, query, top_k=top_k)
            kb_info = kb_service.get_knowledge_base(kb_id)
            kb_name = kb_info.get("name", "Unknown KB") if kb_info else "Unknown KB"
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
