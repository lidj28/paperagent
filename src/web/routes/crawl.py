"""Crawler Routes

Phase 2 重构：爬取和搜索相关的 API 端点。
"""
from typing import Optional
import uuid

from fastapi import APIRouter, BackgroundTasks

from src.web.request_models import CrawlRequest, SearchRequest
from src.web.helpers import get_storage

router = APIRouter(prefix="/api", tags=["crawler"])


@router.post("/crawl")
async def api_start_crawl(request: CrawlRequest, background_tasks: BackgroundTasks):
    """触发爬取API

    使用 Pydantic 模型验证输入：
    - source: 数据源白名单 (all, arxiv, semantic_scholar, huggingface, papers_with_code, dblp)
    - max_results: 1-100 限制，防止资源耗尽
    """
    from src.web.tasks.crawl import do_crawl_task
    
    task_id = str(uuid.uuid4())[:8]
    background_tasks.add_task(do_crawl_task, task_id, request.source, request.max_results)
    return {"status": "started", "task_id": task_id, "source": request.source, "message": "开始爬取论文..."}


@router.get("/sources")
async def api_get_sources():
    """获取可用的数据源列表"""
    try:
        from src.main import get_system
        system = get_system()
        sources = system.get_available_sources()
        return {
            "sources": sources,
            "default_sources": ["arxiv", "semantic_scholar", "huggingface"],
        }
    except Exception as e:
        # 返回默认数据源列表
        return {
            "sources": [
                {"name": "arxiv", "display_name": "arXiv", "is_available": True},
                {"name": "semantic_scholar", "display_name": "Semantic Scholar", "is_available": True},
                {"name": "huggingface", "display_name": "HuggingFace Papers", "is_available": True},
                {"name": "papers_with_code", "display_name": "Papers With Code", "is_available": True},
                {"name": "dblp", "display_name": "DBLP", "is_available": True},
                {"name": "openreview", "display_name": "OpenReview", "is_available": True},
                {"name": "acl_anthology", "display_name": "ACL Anthology", "is_available": True},
            ],
            "default_sources": ["arxiv", "semantic_scholar", "huggingface"],
            "error": str(e),
        }


@router.get("/crawler/status")
async def api_crawler_status():
    """获取爬虫详细状态"""
    try:
        from src.agents.crawler import create_default_crawler
        crawler = create_default_crawler()

        # 获取所有适配器状态
        adapters_status = []
        for name in crawler.available_sources:
            adapter = crawler.get_adapter(name)
            if adapter:
                adapters_status.append({
                    "name": name,
                    "display_name": getattr(adapter, "display_name", name),
                    "is_available": getattr(adapter, "is_available", True),
                })

        # 获取采集统计
        stats = crawler.get_fetch_stats()

        return {
            "adapters": adapters_status,
            "stats": stats,
            "config": {
                "parallel_fetch": crawler.crawler_config.parallel_fetch,
                "dedup_by_title": crawler.crawler_config.dedup_by_title,
            }
        }
    except Exception as e:
        return {"error": str(e), "adapters": [], "stats": {}}


@router.get("/crawler/cache/stats")
async def api_crawler_cache():
    """获取爬虫缓存状态"""
    storage = get_storage()
    if storage and hasattr(storage, "get_cache_stats"):
        return {"success": True, "stats": storage.get_cache_stats()}
    return {"success": False, "stats": {}}


@router.post("/crawler/cache/clear")
async def api_clear_crawler_cache(source: Optional[str] = None):
    """清除爬虫缓存

    Args:
        source: 只清除指定数据源的缓存，None 清除全部
    """
    try:
        from src.agents.crawler import create_default_crawler
        crawler = create_default_crawler()
        crawler.clear_cache(source)
        return {"success": True, "message": f"缓存已清除: {source or 'all'}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.post("/crawler/cache/cleanup")
async def api_cleanup_cache():
    """清理过期缓存"""
    try:
        from src.agents.crawler import create_default_crawler
        crawler = create_default_crawler()
        cleaned = crawler.cleanup_expired_cache()
        return {"success": True, "cleaned": cleaned}
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.post("/search")
async def api_search_papers(request: SearchRequest, background_tasks: BackgroundTasks):
    """搜索论文API

    使用 Pydantic 模型验证输入：
    - query: 1-500 字符限制
    - sources: 逗号分隔的数据源列表，或 'all'
    - max_results: 1-100 限制
    """
    from src.web.tasks.crawl import do_search_task
    
    task_id = str(uuid.uuid4())[:8]

    # 解析 sources
    source_list = None if request.sources == "all" else [s.strip() for s in request.sources.split(",")]

    background_tasks.add_task(do_search_task, task_id, request.query, source_list, request.max_results)
    return {"status": "started", "task_id": task_id, "query": request.query, "message": "开始搜索论文..."}
