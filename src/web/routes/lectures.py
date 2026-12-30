"""Lecture Routes

Phase 2 重构：从 app.py 提取的论文精讲相关 API 端点。
"""
import asyncio
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Query, HTTPException, BackgroundTasks, UploadFile, File, Form, Request

from src.services.storage import get_storage

router = APIRouter(tags=["lectures"])


async def _generate_and_store(paper_id: str, title: str, abstract: str, pdf_content: str):
    from src.agents.lecture import LectureAgent

    report = await LectureAgent().generate_lecture(
        paper_id=paper_id, title=title, abstract=abstract, pdf_content=pdf_content,
    )
    if not get_storage().add_lecture(report.model_dump(mode="json")):
        raise RuntimeError(f"无法保存精讲 {report.id}")


@router.post("/api/lecture/upload")
async def api_upload_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(None),
    auto_generate: bool = Form(False),
):
    """按标题匹配已上传的论文，保存 PDF，按需生成精讲。"""

    if not file.filename or not file.filename.lower().endswith('.pdf'):
        return {"success": False, "error": "请上传PDF文件"}

    content = await file.read()

    if not content.startswith(b'%PDF'):
        return {"success": False, "error": "无效的PDF文件格式"}

    if len(content) > 50 * 1024 * 1024:
        return {"success": False, "error": "文件过大，最大支持50MB"}

    upload_dir = Path("data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)

    temp_id = uuid.uuid4().hex[:12]
    safe_filename = file.filename.replace(" ", "_").replace("/", "_").replace("\\", "_")
    temp_pdf_path = upload_dir / f"temp_{temp_id}_{safe_filename}"

    try:
        await asyncio.to_thread(temp_pdf_path.write_bytes, content)
    except Exception as e:
        return {"success": False, "error": f"文件保存失败: {str(e)}"}

    full_text = ""
    page_count = 0
    extracted_title = title or ""

    try:
        from src.agents.pdf_specialist import PDFSpecialist

        extract_result = await asyncio.to_thread(PDFSpecialist.extract_text_from_pdf, temp_pdf_path)

        if extract_result.get("success"):
            full_text = extract_result.get("text", "")
            page_count = extract_result.get("page_count", 0)

            if not extracted_title and full_text:
                lines = full_text.strip().split('\n')[:10]
                for line in lines:
                    line = line.strip()
                    if 'arxiv' in line.lower():
                        continue
                    if len(line) > 15 and len(line) < 250:
                        extracted_title = line
                        break

    except Exception:
        pass

    if not extracted_title:
        extracted_title = file.filename.replace('.pdf', '').replace('_', ' ')

    storage = get_storage()
    existing_paper = await asyncio.to_thread(storage.find_paper_by_title, extracted_title)
    paper_id = existing_paper.id if existing_paper else f"uploaded:{uuid.uuid4().hex[:12]}"
    final_pdf_path = upload_dir / f"{paper_id.replace(':', '_')}_{temp_id}_{safe_filename}"
    try:
        await asyncio.to_thread(temp_pdf_path.replace, final_pdf_path)
    except OSError:
        final_pdf_path = temp_pdf_path

    if existing_paper:
        saved = await asyncio.to_thread(storage.update_paper_pdf, paper_id, str(final_pdf_path), full_text)
    else:
        from src.services.storage import StoredPaper

        paper = StoredPaper(
            id=paper_id,
            title=extracted_title,
            abstract=full_text[:1500],
            source="upload",
            pdf_url=str(final_pdf_path),
            published_date=datetime.now().strftime("%Y-%m-%d"),
            full_text=full_text,
            pdf_local_path=str(final_pdf_path),
            pdf_downloaded=True,
        )
        saved = await asyncio.to_thread(storage.add_paper, paper)

    if not saved:
        raise HTTPException(status_code=500, detail="PDF 文件已上传，但无法保存论文记录")

    result = {
        "success": True,
        "paper_id": paper_id,
        "title": extracted_title,
        "filename": file.filename,
        "page_count": page_count,
        "text_length": len(full_text),
        "pdf_path": str(final_pdf_path),
        "is_duplicate": existing_paper is not None,
    }

    if existing_paper:
        result["message"] = f"论文已存在，已关联到现有记录: {paper_id}"

    if auto_generate:
        background_tasks.add_task(
            _generate_and_store, paper_id, extracted_title, full_text[:1000] if full_text else "", full_text,
        )
        result["auto_generate"] = True

    return result


@router.post("/api/lecture/generate/{paper_id}")
async def api_generate_lecture(paper_id: str, background_tasks: BackgroundTasks):
    """为指定论文生成精讲。生成结果可通过论文 ID 查询。"""
    paper = get_storage().get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    background_tasks.add_task(_generate_and_store, paper_id, paper.title, paper.abstract, paper.full_text)
    return {"status": "started", "paper_id": paper_id}


@router.get("/api/lecture/{lecture_id}")
async def api_get_lecture(lecture_id: str):
    """获取精讲报告"""
    lecture = get_storage().get_lecture(lecture_id)

    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found")

    return {"success": True, "lecture": lecture}


@router.get("/api/lectures")
async def api_get_lectures(limit: int = 20, paper_id: str = None):
    """获取精讲列表"""
    lectures = get_storage().get_lectures(limit=limit, paper_id=paper_id)
    return {"success": True, "lectures": lectures, "total": len(lectures)}


@router.delete("/api/lecture/{lecture_id}")
async def api_delete_lecture(lecture_id: str):
    """删除精讲报告"""
    storage = get_storage()

    if storage.delete_lecture(lecture_id):
        return {"success": True, "message": f"精讲 {lecture_id} 已删除"}
    return {"success": False, "error": "删除失败"}


@router.post("/api/lecture/{lecture_id}/qa")
async def api_lecture_qa(lecture_id: str, request: Request):
    """精讲问答"""
    try:
        data = await request.json()
        question = data.get("question", "")
        session_id = data.get("session_id")

        if not question:
            return {"success": False, "error": "问题不能为空"}

        storage = get_storage()
        lecture = storage.get_lecture(lecture_id)

        if not lecture:
            raise HTTPException(status_code=404, detail="Lecture not found")

        if session_id:
            session = storage.get_qa_session(session_id)
            if not session or session["lecture_id"] != lecture_id:
                raise HTTPException(status_code=404, detail="会话不存在")
        else:
            session_id = f"qa_{uuid.uuid4().hex[:8]}"
            paper = storage.get_paper(lecture['paper_id'])
            paper_context = paper.abstract if paper else ""
            if paper and hasattr(paper, 'full_text') and paper.full_text:
                paper_context = paper.full_text[:8000]

            session = {
                "id": session_id,
                "lecture_id": lecture_id,
                "messages": [],
                "paper_context": paper_context,
            }
            if not storage.add_qa_session(session):
                raise HTTPException(status_code=500, detail="无法保存问答会话")

        user_msg = {
            "role": "user",
            "content": question,
            "timestamp": datetime.now().isoformat(),
            "references": []
        }
        session["messages"].append(user_msg)

        from src.agents.lecture import LectureAgent
        lecture_agent = LectureAgent()

        from src.models.lecture import QAMessage
        history = [QAMessage(**m) for m in session["messages"][:-1]]

        answer = await lecture_agent.answer_question(
            lecture_id=lecture_id,
            question=question,
            paper_context=session.get("paper_context", ""),
            history=history,
        )

        assistant_msg = answer.model_dump()
        assistant_msg["timestamp"] = assistant_msg["timestamp"].isoformat() if hasattr(assistant_msg["timestamp"], "isoformat") else str(assistant_msg["timestamp"])
        session["messages"].append(assistant_msg)

        if not storage.update_qa_session(session_id, session["messages"]):
            raise HTTPException(status_code=500, detail="无法保存问答历史")

        return {
            "success": True,
            "session_id": session_id,
            "answer": assistant_msg,
        }

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        return {"success": False, "error": str(e), "trace": traceback.format_exc()}


@router.get("/api/lecture/{lecture_id}/qa/history")
async def api_get_qa_history(lecture_id: str, session_id: str = Query(..., min_length=1)):
    """读取指定精讲的单次问答历史。"""
    session = get_storage().get_qa_session(session_id)
    if not session or session["lecture_id"] != lecture_id:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"success": True, "session": session}
