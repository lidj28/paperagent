"""FastAPI Web Application - PaperAgent Dashboard"""
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional
import uuid

from fastapi import FastAPI, Request, Query, HTTPException, BackgroundTasks, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware

# Phase 1: API 输入验证
from src.web.request_models import (
    CrawlRequest,
    SearchRequest,
    ReportRequest,
)

# 路径配置
BASE_DIR = Path(__file__).parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"

# 创建FastAPI应用
app = FastAPI(
    title="PaperAgent",
    description="AI论文追踪与分析系统",
    version="1.0.0",
)

# CORS 中间件（开发环境）
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",  # Vite dev server
        "http://127.0.0.1:3000",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 挂载静态文件
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# 挂载 Vue 前端构建产物（如果存在）
if FRONTEND_DIST.exists():
    app.mount("/app/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="vue-assets")

# 模板引擎
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# 任务状态追踪
running_tasks: dict[str, dict] = {}


# ==================== 数据获取（真实数据 + 备用mock） ====================

def get_storage():
    """获取存储服务"""
    try:
        from src.services.storage import get_storage as _get_storage
        return _get_storage()
    except Exception:
        return None


def get_real_stats() -> dict:
    """获取真实统计数据"""
    storage = get_storage()
    if storage:
        stats = storage.get_stats()

        # 计算 trending_topics
        if not stats.get("trending_topics"):
            stats["trending_topics"] = _calculate_trending_topics(storage)

        return stats

    # 备用空数据
    return {
        "total_papers": 0,
        "today_papers": 0,
        "analyzed_papers": 0,
        "reports_generated": 0,
        "trending_topics": [],
    }


def _calculate_trending_topics(storage) -> list[dict]:
    """从论文数据计算热门主题"""
    try:
        papers = storage.get_papers(limit=100)
        if not papers:
            return []

        # 统计主题频率
        topic_counts: dict[str, int] = {}
        for paper in papers:
            topics = paper.topics or []
            for topic in topics:
                # 标准化主题名
                normalized = _normalize_topic(topic)
                if normalized:
                    topic_counts[normalized] = topic_counts.get(normalized, 0) + 1

        # 排序取前5
        sorted_topics = sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)[:5]

        return [
            {"name": name, "count": count}
            for name, count in sorted_topics
        ]
    except Exception:
        return []


def _normalize_topic(topic: str) -> str:
    """标准化主题名称"""
    topic = topic.strip().lower()

    # 常见主题映射
    topic_map = {
        "cs.lg": "机器学习",
        "cs.cl": "自然语言处理",
        "cs.cv": "计算机视觉",
        "cs.ai": "人工智能",
        "cs.ne": "神经网络",
        "cs.ir": "信息检索",
        "stat.ml": "统计学习",
        "machine learning": "机器学习",
        "natural language processing": "自然语言处理",
        "computer vision": "计算机视觉",
        "deep learning": "深度学习",
        "nlp": "自然语言处理",
        "llm": "大语言模型",
        "transformer": "Transformer",
        "diffusion": "扩散模型",
        "reinforcement learning": "强化学习",
    }

    return topic_map.get(topic, topic.title() if len(topic) > 2 else "")


def get_real_papers(limit: int = 20, offset: int = 0, filter_type: str = "all") -> list:
    """获取真实论文列表"""
    storage = get_storage()
    if storage:
        papers = storage.get_papers(limit=limit, offset=offset, filter_type=filter_type)
        return [p.model_dump() for p in papers]
    return []


def get_paper_count(filter_type: str = "all") -> int:
    """获取论文总数"""
    storage = get_storage()
    if storage:
        return storage.get_paper_count(filter_type)
    return 0


def get_real_paper(paper_id: str) -> Optional[dict]:
    """获取单篇论文"""
    storage = get_storage()
    if storage:
        paper = storage.get_paper(paper_id)
        if paper:
            return paper.model_dump()
    return None


def get_real_reports() -> list:
    """获取真实报告列表"""
    storage = get_storage()
    if storage:
        reports = storage.get_reports()
        return [
            {
                "id": r.id,
                "title": r.title,
                "type": r.report_type,
                "created_at": r.created_at[:16].replace("T", " "),
                "paper_count": r.paper_count,
                "status": r.status,
            }
            for r in reports
        ]
    return []


def get_agents_status() -> list:
    """获取Agent真实状态"""
    try:
        from src.main import get_system
        system = get_system()
        status = system.coordinator.get_system_status()

        agents_list = []
        agents_dict = status.get("agents", {})

        # 如果没有注册的 agents，从 system 直接获取
        if not agents_dict:
            # 直接从 system 获取 agent 状态
            for agent in [
                system.crawler,
                system.reader,
                system.analyst,
                system.critic,
                system.evaluator,
                system.reporter,
                system.publisher,
            ]:
                agent_status = agent.get_status()
                name = agent.id.replace("_main", "").replace("_", " ").title()
                if "crawler" in agent.id.lower():
                    name = "Crawler"

                agents_list.append({
                    "id": agent.id,
                    "name": name,
                    "role": agent_status.get("role", "unknown"),
                    "status": agent_status.get("state", "idle"),
                    "tasks_completed": agent_status.get("tasks_completed", 0),
                    "last_active": agent_status.get("last_active"),
                })
            return agents_list

        for agent_id, agent_status in agents_dict.items():
            # 提取友好的名称
            name = agent_id.replace("_main", "").replace("_", " ").title()
            if "arxiv" in agent_id.lower():
                name = "ArXiv Crawler"
            elif "semantic" in agent_id.lower():
                name = "Semantic Scholar Crawler"
            elif "huggingface" in agent_id.lower() or "hf_" in agent_id.lower():
                name = "HuggingFace Crawler"
            elif "crawler" in agent_id.lower():
                name = "Crawler"

            agents_list.append({
                "id": agent_id,
                "name": name,
                "role": agent_status.get("role", "unknown"),
                "status": agent_status.get("state", "idle"),
                "tasks_completed": agent_status.get("tasks_completed", 0),
                "last_active": agent_status.get("last_active"),
            })

        return agents_list if agents_list else _get_default_agents_status()

    except Exception as e:
        print(f"[ERROR] get_agents_status: {e}")
        return _get_default_agents_status()


def _get_default_agents_status() -> list:
    """默认Agent状态（后备）"""
    return [
        {"id": "coordinator_main", "name": "Coordinator", "role": "coordinator", "status": "idle", "tasks_completed": 0},
        {"id": "arxiv_crawler", "name": "ArXiv Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"id": "hf_crawler", "name": "HuggingFace Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"id": "reader_main", "name": "Reader", "role": "reader", "status": "idle", "tasks_completed": 0},
        {"id": "analyst_main", "name": "Analyst", "role": "analyst", "status": "idle", "tasks_completed": 0},
        {"id": "critic_main", "name": "Critic", "role": "critic", "status": "idle", "tasks_completed": 0},
        {"id": "evaluator_main", "name": "Evaluator", "role": "evaluator", "status": "idle", "tasks_completed": 0},
        {"id": "reporter_main", "name": "Reporter", "role": "writer", "status": "idle", "tasks_completed": 0},
        {"id": "publisher_main", "name": "Publisher", "role": "publisher", "status": "idle", "tasks_completed": 0},
    ]


# ==================== 后台任务 ====================

def _get_obs():
    """获取可观测性服务"""
    try:
        from src.services.observability import get_observability_service, EventType, LogLevel
        return get_observability_service(), EventType, LogLevel
    except ImportError:
        return None, None, None


async def do_crawl_task(task_id: str, source: str = "all", max_results: int = 20):
    """执行爬取任务（包含PDF下载）"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": "正在爬取..."}

    obs, EventType, LogLevel = _get_obs()
    if obs:
        obs.track_agent_start("crawler", "crawler")
        obs.track_agent_state_change("crawler", "idle", "working")
        obs.log(EventType.TASK_STARTED, f"开始爬取任务 (source={source})", source="crawler")

    try:
        from src.main import get_system
        system = get_system()

        running_tasks[task_id]["message"] = f"正在从 {source} 爬取论文..."
        running_tasks[task_id]["progress"] = 10
        papers = await system.fetch_papers(source, max_results)

        # 保存到存储
        storage = get_storage()
        if storage and papers:
            count = storage.add_papers_from_crawl(papers)
            running_tasks[task_id]["progress"] = 30
            running_tasks[task_id]["message"] = f"已保存 {count} 篇论文，正在下载PDF..."

            if obs:
                obs.log(EventType.SYSTEM_INFO, f"已保存 {count} 篇论文到数据库", source="crawl_task")

            # 下载PDF并提取全文
            success_count = 0
            failed_count = 0
            for i, paper in enumerate(papers):
                paper_id = getattr(paper, 'id', '') or getattr(paper, 'arxiv_id', '')
                pdf_url = getattr(paper, 'pdf_url', '')

                if not pdf_url:
                    continue

                # 检查是否已下载
                stored = storage.get_paper(paper_id)
                if stored and stored.pdf_downloaded and stored.full_text:
                    continue

                try:
                    result = await system.pdf_specialist.download_and_extract(
                        url=pdf_url,
                        paper_id=paper_id,
                    )
                    if result.get("success"):
                        storage.update_paper_pdf(
                            paper_id,
                            result.get("pdf_path", ""),
                            result.get("full_text", "")
                        )
                        success_count += 1
                    else:
                        failed_count += 1
                except Exception:
                    failed_count += 1

                # 更新进度
                progress = 30 + int(70 * (i + 1) / len(papers))
                running_tasks[task_id]["progress"] = progress
                running_tasks[task_id]["message"] = f"下载PDF: {i+1}/{len(papers)}"

            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"完成: {count} 篇论文, {success_count} PDF下载成功",
                "result": {"papers_count": count, "pdf_success": success_count, "pdf_failed": failed_count}
            }

            if obs:
                obs.track_task_complete("crawler", task_id, True, (datetime.now() - datetime.now()).total_seconds() * 1000)
                obs.track_agent_state_change("crawler", "working", "idle")
                obs.log(EventType.TASK_COMPLETED, f"爬取完成: {count} 篇论文, {success_count} PDF", source="crawler")
        else:
            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"爬取了 {len(papers)} 篇论文",
                "result": {"papers_count": len(papers)}
            }
            if obs:
                obs.track_task_complete("crawler", task_id, True, 0)
                obs.track_agent_state_change("crawler", "working", "idle")
                obs.log(EventType.TASK_COMPLETED, f"爬取完成: {len(papers)} 篇论文", source="crawler")

    except Exception as e:
        running_tasks[task_id] = {
            "status": "failed",
            "progress": 0,
            "message": f"爬取失败: {str(e)}",
            "error": str(e)
        }
        if obs:
            obs.track_task_complete("crawler", task_id, False, 0)
            obs.track_agent_state_change("crawler", "working", "idle")
            obs.log(EventType.TASK_FAILED, f"爬取失败: {str(e)}", source="crawler", level=LogLevel.ERROR)


async def do_search_task(task_id: str, query: str, sources: list[str] | None = None, max_results: int = 20):
    """执行搜索任务"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": f"正在搜索: {query}..."}

    obs, EventType, LogLevel = _get_obs()
    if obs:
        obs.track_agent_start("crawler", "crawler")
        obs.track_agent_state_change("crawler", "idle", "working")
        obs.log(EventType.TASK_STARTED, f"开始搜索: {query}", source="crawler")

    try:
        from src.main import get_system
        system = get_system()

        running_tasks[task_id]["progress"] = 10
        papers = await system.search_papers(query, sources, max_results)

        # 保存到存储
        storage = get_storage()
        if storage and papers:
            count = storage.add_papers_from_crawl(papers)
            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"搜索完成: 找到 {count} 篇论文",
                "result": {"papers_count": count, "query": query}
            }
            if obs:
                obs.track_task_complete("crawler", task_id, True, 0)
                obs.track_agent_state_change("crawler", "working", "idle")
                obs.log(EventType.TASK_COMPLETED, f"搜索完成: 找到 {count} 篇论文", source="crawler")
        else:
            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"搜索完成: 找到 {len(papers)} 篇论文",
                "result": {"papers_count": len(papers), "query": query}
            }
            if obs:
                obs.track_task_complete("crawler", task_id, True, 0)
                obs.track_agent_state_change("crawler", "working", "idle")
                obs.log(EventType.TASK_COMPLETED, f"搜索完成: 找到 {len(papers)} 篇论文", source="crawler")

    except Exception as e:
        running_tasks[task_id] = {
            "status": "failed",
            "progress": 0,
            "message": f"搜索失败: {str(e)}",
            "error": str(e)
        }
        if obs:
            obs.track_task_complete("crawler", task_id, False, 0)
            obs.track_agent_state_change("crawler", "working", "idle")
            obs.log(EventType.TASK_FAILED, f"搜索失败: {str(e)}", source="crawler", level=LogLevel.ERROR)


async def do_analyze_task(task_id: str, paper_id: str):
    """执行分析任务 - 使用缓存的全文分析（不下载PDF）"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": "正在分析..."}

    obs, EventType, LogLevel = _get_obs()
    if obs:
        obs.track_agent_start("analyst", "analyst")
        obs.track_agent_state_change("analyst", "idle", "working")
        obs.log(EventType.AGENT_STARTED, f"开始分析论文: {paper_id}", source="analyst", data={"paper_id": paper_id})

    try:
        storage = get_storage()
        paper_data = storage.get_paper(paper_id) if storage else None

        if not paper_data:
            running_tasks[task_id] = {
                "status": "failed",
                "message": f"论文 {paper_id} 不存在"
            }
            if obs:
                obs.log(EventType.TASK_FAILED, f"论文不存在: {paper_id}", source="analyze_task", level=LogLevel.WARNING)
            return

        # 检查缓存状态
        has_cached_fulltext = bool(paper_data.full_text)
        has_local_pdf = paper_data.pdf_downloaded and paper_data.pdf_local_path

        if has_cached_fulltext:
            running_tasks[task_id]["message"] = "使用全文分析中..."
        elif has_local_pdf:
            running_tasks[task_id]["message"] = "分析本地PDF..."
        else:
            running_tasks[task_id]["message"] = "摘要分析中（无全文缓存）..."

        # 创建Paper对象
        from src.main import get_system
        from src.models.paper import Paper

        source_id = paper_data.id.split(":", 1)[1] if ":" in paper_data.id else paper_data.id

        paper = Paper(
            id=paper_data.id,
            title=paper_data.title,
            authors=paper_data.authors,
            abstract=paper_data.abstract,
            source=paper_data.source,
            source_id=source_id,
            url=paper_data.url,
            pdf_url=paper_data.pdf_url or None,
        )

        system = get_system()
        running_tasks[task_id]["progress"] = 10

        # 使用 system.analyze_paper - 只使用缓存，不下载PDF
        result = await system.analyze_paper(paper, depth="standard")

        # Pipeline v2.0 返回格式处理
        # result 包含: evaluation, score, recommendation, has_full_text, pipeline_version
        # 以及中间结果: reader_output, analyst_output, critic_output
        pipeline_result = result.get("evaluation", {})

        # 从 pipeline_result 中提取评分（FinalEvaluation 格式）
        # FinalEvaluation.aggregated_scores 格式
        aggregated_scores = pipeline_result.get("aggregated_scores", {})
        innovation = aggregated_scores.get("innovation", {}).get("final_score", 5)
        rigor = aggregated_scores.get("rigor", {}).get("final_score", 5)
        clarity = aggregated_scores.get("clarity", {}).get("final_score", 5)
        practicality = aggregated_scores.get("practicality", {}).get("final_score", 5)

        # 使用 Pipeline 返回的评分和推荐
        final_score = result.get("score", 5.0)
        recommendation = result.get("recommendation", "optional")

        # 从 result 顶层获取中间结果（coordinator 添加的）
        analyst_output = result.get("analyst_output", {})
        reader_output = result.get("reader_output", {})
        critic_output = result.get("critic_output", {})

        # 构建详细分析结果（兼容前端期望的格式）
        # 从 analyst_output 获取 summary（technical_depth）
        one_sentence_summary = ""
        if analyst_output.get("summary"):
            one_sentence_summary = analyst_output["summary"]
        elif analyst_output.get("technical_depth"):
            one_sentence_summary = analyst_output["technical_depth"][:500]
        elif reader_output.get("problem_statement"):
            one_sentence_summary = reader_output["problem_statement"]

        # 提取关键要点
        key_takeaways = analyst_output.get("key_insights") or []

        # 提取创新性分析
        innovation_data = analyst_output.get("innovation", {})
        rigor_data = analyst_output.get("rigor", {})

        # 提取批判性分析（从 potential_issues 和 innovation 构建）
        potential_issues = analyst_output.get("potential_issues", [])

        # 从 innovation 和 rigor 提取优势和劣势
        strengths = []
        weaknesses = potential_issues.copy() if potential_issues else []

        if innovation_data:
            novelty = innovation_data.get("novelty_description", "")
            if novelty:
                strengths.append(f"创新性: {novelty[:200]}")
            innovation_type = innovation_data.get("innovation_type", "")
            if innovation_type:
                strengths.append(f"创新类型: {innovation_type}")

        if rigor_data:
            methodology_sound = rigor_data.get("methodology_sound", False)
            if methodology_sound:
                strengths.append("方法论严谨")
            reproducibility = rigor_data.get("reproducibility_score", 0)
            if reproducibility and reproducibility >= 0.7:
                strengths.append(f"可复现性良好 ({reproducibility:.0%})")

        critical_analysis = {
            "strengths": strengths,
            "weaknesses": weaknesses,
        }

        # 提取详细分析
        core_contribution = reader_output.get("main_contributions", "")
        if not core_contribution and innovation_data:
            core_contribution = innovation_data.get("novelty_description", "")

        technical_approach = ""
        if analyst_output.get("technical_depth"):
            technical_approach = analyst_output["technical_depth"][:1000]

        detailed_analysis = {
            "problem_background": reader_output.get("problem_statement", ""),
            "core_contribution": core_contribution,
            "technical_approach": technical_approach,
            "key_insights": key_takeaways,
        }

        # 从 analyst_output.scores 获取评分详情
        scores_data = analyst_output.get("scores", {})
        if scores_data:
            innovation = scores_data.get("innovation", {}).get("score", innovation)
            rigor = scores_data.get("rigor", {}).get("score", rigor)
            clarity = scores_data.get("clarity", {}).get("score", clarity)
            practicality = scores_data.get("practicality", {}).get("score", practicality)

        # Critic 评审
        critic_review_text = ""
        if critic_output:
            if isinstance(critic_output, dict):
                critic_review_text = critic_output.get("summary", "")
                # 添加问题列表
                issues = critic_output.get("issues", [])
                if issues:
                    issue_texts = [f"- {i.get('description', str(i)) if isinstance(i, dict) else str(i)}" for i in issues[:5]]
                    if issue_texts:
                        critic_review_text += "\n\n发现的问题:\n" + "\n".join(issue_texts)
            elif isinstance(critic_output, str):
                critic_review_text = critic_output

        detailed_analysis_result = {
            "one_sentence_summary": one_sentence_summary,
            "detailed_analysis": detailed_analysis,
            "methodology": {
                "summary": reader_output.get("methodology_summary", ""),
            },
            "experiments": {},
            "critical_analysis": critical_analysis,
            "evaluation": {
                "innovation_score": innovation,
                "rigor_score": rigor,
                "clarity_score": clarity,
                "practicality_score": practicality,
            },
            "practical_value": {
                "applications": [],
                "code_available": reader_output.get("code_available", False),
                "code_url": reader_output.get("code_url", ""),
            },
            "limitations": weaknesses,
            "potential_applications": [],
            "key_takeaways": key_takeaways,
            "related_work_comparison": "",
            "critic_review": critic_review_text,
            "based_on_full_text": result.get("has_full_text", False),
            "analyzed_at": datetime.now().isoformat(),
            # 保留原始数据供调试
            "_pipeline_version": result.get("pipeline_version", "unknown"),
            "_analyst_output": analyst_output,
            "_reader_output": reader_output,
        }

        # 保存分析结果到数据库
        if storage:
            storage.update_paper_analysis(
                paper_id=paper_id,
                analysis=detailed_analysis_result,
                score=final_score,
                recommendation=recommendation,
            )

        running_tasks[task_id] = {
            "status": "completed",
            "progress": 100,
            "message": f"分析完成 (评分: {final_score:.1f}/10)",
            "result": {
                "score": final_score,
                "recommendation": recommendation,
                "used_fulltext": result.get("has_full_text", False),
                "summary": one_sentence_summary[:200] if one_sentence_summary else "",
                "key_takeaways": key_takeaways[:3] if key_takeaways else [],
                "innovation_score": innovation,
                "practicality_score": practicality,
            }
        }

        if obs:
            obs.track_task_complete("analyst", task_id, True, 0)
            obs.track_agent_state_change("analyst", "working", "idle")
            summary_text = one_sentence_summary[:60] if one_sentence_summary else ""
            obs.log(EventType.TASK_COMPLETED, f"分析完成: {paper_data.title[:40]}... [{recommendation}] {summary_text}", source="analyst", data={"score": final_score, "recommendation": recommendation})

    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        running_tasks[task_id] = {
            "status": "failed",
            "message": f"分析失败: {str(e)}",
            "error": str(e),
            "trace": error_trace
        }
        if obs:
            obs.track_task_complete("analyst", task_id, False, 0)
            obs.track_agent_state_change("analyst", "working", "idle")
            obs.log(EventType.TASK_FAILED, f"分析失败: {str(e)}", source="analyst", level=LogLevel.ERROR)


async def do_generate_report(task_id: str, report_type: str = "daily"):
    """生成报告任务"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": "正在生成报告..."}

    obs, EventType, LogLevel = _get_obs()
    if obs:
        obs.track_agent_start("reporter", "reporter")
        obs.track_agent_state_change("reporter", "idle", "working")
        obs.log(EventType.TASK_STARTED, f"开始生成{report_type}报告", source="reporter")

    try:
        storage = get_storage()
        papers_data = storage.get_papers(limit=30) if storage else []

        if not papers_data:
            running_tasks[task_id] = {
                "status": "failed",
                "message": "没有可用的论文数据"
            }
            if obs:
                obs.track_agent_state_change("reporter", "working", "idle")
                obs.log(EventType.TASK_FAILED, "没有可用的论文数据", source="reporter", level=LogLevel.WARNING)
            return

        from src.main import get_system
        from src.models.paper import Paper

        # 转换为Paper对象
        papers = []
        for pd in papers_data:
            source_id = pd.id.split(":", 1)[1] if ":" in pd.id else pd.id
            papers.append(Paper(
                id=pd.id,
                title=pd.title,
                authors=pd.authors,
                abstract=pd.abstract,
                source=pd.source,
                source_id=source_id,
                url=pd.url,
                pdf_url=pd.pdf_url or None,
            ))

        system = get_system()

        running_tasks[task_id]["message"] = "Reporter 正在生成报告..."
        running_tasks[task_id]["progress"] = 50

        if report_type == "daily":
            report = await system.reporter.generate_digest(papers)
        else:
            report = await system.reporter.generate_report(papers, report_type)

        # 保存报告
        if storage:
            from src.services.storage import StoredReport
            stored_report = StoredReport(
                id=f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                title=report.get("title", f"{report_type}报告 - {datetime.now().strftime('%Y-%m-%d')}"),
                report_type=report_type,
                content=report.get("content", ""),
                paper_count=len(papers),
                paper_ids=[p.id for p in papers],
                status="published",
            )
            storage.add_report(stored_report)

        running_tasks[task_id] = {
            "status": "completed",
            "progress": 100,
            "message": "报告生成完成",
            "result": {"report_type": report_type, "paper_count": len(papers)}
        }

        if obs:
            obs.track_task_complete("reporter", task_id, True, 0)
            obs.track_agent_state_change("reporter", "working", "idle")
            obs.log(EventType.TASK_COMPLETED, f"{report_type}报告生成完成，包含 {len(papers)} 篇论文", source="reporter")

    except Exception as e:
        running_tasks[task_id] = {
            "status": "failed",
            "message": f"生成失败: {str(e)}",
            "error": str(e)
        }
        if obs:
            obs.track_task_complete("reporter", task_id, False, 0)
            obs.track_agent_state_change("reporter", "working", "idle")
            obs.log(EventType.TASK_FAILED, f"报告生成失败: {str(e)}", source="reporter", level=LogLevel.ERROR)


# ==================== 页面路由 ====================

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """首页仪表盘"""
    stats = get_real_stats()
    papers = get_real_papers(limit=5)
    reports = get_real_reports()[:3]
    agents = get_agents_status()

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "page": "dashboard",
        "stats": stats,
        "papers": papers,
        "reports": reports,
        "agents": agents,
    })


@app.get("/papers", response_class=HTMLResponse)
async def papers_list(
    request: Request,
    page: int = Query(1, ge=1),
    filter: str = Query("all"),
    search: str = Query(""),
    source: str = Query(""),
    sort: str = Query("date"),
):
    """论文列表页"""
    per_page = 20
    offset = (page - 1) * per_page

    # 获取论文总数和当前页论文
    total_count = get_paper_count(filter_type=filter)
    papers = get_real_papers(limit=per_page, offset=offset, filter_type=filter)

    # 来源过滤
    if source:
        papers = [p for p in papers if p.get("source", "").lower() == source.lower()]

    # 搜索过滤
    if search:
        search_lower = search.lower()
        papers = [p for p in papers if search_lower in p.get("title", "").lower()]

    # 计算分页信息
    total_pages = max(1, (total_count + per_page - 1) // per_page)

    return templates.TemplateResponse("papers.html", {
        "request": request,
        "page": "papers",
        "papers": papers,
        "current_page": page,
        "total_pages": total_pages,
        "total_count": total_count,
        "filter": filter,
        "search": search,
        "source": source,
        "sort": sort,
    })


@app.get("/papers/{paper_id}", response_class=HTMLResponse)
async def paper_detail(request: Request, paper_id: str):
    """论文详情页"""

    def _extract_critic_review(review_data) -> str:
        """从critic_review数据中提取有效的评审文本"""
        if not review_data:
            return ""
        if isinstance(review_data, str):
            # 如果是字符串且看起来像JSON/dict，返回空
            if review_data.strip().startswith('{'):
                return ""
            return review_data
        if isinstance(review_data, dict):
            # 如果是字典，尝试提取有意义的文本
            # 优先使用 review 或 summary 字段
            for key in ['review', 'summary', 'conclusion', 'overall']:
                if key in review_data and isinstance(review_data[key], str):
                    return review_data[key]
            return ""
        return ""

    paper = get_real_paper(paper_id)

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    # 获取原始分析结果
    raw_analysis = paper.get("analysis") or {}

    # 检查是否是新格式的分析结果（直接存储的详细分析）
    if "one_sentence_summary" in raw_analysis:
        # 新格式：直接使用存储的详细分析
        methodology = raw_analysis.get("methodology", {})
        experiments = raw_analysis.get("experiments", {})
        evaluation = raw_analysis.get("evaluation", {})
        detailed = raw_analysis.get("detailed_analysis", {})
        critical = raw_analysis.get("critical_analysis", {})
        practical = raw_analysis.get("practical_value", {})

        analysis = {
            "summary": raw_analysis.get("one_sentence_summary", "该论文尚未分析，请点击下方按钮开始分析。"),
            # 详细分析（新增）
            "detailed_analysis": {
                "problem_background": detailed.get("problem_background", ""),
                "core_contribution": detailed.get("core_contribution", ""),
                "technical_approach": detailed.get("technical_approach", ""),
                "key_insights": detailed.get("key_insights", ""),
            },
            # 方法论
            "key_innovations": methodology.get("innovation_points", []),
            "methodology": methodology.get("technical_details", ""),
            "core_method": methodology.get("core_method", ""),
            "key_components": methodology.get("key_components", []),
            # 实验
            "experiments": {
                "datasets": experiments.get("datasets", []),
                "baselines": experiments.get("baselines", []),
                "results": experiments.get("main_results", ""),
                "ablation": experiments.get("ablation_findings", ""),
                "has_code": experiments.get("has_code", False),
                "reproducibility": experiments.get("reproducibility", ""),
            },
            # 批判性分析（新增）
            "critical_analysis": {
                "strengths": critical.get("strengths", []),
                "weaknesses": critical.get("weaknesses", []),
                "assumptions": critical.get("assumptions", ""),
                "open_questions": critical.get("open_questions", ""),
            },
            # 评分
            "evaluation": {
                "innovation_score": evaluation.get("innovation_score", 0),
                "rigor_score": evaluation.get("rigor_score", 0),
                "clarity_score": evaluation.get("clarity_score", 0),
                "practicality_score": evaluation.get("practicality_score", 0),
                "score_reasons": evaluation.get("score_reasons", {}),
            },
            # 实用价值（新增）
            "practical_value": {
                "applications": practical.get("applications", []),
                "implementation_difficulty": practical.get("implementation_difficulty", ""),
                "prerequisites": practical.get("prerequisites", ""),
            },
            # 向后兼容
            "limitations": raw_analysis.get("limitations", critical.get("weaknesses", [])),
            "potential_applications": raw_analysis.get("potential_applications", practical.get("applications", [])),
            "key_takeaways": raw_analysis.get("key_takeaways", []),
            "related_work_comparison": raw_analysis.get("related_work_comparison", ""),
            "critic_review": {
                "strengths": critical.get("strengths", []),
                "weaknesses": critical.get("weaknesses", raw_analysis.get("limitations", [])),
                "score": paper.get("score", 0),
                "review": _extract_critic_review(raw_analysis.get("critic_review", ""))
            },
            "has_full_text": raw_analysis.get("based_on_full_text", False),
            "analyzed_at": raw_analysis.get("analyzed_at", ""),
        }
    else:
        # 旧格式：从 reader/analyst/critic 结构提取
        analysis = {
            "summary": raw_analysis.get("reader", {}).get("summary", "该论文尚未分析，请点击下方按钮开始分析。"),
            # 详细分析（空）
            "detailed_analysis": {
                "problem_background": "",
                "core_contribution": "",
                "technical_approach": "",
                "key_insights": "",
            },
            "key_innovations": [],
            "methodology": raw_analysis.get("analyst", {}).get("analysis", ""),
            "core_method": "",
            "key_components": [],
            "experiments": {
                "datasets": [],
                "baselines": [],
                "results": "",
                "ablation": "",
                "has_code": False,
                "reproducibility": "",
            },
            # 批判性分析（空）
            "critical_analysis": {
                "strengths": [],
                "weaknesses": [],
                "assumptions": "",
                "open_questions": "",
            },
            "evaluation": {
                "innovation_score": 0,
                "rigor_score": 0,
                "clarity_score": 0,
                "practicality_score": 0,
                "score_reasons": {},
            },
            # 实用价值（空）
            "practical_value": {
                "applications": [],
                "implementation_difficulty": "",
                "prerequisites": "",
            },
            "limitations": [],
            "potential_applications": [],
            "key_takeaways": [],
            "related_work_comparison": "",
            "critic_review": {
                "strengths": [],
                "weaknesses": [],
                "score": raw_analysis.get("critic", {}).get("confidence", 0) * 10,
                "review": raw_analysis.get("critic", {}).get("review", "")
            },
            "has_full_text": raw_analysis.get("has_full_text", False),
            "analyzed_at": "",
        }

    return templates.TemplateResponse("paper_detail.html", {
        "request": request,
        "page": "papers",
        "paper": paper,
        "analysis": analysis,
    })


@app.get("/reports", response_class=HTMLResponse)
async def reports_list(request: Request):
    """报告列表页"""
    reports = get_real_reports()

    return templates.TemplateResponse("reports.html", {
        "request": request,
        "page": "reports",
        "reports": reports,
    })


@app.get("/agents", response_class=HTMLResponse)
async def agents_status(request: Request):
    """Agent状态页"""
    agents = get_agents_status()

    return templates.TemplateResponse("agents.html", {
        "request": request,
        "page": "agents",
        "agents": agents,
    })


@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    """设置页"""
    return templates.TemplateResponse("settings.html", {
        "request": request,
        "page": "settings",
    })


# ==================== API路由 ====================

# ==================== 健康检查端点 ====================

@app.get("/health")
async def health_check():
    """基础健康检查（K8s liveness probe）"""
    return {"status": "alive", "timestamp": datetime.now().isoformat()}


@app.get("/health/ready")
async def readiness_check():
    """就绪检查（K8s readiness probe）"""
    try:
        from src.services.health import get_health_endpoint
        endpoint = get_health_endpoint()
        return await endpoint.readiness()
    except Exception as e:
        return {"status": "not_ready", "error": str(e)}


@app.get("/health/full")
async def full_health_check():
    """完整健康检查报告"""
    try:
        from src.services.health import get_health_endpoint
        endpoint = get_health_endpoint()
        return await endpoint.full_health()
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


# ==================== Prometheus 指标端点 ====================

@app.get("/metrics")
async def prometheus_metrics():
    """Prometheus 指标端点

    供 Prometheus 服务器抓取指标数据。
    安装可观测性依赖: pip install paperagent[observability]
    """
    from fastapi.responses import Response

    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return Response(
            content=obs.get_prometheus_metrics(),
            media_type=obs.get_prometheus_content_type(),
        )
    except Exception as e:
        return Response(
            content=f"# Error: {e}\n".encode(),
            media_type="text/plain",
        )


@app.get("/api/health")
async def api_health():
    """健康检查API - 返回详细的系统健康状态"""
    try:
        from src.services.health import get_health_checker, HealthStatus
        checker = get_health_checker()
        health = await checker.check_all()

        return {
            "status": health.status.value,
            "timestamp": health.timestamp.isoformat(),
            "uptime_seconds": health.uptime_seconds,
            "components": {c.name: c.to_dict() for c in health.components},
            "summary": {
                "total": len(health.components),
                "healthy": sum(1 for c in health.components if c.status == HealthStatus.HEALTHY),
                "degraded": sum(1 for c in health.components if c.status == HealthStatus.DEGRADED),
                "unhealthy": sum(1 for c in health.components if c.status == HealthStatus.UNHEALTHY),
            }
        }
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


@app.get("/api/health/llm")
async def api_health_llm():
    """LLM服务健康检查 - 包含熔断器状态"""
    try:
        from src.services.llm import get_llm_service
        from src.services.health import get_health_checker

        llm = get_llm_service()
        checker = get_health_checker()

        # 获取LLM组件健康状态
        llm_health = await checker.check_component("llm")

        # 获取熔断器统计
        circuit_stats = llm.get_circuit_stats()

        return {
            "status": llm_health.status.value,
            "message": llm_health.message,
            "latency_ms": llm_health.latency_ms,
            "mode": "cli" if llm.use_cli else "sdk",
            "circuit_breaker": circuit_stats.get("circuit_breaker", {}),
            "call_stats": {
                "total_calls": circuit_stats.get("total_calls", 0),
                "successful_calls": circuit_stats.get("successful_calls", 0),
                "failed_calls": circuit_stats.get("failed_calls", 0),
                "circuit_open_count": circuit_stats.get("circuit_open_count", 0),
            }
        }
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


@app.get("/api/health/resilience")
async def api_health_resilience():
    """可靠性基础设施状态"""
    try:
        from src.services.resilience import get_circuit_registry

        registry = get_circuit_registry()
        stats = registry.get_all_stats()

        return {
            "status": "healthy",
            "circuit_breakers": stats,
            "summary": {
                "total_breakers": len(stats),
                "open_breakers": sum(1 for s in stats.values() if s.get("state") == "open"),
                "half_open_breakers": sum(1 for s in stats.values() if s.get("state") == "half_open"),
            }
        }
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


@app.get("/api/stats")
async def api_stats():
    """获取统计数据API"""
    return get_real_stats()


@app.get("/api/papers")
async def api_papers(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    filter: str = Query("all"),
    source: Optional[str] = Query(None),
    sort: str = Query("date"),
):
    """获取论文列表API"""
    papers = get_real_papers(limit=limit * 2, filter_type=filter)  # 获取更多以供过滤

    # 源过滤
    if source and source != "all":
        papers = [p for p in papers if p.get("source") == source]

    # 排序
    if sort == "date":
        papers.sort(key=lambda x: x.get("published_date", "") or "", reverse=True)
    elif sort == "score":
        papers.sort(key=lambda x: x.get("score") or 0, reverse=True)
    elif sort == "citations":
        papers.sort(key=lambda x: x.get("citation_count") or 0, reverse=True)

    # 分页
    total = len(papers)
    papers = papers[offset:offset + limit]

    storage = get_storage()
    db_total = storage.get_paper_count() if storage else total

    return {
        "papers": papers,
        "total": db_total,
        "offset": offset,
        "limit": limit,
        "filter": filter,
        "source": source,
        "sort": sort,
    }


@app.post("/api/crawl")
async def api_start_crawl(request: CrawlRequest, background_tasks: BackgroundTasks):
    """触发爬取API

    使用 Pydantic 模型验证输入：
    - source: 数据源白名单 (all, arxiv, semantic_scholar, huggingface, papers_with_code, dblp)
    - max_results: 1-100 限制，防止资源耗尽
    """
    task_id = str(uuid.uuid4())[:8]
    background_tasks.add_task(do_crawl_task, task_id, request.source, request.max_results)
    return {"status": "started", "task_id": task_id, "source": request.source, "message": "开始爬取论文..."}


@app.get("/api/sources")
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


@app.get("/api/crawler/status")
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
                "default_limit": crawler.crawler_config.default_limit,
            }
        }
    except Exception as e:
        return {"error": str(e), "adapters": [], "stats": {}}


@app.get("/api/crawler/cache")
async def api_crawler_cache():
    """获取爬虫缓存状态"""
    try:
        from src.services.cache import get_crawler_cache
        cache = get_crawler_cache()
        return cache.get_stats()
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/crawler/cache/clear")
async def api_clear_crawler_cache(source: Optional[str] = None):
    """清除爬虫缓存

    Args:
        source: 只清除指定数据源的缓存，None 清除全部
    """
    try:
        from src.services.cache import get_crawler_cache
        cache = get_crawler_cache()
        count = cache.clear(source)
        return {"success": True, "cleared": count, "source": source or "all"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/crawler/cache/cleanup")
async def api_cleanup_cache():
    """清理过期缓存"""
    try:
        from src.services.cache import get_crawler_cache
        cache = get_crawler_cache()
        count = cache.cleanup_expired()
        return {"success": True, "cleaned": count}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/search")
async def api_search_papers(request: SearchRequest, background_tasks: BackgroundTasks):
    """搜索论文API

    使用 Pydantic 模型验证输入：
    - query: 1-500 字符限制
    - sources: 逗号分隔的数据源列表，或 'all'
    - max_results: 1-100 限制
    """
    task_id = str(uuid.uuid4())[:8]

    # 解析 sources
    source_list = None if request.sources == "all" else [s.strip() for s in request.sources.split(",")]

    background_tasks.add_task(do_search_task, task_id, request.query, source_list, request.max_results)
    return {"status": "started", "task_id": task_id, "query": request.query, "message": "开始搜索论文..."}


@app.post("/api/analyze/{paper_id}")
async def api_analyze_paper(paper_id: str):
    """触发论文分析API"""
    import asyncio

    task_id = str(uuid.uuid4())[:8]

    # 立即返回任务ID
    running_tasks[task_id] = {
        "status": "running",
        "progress": 0,
        "message": "正在初始化分析任务..."
    }

    # 使用 asyncio.create_task 在后台执行
    asyncio.create_task(do_analyze_task(task_id, paper_id))

    return {"status": "started", "task_id": task_id, "paper_id": paper_id, "message": "开始分析论文..."}


@app.post("/api/report/generate")
async def api_generate_report(request: ReportRequest, background_tasks: BackgroundTasks):
    """生成报告API

    使用 Pydantic 模型验证输入：
    - report_type: 白名单 (daily, weekly, digest, summary, trend)
    """
    task_id = str(uuid.uuid4())[:8]
    background_tasks.add_task(do_generate_report, task_id, request.report_type)
    return {"status": "started", "task_id": task_id, "type": request.report_type, "message": "开始生成报告..."}


@app.get("/api/task/{task_id}")
async def api_task_status(task_id: str):
    """获取任务状态"""
    if task_id in running_tasks:
        return running_tasks[task_id]
    return {"status": "not_found", "message": "任务不存在"}


@app.get("/api/agents")
async def api_agents():
    """获取Agent状态API"""
    agents = get_agents_status()
    return {"agents": agents}


@app.get("/api/reports")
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


@app.get("/api/paper/{paper_id}")
async def api_get_paper(paper_id: str):
    """获取单篇论文详情API"""
    paper = get_real_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@app.post("/api/paper/{paper_id}/favorite")
async def api_toggle_favorite(paper_id: str):
    """切换论文收藏状态"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

    paper = storage.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    # 切换收藏状态
    new_status = not getattr(paper, 'is_favorite', False)
    try:
        storage.update_paper(paper_id, {"is_favorite": new_status})
        return {"success": True, "is_favorite": new_status, "message": "已收藏" if new_status else "已取消收藏"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/paper/{paper_id}/download")
async def api_download_pdf(paper_id: str):
    """获取PDF下载链接"""
    paper = get_real_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    pdf_url = paper.get("pdf_url")
    if not pdf_url:
        # 尝试构建arxiv PDF URL
        if paper.get("source") == "arxiv":
            arxiv_id = paper_id.replace("arxiv:", "")
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

    if pdf_url:
        return {"success": True, "pdf_url": pdf_url, "title": paper.get("title", "paper")}
    else:
        return {"success": False, "error": "PDF链接不可用"}


@app.get("/api/report/{report_id}")
async def api_get_report(report_id: str):
    """获取单个报告详情"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

    try:
        report = storage.get_report(report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")
        return {
            "success": True,
            "report": {
                "id": report.id,
                "title": report.title,
                "type": report.report_type,
                "content": report.content,
                "paper_count": report.paper_count,
                "created_at": report.created_at,
                "status": report.status,
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/report/{report_id}/download")
async def api_download_report(report_id: str, format: str = "markdown"):
    """下载报告"""
    from fastapi.responses import Response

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
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.delete("/api/report/{report_id}")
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


@app.post("/api/agent/{agent_id}/restart")
async def api_restart_agent(agent_id: str):
    """重启Agent"""
    try:
        from src.main import get_system
        system = get_system()

        # 尝试重启agent
        if hasattr(system.coordinator, 'restart_agent'):
            result = await system.coordinator.restart_agent(agent_id)
            return {"success": True, "agent_id": agent_id, "message": f"Agent {agent_id} 已重启"}
        else:
            # 简单的重置状态
            return {"success": True, "agent_id": agent_id, "message": f"Agent {agent_id} 状态已重置"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/agent/{agent_id}")
async def api_get_agent(agent_id: str):
    """获取单个Agent详情"""
    try:
        from src.main import get_system
        system = get_system()

        status = system.coordinator.get_system_status()
        agent_status = status.get("agents", {}).get(agent_id)

        if not agent_status:
            # 检查默认列表
            for agent in _get_default_agents_status():
                if agent["id"] == agent_id:
                    return {"success": True, "agent": agent}
            raise HTTPException(status_code=404, detail="Agent not found")

        name = agent_id.replace("_main", "").replace("_", " ").title()

        return {
            "success": True,
            "agent": {
                "id": agent_id,
                "name": name,
                "role": agent_status.get("role", "unknown"),
                "status": agent_status.get("state", "idle"),
                "tasks_completed": agent_status.get("tasks_completed", 0),
                "current_task": agent_status.get("current_task"),
                "last_active": agent_status.get("last_active"),
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/settings")
async def api_get_settings():
    """获取设置API"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        scheduler_status = scheduler.get_status()

        # 默认设置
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


@app.post("/api/settings")
async def api_save_settings(request: Request):
    """保存设置API"""
    try:
        data = await request.json()

        # 获取配置
        from src.config import get_settings
        settings = get_settings()

        # 更新数据源设置
        sources = data.get("sources", {})
        if sources:
            if hasattr(settings, 'crawlers'):
                for source_name, enabled in sources.items():
                    if hasattr(settings.crawlers, source_name):
                        setattr(settings.crawlers, source_name + "_enabled", enabled)

        # 更新分析设置
        analysis = data.get("analysis", {})
        if analysis:
            if hasattr(settings, 'analysis'):
                if "default_depth" in analysis:
                    settings.analysis.default_depth = analysis["default_depth"]

        # 更新输出设置
        output = data.get("output", {})
        if output:
            if hasattr(settings, 'output'):
                if "default_format" in output:
                    settings.output.default_format = output["default_format"]

        return {"success": True, "message": "设置已保存"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ==================== 调度器API ====================

@app.get("/api/scheduler/status")
async def api_scheduler_status():
    """获取调度器状态"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        return scheduler.get_status()
    except Exception as e:
        return {"running": False, "error": str(e)}


@app.get("/api/scheduler/tasks")
async def api_scheduler_tasks():
    """获取所有定时任务"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        return {"tasks": [task.model_dump() for task in scheduler.list_tasks()]}
    except Exception as e:
        return {"tasks": [], "error": str(e)}


@app.post("/api/scheduler/tasks/{task_id}/run")
async def api_run_task(task_id: str):
    """立即执行指定任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    result = await scheduler.execute_task(task_id)
    return {"task_id": task_id, "result": result}


@app.post("/api/scheduler/tasks/{task_id}/enable")
async def api_enable_task(task_id: str):
    """启用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.enable_task(task_id)
    return {"task_id": task_id, "enabled": success}


@app.post("/api/scheduler/tasks/{task_id}/disable")
async def api_disable_task(task_id: str):
    """禁用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.disable_task(task_id)
    return {"task_id": task_id, "disabled": success}


@app.get("/api/scheduler/logs")
async def api_scheduler_logs(task_id: Optional[str] = None, limit: int = 50):
    """获取执行日志"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    logs = scheduler.get_execution_logs(task_id, limit)
    return {"logs": [log.model_dump() for log in logs]}


# ==================== 可观测性API ====================

@app.get("/api/observability/dashboard")
async def api_observability_dashboard():
    """获取可观测性仪表盘数据"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return obs.get_dashboard_data()
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/observability/logs")
async def api_observability_logs(
    limit: int = Query(100, ge=1, le=500),
    level: Optional[str] = Query(None),
    event_type: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    since: Optional[str] = Query(None),
):
    """获取系统日志"""
    try:
        from src.services.observability import get_observability_service, LogLevel, EventType
        obs = get_observability_service()

        log_level = LogLevel(level) if level else None
        log_event_type = EventType(event_type) if event_type else None

        logs = obs.get_logs(
            limit=limit,
            level=log_level,
            event_type=log_event_type,
            source=source,
            since=since,
        )
        return {"logs": [l.model_dump() for l in logs]}
    except Exception as e:
        return {"error": str(e), "logs": []}


@app.get("/api/observability/agents")
async def api_observability_agents(agent_id: Optional[str] = Query(None)):
    """获取Agent指标"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return {"agents": obs.get_agent_metrics(agent_id)}
    except Exception as e:
        return {"error": str(e), "agents": []}


@app.get("/api/observability/workflows")
async def api_observability_workflows(
    active_only: bool = Query(False),
    limit: int = Query(20, ge=1, le=100),
):
    """获取工作流追踪"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()

        if active_only:
            return {"workflows": obs.get_active_workflows()}
        else:
            return {"workflows": obs.get_workflow_history(limit)}
    except Exception as e:
        return {"error": str(e), "workflows": []}


@app.get("/api/observability/workflow/{execution_id}")
async def api_observability_workflow_detail(execution_id: str):
    """获取单个工作流追踪详情"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        trace = obs.get_workflow_trace(execution_id)
        if trace:
            return {"workflow": trace}
        raise HTTPException(status_code=404, detail="Workflow trace not found")
    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/observability/quality")
async def api_observability_quality():
    """获取质量指标"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return obs.get_quality_metrics()
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/observability/system")
async def api_observability_system():
    """获取系统指标"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return obs.get_system_metrics()
    except Exception as e:
        return {"error": str(e)}


# ==================== WebSocket 实时推送 ====================

# WebSocket 连接管理
class ConnectionManager:
    def __init__(self):
        self.active_connections: list = []
        self._callbacks: dict = {}  # websocket -> callback 映射

    async def connect(self, websocket):
        await websocket.accept()
        self.active_connections.append(websocket)

        # 创建回调并注册到可观测性服务
        try:
            from src.services.observability import get_observability_service
            obs = get_observability_service()

            # 创建异步安全的回调
            async def send_callback(event):
                if websocket in self.active_connections:
                    try:
                        import json
                        await websocket.send_text(json.dumps(event))
                    except Exception:
                        # 发送失败，移除连接
                        self.disconnect(websocket)

            # 包装为同步回调
            def callback_wrapper(event):
                import asyncio
                if websocket in self.active_connections:
                    try:
                        asyncio.create_task(send_callback(event))
                    except Exception:
                        pass

            self._callbacks[websocket] = callback_wrapper
            obs.subscribe(callback_wrapper)
        except Exception:
            pass

    def disconnect(self, websocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

        # 取消订阅
        if websocket in self._callbacks:
            try:
                from src.services.observability import get_observability_service
                obs = get_observability_service()
                obs.unsubscribe(self._callbacks[websocket])
            except Exception:
                pass
            del self._callbacks[websocket]

    async def broadcast(self, message: dict):
        import json
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_text(json.dumps(message))
            except Exception:
                disconnected.append(connection)

        # 清理断开的连接
        for conn in disconnected:
            self.disconnect(conn)


ws_manager = ConnectionManager()


try:
    from fastapi import WebSocket, WebSocketDisconnect

    @app.websocket("/ws/observability")
    async def websocket_observability(websocket: WebSocket):
        """WebSocket 实时可观测性数据推送"""
        await ws_manager.connect(websocket)
        try:
            while True:
                # 保持连接，等待客户端消息（如心跳）
                data = await websocket.receive_text()
                if data == "ping":
                    await websocket.send_text("pong")
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)
        except Exception:
            ws_manager.disconnect(websocket)
except ImportError:
    pass  # WebSocket 支持可选


# ==================== 可观测性页面 ====================

@app.get("/monitor", response_class=HTMLResponse)
async def monitor_page(request: Request):
    """可观测性监控页面"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        dashboard_data = obs.get_dashboard_data()
    except Exception:
        dashboard_data = {
            "system": {},
            "quality": {},
            "agents": [],
            "active_workflows": [],
            "recent_logs": [],
        }

    return templates.TemplateResponse("monitor.html", {
        "request": request,
        "page": "monitor",
        "dashboard": dashboard_data,
    })


# ==================== 爬虫监控 ====================

@app.get("/crawler", response_class=HTMLResponse)
async def crawler_page(request: Request):
    """爬虫监控页面"""
    try:
        from src.agents.crawler import create_default_crawler
        crawler = create_default_crawler()
        sources = []
        for name, adapter in crawler.adapters.items():
            sources.append({
                "name": name,
                "display_name": adapter.display_name,
                "available": adapter.is_available,
            })
        stats = crawler.get_fetch_stats()
    except Exception as e:
        sources = []
        stats = {"error": str(e)}

    return templates.TemplateResponse("crawler.html", {
        "request": request,
        "page": "crawler",
        "sources": sources,
        "stats": stats,
    })


@app.get("/api/crawler/status")
async def crawler_status():
    """获取爬虫状态"""
    try:
        from src.agents.crawler import create_default_crawler
        crawler = create_default_crawler()

        sources = []
        for name, adapter in crawler.adapters.items():
            source_info = {
                "name": name,
                "display_name": adapter.display_name,
                "available": adapter.is_available,
            }
            # 获取适配器统计（如果支持）
            if hasattr(adapter, 'get_stats'):
                source_info["stats"] = adapter.get_stats()
            sources.append(source_info)

        return {
            "success": True,
            "sources": sources,
            "stats": crawler.get_fetch_stats(),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/crawler/fetch")
async def trigger_crawler_fetch(
    background_tasks: BackgroundTasks,
    sources: list[str] | None = None,
    limit: int = 50,
):
    """手动触发爬取"""
    task_id = f"fetch_{uuid.uuid4().hex[:8]}"

    async def do_fetch():
        running_tasks[task_id] = {"status": "running", "progress": 0, "message": "开始爬取..."}
        try:
            from src.agents.crawler import create_default_crawler
            crawler = create_default_crawler()

            running_tasks[task_id]["progress"] = 10
            papers = await crawler.fetch_latest(sources=sources, limit=limit)

            running_tasks[task_id]["progress"] = 50
            running_tasks[task_id]["message"] = f"获取到 {len(papers)} 篇论文，正在保存..."

            # 保存到数据库
            storage = get_storage()
            saved_count = 0
            if storage:
                saved_count = storage.add_papers_from_crawl(papers)

            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"完成：获取 {len(papers)} 篇，保存 {saved_count} 篇",
                "result": {
                    "fetched": len(papers),
                    "saved": saved_count,
                    "sources": sources or "all",
                }
            }
        except Exception as e:
            running_tasks[task_id] = {
                "status": "failed",
                "progress": 0,
                "message": f"爬取失败: {str(e)}",
                "error": str(e),
            }

    background_tasks.add_task(do_fetch)
    return {"task_id": task_id, "status": "started"}


@app.post("/api/crawler/search")
async def trigger_crawler_search(
    background_tasks: BackgroundTasks,
    query: str,
    sources: list[str] | None = None,
    limit: int = 50,
):
    """触发搜索"""
    task_id = f"search_{uuid.uuid4().hex[:8]}"

    async def do_search():
        running_tasks[task_id] = {"status": "running", "progress": 0, "message": f"搜索: {query}..."}
        try:
            from src.agents.crawler import create_default_crawler
            crawler = create_default_crawler()

            running_tasks[task_id]["progress"] = 10
            papers = await crawler.fetch(query=query, sources=sources, limit=limit)

            running_tasks[task_id]["progress"] = 50

            # 保存到数据库
            storage = get_storage()
            saved_count = 0
            if storage:
                saved_count = storage.add_papers_from_crawl(papers)

            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"完成：找到 {len(papers)} 篇，保存 {saved_count} 篇",
                "result": {
                    "query": query,
                    "fetched": len(papers),
                    "saved": saved_count,
                }
            }
        except Exception as e:
            running_tasks[task_id] = {
                "status": "failed",
                "progress": 0,
                "message": f"搜索失败: {str(e)}",
                "error": str(e),
            }

    background_tasks.add_task(do_search)
    return {"task_id": task_id, "status": "started"}


@app.get("/api/crawler/cache/stats")
async def crawler_cache_stats():
    """获取缓存统计"""
    try:
        from src.services.cache import get_crawler_cache
        cache = get_crawler_cache()
        return {"success": True, "stats": cache.get_stats()}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/crawler/cache/clear")
async def clear_crawler_cache(source: str | None = None):
    """清除缓存"""
    try:
        from src.services.cache import get_crawler_cache
        cache = get_crawler_cache()
        count = cache.clear(source)
        return {"success": True, "cleared": count}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/crawler/cache/cleanup")
async def cleanup_crawler_cache():
    """清理过期缓存"""
    try:
        from src.services.cache import get_crawler_cache
        cache = get_crawler_cache()
        count = cache.cleanup_expired()
        return {"success": True, "cleaned": count}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ==================== 论文精讲 API ====================

@app.get("/lecture", response_class=HTMLResponse)
async def lecture_page(request: Request):
    """精讲页面"""
    storage = get_storage()
    lectures = storage.get_lectures(limit=20) if storage else []

    return templates.TemplateResponse("lecture.html", {
        "request": request,
        "page": "lecture",
        "lectures": lectures,
    })


@app.get("/lecture/{lecture_id}", response_class=HTMLResponse)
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


@app.post("/api/lecture/upload")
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

    Args:
        file: PDF文件
        title: 论文标题（可选，不提供则从PDF提取）
        auto_generate: 是否自动生成精讲
    """
    import uuid as uuid_module
    import re
    from pathlib import Path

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

    temp_id = uuid_module.uuid4().hex[:12]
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

    except Exception as e:
        # 文本提取失败不阻止上传
        pass

    if not extracted_title:
        extracted_title = file.filename.replace('.pdf', '').replace('_', ' ')

    # 4. 去重检查
    storage = get_storage()
    existing_paper = None
    is_duplicate = False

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
            paper_id = f"uploaded:{uuid_module.uuid4().hex[:12]}"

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
            from datetime import datetime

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
        task_id = str(uuid_module.uuid4())[:8]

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
                import traceback
                running_tasks[task_id] = {
                    "status": "failed",
                    "message": f"生成失败: {str(e)}",
                    "error": str(e),
                }

        asyncio.create_task(do_generate())
        result["task_id"] = task_id
        result["auto_generate"] = True

    return result


@app.post("/api/lecture/generate/{paper_id}")
async def api_generate_lecture(paper_id: str, background_tasks: BackgroundTasks):
    """为指定论文生成精讲"""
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

    import asyncio
    asyncio.create_task(do_generate())
    return {"status": "started", "task_id": task_id, "paper_id": paper_id}


@app.get("/api/lecture/{lecture_id}")
async def api_get_lecture(lecture_id: str):
    """获取精讲报告"""
    storage = get_storage()
    lecture = storage.get_lecture(lecture_id) if storage else None

    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found")

    return {"success": True, "lecture": lecture}


@app.get("/api/lectures")
async def api_get_lectures(limit: int = 20, paper_id: str = None):
    """获取精讲列表"""
    storage = get_storage()
    lectures = storage.get_lectures(limit=limit, paper_id=paper_id) if storage else []
    return {"success": True, "lectures": lectures, "total": len(lectures)}


@app.delete("/api/lecture/{lecture_id}")
async def api_delete_lecture(lecture_id: str):
    """删除精讲报告"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

    if storage.delete_lecture(lecture_id):
        return {"success": True, "message": f"精讲 {lecture_id} 已删除"}
    return {"success": False, "error": "删除失败"}


@app.post("/api/lecture/{lecture_id}/qa")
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
        from datetime import datetime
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


@app.get("/api/lecture/{lecture_id}/qa/history")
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


# ==================== PDF Chat 路由 ====================

from src.web.pdf_chat_routes import router as pdf_chat_router
app.include_router(pdf_chat_router, prefix="/api/pdf-chat", tags=["PDF Chat"])


# ==================== Vue SPA 支持 ====================

@app.get("/app", response_class=HTMLResponse)
@app.get("/app/{full_path:path}", response_class=HTMLResponse)
async def serve_vue_spa(request: Request, full_path: str = ""):
    """Serve Vue SPA for /app routes"""
    index_html = FRONTEND_DIST / "index.html"
    if index_html.exists():
        return HTMLResponse(content=index_html.read_text(encoding="utf-8"))
    # Fallback to Jinja2 dashboard during transition
    return templates.TemplateResponse(
        "dashboard.html",
        {"request": request, "page": "dashboard"}
    )


# ==================== 启动入口 ====================

def run_server(host: str = "127.0.0.1", port: int = 8080):
    """运行Web服务器"""
    import uvicorn
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
