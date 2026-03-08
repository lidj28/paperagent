"""Reports Routes

Phase 2 重构：报告相关的 API 端点。
"""
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Query, HTTPException, BackgroundTasks
from fastapi.responses import Response

from src.web.helpers import get_storage, get_real_reports
from src.web.request_models import ReportRequest

router = APIRouter(prefix="/api", tags=["reports"])


@router.get("/reports")
async def api_reports(
    limit: int = Query(20, ge=1, le=100),
    report_type: Optional[str] = Query(None),
):
    """获取报告列表API"""
    reports = get_real_reports()

    # 类型过滤
    if report_type and report_type != "all":
        reports = [r for r in reports if r.get("type") == report_type]

    # 限制数量
    reports = reports[:limit]

    return {
        "reports": reports,
        "total": len(reports),
        "filter": report_type,
    }


@router.post("/report/generate")
async def api_generate_report(request: ReportRequest, background_tasks: BackgroundTasks):
    """生成报告API

    使用 Pydantic 模型验证输入：
    - report_type: 白名单 (daily, weekly, digest, summary, trend)
    """
    import uuid
    from src.web.app import running_tasks, do_generate_report
    
    task_id = str(uuid.uuid4())[:8]
    background_tasks.add_task(do_generate_report, task_id, request.report_type)
    return {"status": "started", "task_id": task_id, "type": request.report_type, "message": "开始生成报告..."}


@router.get("/report/{report_id}")
async def api_get_report(report_id: str):
    """获取单个报告详情"""
    storage = get_storage()
    if not storage:
        raise HTTPException(status_code=500, detail="存储服务不可用")

    report = storage.get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    return {
        "id": report.id,
        "title": report.title,
        "type": report.report_type,
        "content": report.content,
        "summary": report.summary,
        "created_at": report.created_at,
        "paper_count": report.paper_count,
        "status": report.status,
    }


@router.get("/report/{report_id}/download")
async def api_download_report(report_id: str, format: str = "markdown"):
    """下载报告"""
    storage = get_storage()
    if not storage:
        raise HTTPException(status_code=500, detail="存储服务不可用")

    report = storage.get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    content = report.content
    filename = f"{report.title}_{report.id}"

    if format == "html":
        # 转换为HTML
        try:
            from src.agents.publisher import PublisherAgent
            publisher = PublisherAgent()
            content = publisher._markdown_to_simple_html(content)
            filename += ".html"
            media_type = "text/html"
        except Exception:
            filename += ".md"
            media_type = "text/markdown"
    else:
        filename += ".md"
        media_type = "text/markdown"

    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    )


@router.delete("/report/{report_id}")
async def api_delete_report(report_id: str):
    """删除报告"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

    try:
        # 先检查报告是否存在
        report = storage.get_report(report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")

        # 删除报告
        if storage.delete_report(report_id):
            return {"success": True, "message": f"报告 {report_id} 已删除"}
        else:
            return {"success": False, "error": "删除失败"}
    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}
