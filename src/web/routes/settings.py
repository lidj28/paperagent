"""Settings Routes

Phase 2 重构：从 app.py 提取的设置相关 API 端点。
"""
from fastapi import APIRouter, Request

router = APIRouter(tags=["settings"])





@router.get("/api/settings")
async def api_get_settings():
    """获取设置API"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        scheduler_status = scheduler.get_status()

        return {
            "sources": {
                "arxiv": True,
                "semantic_scholar": True,
                "huggingface": False,
                "dblp": True,
                "openreview": True,
                "acl_anthology": True,
                "cvf": True,
                "papers_with_code": False,
            },
            "scheduler": {
                "crawl_time": "08:00",
                "report_time": "18:00",
                "enabled": scheduler_status.get("running", False),
            },
            "notifications": {
                "email": False,
                "desktop": True,
                "webhook": "",
            },
        }
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/settings")
async def api_save_settings(request: Request):
    """保存设置API"""
    try:
        data = await request.json()

        from src.config import get_settings
        settings = get_settings()

        sources = data.get("sources", {})
        if sources:
            if hasattr(settings, 'crawlers'):
                for source_name, enabled in sources.items():
                    if hasattr(settings.crawlers, source_name):
                        setattr(settings.crawlers, source_name + "_enabled", enabled)

        analysis = data.get("analysis", {})
        if analysis:
            if hasattr(settings, 'analysis'):
                if "default_depth" in analysis:
                    settings.analysis.default_depth = analysis["default_depth"]

        output = data.get("output", {})
        if output:
            if hasattr(settings, 'output'):
                if "default_format" in output:
                    settings.output.default_format = output["default_format"]

        return {"success": True, "message": "设置已保存"}
    except Exception as e:
        return {"success": False, "error": str(e)}
