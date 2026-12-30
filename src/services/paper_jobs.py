"""One user-initiated batch per desktop process, independent of the HTTP connection.

Persist the small, bounded list of results, not paper text or model credentials.
An interrupted process never silently spends a second analysis budget.
"""

import asyncio
import json
import logging
import uuid
from collections import Counter
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.services.agent_profile import AgentProfileService, require_available_model
from src.services.discovery import CollectionPlan, collect_source

logger = logging.getLogger(__name__)
ACTIVE = ("running", "stopping")
UNFINISHED = ("pending", "running")


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["collect", "triage", "deep"]
    plan: CollectionPlan | None = None
    auto_triage: bool = False
    paper_ids: list[str] = Field(default_factory=list, max_length=100)
    force: bool = False
    budget: int = Field(12, ge=4, le=100)
    profile_id: str | None = None

    @model_validator(mode="after")
    def valid_selection(self):
        if self.kind == "collect":
            if not self.plan or self.paper_ids or self.force or self.profile_id:
                raise ValueError("请指定采集范围")
            if self.auto_triage and len(self.plan.sources) * self.plan.max_results > 100:
                raise ValueError("自动快筛最多 100 篇，请缩小采集范围")
        else:
            if (
                self.plan
                or self.auto_triage
                or not self.paper_ids
                or any(not pid for pid in self.paper_ids)
            ):
                raise ValueError("批量分析需要明确选择论文")
            self.paper_ids = list(dict.fromkeys(self.paper_ids))
            if self.kind == "deep" and len(self.paper_ids) > 20:
                raise ValueError("单次最多深读 20 篇")
        return self


class JobConflictError(Exception):
    pass


def _now():
    return datetime.now().isoformat()


def _close_pending(job, status):
    for entry in job["items"] + job["sources"]:
        if entry["status"] in UNFINISHED:
            entry["status"] = status


class PaperJobs:
    def __init__(self, service):
        self.service = service
        self.db = service.db
        self.active = None
        self.task = None
        # The desktop server runs in one process. Recover snapshots on first use
        # after a restart, without automatically re-running a paid request.
        with self.db._connect() as conn:
            stale = conn.execute(
                "SELECT payload FROM discovery_jobs WHERE status IN ('running','stopping')"
            ).fetchall()
        for (raw,) in stale:
            job = json.loads(raw)
            # The analysis/triage commit may have succeeded just before shutdown,
            # even though the final batch snapshot did not.
            for item in job["items"]:
                if item["status"] != "running":
                    continue
                if job["kind"] == "deep" and item.get("run_id"):
                    saved = self.db.get_analysis_run(item["run_id"])
                    if saved and saved.get("report"):
                        item.update(status="done")
                elif job["phase"] == "triage":
                    verdict = self.db.get_paper_triage(item["paper_id"])
                    if verdict and (verdict.get("created_at") or "") >= job["created_at"]:
                        item.update(
                            status="done",
                            worth_reading=verdict["worth_reading"],
                            reason=verdict.get("reason"),
                        )
            _close_pending(job, "interrupted")
            states = {i["status"] for i in job["items"] + job["sources"]}
            if "interrupted" in states:
                job.update(status="interrupted", error="服务中断，未完成的任务可手动重试")
            elif "failed" in states:
                job["status"] = "partial" if "done" in states else "failed"
            else:
                job["status"] = "done"
            self._save(job)

    def _save(self, job):
        items = job["items"]
        counts = Counter(item["status"] for item in items)
        counts["total"] = len(items)
        counts["worth"] = sum(bool(item.get("worth_reading")) for item in items)
        job.update(counts=dict(counts), updated_at=_now())
        with self.db._connect() as conn:
            conn.execute(
                """INSERT INTO discovery_jobs (id,created_at,status,payload) VALUES (?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET status=excluded.status,payload=excluded.payload""",
                (job["id"], job["created_at"], job["status"], json.dumps(job, ensure_ascii=False)),
            )

    def recent(self, limit):
        with self.db._connect() as conn:
            rows = conn.execute(
                """SELECT json_remove(payload, '$.items') FROM discovery_jobs
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def get(self, job_id):
        with self.db._connect() as conn:
            row = conn.execute(
                "SELECT payload FROM discovery_jobs WHERE id=?", (job_id,)
            ).fetchone()
        if not row:
            raise KeyError("找不到该任务")
        job = json.loads(row[0])
        if job["status"] in ACTIVE and job["kind"] == "deep":
            from src.services.analysis.intervention import get_run

            for item in job["items"]:
                if item["status"] == "running" and item.get("run_id"):
                    run = get_run(item["run_id"])
                    if run:
                        item.update(
                            stage=run.stage,
                            paused=run.is_paused,
                            rounds=run.state.rounds_used if run.state else 0,
                        )
        return job

    def _items(self, ids):
        if not ids:
            return []
        with self.db._connect() as conn:
            titles = dict(
                conn.execute(
                    "SELECT id, title FROM papers WHERE id IN (SELECT value FROM json_each(?))",
                    (json.dumps(ids),),
                )
            )
        if any(pid not in titles for pid in ids):
            raise KeyError("选择中有不存在的论文，请刷新后重选")
        return [dict(paper_id=pid, title=titles[pid], status="pending") for pid in ids]

    def start(self, request: JobRequest):
        if self.active:
            raise JobConflictError("已有任务正在执行，请等待完成或停止后续任务")
        defaults = {}
        if request.profile_id:
            profiles = AgentProfileService(self.db)
            if not profiles.get_profile(request.profile_id):
                raise KeyError("分析方案已不存在")
            defaults = profiles.resolve_analysis_defaults(request.profile_id)
            require_available_model(self.db, defaults.get("provider_id"), defaults.get("model_id"))
            if request.kind == "deep" and "budget" not in request.model_fields_set and "budget" in defaults:
                if defaults["budget"] > 100:
                    raise ValueError("批量深读每篇最多 100 轮，请手动指定本次轮次")
                request = request.model_copy(update={"budget": defaults["budget"]})
        if (request.kind != "collect" or request.auto_triage) and not defaults.get("model_id"):
            active = self.db.get_active_model() or {}
            if active.get("modelId"):
                defaults["model_id"] = active["modelId"]
                defaults["provider_id"] = active.get("providerId")
        job = {
            "id": uuid.uuid4().hex,
            "kind": request.kind,
            "created_at": _now(),
            "model_id": defaults.get("model_id"),
            "status": "running",
            "phase": request.kind,
            "options": request.model_dump(mode="json", exclude={"paper_ids", "kind"}),
            "sources": [{"source": name, "status": "pending"} for name in request.plan.sources]
            if request.plan
            else [],
            "items": self._items(request.paper_ids),
        }
        self._save(job)
        self.active = job
        self.task = asyncio.create_task(self._execute(job, request, defaults))
        return {"id": job["id"], "status": "running"}

    def stop(self, job_id):
        if not self.active or self.active["id"] != job_id:
            raise JobConflictError("这项任务已经结束")
        self.active["status"] = "stopping"
        self._save(self.active)
        return {"id": job_id, "status": "stopping"}

    def retry(self, job_id, part=None):
        old = self.get(job_id)
        if old["status"] in ACTIVE:
            raise JobConflictError("任务仍在进行中")
        retryable = ("failed", "interrupted", "cancelled")
        ids = [i["paper_id"] for i in old["items"] if i["status"] in retryable]
        if old["kind"] == "collect":
            sources = [s["source"] for s in old["sources"] if s["status"] in retryable]
            if sources and part != "items":
                old["options"]["plan"]["sources"] = sources
                return self.start(JobRequest(kind="collect", **old["options"]))
            if ids and old["options"]["auto_triage"] and part != "sources":
                return self.start(JobRequest(kind="triage", paper_ids=ids))
        elif ids and part != "sources":
            return self.start(JobRequest(kind=old["kind"], paper_ids=ids, **old["options"]))
        raise JobConflictError("没有需要重试的项目")

    async def _execute(self, job, request, defaults):
        try:
            if request.plan:
                for source in job["sources"]:
                    if job["status"] == "stopping":
                        break
                    source["status"] = "running"
                    self._save(job)
                    result = await collect_source(self.service, source["source"], request.plan)
                    items = self._items(result.pop("paper_ids"))
                    if not request.auto_triage:
                        for item in items:
                            item["status"] = "done"
                    job["items"].extend(items)
                    source.update(result, status="failed" if result["error"] else "done")
                    self._save(job)
            if request.kind == "triage" or request.auto_triage:
                job["phase"] = "triage"
                await self._triage(job, request, defaults)
            if request.kind == "deep":
                await self._deep(job, request, defaults)

            if job["status"] == "stopping":
                _close_pending(job, "cancelled")
                job["status"] = "stopped"
            else:
                states = {i["status"] for i in job["items"] + job["sources"]}
                if "failed" in states:
                    job["status"] = (
                        "partial" if "done" in states or "skipped" in states else "failed"
                    )
                else:
                    job["status"] = "done"
        except asyncio.CancelledError:
            _close_pending(job, "interrupted")
            job["status"] = "interrupted"
            raise
        except Exception as exc:
            logger.exception("Paper batch %s failed", job["id"])
            _close_pending(job, "failed")
            job.update(status="failed", error=f"任务异常（{type(exc).__name__}）")
        finally:
            self.active = None
            self._save(job)

    async def _triage(self, job, request, defaults):
        from src.services.analysis.triage import TriageService

        service = TriageService(self.db)
        items = job["items"]
        if not items or job["status"] == "stopping":
            return
        preferences = await service._preference_text()
        for start in range(0, len(items), 4):
            if job["status"] == "stopping":
                break
            chunk = items[start : start + 4]
            for item in chunk:
                item["status"] = "running"
            self._save(job)
            verdicts = await service.triage_papers(
                [i["paper_id"] for i in chunk],
                force=request.force,
                provider_id=defaults.get("provider_id"),
                model_id=defaults.get("model_id"),
                preference_text=preferences,
            )
            by_id = {v.paper_id: v for v in verdicts}
            for item in chunk:
                verdict = by_id.get(item["paper_id"])
                if not verdict:
                    item.update(status="skipped", reason="已有快筛结论或深读报告")
                elif verdict.failed:
                    item.update(status="failed", reason=verdict.reason)
                else:
                    item.update(
                        status="done", worth_reading=verdict.worth_reading, reason=verdict.reason
                    )
            if any(v.rate_limited for v in verdicts):
                for item in items[start + len(chunk):]:
                    item.update(status="failed", reason="模型服务限流，尚未发送本篇，稍后可重试")
                self._save(job)
                break
            self._save(job)

    async def _deep(self, job, request, defaults):
        from src.services.analysis.harness import AnalysisConfig
        from src.services.analysis.intervention import get_active_run_for_paper, start_run

        # Only an explicitly chosen profile may extend the batch's tool access.
        options = {
            "code_exec": False,
            "web_search": False,
            "skills": False,
            "history_search": False,
            **defaults,
            "budget": request.budget,
            "profile_id": request.profile_id,
            "finalize_at_budget": True,
        }
        for item in job["items"]:
            if job["status"] == "stopping":
                break
            pid = item["paper_id"]
            try:
                paper = self.db.get_paper(pid)
                existing = get_active_run_for_paper(pid)
                if not paper:
                    item.update(status="failed", reason="论文不存在")
                elif existing and not existing.done:
                    item.update(status="skipped", reason="单篇分析正在进行", run_id=existing.run_id)
                elif paper["is_analyzed"] and not request.force:
                    item.update(status="skipped", reason="已有深读报告")
                else:
                    run = start_run(AnalysisConfig(paper_id=pid, **options))
                    item.update(status="running", run_id=run.run_id)
                    self._save(job)
                    try:
                        await asyncio.shield(run.task)
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():
                            raise
                    stored = self.db.get_analysis_run(run.run_id)
                    if stored and stored.get("report"):
                        item["status"] = "done"
                    else:
                        item.update(
                            status="failed", reason=(run.error or "分析已停止，未生成报告")[:250]
                        )
            except Exception as exc:
                logger.exception("Analysis failed for paper %s", pid)
                item.update(status="failed", reason=f"分析失败（{type(exc).__name__}）")
            self._save(job)
