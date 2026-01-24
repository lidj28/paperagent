"""Lecture Routes

Phase 2 重构：从 app.py 提取的论文精讲相关 API 端点。
"""
import asyncio
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request, Query, HTTPException, BackgroundTasks, UploadFile, File, Form
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.web.helpers.storage import get_storage

router = APIRouter(tags=["lectures"])

# 模板引擎
TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# 引用全局任务状态（从 app.py 导入）
# 注意：这需要在 app.py 中暴露 running_tasks
def get_running_tasks():
    """获取运行中的任务字典"""
    from src.web.app import running_tasks
    return running_tasks


# ==================== 页面路由 ====================

@router.get("/lecture", response_class=HTMLResponse)
async def lecture_page(request: Request):
    """精讲页面"""
    storage = get_storage()
    lectures = storage.get_lectures(limit=20) if storage else []

    return templates.TemplateResponse("lecture.html", {
        "request": request,
        "page": "lecture",
        "lectures": lectures,
    })


@router.get("/lecture/{lecture_id}", response_class=HTMLResponse)
async def lecture_detail_page(request: Request, lecture_id: str):
    """精讲详情页"""
    storage = get_storage()
    lecture = storage.get_lecture(lecture_id) if storage else None

    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found")

    return templates.TemplateResponse("lecture_detail.html", {
        "request": request,
        "page": "lecture",
        "lecture": lecture,
    })


# ==================== API 路由 ====================

@router.post("/api/lecture/upload")
async def api_upload_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(None),
    auto_generate: bool = Form(False),
):
    """上传PDF文件并创建精讲任务

    与爬取的论文使用相同的处理流程：
    - 提取arXiv ID（如果有）
    - 去重检查（按arXiv ID或标题）
    - 如果是已有论文，更新PDF信息并关联
    - 如果是新论文，创建新记录
    """
    import re

    running_tasks = get_running_tasks()

    # 1. 验证文件类型
    if not file.filename or not file.filename.lower().endswith('.pdf'):
        return {"success": False, "error": "请上传PDF文件"}

    # 读取文件内容
    content = await file.read()

    # 检查PDF magic bytes
    if not content.startswith(b'%PDF'):
        return {"success": False, "error": "无效的PDF文件格式"}

    # 限制文件大小 (50MB)
    if len(content) > 50 * 1024 * 1024:
        return {"success": False, "error": "文件过大，最大支持50MB"}

    # 2. 临时保存文件用于提取
    upload_dir = Path("data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)

    temp_id = uuid.uuid4().hex[:12]
    safe_filename = file.filename.replace(" ", "_").replace("/", "_").replace("\\", "_")
    temp_pdf_path = upload_dir / f"temp_{temp_id}_{safe_filename}"

    try:
        with open(temp_pdf_path, "wb") as f:
            f.write(content)
    except Exception as e:
        return {"success": False, "error": f"文件保存失败: {str(e)}"}

    # 3. 提取PDF文本和元数据
    full_text = ""
    page_count = 0
    extracted_title = title or ""
    arxiv_id = None
    authors = []

    try:
        from src.agents.pdf_specialist import PDFSpecialist
        pdf_specialist = PDFSpecialist()
        extract_result = pdf_specialist.extract_text_from_pdf(temp_pdf_path)

        if extract_result.get("success"):
            full_text = extract_result.get("text", "")
            page_count = extract_result.get("page_count", 0)

            # 尝试提取arXiv ID
            arxiv_patterns = [
                r'arXiv:(\d{4}\.\d{4,5}(?:v\d+)?)',
                r'arxiv\.org/abs/(\d{4}\.\d{4,5}(?:v\d+)?)',
                r'arxiv\.org/pdf/(\d{4}\.\d{4,5}(?:v\d+)?)',
            ]
            for pattern in arxiv_patterns:
                match = re.search(pattern, full_text[:5000], re.IGNORECASE)
                if match:
                    arxiv_id = match.group(1)
                    # 移除版本号进行匹配
                    arxiv_id = re.sub(r'v\d+$', '', arxiv_id)
                    break

            # 尝试从PDF内容提取标题（如果未提供）
            if not extracted_title and full_text:
                lines = full_text.strip().split('\n')[:10]
                for line in lines:
                    line = line.strip()
                    # 跳过arXiv标识行
                    if 'arxiv' in line.lower():
                        continue
                    if len(line) > 15 and len(line) < 250:
                        extracted_title = line
                        break

    except Exception:
        # 文本提取失败不阻止上传
        pass

    if not extracted_title:
        extracted_title = file.filename.replace('.pdf', '').replace('_', ' ')

    # 4. 去重检查
    storage = get_storage()
    existing_paper = None
    is_duplicate = False
    paper_id = None

    if storage:
        existing_paper = storage.find_duplicate(extracted_title, arxiv_id)
        if existing_paper:
            is_duplicate = True
            paper_id = existing_paper.id

            # 重命名PDF文件使用已存在的paper_id
            final_pdf_path = upload_dir / f"{paper_id.replace(':', '_')}_{safe_filename}"
            try:
                import shutil
                if temp_pdf_path != final_pdf_path:
                    shutil.move(str(temp_pdf_path), str(final_pdf_path))
            except Exception:
                final_pdf_path = temp_pdf_path

            # 更新PDF信息
            storage.update_paper_pdf(paper_id, str(final_pdf_path), full_text)

    # 5. 如果不是重复，创建新论文记录
    if not is_duplicate:
        if arxiv_id:
            paper_id = f"arxiv:{arxiv_id}"
        else:
            paper_id = f"uploaded:{uuid.uuid4().hex[:12]}"

        # 重命名临时文件
        final_pdf_path = upload_dir / f"{paper_id.replace(':', '_')}_{safe_filename}"
        try:
            import shutil
            if temp_pdf_path != final_pdf_path:
                shutil.move(str(temp_pdf_path), str(final_pdf_path))
        except Exception:
            final_pdf_path = temp_pdf_path

        if storage:
            from src.services.storage import StoredPaper

            paper = StoredPaper(
                id=paper_id,
                title=extracted_title,
                authors=authors,
                abstract=full_text[:1500] if full_text else "",
                source="arxiv" if arxiv_id else "upload",
                url=f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "",
                pdf_url=str(final_pdf_path),
                published_date=datetime.now().strftime("%Y-%m-%d"),
                full_text=full_text,
                pdf_local_path=str(final_pdf_path),
                pdf_downloaded=True,
            )
            storage.add_paper(paper)
    else:
        final_pdf_path = upload_dir / f"{paper_id.replace(':', '_')}_{safe_filename}"

    result = {
        "success": True,
        "paper_id": paper_id,
        "title": extracted_title,
        "filename": file.filename,
        "page_count": page_count,
        "text_length": len(full_text),
        "pdf_path": str(final_pdf_path),
        "is_duplicate": is_duplicate,
        "arxiv_id": arxiv_id,
    }

    if is_duplicate:
        result["message"] = f"论文已存在，已关联到现有记录: {paper_id}"

    # 6. 可选：自动触发精讲生成
    if auto_generate:
        task_id = str(uuid.uuid4())[:8]

        async def do_generate():
            running_tasks[task_id] = {
                "status": "running",
                "progress": 0,
                "message": "正在生成精讲...",
                "current_section": None,
            }
            try:
                from src.agents.lecture import LectureAgent
                lecture_agent = LectureAgent()

                # 定义进度回调函数
                def progress_callback(progress: int, message: str, section: str | None):
                    running_tasks[task_id].update({
                        "progress": progress,
                        "message": message,
                        "current_section": section,
                    })

                report = await lecture_agent.generate_lecture(
                    paper_id=paper_id,
                    title=extracted_title,
                    abstract=full_text[:1000] if full_text else "",
                    pdf_content=full_text,
                    progress_callback=progress_callback,
                )

                if storage:
                    storage.add_lecture(report.model_dump())

                running_tasks[task_id] = {
                    "status": "completed",
                    "progress": 100,
                    "message": "精讲生成完成",
                    "result": {"lecture_id": report.id}
                }
            except Exception as e:
                running_tasks[task_id] = {
                    "status": "failed",
                    "message": f"生成失败: {str(e)}",
                    "error": str(e),
                }

        asyncio.create_task(do_generate())
        result["task_id"] = task_id
        result["auto_generate"] = True

    return result


@router.post("/api/lecture/generate/{paper_id}")
async def api_generate_lecture(paper_id: str, background_tasks: BackgroundTasks):
    """为指定论文生成精讲"""
    running_tasks = get_running_tasks()
    task_id = str(uuid.uuid4())[:8]

    async def do_generate():
        running_tasks[task_id] = {
            "status": "running",
            "progress": 0,
            "message": "正在生成精讲...",
            "current_section": None,
        }
        try:
            storage = get_storage()
            paper = storage.get_paper(paper_id) if storage else None

            if not paper:
                running_tasks[task_id] = {"status": "failed", "message": f"论文 {paper_id} 不存在"}
                return

            from src.agents.lecture import LectureAgent
            lecture_agent = LectureAgent()

            # 定义进度回调函数
            def progress_callback(progress: int, message: str, section: str | None):
                running_tasks[task_id].update({
                    "progress": progress,
                    "message": message,
                    "current_section": section,
                })

            # 获取PDF内容（如果有）
            pdf_content = paper.full_text if hasattr(paper, 'full_text') else ""

            report = await lecture_agent.generate_lecture(
                paper_id=paper_id,
                title=paper.title,
                abstract=paper.abstract,
                pdf_content=pdf_content,
                progress_callback=progress_callback,
            )

            # 保存到数据库
            if storage:
                storage.add_lecture(report.model_dump())

            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": "精讲生成完成",
                "result": {"lecture_id": report.id}
            }

        except Exception as e:
            import traceback
            running_tasks[task_id] = {
                "status": "failed",
                "message": f"生成失败: {str(e)}",
                "error": str(e),
                "trace": traceback.format_exc()
            }

    asyncio.create_task(do_generate())
    return {"status": "started", "task_id": task_id, "paper_id": paper_id}


@router.get("/api/lecture/{lecture_id}")
async def api_get_lecture(lecture_id: str):
    """获取精讲报告"""
    storage = get_storage()
    lecture = storage.get_lecture(lecture_id) if storage else None

    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found")

    return {"success": True, "lecture": lecture}


@router.get("/api/lectures")
async def api_get_lectures(limit: int = 20, paper_id: str = None):
    """获取精讲列表"""
    storage = get_storage()
    lectures = storage.get_lectures(limit=limit, paper_id=paper_id) if storage else []
    return {"success": True, "lectures": lectures, "total": len(lectures)}


@router.delete("/api/lecture/{lecture_id}")
async def api_delete_lecture(lecture_id: str):
    """删除精讲报告"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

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
        lecture = storage.get_lecture(lecture_id) if storage else None

        if not lecture:
            raise HTTPException(status_code=404, detail="Lecture not found")

        # 获取或创建会话
        session = None
        if session_id:
            session = storage.get_qa_session(session_id)

        if not session:
            # 创建新会话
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
            storage.add_qa_session(session)

        # 添加用户问题
        user_msg = {
            "role": "user",
            "content": question,
            "timestamp": datetime.now().isoformat(),
            "references": []
        }
        session["messages"].append(user_msg)

        # 生成回答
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

        # 添加助手回答
        assistant_msg = answer.model_dump()
        assistant_msg["timestamp"] = assistant_msg["timestamp"].isoformat() if hasattr(assistant_msg["timestamp"], "isoformat") else str(assistant_msg["timestamp"])
        session["messages"].append(assistant_msg)

        # 更新会话
        storage.update_qa_session(session_id, session["messages"])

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
async def api_get_qa_history(lecture_id: str, session_id: str = None):
    """获取问答历史"""
    storage = get_storage()

    if session_id:
        session = storage.get_qa_session(session_id)
        if session:
            return {"success": True, "session": session}
        return {"success": False, "error": "会话不存在"}

    # 返回该精讲的所有会话（简化实现）
    return {"success": True, "sessions": []}
