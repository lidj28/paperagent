"""联网搜索设置路由

GET  /api/web-search/config — 读取配置 + 提供商元数据 + 内置白名单
PUT  /api/web-search/config — 保存配置（部分字段），保存即生效
POST /api/web-search/test   — 用指定/已存配置实测一次搜索
"""
import logging
import sqlite3
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.services.web_search import PROVIDERS, get_web_search_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/web-search", tags=["web-search"])


class WebSearchConfigUpdate(BaseModel):
    provider: Optional[str] = None
    api_keys: Optional[dict[str, str]] = None
    max_results: Optional[int] = Field(None, strict=True, ge=1, le=10)
    fetch_url_enabled: Optional[bool] = None
    domain_policy: Optional[str] = None
    custom_whitelist: Optional[list[str]] = None
    domain_blacklist: Optional[list[str]] = None


class WebSearchTestRequest(BaseModel):
    provider: Optional[str] = None
    api_key: Optional[str] = None
    query: Optional[str] = None


def _config_payload() -> dict:
    from src.services.tools import OFFICIAL_DOMAIN_WHITELIST

    service = get_web_search_service()
    config = service.get_config()
    return {
        "success": True,
        "config": {**config, "api_keys": {}},
        "providers": [
            {
                "id": p.id,
                "name": p.name,
                "requiresKey": p.requires_key,
                "hasKey": bool(config["api_keys"].get(p.id)) if p.requires_key else True,
            }
            for p in PROVIDERS.values()
        ],
        "builtinWhitelist": sorted(OFFICIAL_DOMAIN_WHITELIST),
    }


@router.get("/config")
async def get_config():
    """获取联网搜索配置"""
    return _config_payload()


@router.put("/config")
async def update_config(request: WebSearchConfigUpdate):
    """保存联网搜索配置（部分更新）"""
    patch = {k: v for k, v in request.model_dump().items() if v is not None}
    if not patch:
        raise HTTPException(status_code=400, detail="No config fields provided")

    try:
        get_web_search_service().save_config(patch)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except sqlite3.Error as e:
        raise HTTPException(status_code=500, detail="联网搜索配置保存失败，请检查本地存储") from e

    # 白名单可能变化，立即失效工具层缓存
    from src.services.tools import invalidate_whitelist_cache
    invalidate_whitelist_cache()

    return _config_payload()


@router.post("/test")
async def test_search(request: WebSearchTestRequest):
    """实测一次搜索（不落库，用于设置页测试按钮）"""
    result = await get_web_search_service().test(
        provider_id=request.provider,
        api_key=request.api_key,
        query=request.query or "arxiv large language model",
    )
    return result
