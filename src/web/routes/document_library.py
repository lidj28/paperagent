"""Document Library Routes - 文档库分级分类 API

管理 PDF 文档库的文件夹树（分级）与标签（分类）。
"""

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.services.document_library import FolderError, get_document_library_service

router = APIRouter(prefix="/api/document-library", tags=["document-library"])


# ==================== 请求模型 ====================

class CreateFolderRequest(BaseModel):
    name: str
    parent_id: Optional[str] = None
    color: str = ""
    icon: str = ""


class UpdateFolderRequest(BaseModel):
    name: Optional[str] = None
    parent_id: Optional[str] = None
    # 显式移到根级（与"不传 parent_id"区分）
    move_to_root: bool = False
    color: Optional[str] = None
    icon: Optional[str] = None
    sort_order: Optional[int] = None


class ReorderRequest(BaseModel):
    parent_id: Optional[str] = None
    ordered_ids: list[str]


class UpdateDocumentRequest(BaseModel):
    folder_id: Optional[str] = None
    clear_folder: bool = False
    tags: Optional[list[str]] = None
    pinned: Optional[bool] = None
    archived: Optional[bool] = None


class BatchUpdateRequest(BaseModel):
    session_ids: list[str]
    folder_id: Optional[str] = None
    clear_folder: bool = False
    add_tags: Optional[list[str]] = None
    remove_tags: Optional[list[str]] = None
    pinned: Optional[bool] = None
    archived: Optional[bool] = None


class RenameTagRequest(BaseModel):
    old_name: str
    new_name: str


class DeleteTagRequest(BaseModel):
    name: str


class ImportLocalRequest(BaseModel):
    items: list[dict]


# ==================== 文件夹 ====================

@router.get("/tree")
async def get_tree():
    """文件夹树 + 标签统计 + 未分类/归档计数"""
    service = get_document_library_service()
    return {"success": True, **service.list_tree()}


@router.post("/folders")
async def create_folder(req: CreateFolderRequest):
    """新建文件夹"""
    service = get_document_library_service()
    try:
        folder = service.create_folder(req.name, req.parent_id, req.color, req.icon)
    except FolderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"success": True, "folder": folder}


@router.patch("/folders/reorder")
async def reorder_folders(req: ReorderRequest):
    """同层重排序"""
    service = get_document_library_service()
    updated = service.reorder_folders(req.parent_id, req.ordered_ids)
    return {"success": True, "updated": updated}


@router.patch("/folders/{folder_id}")
async def update_folder(folder_id: str, req: UpdateFolderRequest):
    """重命名 / 移动 / 改色 / 排序"""
    service = get_document_library_service()
    try:
        folder = service.update_folder(
            folder_id,
            name=req.name,
            parent_id=req.parent_id,
            move_to_root=req.move_to_root,
            color=req.color,
            icon=req.icon,
            sort_order=req.sort_order,
        )
    except FolderError as e:
        status = 404 if "不存在" in str(e) else 400
        raise HTTPException(status_code=status, detail=str(e))
    return {"success": True, "folder": folder}


@router.delete("/folders/{folder_id}")
async def delete_folder(folder_id: str):
    """删除文件夹（子文件夹与文档上移到父级，不删文档）"""
    service = get_document_library_service()
    try:
        result = service.delete_folder(folder_id)
    except FolderError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"success": True, **result}


# ==================== 文档归属 ====================

@router.patch("/documents/{session_id}")
async def update_document(session_id: str, req: UpdateDocumentRequest):
    """设置单个文档的文件夹 / 标签 / 置顶 / 归档"""
    service = get_document_library_service()
    try:
        document = service.set_document_meta(
            session_id,
            folder_id=req.folder_id,
            clear_folder=req.clear_folder,
            tags=req.tags,
            pinned=req.pinned,
            archived=req.archived,
        )
    except FolderError as e:
        raise HTTPException(status_code=404 if "不存在" in str(e) else 400, detail=str(e))
    return {"success": True, "document": document}


@router.post("/documents/batch")
async def batch_update_documents(req: BatchUpdateRequest):
    """批量移动 / 打标签 / 置顶 / 归档"""
    service = get_document_library_service()
    try:
        affected = service.batch_update(
            req.session_ids,
            folder_id=req.folder_id,
            clear_folder=req.clear_folder,
            add_tags=req.add_tags,
            remove_tags=req.remove_tags,
            pinned=req.pinned,
            archived=req.archived,
        )
    except FolderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"success": True, "affected": affected}


# ==================== 标签 ====================

# 标签名走请求体而不是路径参数：标签可能含 "/"、空格等，放路径里会被路由切碎
@router.post("/tags/rename")
async def rename_tag(req: RenameTagRequest):
    """全局重命名标签"""
    service = get_document_library_service()
    try:
        affected = service.rename_tag(req.old_name, req.new_name)
    except FolderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"success": True, "affected": affected}


@router.post("/tags/delete")
async def delete_tag(req: DeleteTagRequest):
    """从所有文档移除该标签"""
    service = get_document_library_service()
    try:
        affected = service.delete_tag(req.name)
    except FolderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"success": True, "affected": affected}


# ==================== 迁移 ====================

@router.post("/import-local")
async def import_local(req: ImportLocalRequest):
    """导入前端 localStorage 里的旧标签/置顶/归档（幂等）"""
    service = get_document_library_service()
    result = service.import_local_meta(req.items)
    return {"success": True, **result}
