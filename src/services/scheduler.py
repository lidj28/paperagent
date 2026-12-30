"""Scheduler Service - 定时任务调度系统 (v2.0 DB持久化)

所有任务配置和执行日志持久化到 SQLite。
使用 PaperService 进行爬取，不再依赖 PaperAgentSystem。
"""
import asyncio
import json
import logging
from threading import Lock
import uuid
from datetime import datetime
from typing import Callable, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.memory import MemoryJobStore

from src.services.database import get_database
from src.services.notification import notify_task

logger = logging.getLogger(__name__)


# ==================== 默认任务定义 ====================

DEFAULT_TASKS = [
    {
        'id': 'daily_crawl',
        'name': '每日论文爬取',
        'description': '每天早上自动爬取所有启用订阅的最新论文（仅爬取，不分析）',
        'task_type': 'crawl',
        'enabled': True,
        'cron': '0 7 * * *',
        'params': {},
    },
    {
        'id': 'daily_crawl_analyze',
        'name': '每日爬取+快筛',
        'description': '爬取新论文 → 快筛（只看标题摘要，判断值不值得深读）。深读由用户在论文卡片上点',
        'task_type': 'crawl_and_analyze',
        'enabled': False,
        'cron': '0 8 * * *',
        'params': {'max_papers': 50},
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
        'cron': '0 3 * * sun',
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
        self._lifecycle_lock = asyncio.Lock()
        self._collection_lock = asyncio.Lock()
        self._running_tasks: set[str] = set()
        self._task_handlers: dict[str, Callable] = {}

        # 注册任务处理器
        self._register_handlers()
        # Seed 默认任务
        self._seed_default_tasks()
        self.db.recover_interrupted_scheduler_runs()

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
                seeded = {**default, 'created_at': datetime.now().isoformat()}
                if default["id"] == "daily_crawl" and existing_ids:
                    seeded["enabled"] = False
                self.db.add_scheduler_task(seeded)
                logger.info(f"Seeded scheduler task: {default['name']}")

        # Never replace a user's metadata-only choice with a model-backed task.
        analyze_task = existing_map.get('daily_crawl_analyze')
        # 存量迁移：这条任务的行为已从「爬完自动全量深度分析」换成「爬完只快筛」，
        # 老库里的名称/描述/参数还写着分析，界面上会误导用户
        if analyze_task and '分析' in (analyze_task.get('name') or ''):
            default = next(d for d in DEFAULT_TASKS if d['id'] == 'daily_crawl_analyze')
            self.db.update_scheduler_task('daily_crawl_analyze', {
                'name': default['name'],
                'description': default['description'],
            })
            logger.info("Migrated: daily_crawl_analyze 改为「爬取+快筛」，不再自动深度分析")

    # ==================== 任务处理器 ====================

    async def _handle_crawl(self, params: dict) -> dict:
        """Collect only enabled subscriptions due at the current trigger."""
        from src.services.paper_service import get_paper_service

        service = get_paper_service()
        sub_id = params.get("subscription_id")
        if sub_id:
            sub = service.get_subscription(sub_id)
            if not sub:
                raise ValueError("关联订阅不存在")
            results = [await service.crawl_subscription(sub_id)] if service._is_due(sub, datetime.now()) else []
        else:
            results = await service.crawl_all_enabled()
        errors = [error for result in results for error in result.errors]
        ids = list(dict.fromkeys(pid for result in results for pid in result.paper_ids))
        if errors and not ids and not any(result.sources_used for result in results):
            raise RuntimeError("；".join(errors[:3]))
        self.db.queue_scheduled_screenings(results)
        return {
            "subscriptions_crawled": len(results),
            "total_fetched": sum(result.papers_fetched for result in results),
            "total_stored": len(ids),
            "paper_ids": ids,
            "errors": errors,
        }

    async def _handle_crawl_and_analyze(self, params: dict) -> dict:
        """Consume this opted-in task's scheduled discoveries, oldest first."""
        from src.services.agent_profile import AgentProfileService, require_available_model
        from src.services.analysis.triage import get_triage_service

        model = {}
        if profile_id := params.get("profile_id"):
            profiles = AgentProfileService(self.db)
            profile = profiles.get_profile(profile_id)
            if not profile:
                raise ValueError("绑定的分析方案不存在，请重新选择")
            provider_id, model_id = profiles.resolve_analysis_model(profile_id, profile)
            require_available_model(self.db, provider_id, model_id)
            model = {"provider_id": provider_id, "model_id": model_id}

        result = await self._handle_crawl(params)
        limit = max(1, min(100, int(params.get("max_papers", 50))))
        task_id = params.get("scheduled_screening_id")
        if task_id:
            ids, total = self.db.pending_screenings(task_id, limit)
        else:
            # A one-off manual run of a disabled task has no standing permission.
            ids = result["paper_ids"][:limit]
            total = len(ids)
        result.update(crawled=result["total_stored"], candidates=len(ids), triaged=0,
                      pending=total - len(ids), profile_id=params.get("profile_id"), **model)
        if not ids:
            result["message"] = "没有待快筛的定时新增论文，未调用快筛"
            if task_id:
                self.db.finish_screenings(task_id, [])
            return result
        concurrency = max(1, min(4, int(params.get("concurrency", 1))))
        verdicts = await get_triage_service().triage_papers(ids, concurrency=concurrency, **model)
        deferred = {v.paper_id for v in verdicts if v.rate_limited}
        if task_id:
            self.db.finish_screenings(task_id, [pid for pid in ids if pid not in deferred])
            result["pending"] += len(deferred)
        worth = [v.paper_id for v in verdicts if v.worth_reading and not v.failed]
        failed = sum(v.failed for v in verdicts)
        result.update(
            triaged=len(verdicts) - failed, worth_reading=len(worth),
            skipped=len(verdicts) - len(worth) - failed, triage_failed=failed,
            worth_reading_ids=worth[:20], concurrency=concurrency,
        )
        if deferred:
            reason = next(v.reason for v in verdicts if v.rate_limited)
            remaining = (f"待下次快筛 {result['pending']} 篇" if task_id else "请在论文库手动重试未完成项")
            result["error"] = f"{reason}。已完成 {result['triaged']} 篇，{remaining}"
        elif failed and failed == len(verdicts):
            result["error"] = f"{failed} 篇快筛全部失败，{verdicts[0].reason}。请在论文库重试"
        return result

    async def _handle_daily_digest(self, params: dict) -> dict:
        """每日摘要 — 汇总当日爬取/分析结果，LLM 生成研究简报"""
        import sqlite3
        from datetime import timedelta

        # 查询过去 24 小时分析完成的论文
        cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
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

                # 被快筛挡掉的
                cursor.execute(
                    "SELECT COUNT(*) as total FROM paper_triage "
                    "WHERE worth_reading = 0 AND created_at >= ?",
                    (cutoff,),
                )
                triaged_out = cursor.fetchone()['total']

        except Exception as e:
            logger.error(f"Daily digest DB query failed: {e}")
            return {'status': 'error', 'error': str(e)}

        if not analyzed_papers:
            return {
                'status': 'empty',
                'message': '过去 24 小时没有已完成的深读，未调用模型或生成摘要',
                'total_crawled': total_crawled,
            }

        # 分级推荐
        must_read = [p for p in analyzed_papers if p.get('recommendation') == 'must_read']
        recommended = [p for p in analyzed_papers if p.get('recommendation') == 'recommended']
        optional = [p for p in analyzed_papers if p.get('recommendation') == 'optional']
        skip = [p for p in analyzed_papers if p.get('recommendation') == 'skip']

        # LLM 生成研究简报
        digest_text, generation = await self._generate_llm_digest(
            analyzed_papers, must_read, recommended, optional,
            total_crawled, triaged_out, cutoff
        )

        report_id = f"digest_{uuid.uuid4().hex[:8]}"
        saved = self.db.add_report({
            "id": report_id,
            "title": f"每日研究摘要 · {datetime.now():%Y-%m-%d}",
            "report_type": "daily_digest",
            "content": digest_text,
            "paper_count": len(analyzed_papers),
            "paper_ids": [p["id"] for p in analyzed_papers],
            "status": "published",
        })
        if not saved:
            raise RuntimeError("每日摘要保存失败，请检查本地存储")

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
            'generation': generation,
            'message': '已生成每日摘要' if generation == 'model' else '模型未生成简报，已保存本地模板摘要',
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
    ) -> tuple[str, str]:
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

            if not isinstance(analysis, dict):
                analysis = {}
            summary_text = (analysis.get('summary') or analysis.get('one_sentence_summary')
                            or analysis.get('markdown') or '')
            if not isinstance(summary_text, str):
                summary_text = ''
            key_findings = analysis.get('key_findings') or []
            if not isinstance(key_findings, list):
                key_findings = []
            evidence = analysis.get('substance') or {}
            if isinstance(evidence, dict) and evidence.get('sufficient') is False:
                summary_text = '[Insufficient evidence] ' + summary_text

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
            if not isinstance(llm_digest, str) or not llm_digest.strip():
                raise ValueError("模型返回空摘要")
            return header + llm_digest, "model"

        except Exception as e:
            logger.warning(f"LLM digest generation failed, using template: {e}")
            return self._generate_template_digest(
                analyzed_papers, must_read, recommended, optional,
                total_crawled, triaged_out, cutoff
            ), "template"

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

        # Current deep reports carry a free-text recommendation, unlike the legacy enum.
        others = [p for p in analyzed_papers if p.get("recommendation") not in {"must_read", "recommended", "optional"}]
        if others:
            lines.append("## 其他已深读论文")
            for p in others:
                lines.append(f"- {p['title']}  {p.get('recommendation') or ''}")
        return "\n".join(lines)

    async def _handle_cleanup(self, params: dict) -> dict:
        """清理旧日志"""
        days = params.get('days', 30)
        cleaned = self.db.cleanup_old_scheduler_logs(days)
        return {'logs_cleaned': cleaned}

    # ==================== 任务执行 ====================

    async def execute_task(self, task_id: str, *, scheduled: bool = False) -> dict:
        # Manual and APScheduler calls share the same event loop and must share a guard.
        if task_id in self._running_tasks:
            return {"error": "任务正在运行，请勿重复执行"}
        self._running_tasks.add(task_id)
        try:
            task = self.get_task(task_id)
            if task and task["taskType"] in {"crawl", "crawl_and_analyze"}:
                # Concurrent cron entries must share the same frequency check,
                # insert and triage sequence, regardless of task ID.
                async with self._collection_lock:
                    return await self._execute_once(task_id, scheduled=scheduled)
            return await self._execute_once(task_id, scheduled=scheduled)
        finally:
            self._running_tasks.discard(task_id)

    async def _execute_once(self, task_id: str, *, scheduled: bool) -> dict:
        """执行指定任务"""
        task = self.db.get_scheduler_task(task_id)
        if not task:
            return {'error': f'Task {task_id} not found'}
        if scheduled and (not task.get("enabled") or not self.is_running):
            return {"message": "定时任务已暂停，已跳过本次执行"}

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

        result = {}
        try:
            params = dict(task.get('params') or {})
            params["subscription_id"] = task.get("subscriptionId")
            params["profile_id"] = task.get("profileId")
            params["scheduled_screening_id"] = task_id if task.get("enabled") else None
            result = await handler(params)
            if result.get('error'):
                raise RuntimeError(str(result['error']))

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

            await notify_task(self.db, task, True)
            return result

        except (Exception, asyncio.CancelledError) as e:
            finished_at = datetime.now().isoformat()
            duration_ms = int((datetime.fromisoformat(finished_at) - datetime.fromisoformat(started_at)).total_seconds() * 1000)
            error_msg = "调度任务已中断" if isinstance(e, asyncio.CancelledError) else str(e)

            # 更新日志
            self.db.update_scheduler_log(log_id, {
                'finished_at': finished_at,
                'status': 'failed',
                'duration_ms': duration_ms,
                'error': error_msg,
                'result': result,
            })

            # 更新任务统计
            self.db.update_scheduler_task(task_id, {
                'last_status': 'failed',
                'last_error': error_msg,
                'last_duration_ms': duration_ms,
                'error_count': task.get('errorCount', 0) + 1,
            })

            if isinstance(e, asyncio.CancelledError):
                raise
            logger.error(f"Task {task_id} failed: {error_msg}")
            await notify_task(self.db, task, False)
            return {**result, 'error': error_msg}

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
            # Preserve the cadence across restarts. APScheduler advances a past
            # start date to the next future slot without replaying missed runs.
            try:
                anchor = datetime.fromisoformat(task.get("nextRunAt") or "")
            except ValueError:
                anchor = None
            trigger = IntervalTrigger(hours=interval_hours, start_date=anchor, timezone=self.scheduler.timezone)
        else:
            return

        # APScheduler must see the coroutine function. A sync wrapper runs in a
        # worker thread without the server's event loop.
        job = self.scheduler.add_job(
            self.execute_task,
            args=[task_id],
            kwargs={"scheduled": True},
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

    @property
    def autostart(self) -> bool:
        return self.db.general_settings().get("scheduler", {}).get("enabled", True)

    async def set_enabled(self, enabled: bool) -> None:
        """仅由订阅与定时面板改变开机状态。应用退出时直接调用 stop()。"""
        async with self._lifecycle_lock:
            self.db.set_scheduler_autostart(enabled)
            if enabled:
                self.start()
            else:
                self.stop()
                # AsyncIOScheduler 在下一次事件循环执行 shutdown。
                await asyncio.sleep(0)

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

    def _validate_task(self, data: dict) -> None:
        kind = data.get("task_type")
        if kind not in self._task_handlers:
            raise ValueError("未知的任务类型")
        if bool(data.get("cron")) == bool(data.get("interval_hours")):
            raise ValueError("请选择一种触发方式，填写 Cron 或间隔小时数")
        if data.get("cron"):
            CronTrigger.from_crontab(data["cron"])
        if data.get("subscription_id") is not None:
            if kind not in {"crawl", "crawl_and_analyze"} or not self.db.get_subscription(data["subscription_id"]):
                raise ValueError("任务不支持关联订阅，或该订阅已不存在")
        if data.get("profile_id") is not None:
            if kind != "crawl_and_analyze" or not self.db.get_agent_profile(data["profile_id"]):
                raise ValueError("仅快筛任务可选择分析方案，请检查方案是否存在")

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

        self._validate_task(task_data)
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

        current = self.get_task(task_id)
        if not current:
            return None
        # Let the user stop a task even after a referenced subscription/profile was deleted.
        if normalized == {"enabled": False}:
            return self.get_task(task_id) if self.disable_task(task_id) else None
        if normalized.get("cron") and "interval_hours" not in normalized:
            normalized["interval_hours"] = None
        if normalized.get("interval_hours") and "cron" not in normalized:
            normalized["cron"] = None
        if (normalized.get("interval_hours", current["intervalHours"]) != current["intervalHours"]
                or normalized.get("cron", current["cron"]) != current["cron"]):
            normalized["next_run_at"] = None
        self._validate_task({
            "task_type": current["taskType"], "cron": current["cron"],
            "interval_hours": current["intervalHours"],
            "subscription_id": current["subscriptionId"], "profile_id": current["profileId"],
            **normalized,
        })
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
        return self.update_task(task_id, {"enabled": True}) is not None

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

    def get_log_count(self, task_id: str = None, status: str = None) -> int:
        return self.db.get_scheduler_log_count(task_id, status)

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

    def _next_trigger(self, task_id: str):
        job = self.scheduler.get_job(task_id) if self.scheduler.running else None
        return job.next_run_time.isoformat() if job and job.next_run_time else None

    def _format_task_for_frontend(self, task: dict) -> dict:
        """格式化任务数据，对齐前端 SchedulerTask 接口"""
        pending = 0
        if task.get("taskType") == "crawl_and_analyze" and task.get("enabled"):
            _, pending = self.db.pending_screenings(task["id"], 1)
        return {
            'id': task['id'],
            'name': task.get('name', ''),
            'description': task.get('description', ''),
            'schedule': task.get('cron') or '',
            'subscription_id': task.get('subscriptionId'),
            'interval_hours': task.get('intervalHours'),
            'task_type': task.get('taskType'),
            'params': task.get('params', {}),
            'status': self._map_task_status(task),
            'enabled': task.get('enabled', False),
            'last_run': task.get('lastRunAt'),
            'next_run': self._next_trigger(task['id']),
            'last_duration_ms': task.get('lastDurationMs'),
            'run_count': task.get('runCount', 0),
            'error_count': task.get('errorCount', 0),
            'last_error': task.get('lastError'),
            'profile_id': task.get('profileId'),
            'pending_count': pending,
        }

    @staticmethod
    def _map_task_status(task: dict) -> str:
        """将 DB 状态映射到前端 TaskStatus"""
        last = task.get('lastStatus')
        if last == 'running':
            return 'running'
        if not task.get('enabled'):
            return 'disabled'
        if last == 'completed':
            return 'success'
        if last == 'failed':
            return 'failed'
        return 'idle'


# 全局调度器实例
_scheduler: Optional[SchedulerService] = None
_scheduler_lock = Lock()


def get_scheduler() -> SchedulerService:
    """获取全局调度器实例"""
    global _scheduler
    with _scheduler_lock:
        if _scheduler is None:
            _scheduler = SchedulerService()
    return _scheduler
