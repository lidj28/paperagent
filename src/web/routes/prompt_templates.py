"""Prompt Templates Routes - 提示词模板管理 API

提供全局提示词模板库的 CRUD 接口。
"""

from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from src.models.assistant import (
    PromptTemplateCreateRequest,
    PromptTemplateUpdateRequest,
)
from src.services.prompt_library import get_prompt_library_service

router = APIRouter(prefix="/api/prompt-templates", tags=["prompt-templates"])


@router.get("")
async def list_templates(category: Optional[str] = Query(None)):
    """获取提示词模板列表"""
    service = get_prompt_library_service()
    templates = service.list_templates(category)
    return {"success": True, "templates": templates}


@router.post("")
async def create_template(req: PromptTemplateCreateRequest):
    """创建提示词模板"""
    service = get_prompt_library_service()
    template = service.create_template(req.model_dump())
    if not template:
        raise HTTPException(status_code=500, detail="Failed to create template")
    return {"success": True, "template": template}


@router.get("/search")
async def search_templates(q: str = Query("", min_length=0)):
    """搜索提示词模板"""
    service = get_prompt_library_service()
    templates = service.search_templates(q)
    return {"success": True, "templates": templates}


@router.get("/{template_id}")
async def get_template(template_id: str):
    """获取单个模板"""
    service = get_prompt_library_service()
    template = service.get_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"success": True, "template": template}


@router.put("/{template_id}")
async def update_template(template_id: str, req: PromptTemplateUpdateRequest):
    """更新模板"""
    service = get_prompt_library_service()
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    template = service.update_template(template_id, updates)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"success": True, "template": template}


@router.delete("/{template_id}")
async def delete_template(template_id: str):
    """删除模板"""
    service = get_prompt_library_service()
    template = service.get_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    if template.get('isBuiltIn'):
        raise HTTPException(status_code=400, detail="Cannot delete built-in template")

    success = service.delete_template(template_id)
    return {"success": success}
