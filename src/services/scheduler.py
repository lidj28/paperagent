"""Scheduler Service - 定时任务调度系统 (v2.0 DB持久化)

所有任务配置和执行日志持久化到 SQLite。
使用 PaperService 进行爬取，不再依赖 PaperAgentSystem。
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import Callable, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.memory import MemoryJobStore

from src.services.database import get_database

logger = logging.getLogger(__name__)


# ==================== 默认任务定义 ====================

DEFAULT_TASKS = [
    {
        'id': 'daily_crawl',
        'name': '每日论文爬取',
        'description': '每天早上自动爬取所有启用订阅的最新论文（仅爬取，不分析）',
        'task_type': 'crawl',
        'enabled': False,
        'cron': '0 7 * * *',
        'params': {},
    },
    {
        'id': 'daily_crawl_analyze',
        'name': '每日爬取+分析',
        'description': '爬取新论文 → PDF下载 → Triage筛选 → 全文分析 → 评分推荐',
        'task_type': 'crawl_and_analyze',
        'enabled': True,
        'cron': '0 8 * * *',
        'params': {'complexity': 'standard'},
    },
    {
        'id': 'daily_digest',
        'name': '每日摘要生成',
        'description': '每天早上生成前一天论文的研究摘要',
        'task_type': 'daily_digest',
        'enabled': False,
        'cron': '0 9 * * *',
        'params': {},
    },
    {
        'id': 'cleanup',
        'name': '日志清理',
        'description': '每周日凌晨清理30天前的调度日志',
        'task_type': 'cleanup',
        'enabled': True,
        'cron': '0 3 * * 0',
        'params': {'days': 30},
    },
]


class SchedulerService:
    """定时任务调度服务 (DB持久化版)"""

    def __init__(self):
        self.db = get_database()
        self.scheduler = AsyncIOScheduler(
            jobstores={'default': MemoryJobStore()},
            job_defaults={
                'coalesce': True,
                'max_instances': 1,
            }
        )
        self._started_at: Optional[datetime] = None
        self._task_handlers: dict[str, Callable] = {}

        # 注册任务处理器
        self._register_handlers()
        # Seed 默认任务
        self._seed_default_tasks()

    def _register_handlers(self):
        """注册任务类型到处理函数的映射"""
        self._task_handlers = {
            'crawl': self._handle_crawl,
            'crawl_and_analyze': self._handle_crawl_and_analyze,
            'daily_digest': self._handle_daily_digest,
            'cleanup': self._handle_cleanup,
        }

    def _seed_default_tasks(self):
        """首次运行时插入默认任务 + 存量数据库迁移"""
        existing = self.db.get_scheduler_tasks()
        existing_ids = {t['id'] for t in existing}
        existing_map = {t['id']: t for t in existing}

        for default in DEFAULT_TASKS:
            if default['id'] not in existing_ids:
                default['created_at'] = datetime.now().isoformat()
                self.db.add_scheduler_task(default)
                logger.info(f"Seeded scheduler task: {default['name']}")

        # 存量迁移：将 daily_crawl(仅爬取) 换为 daily_crawl_analyze(爬取+分析)
        crawl_task = existing_map.get('daily_crawl')
        analyze_task = existing_map.get('daily_crawl_analyze')
        if crawl_task and analyze_task:
            crawl_enabled = crawl_task.get('enabled', False)
            analyze_enabled = analyze_task.get('enabled', False)
            if crawl_enabled and not analyze_enabled:
                self.db.update_scheduler_task('daily_crawl', {'enabled': False})
                self.db.update_scheduler_task('daily_crawl_analyze', {'enabled': True})
                logger.info("Migrated: disabled daily_crawl, enabled daily_crawl_analyze")

    # ==================== 任务处理器 ====================

    async def _handle_crawl(self, params: dict) -> dict:
        """爬取任务：使用 PaperService 爬取所有启用的订阅"""
        from src.services.paper_service import get_paper_service
        service = get_paper_service()

        sub_id = params.get('subscription_id')
        if sub_id:
            result = await service.crawl_subscription(sub_id)
            return result.model_dump()
        else:
            results = await service.crawl_all_enabled()
            total_fetched = sum(r.papers_fetched for r in results)
            total_stored = sum(r.papers_stored for r in results)
            return {
                'subscriptions_crawled': len(results),
                'total_fetched': total_fetched,
                'total_stored': total_stored,
            }

    async def _handle_crawl_and_analyze(self, params: dict) -> dict:
        """爬取 + Triage + 自动分析：爬取后对新论文运行 Triage，通过的自动启动 STANDARD 分析"""
        from src.services.paper_service import get_paper_service

        service = get_paper_service()

        # Step 1: Crawl
        sub_id = params.get('subscription_id')
        if sub_id:
            crawl_result = await service.crawl_subscription(sub_id)
            new_paper_ids = crawl_result.paper_ids
            papers_stored = crawl_result.papers_stored
        else:
            results = await service.crawl_all_enabled()
            new_paper_ids = []
            papers_stored = 0
            for r in results:
                papers_stored += r.papers_stored
                new_paper_ids.extend(r.paper_ids)

        if not new_paper_ids:
            # Fallback: get recent un-analyzed papers
            try:
                rows = service.db.execute_query(
                    "SELECT id FROM papers WHERE is_analyzed = 0 ORDER BY created_at DESC LIMIT 50"
                )
                new_paper_ids = [r['id'] for r in rows]
            except Exception:
                pass

        if not new_paper_ids:
            return {'crawled': papers_stored, 'analyzed': 0, 'message': 'No new papers to analyze'}

        # Step 2: Triage — 快速筛选，节省分析预算
        max_papers = params.get('max_papers', 20)  # 单次最大分析论文数
        enable_triage = params.get('enable_triage', True)
        triage_threshold = params.get('triage_threshold', 0.4)
        triaged_out = 0
        papers_to_analyze = []

        try:
            from src.utils.converters import paper_from_db

            candidate_papers = []
            for pid in new_paper_ids[:100]:  # 候选上限 100
                row = service.db.get_paper(pid)
                if row:
                    candidate_papers.append(paper_from_db(row))

            if enable_triage and candidate_papers:
                papers_to_analyze, triaged_out = await self._run_triage(
                    candidate_papers, service.db, triage_threshold
                )
            else:
                papers_to_analyze = candidate_papers

            # 预算控制：限制最大分析数量
            papers_to_analyze = papers_to_analyze[:max_papers]

        except Exception as e:
            logger.error(f"crawl_and_analyze triage step failed: {e}")
            # Triage 失败不影响后续分析，全部通过
            from src.utils.converters import paper_from_db as _paper_from_db
            papers_to_analyze = []
            for pid in new_paper_ids[:max_papers]:
                row = service.db.get_paper(pid)
                if row:
                    papers_to_analyze.append(_paper_from_db(row))

        # Step 2.5: PDF下载重试 — 确保待分析论文有全文
        pdf_download_retried = 0
        pdf_download_failed = 0
        if papers_to_analyze:
            ids_needing_pdf = []
            for paper in papers_to_analyze:
                row = service.db.get_paper(paper.id)
                if row:
                    full_text = (row.get("full_text") or "").strip()
                    pdf_path = row.get("pdf_local_path") or ""
                    if not full_text and not pdf_path:
                        ids_needing_pdf.append(paper.id)

            if ids_needing_pdf:
                logger.info(f"PDF download retry for {len(ids_needing_pdf)} papers missing full text")
                stats1 = await service.download_pdfs_for_papers(ids_needing_pdf)
                pdf_download_retried += stats1["downloaded"]

                # 第二次重试：对仍失败的论文等待后再试一次
                still_missing = []
                for pid in ids_needing_pdf:
                    row = service.db.get_paper(pid)
                    if row:
                        ft = (row.get("full_text") or "").strip()
                        pp = row.get("pdf_local_path") or ""
                        if not ft and not pp:
                            still_missing.append(pid)

                if still_missing:
                    await asyncio.sleep(3)
                    stats2 = await service.download_pdfs_for_papers(still_missing)
                    pdf_download_retried += stats2["downloaded"]
                    pdf_download_failed = stats2["failed"]
                    if pdf_download_failed > 0:
                        logger.warning(
                            f"PDF download failed for {pdf_download_failed} papers after retry: "
                            f"{stats2['errors'][:3]}"
                        )

        # Step 3: Analyze
        analyzed = 0
        missing_full_text = 0
        if papers_to_analyze:
            try:
                from src.services.pipeline import get_pipeline

                eligible_papers = []
                pdf_contents: dict[str, str] = {}
                pdf_paths: dict[str, str] = {}

                for paper in papers_to_analyze:
                    row = service.db.get_paper(paper.id)
                    if not row:
                        continue
                    full_text = (row.get("full_text") or "").strip()
                    pdf_path = row.get("pdf_local_path") or None
                    if not full_text and not pdf_path:
                        missing_full_text += 1
                        continue
                    eligible_papers.append(paper)
                    if full_text:
                        pdf_contents[paper.id] = full_text
                    if pdf_path:
                        pdf_paths[paper.id] = pdf_path

                if eligible_papers:
                    pipeline = get_pipeline(db=service.db)
                    results = await pipeline.execute_batch(
                        papers=eligible_papers,
                        pdf_contents=pdf_contents,
                        pdf_paths=pdf_paths,
                    )
                    analyzed = sum(1 for r in results if r.success)
            except Exception as e:
                logger.error(f"crawl_and_analyze analysis step failed: {e}")

        return {
            'crawled': papers_stored,
            'candidates': len(new_paper_ids),
            'triaged_out': triaged_out,
            'budget_limit': max_papers,
            'analyzed': analyzed,
            'missing_full_text': missing_full_text,
            'pdf_download_retried': pdf_download_retried,
            'pdf_download_failed': pdf_download_failed,
        }

    async def _run_triage(
        self,
        candidates: list,
        db,
        threshold: float = 0.4,
    ) -> tuple[list, int]:
        """对候选论文运行 Triage 筛选

        Returns:
            (passed_papers, triaged_out_count)
        """
        from src.agents.triage import TriageAgent
        from src.services.preference_manager import PreferenceManager

        triage_agent = TriageAgent()
        pref_mgr = PreferenceManager(db)

        # 获取用户偏好上下文（一次查询，所有论文共享）
        try:
            preference_context = await pref_mgr.get_preference_context()
        except Exception as e:
            logger.warning(f"Failed to get preference context: {e}")
            preference_context = ""

        passed = []
        triaged_out = 0

        for paper in candidates:
            try:
                result = await triage_agent.triage_paper(
                    title=paper.title,
                    abstract=paper.abstract or "",
                    preference_context=preference_context,
                    threshold=threshold,
                )
                result.paper_id = paper.id

                if result.passed:
                    passed.append(paper)
                    logger.debug(f"Triage PASS: {paper.id} (score={result.relevance_score:.2f})")
                else:
                    triaged_out += 1
                    logger.info(
                        f"Triage SKIP: {paper.id} (score={result.relevance_score:.2f}, "
                        f"reason={result.reason[:80]})"
                    )
                    # 记录到 pipeline_runs 以便统计
                    self._record_triage_skip(db, paper.id, result)

            except Exception as e:
                logger.warning(f"Triage error for {paper.id}: {e}, defaulting to pass")
                passed.append(paper)

        logger.info(
            f"Triage complete: {len(passed)} passed, {triaged_out} filtered "
            f"(threshold={threshold}, total={len(candidates)})"
        )
        return passed, triaged_out

    def _record_triage_skip(self, db, paper_id: str, result) -> None:
        """将 triage 跳过记录写入 pipeline_runs，以便 daily_digest 统计"""
        try:
            import sqlite3
            run_id = f"triage_{uuid.uuid4().hex[:12]}"
            with sqlite3.connect(db.db_path) as conn:
                conn.execute(
                    """INSERT OR IGNORE INTO pipeline_runs
                       (id, paper_id, status, stages_completed, error_message, created_at)
                       VALUES (?, ?, 'skipped', 0, ?, ?)""",
                    (
                        run_id,
                        paper_id,
                        json.dumps({
                            "triage_score": result.relevance_score,
                            "reason": result.reason,
                            "preference_match": result.preference_match,
                        }),
                        datetime.now().isoformat(),
                    ),
                )
                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to record triage skip for {paper_id}: {e}")

    async def _handle_daily_digest(self, params: dict) -> dict:
        """每日摘要 — 汇总当日爬取/分析结果，LLM 生成研究简报"""
        import sqlite3
        from datetime import timedelta

        # 查询过去 24 小时分析完成的论文
        cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
        report_id = None
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                # 已分析的论文（包含 analysis JSON）
                cursor.execute("""
                    SELECT id, title, score, recommendation, analysis, analyzed_at
                    FROM papers
                    WHERE is_analyzed = 1 AND analyzed_at >= ?
                    ORDER BY score DESC
                """, (cutoff,))
                analyzed_papers = [dict(row) for row in cursor.fetchall()]

                # 统计
                cursor.execute(
                    "SELECT COUNT(*) as total FROM papers WHERE created_at >= ?",
                    (cutoff,),
                )
                total_crawled = cursor.fetchone()['total']

                # 被 triage 过滤的
                cursor.execute(
                    "SELECT COUNT(*) as total FROM pipeline_runs WHERE status = 'skipped' AND created_at >= ?",
                    (cutoff,),
                )
                triaged_out = cursor.fetchone()['total']

        except Exception as e:
            logger.error(f"Daily digest DB query failed: {e}")
            return {'status': 'error', 'error': str(e)}

        if not analyzed_papers:
            return {
                'status': 'empty',
                'message': 'No papers analyzed in the last 24 hours',
                'total_crawled': total_crawled,
            }

        # 分级推荐
        must_read = [p for p in analyzed_papers if p.get('recommendation') == 'must_read']
        recommended = [p for p in analyzed_papers if p.get('recommendation') == 'recommended']
        optional = [p for p in analyzed_papers if p.get('recommendation') == 'optional']
        skip = [p for p in analyzed_papers if p.get('recommendation') == 'skip']

        # LLM 生成研究简报
        digest_text = await self._generate_llm_digest(
            analyzed_papers, must_read, recommended, optional,
            total_crawled, triaged_out, cutoff
        )

        # 存储到 reports 表
        try:
            report_id = f"digest_{uuid.uuid4().hex[:8]}"
            paper_ids_json = json.dumps([p['id'] for p in analyzed_papers])
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute(
                    """INSERT INTO reports (id, title, report_type, content, paper_count, paper_ids, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        report_id,
                        f"Daily Digest - {datetime.now().strftime('%Y-%m-%d')}",
                        'daily_digest',
                        digest_text,
                        len(analyzed_papers),
                        paper_ids_json,
                        'published',
                        datetime.now().isoformat(),
                    ),
                )
                conn.commit()
            logger.info(f"Daily digest report saved: {report_id}")
        except Exception as e:
            logger.warning(f"Failed to save digest report: {e}")

        return {
            'status': 'completed',
            'total_crawled': total_crawled,
            'total_analyzed': len(analyzed_papers),
            'triaged_out': triaged_out,
            'must_read': len(must_read),
            'recommended': len(recommended),
            'optional': len(optional),
            'skip': len(skip),
            'report_id': report_id,
        }

    async def _generate_llm_digest(
        self,
        analyzed_papers: list[dict],
        must_read: list[dict],
        recommended: list[dict],
        optional: list[dict],
        total_crawled: int,
        triaged_out: int,
        cutoff: str,
    ) -> str:
        """使用 LLM 生成有深度的研究简报

        LLM 分析趋势、提供 must_read 理由、总结领域动态。
        失败时回退到结构化模板。
        """
        # 构建论文摘要信息（限制 token，每篇取关键字段）
        paper_summaries = []
        for p in analyzed_papers[:30]:  # 最多 30 篇
            analysis = {}
            if p.get('analysis'):
                try:
                    analysis = json.loads(p['analysis']) if isinstance(p['analysis'], str) else p['analysis']
                except (json.JSONDecodeError, TypeError):
                    pass

            summary_text = analysis.get('summary', '')
            key_findings = analysis.get('key_findings', [])
            strengths = analysis.get('strengths', [])

            entry = f"- **{p['title']}** (score: {p.get('score', 0):.1f}, rec: {p.get('recommendation', 'unknown')})"
            if summary_text:
                entry += f"\n  Summary: {summary_text[:200]}"
            if key_findings:
                entry += f"\n  Key findings: {'; '.join(str(f) for f in key_findings[:3])[:200]}"
            paper_summaries.append(entry)

        papers_block = "\n".join(paper_summaries)

        prompt = f"""Based on the following research papers analyzed in the last 24 hours, generate a concise daily research briefing.

## Statistics
- Papers crawled: {total_crawled}
- Papers analyzed: {len(analyzed_papers)}
- Filtered by triage: {triaged_out}
- Must-read: {len(must_read)}
- Recommended: {len(recommended)}
- Optional: {len(optional)}

## Analyzed Papers (sorted by score)
{papers_block}

## Your Task
Write a research briefing in Markdown with these sections:
1. **Today's Highlights** — 2-3 sentence overview of the most significant findings
2. **Must-Read Papers** — For each must-read paper, explain WHY it matters (1-2 sentences each)
3. **Research Trends** — What themes or directions emerge from today's batch?
4. **Notable Methods** — Any interesting techniques or approaches worth noting
5. **Field Dynamics** — Brief observations about the research landscape

Keep it concise but insightful. Write in English. Focus on substance, not generic descriptions."""

        system_prompt = (
            "You are a senior research analyst who writes daily briefings for a research team. "
            "Your briefings are valued for identifying non-obvious connections between papers "
            "and spotting emerging trends before they become mainstream. Be specific and analytical."
        )

        try:
            from src.services.llm import get_llm_service
            llm = get_llm_service()
            llm_digest = await llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=2000,
            )

            # 在 LLM 简报前添加统计头部
            header = (
                f"# Daily Research Briefing — {datetime.now().strftime('%Y-%m-%d')}\n\n"
                f"> **{total_crawled}** papers crawled | "
                f"**{len(analyzed_papers)}** analyzed | "
                f"**{triaged_out}** filtered by triage | "
                f"**{len(must_read)}** must-read\n\n"
                f"---\n\n"
            )
            return header + llm_digest

        except Exception as e:
            logger.warning(f"LLM digest generation failed, using template: {e}")
            return self._generate_template_digest(
                analyzed_papers, must_read, recommended, optional,
                total_crawled, triaged_out, cutoff
            )

    def _generate_template_digest(
        self,
        analyzed_papers: list[dict],
        must_read: list[dict],
        recommended: list[dict],
        optional: list[dict],
        total_crawled: int,
        triaged_out: int,
        cutoff: str,
    ) -> str:
        """模板回退：LLM 不可用时生成结构化摘要"""
        lines = [
            "# Daily Paper Digest",
            "",
            f"**Period**: Last 24 hours (since {cutoff[:10]})",
            f"**Papers crawled**: {total_crawled}",
            f"**Papers analyzed**: {len(analyzed_papers)}",
            f"**Triaged out**: {triaged_out}",
            "",
        ]

        if must_read:
            lines.append(f"## Must Read ({len(must_read)})")
            for p in must_read:
                lines.append(f"- **{p['title']}** (score: {p.get('score', 0):.1f})")
            lines.append("")

        if recommended:
            lines.append(f"## Recommended ({len(recommended)})")
            for p in recommended:
                lines.append(f"- **{p['title']}** (score: {p.get('score', 0):.1f})")
            lines.append("")

        if optional:
            lines.append(f"## Optional ({len(optional)})")
            for p in optional[:10]:
                lines.append(f"- {p['title']} (score: {p.get('score', 0):.1f})")
            lines.append("")

        return "\n".join(lines)

    async def _handle_cleanup(self, params: dict) -> dict:
        """清理旧日志"""
        days = params.get('days', 30)
        cleaned = self.db.cleanup_old_scheduler_logs(days)
        return {'logs_cleaned': cleaned}

    # ==================== 任务执行 ====================

    async def execute_task(self, task_id: str) -> dict:
        """执行指定任务"""
        task = self.db.get_scheduler_task(task_id)
        if not task:
            return {'error': f'Task {task_id} not found'}

        task_type = task.get('taskType', '')
        handler = self._task_handlers.get(task_type)
        if not handler:
            return {'error': f'No handler for task type: {task_type}'}

        # 创建执行日志
        log_id = f"log_{uuid.uuid4().hex[:12]}"
        started_at = datetime.now().isoformat()
        self.db.add_scheduler_log({
            'id': log_id,
            'task_id': task_id,
            'task_name': task.get('name', ''),
            'started_at': started_at,
            'status': 'running',
            'created_at': started_at,
        })

        # 更新任务状态
        self.db.update_scheduler_task(task_id, {
            'last_run_at': started_at,
            'last_status': 'running',
        })

        try:
            params = task.get('params', {})
            result = await handler(params)

            finished_at = datetime.now().isoformat()
            duration_ms = int((datetime.fromisoformat(finished_at) - datetime.fromisoformat(started_at)).total_seconds() * 1000)

            # 更新日志
            self.db.update_scheduler_log(log_id, {
                'finished_at': finished_at,
                'status': 'completed',
                'duration_ms': duration_ms,
                'result': result,
            })

            # 更新任务统计
            self.db.update_scheduler_task(task_id, {
                'last_status': 'completed',
                'last_error': None,
                'last_duration_ms': duration_ms,
                'run_count': task.get('runCount', 0) + 1,
            })

            return result

        except Exception as e:
            finished_at = datetime.now().isoformat()
            duration_ms = int((datetime.fromisoformat(finished_at) - datetime.fromisoformat(started_at)).total_seconds() * 1000)
            error_msg = str(e)

            # 更新日志
            self.db.update_scheduler_log(log_id, {
                'finished_at': finished_at,
                'status': 'failed',
                'duration_ms': duration_ms,
                'error': error_msg,
            })

            # 更新任务统计
            self.db.update_scheduler_task(task_id, {
                'last_status': 'failed',
                'last_error': error_msg,
                'last_duration_ms': duration_ms,
                'error_count': task.get('errorCount', 0) + 1,
            })

            logger.error(f"Task {task_id} failed: {error_msg}")
            return {'error': error_msg}

    # ==================== APScheduler 管理 ====================

    def _schedule_task_to_apscheduler(self, task: dict):
        """将 DB 中的任务调度到 APScheduler"""
        task_id = task['id']

        # 移除旧调度
        try:
            self.scheduler.remove_job(task_id)
        except Exception:
            pass

        if not task.get('enabled'):
            return

        cron = task.get('cron')
        interval_hours = task.get('intervalHours')

        if cron:
            trigger = CronTrigger.from_crontab(cron)
        elif interval_hours:
            trigger = IntervalTrigger(hours=interval_hours)
        else:
            return

        def job_wrapper():
            asyncio.ensure_future(self.execute_task(task_id))

        job = self.scheduler.add_job(
            job_wrapper,
            trigger=trigger,
            id=task_id,
            name=task.get('name', task_id),
            replace_existing=True,
        )

        # 更新下次运行时间
        if job.next_run_time:
            self.db.update_scheduler_task(task_id, {
                'next_run_at': job.next_run_time.isoformat(),
            })

    def start(self):
        """启动调度器"""
        if self.scheduler.running:
            return

        self.scheduler.start()
        self._started_at = datetime.now()

        # 将所有启用的任务调度到 APScheduler
        tasks = self.db.get_scheduler_tasks()
        for task in tasks:
            if task.get('enabled'):
                self._schedule_task_to_apscheduler(task)

        logger.info(f"Scheduler started with {len(tasks)} tasks")

    def stop(self):
        """停止调度器"""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            self._started_at = None
            logger.info("Scheduler stopped")

    @property
    def is_running(self) -> bool:
        return self.scheduler.running

    # ==================== 任务 CRUD ====================

    def create_task(self, data: dict) -> Optional[dict]:
        """创建新任务"""
        task_id = data.get('id') or f"task_{uuid.uuid4().hex[:12]}"
        task_data = {
            'id': task_id,
            'name': data.get('name', '未命名任务'),
            'description': data.get('description', ''),
            'task_type': data.get('taskType', data.get('task_type', 'crawl')),
            'enabled': data.get('enabled', True),
            'cron': data.get('cron'),
            'interval_hours': data.get('intervalHours', data.get('interval_hours')),
            'params': data.get('params', {}),
            'subscription_id': data.get('subscriptionId', data.get('subscription_id')),
            'profile_id': data.get('profileId', data.get('profile_id')),
            'created_at': datetime.now().isoformat(),
        }

        if self.db.add_scheduler_task(task_data):
            task = self.db.get_scheduler_task(task_id)
            if task and self.scheduler.running:
                self._schedule_task_to_apscheduler(task)
            return task
        return None

    def update_task(self, task_id: str, updates: dict) -> Optional[dict]:
        """更新任务"""
        # 转换 camelCase
        normalized = {}
        for key, val in updates.items():
            if key == 'taskType':
                normalized['task_type'] = val
            elif key == 'intervalHours':
                normalized['interval_hours'] = val
            elif key == 'subscriptionId':
                normalized['subscription_id'] = val
            elif key == 'profileId':
                normalized['profile_id'] = val
            else:
                normalized[key] = val

        if self.db.update_scheduler_task(task_id, normalized):
            task = self.db.get_scheduler_task(task_id)
            if task and self.scheduler.running:
                self._schedule_task_to_apscheduler(task)
            return task
        return None

    def delete_task(self, task_id: str) -> bool:
        """删除任务"""
        try:
            self.scheduler.remove_job(task_id)
        except Exception:
            pass
        return self.db.delete_scheduler_task(task_id)

    def enable_task(self, task_id: str) -> bool:
        """启用任务"""
        if self.db.update_scheduler_task(task_id, {'enabled': True}):
            task = self.db.get_scheduler_task(task_id)
            if task and self.scheduler.running:
                self._schedule_task_to_apscheduler(task)
            return True
        return False

    def disable_task(self, task_id: str) -> bool:
        """禁用任务"""
        try:
            self.scheduler.remove_job(task_id)
        except Exception:
            pass
        return self.db.update_scheduler_task(task_id, {'enabled': False})

    # ==================== 查询 ====================

    def get_task(self, task_id: str) -> Optional[dict]:
        return self.db.get_scheduler_task(task_id)

    def list_tasks(self) -> list[dict]:
        return self.db.get_scheduler_tasks()

    def get_logs(self, task_id: str = None, status: str = None,
                 limit: int = 50, offset: int = 0) -> list[dict]:
        return self.db.get_scheduler_logs(task_id=task_id, status=status, limit=limit, offset=offset)

    def get_log_count(self, task_id: str = None) -> int:
        return self.db.get_scheduler_log_count(task_id)

    def get_status(self) -> dict:
        """获取调度器状态 — 对齐前端 SchedulerStatusResponse 接口"""
        tasks = self.list_tasks()
        running_count = sum(1 for t in tasks if t.get('lastStatus') == 'running')
        enabled_count = sum(1 for t in tasks if t.get('enabled'))
        uptime = 0
        if self._started_at:
            uptime = int((datetime.now() - self._started_at).total_seconds())

        return {
            "status": {
                "running": self.scheduler.running,
                "uptime_seconds": uptime,
                "tasks_total": len(tasks),
                "tasks_running": running_count,
                "tasks_enabled": enabled_count,
            },
            "tasks": [self._format_task_for_frontend(t) for t in tasks],
        }

    def _format_task_for_frontend(self, task: dict) -> dict:
        """格式化任务数据，对齐前端 SchedulerTask 接口"""
        return {
            'id': task['id'],
            'name': task.get('name', ''),
            'description': task.get('description', ''),
            'schedule': task.get('cron', ''),
            'status': self._map_task_status(task),
            'enabled': task.get('enabled', False),
            'last_run': task.get('lastRunAt'),
            'next_run': task.get('nextRunAt'),
            'last_duration_ms': task.get('lastDurationMs'),
            'run_count': task.get('runCount', 0),
            'error_count': task.get('errorCount', 0),
            'last_error': task.get('lastError'),
            'profile_id': task.get('profile_id'),
        }

    @staticmethod
    def _map_task_status(task: dict) -> str:
        """将 DB 状态映射到前端 TaskStatus"""
        if not task.get('enabled'):
            return 'disabled'
        last = task.get('lastStatus')
        if last == 'running':
            return 'running'
        if last == 'completed':
            return 'success'
        if last == 'failed':
            return 'failed'
        return 'idle'


# 全局调度器实例
_scheduler: Optional[SchedulerService] = None


def get_scheduler() -> SchedulerService:
    """获取全局调度器实例"""
    global _scheduler
    if _scheduler is None:
        _scheduler = SchedulerService()
    return _scheduler
