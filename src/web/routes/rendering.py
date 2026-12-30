"""Rendering Service Routes

渲染服务 API：Artifact 管理、文件管理、代码执行、PlantUML、导出、图片处理、用户偏好。
"""
import json
import logging
from urllib.parse import quote
from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import Response
from pydantic import BaseModel
from typing import Literal, Optional

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/rendering", tags=["rendering"])


# ==================== Request Models ====================

class CreateArtifactRequest(BaseModel):
    session_id: str
    message_id: str
    content: str
    title: str = "Untitled"
    type: str = "html"
    metadata: Optional[str] = None


class UpdateArtifactRequest(BaseModel):
    content: str
    change_summary: Optional[str] = None
    title: Optional[str] = None


class SetPreferenceRequest(BaseModel):
    key: str
    value: str  # JSON string


# ==================== Artifact Routes ====================

def _get_artifact_service():
    from src.services.artifacts import ArtifactService
    return ArtifactService()


def _get_file_service():
    from src.services.file_generator import FileGeneratorService
    return FileGeneratorService()


@router.post("/artifacts")
async def create_artifact(req: CreateArtifactRequest):
    """创建新的 Artifact"""
    svc = _get_artifact_service()
    result = svc.create_artifact(
        session_id=req.session_id,
        message_id=req.message_id,
        content=req.content,
        title=req.title,
        artifact_type=req.type,
        metadata=req.metadata,
    )
    return result


@router.get("/artifacts/{artifact_id}")
async def get_artifact(artifact_id: str):
    """获取 Artifact"""
    svc = _get_artifact_service()
    result = svc.get_artifact(artifact_id)
    if not result:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return result


@router.put("/artifacts/{artifact_id}")
async def update_artifact(artifact_id: str, req: UpdateArtifactRequest):
    """更新 Artifact（创建新版本）"""
    svc = _get_artifact_service()
    result = svc.update_artifact(
        artifact_id,
        req.content,
        change_summary=req.change_summary,
        title=req.title,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return result


@router.delete("/artifacts/{artifact_id}")
async def delete_artifact(artifact_id: str):
    """删除 Artifact"""
    svc = _get_artifact_service()
    success = svc.delete_artifact(artifact_id)
    if not success:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return {"status": "deleted"}


@router.get("/artifacts/session/{session_id}")
async def list_artifacts_by_session(session_id: str, include_deleted: bool = False):
    """按会话列出 Artifacts"""
    svc = _get_artifact_service()
    return svc.list_by_session(session_id, include_deleted=include_deleted)


@router.get("/artifacts/message/{message_id}")
async def list_artifacts_by_message(message_id: str):
    """按消息列出 Artifacts"""
    svc = _get_artifact_service()
    return svc.list_by_message(message_id)


# ==================== Version Routes ====================

@router.get("/artifacts/{artifact_id}/versions")
async def list_artifact_versions(artifact_id: str):
    """获取 Artifact 版本列表"""
    svc = _get_artifact_service()
    return svc.get_versions(artifact_id)


@router.get("/artifacts/{artifact_id}/versions/{version}")
async def get_artifact_version(artifact_id: str, version: int):
    """获取指定版本"""
    svc = _get_artifact_service()
    result = svc.get_version(artifact_id, version)
    if not result:
        raise HTTPException(status_code=404, detail="Version not found")
    return result


@router.post("/artifacts/{artifact_id}/rollback/{version}")
async def rollback_artifact(artifact_id: str, version: int):
    """回滚到指定版本"""
    svc = _get_artifact_service()
    result = svc.rollback_to_version(artifact_id, version)
    if not result:
        raise HTTPException(status_code=404, detail="Artifact or version not found")
    return result


# ==================== File Routes ====================

@router.get("/files/{file_id}")
async def get_file_info(file_id: str):
    """获取文件信息"""
    svc = _get_file_service()
    result = svc.get_file(file_id)
    if not result:
        raise HTTPException(status_code=404, detail="File not found")
    return result


@router.get("/files/{file_id}/download")
async def download_file(file_id: str):
    """下载文件"""
    svc = _get_file_service()
    file_info = svc.get_file(file_id)
    if not file_info:
        raise HTTPException(status_code=404, detail="File not found")

    content = svc.get_file_content(file_id)
    if content is None:
        raise HTTPException(status_code=404, detail="File content not found on disk")

    return Response(
        content=content,
        media_type=file_info["mime_type"],
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_info['filename'])}",
            "Content-Length": str(len(content)),
        },
    )


@router.get("/files/session/{session_id}")
async def list_files_by_session(session_id: str):
    """按会话列出文件"""
    svc = _get_file_service()
    return svc.list_by_session(session_id)


@router.get("/files/message/{message_id}")
async def list_files_by_message(message_id: str):
    """按消息列出文件"""
    svc = _get_file_service()
    return svc.list_by_message(message_id)


@router.delete("/files/{file_id}")
async def delete_file(file_id: str):
    """删除文件"""
    svc = _get_file_service()
    success = svc.delete_file(file_id)
    if not success:
        raise HTTPException(status_code=404, detail="File not found")
    return {"status": "deleted"}


@router.delete("/files/session/{session_id}")
async def cleanup_session_files(session_id: str):
    """清理会话文件"""
    svc = _get_file_service()
    count = svc.cleanup_session(session_id)
    return {"status": "cleaned", "deleted_count": count}


# ==================== Preferences Routes ====================

@router.get("/preferences")
async def get_all_preferences():
    """获取所有用户偏好"""
    from src.config import get_settings
    import sqlite3

    settings = get_settings()
    db_path = settings.data_dir / "paperagent.db"

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM user_preferences").fetchall()
    return {row["key"]: json.loads(row["value"]) for row in rows}


@router.get("/preferences/{key}")
async def get_preference(key: str):
    """获取单个偏好"""
    from src.config import get_settings
    import sqlite3

    settings = get_settings()
    db_path = settings.data_dir / "paperagent.db"

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM user_preferences WHERE key = ?", (key,)).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Preference not found")
    return {"key": row["key"], "value": json.loads(row["value"])}


@router.put("/preferences")
async def set_preference(req: SetPreferenceRequest):
    """设置用户偏好"""
    from src.config import get_settings
    from datetime import datetime
    import sqlite3

    settings = get_settings()
    db_path = settings.data_dir / "paperagent.db"
    now = datetime.utcnow().isoformat()

    # 验证 value 是有效 JSON
    try:
        json.loads(req.value)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Value must be valid JSON")

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """INSERT INTO user_preferences (key, value, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
            (req.key, req.value, now),
        )
        conn.commit()
    return {"status": "ok", "key": req.key}


# ==================== Code Execution Routes ====================
#
# 已移除。这里曾有四条**无鉴权**的任意代码执行端点（POST /code/execute 等），
# 前端从未调用过 —— 死 API，活 RCE。代码执行现在统一收口到
# src/services/sandbox，且只能经由 LLM 工具（execute_code / run_skill_script）
# 触发，每次都要用户批准。不再对外暴露任何 HTTP 执行入口。


# ==================== PlantUML Routes ====================

class PlantUMLRequest(BaseModel):
    code: str
    format: Literal["svg", "png"] = "svg"


def _get_plantuml_service():
    from src.services.plantuml import PlantUMLService
    return PlantUMLService()


@router.post("/plantuml")
async def render_plantuml(req: PlantUMLRequest):
    """渲染 PlantUML 代码"""
    svc = _get_plantuml_service()
    try:
        result = await svc.render(req.code, req.format)
        mime_type = "image/svg+xml" if req.format == "svg" else "image/png"
        return Response(content=result, media_type=mime_type)
    except Exception as e:
        logger.exception("PlantUML rendering failed")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/plantuml/stats")
async def get_plantuml_stats():
    """获取 PlantUML 缓存统计"""
    svc = _get_plantuml_service()
    return svc.get_cache_stats()


@router.delete("/plantuml/cache")
async def clear_plantuml_cache():
    """清空 PlantUML 缓存"""
    svc = _get_plantuml_service()
    count = svc.clear_cache()
    return {"status": "cleared", "count": count}


# ==================== Export Routes ====================

class ExportRequest(BaseModel):
    messages: list[dict]
    format: Literal["markdown", "html", "json", "txt"] = "markdown"
    title: Optional[str] = None
    include_metadata: bool = False
    include_timestamps: bool = True
    include_thinking: bool = False


def _get_export_service():
    from src.services.export import ExportService
    return ExportService()


@router.post("/export")
async def export_conversation(req: ExportRequest):
    """导出对话"""
    svc = _get_export_service()
    result = svc.export_conversation(
        messages=req.messages,
        format=req.format,
        title=req.title,
        include_metadata=req.include_metadata,
        include_timestamps=req.include_timestamps,
        include_thinking=req.include_thinking,
    )
    return result


@router.post("/export/download")
async def export_and_download(req: ExportRequest):
    """导出并下载对话"""
    svc = _get_export_service()
    result = svc.export_conversation(
        messages=req.messages,
        format=req.format,
        title=req.title,
        include_metadata=req.include_metadata,
        include_timestamps=req.include_timestamps,
        include_thinking=req.include_thinking,
    )
    return Response(
        content=result["content"],
        media_type=result["mime_type"],
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(result['filename'])}",
        },
    )


@router.get("/exports")
async def list_exports(limit: int = 50):
    """列出导出文件"""
    svc = _get_export_service()
    return svc.list_exports(limit=limit)


@router.delete("/exports/{filename}")
async def delete_export(filename: str):
    """删除导出文件"""
    svc = _get_export_service()
    success = svc.delete_export(filename)
    if not success:
        raise HTTPException(status_code=404, detail="Export file not found")
    return {"status": "deleted"}


# ==================== Image Processing Routes ====================

def _get_image_processor():
    from src.services.image_processor import ImageProcessorService
    return ImageProcessorService()


@router.post("/images/thumbnail")
async def generate_thumbnail(
    file: UploadFile = File(...),
    width: int = 200,
    height: int = 200,
    output_format: str = "png",
    quality: int = 85,
):
    """生成缩略图"""
    from src.services.image_processor import get_mime_type

    processor = _get_image_processor()
    image_data = await file.read()

    try:
        result = processor.generate_thumbnail_from_bytes(
            image_data,
            size=(width, height),
            output_format=output_format,
            quality=quality,
        )
        return Response(
            content=result,
            media_type=get_mime_type(output_format),
        )
    except Exception as e:
        logger.exception("Thumbnail generation failed")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/images/info")
async def get_image_info(file: UploadFile = File(...)):
    """获取图片信息"""
    processor = _get_image_processor()
    image_data = await file.read()

    try:
        return processor.get_info_from_bytes(image_data)
    except Exception as e:
        logger.exception("Failed to get image info")
        raise HTTPException(status_code=500, detail=str(e))
