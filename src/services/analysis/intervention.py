"""可干预的分析运行体

harness 负责「怎么分析」，这个模块负责「跑的过程中人能插手」。两件事分开：
harness.run() 是一个纯事件生成器，这里把它挂到后台任务上，事件先落缓冲区
再落库，HTTP 连接只是缓冲区的订阅者 —— 关页面、刷新、断网都不中断分析，
重连按 index 续读即可（沿用 assistant_chat.TopicRun 已验证过的形状）。

四种干预都不打断进行中的工具调用，而是在**轮次边界**生效（见
AnalysisRoundControl.before_round）：
- 插话：入队，下一轮作为 <user_interjection> 拼进上下文
- 暂停/继续/终止：asyncio.Event 门闩
- 编辑中间产物：改内存 + 落库，并把「这条被你改过」如实告诉模型
- 回退重跑：作废该待办名下的结论，待办置回 pending，注入重做指令

harness 要先抽 PDF、建大纲才建得出 control，这中间有好几秒，而页面在
POST /runs 返回时就已经把干预按钮点亮了。这段空窗期里的操作由
_ControlRef 攒下、control 落位时补发，而不是静默丢掉。

预算用尽时不是硬停：挂起一个 Future 等用户决定加不加轮次，超时无人应答
才回落到「用已有结论收尾」。
"""

import asyncio
import logging
import time
import uuid
from datetime import datetime
from typing import AsyncGenerator, Optional

from src.services.analysis.harness import AnalysisConfig, get_harness
from src.services.database import get_database

logger = logging.getLogger(__name__)

# 运行结束后的保留时长：期间刷新页面仍能从缓冲区拉到完整事件流
_RUN_RETENTION_SEC = 1800

# 不落库的事件类型：逐字增量，落库等于把一次运行写成几万行，
# 而刷新页面时前端要的是「发生了什么」，不是打字过程
_TRANSIENT_EVENTS = {"chunk", "thinking_delta", "ping"}

# 预算耗尽后等待用户决定的时长；超时按「无人应答」处理
_BUDGET_WAIT_SEC = 600


class _ControlRef(dict):
    """control 落位时机的桥接

    harness 把 control / state 放进这个 dict 时，运行才真正可干预。在那之前
    用户已经能点暂停、发插话了 —— 这个子类在 control 写入的瞬间回调运行体，
    把空窗期攒下的干预补上，避免「接口报了成功、实际什么都没发生」。
    """

    def __init__(self, run: "AnalysisRun"):
        super().__init__()
        self._run = run

    def __setitem__(self, key, value) -> None:
        super().__setitem__(key, value)
        if key == "control" and value is not None:
            self._run._flush_pending(value)


class AnalysisRun:
    """一次深度分析的后台运行"""

    def __init__(self, run_id: str, paper_id: str, config: AnalysisConfig):
        self.run_id = run_id
        self.paper_id = paper_id
        self.config = config

        self.events: list[dict] = []
        self.done = False
        self.error: Optional[str] = None
        self.finished_at: Optional[float] = None
        self.stage = "plan"

        self._updated = asyncio.Event()
        self._control_ref: dict = _ControlRef(self)
        self._budget_waiter: Optional[asyncio.Future] = None
        self.task: Optional[asyncio.Task] = None

        # control 就绪前攒下的干预，由 _flush_pending 补发
        self._pending_pause = False
        self._pending_abort: Optional[str] = None
        self._pending_interjections: list[str] = []
        self._pending_budget = 0

    # ------------------------------------------------------------ 运行态
    @property
    def control(self):
        return self._control_ref.get("control")

    @property
    def state(self):
        return self._control_ref.get("state")

    @property
    def is_paused(self) -> bool:
        """真的停在轮次边界上了

        闸门落下但当前这一轮还在跑时不算 —— 那种中间态由 pause_requested 表达，
        免得刷新页面时界面显示「已暂停」而流还在动。
        """
        if self.done:
            return False
        control = self.control
        return bool(control.is_pause_effective) if control else False

    @property
    def pause_requested(self) -> bool:
        """已受理暂停，但还没走到轮次边界（含 control 未就绪时攒下的）"""
        if self.done:
            return False
        control = self.control
        if not control:
            return self._pending_pause
        return control.is_paused and not control.is_pause_effective

    def _flush_pending(self, control) -> None:
        """control 刚落位：把空窗期攒下的干预依次补上

        顺序按语义来：终止一旦攒下，后面几项都没意义了；否则先加预算、再补
        插话、最后落暂停闸 —— 这样插话内容能进到停下来之前的那一轮上下文。
        """
        if self._pending_abort is not None:
            reason, self._pending_abort = self._pending_abort, None
            self._pending_pause = False
            self._pending_interjections.clear()
            self._pending_budget = 0
            control.abort(reason)
            return

        if self._pending_budget:
            extra, self._pending_budget = self._pending_budget, 0
            control.grant_budget(extra)
            get_database().update_analysis_run(self.run_id, budget=control.budget)

        while self._pending_interjections:
            control.intervene(self._pending_interjections.pop(0))

        if self._pending_pause:
            self._pending_pause = False
            control.pause()
            get_database().update_analysis_run(self.run_id, status="paused")

    def status(self) -> dict:
        state = self.state
        control = self.control
        return {
            "run_id": self.run_id,
            "paper_id": self.paper_id,
            "done": self.done,
            "error": self.error,
            "paused": self.is_paused,
            "pause_requested": self.pause_requested,
            "stage": self.stage,
            "event_count": len(self.events),
            "rounds_used": state.rounds_used if state else 0,
            "budget": control.budget if control else self.config.budget + self._pending_budget,
            "awaiting_budget": bool(self._budget_waiter and not self._budget_waiter.done()),
            "todos": [t.to_dict() for t in state.todos] if state else [],
            "findings": [f.to_dict() for f in state.findings] if state else [],
            "report": state.report if state else None,
        }

    # ------------------------------------------------------------ 事件泵
    async def _pump(self) -> None:
        db = get_database()
        harness = get_harness()
        gen = harness.run(
            self.config,
            control_ref=self._control_ref,
            on_budget_exhausted=self._ask_budget,
            # control / state 的事件直投缓冲区：暂停与预算询问都是「先发事件、
            # 再阻塞」，走 harness 内部 buffer 的话事件会被卡到解除阻塞之后才
            # 出来 —— 那正是用户最需要看到它的时候
            emit_sink=self._push,
        )
        try:
            async for ev in gen:
                index = len(self.events)
                self.events.append(ev)
                self._persist(db, index, ev)
                self._updated.set()
        except asyncio.CancelledError:
            self.events.append({"type": "notice", "content": "分析已被终止"})
            raise
        except Exception as e:
            logger.error(f"[analysis] 运行异常 run={self.run_id}: {e}", exc_info=True)
            self.error = str(e)
            self.events.append({"type": "error", "content": f"分析失败: {e}"})
        finally:
            self.done = True
            self.finished_at = time.monotonic()
            state = self.state
            if state and state.report:
                # A later successful round can recover from a transient failure.
                self.error = None
            elif (self.config.finalize_at_budget and state
                  and state.rounds_used >= self.config.budget and not self.error):
                self.error = "达到批量轮次上限，未生成报告。可在运行中心检查已有结论。"
            db.update_analysis_run(
                self.run_id,
                status="failed" if self.error else ("done" if (state and state.report) else "stopped"),
                stage=self.stage,
                rounds_used=state.rounds_used if state else 0,
                error=self.error,
                finished_at=datetime.now().isoformat(),
            )
            self._updated.set()

    def _persist(self, db, index: int, ev: dict) -> None:
        """把结构性事件与派生状态落库（落库失败不能拖垮运行）"""
        etype = ev.get("type")
        try:
            if etype not in _TRANSIENT_EVENTS:
                payload = {k: v for k, v in ev.items() if k != "type"}
                db.append_analysis_event(self.run_id, index, etype or "unknown", payload)

            if etype == "stage":
                self.stage = ev.get("stage") or self.stage
                db.update_analysis_run(self.run_id, stage=self.stage)
            elif etype == "error":
                self.error = ev.get("content") or "分析失败"
            elif etype == "todos_updated":
                db.save_analysis_todos(self.run_id, ev.get("todos") or [])
            elif etype == "finding":
                db.upsert_analysis_finding(self.run_id, ev)
            elif etype == "report":
                # 去掉信封上的 type，库里存的是报告本身
                report = {k: v for k, v in ev.items() if k != "type"}
                db.update_analysis_run(self.run_id, report=report, stage="done")
                self._write_back_to_paper(db, report)
            elif etype == "run_finished":
                db.update_analysis_run(self.run_id, rounds_used=ev.get("rounds_used") or 0)
        except Exception as e:
            logger.warning(f"[analysis] 事件落库失败 run={self.run_id} type={etype}: {e}")

    def _write_back_to_paper(self, db, report: dict) -> None:
        """把报告结论回写到 papers 行

        不回写的话，深读产出只活在 analysis_runs 里：论文卡片仍显示「未分析」、
        每日摘要（读 papers.is_analyzed）永远是空的、跨论文对比也检索不到这篇。

        总分取有分的维度的平均 —— 拿不到证据的维度是 null（见 write_report 的
        评分闸门），不能当 0 拉低均值，也不该拿来凑数。五维全空就不写分，
        只标记已分析。
        """
        scores = (report.get("scores") or {}) if isinstance(report, dict) else {}
        values = [
            float(v["score"]) for v in scores.values()
            if isinstance(v, dict) and isinstance(v.get("score"), (int, float))
        ]
        overall = round(sum(values) / len(values), 2) if values else 0.0

        recommendation = (report.get("recommendation") or "").strip()
        analysis = {
            "source": "analysis_run",
            "run_id": self.run_id,
            "markdown": report.get("markdown") or "",
            "scores": scores,
            "recommendation": recommendation,
            "finding_count": report.get("finding_count") or 0,
            "substance": report.get("substance"),
            "dimension_scores": {
                dim: v.get("score") for dim, v in scores.items()
                if isinstance(v, dict) and v.get("score") is not None
            },
        }
        try:
            db.update_paper_analysis(self.paper_id, analysis, overall, recommendation)
        except Exception as e:
            logger.warning(f"[analysis] 报告回写 papers 失败 paper={self.paper_id}: {e}")

    async def follow(self, from_index: int = 0) -> AsyncGenerator[tuple[int, dict], None]:
        """从 from_index 订阅事件；运行结束且事件读完后正常返回"""
        i = max(0, from_index)
        while True:
            if i < len(self.events):
                yield i, self.events[i]
                i += 1
                continue
            if self.done:
                return
            self._updated.clear()
            if i < len(self.events) or self.done:
                continue
            try:
                await asyncio.wait_for(self._updated.wait(), timeout=15)
            except asyncio.TimeoutError:
                # 心跳：长工具调用期间别让代理/浏览器掐断空闲连接
                yield -1, {"type": "ping"}

    def _push(self, ev: dict) -> None:
        """把一条事件直接放进缓冲区并落库

        两个来源：一是干预动作自己产生的事件（不经过 harness），二是 harness
        里 control / state 的 emit —— 后者作为 emit_sink 传进去，这样
        「先发事件再阻塞」的暂停与预算询问才能当场推给前端。
        """
        index = len(self.events)
        self.events.append(ev)
        self._persist(get_database(), index, ev)
        self._updated.set()

    # ------------------------------------------------------------ 预算询问
    async def _ask_budget(self, round_num: int) -> Optional[int]:
        """轮次用尽 —— 挂起等用户决定，而不是直接停"""
        if self.config.finalize_at_budget:
            return None
        loop = asyncio.get_running_loop()
        self._budget_waiter = loop.create_future()
        try:
            return await asyncio.wait_for(self._budget_waiter, timeout=_BUDGET_WAIT_SEC)
        except asyncio.TimeoutError:
            self._push({
                "type": "notice",
                "content": f"轮次预算用尽后 {_BUDGET_WAIT_SEC // 60} 分钟无人应答，按已有结论收尾",
            })
            return None
        finally:
            self._budget_waiter = None

    def grant_budget(self, extra_rounds: int) -> bool:
        """追加轮次；正在等待时唤醒，否则直接加到 control 上"""
        extra = max(0, int(extra_rounds))
        control = self.control
        waiter = self._budget_waiter
        if waiter and not waiter.done():
            # 当场加满再唤醒，而不是把数字丢给 before_round 去加 —— 否则
            # 「刚点完加 4 轮就去查状态」会读到唤醒前的旧预算，看着像没生效。
            # 唤醒值给 0：harness 那边按 `is not None` 判断要不要继续，
            # 再 grant 一次 0 是空操作，不会重复计入
            if control:
                control.grant_budget(extra)
                get_database().update_analysis_run(self.run_id, budget=control.budget)
            else:
                self._pending_budget += extra
            waiter.set_result(0)
            self._push({"type": "budget_granted", "extra_rounds": extra})
            return True
        if self.done:
            return False
        if not control:
            self._pending_budget += extra
        else:
            control.grant_budget(extra)
            get_database().update_analysis_run(self.run_id, budget=control.budget)
        self._push({"type": "budget_granted", "extra_rounds": extra})
        return True

    def decline_budget(self) -> bool:
        """不加轮次，让它用现有结论收尾

        只在「正卡在预算询问上」时有意义：唤醒 waiter 返回 None，
        harness 会切到 FINALIZE 让模型写报告 —— 与终止不同，报告还是要的。
        """
        waiter = self._budget_waiter
        if not waiter or waiter.done():
            return False
        waiter.set_result(None)
        self._push({"type": "notice", "content": "不再加轮次，让它用现有结论收尾"})
        return True

    # ------------------------------------------------------------ 干预动作
    def intervene(self, message: str) -> bool:
        if self.done:
            return False
        control = self.control
        if not control:
            self._pending_interjections.append(message)
        else:
            control.intervene(message)
        self._push({"type": "interjection_queued", "message": message})
        return True

    def pause(self) -> bool:
        if self.done:
            return False
        control = self.control
        if not control:
            self._pending_pause = True
        else:
            control.pause()
            get_database().update_analysis_run(self.run_id, status="paused")
        # 真正停住是在轮次边界（那时 harness 会发 paused 事件），这里只回执
        # 「已受理」，免得用户以为点了没反应又猛点
        self._push({
            "type": "pause_requested",
            "content": "已请求暂停 —— 当前这一轮工具调用跑完后停下",
        })
        return True

    def resume(self) -> bool:
        if self.done:
            return False
        control = self.control
        if not control:
            # 还没停下就要继续：把攒着的暂停撤掉即可
            self._pending_pause = False
        else:
            control.resume()
            get_database().update_analysis_run(self.run_id, status="running")
        return True

    def abort(self, reason: str = "用户终止") -> bool:
        control = self.control
        if control:
            control.abort(reason)
        else:
            # 交底阶段（还在抽 PDF 建大纲）：取消任务是最快的，但取消若落在
            # 两个 await 之间没赶上，_pending_abort 会在 control 落位时兜底
            self._pending_abort = reason
            if self.task and not self.task.done():
                self.task.cancel()
        waiter = self._budget_waiter
        if waiter and not waiter.done():
            waiter.set_result(None)
        return True

    def edit_finding(self, finding_id: str, updates: dict) -> Optional[dict]:
        """编辑一条结论

        改内存也改库，并把这次修改如实告诉模型 —— 否则模型的上下文里还是
        旧版本，后面写报告仍会引用被你改掉的说法。
        """
        state = self.state
        if not state:
            return None
        finding = state.get_finding(finding_id)
        if not finding:
            return None

        changed = []
        if "claim" in updates and updates["claim"] is not None:
            finding.claim = str(updates["claim"]).strip()
            changed.append("结论")

        # 锚点/说明/类型/置信度是一组相互依赖的字段（kind 决定证据形状），
        # 逐字段各改各的会放进来不自洽的组合。所以先合成一份完整候选值，
        # 整体过一次 validate_finding，通过了再落到 finding 上
        prospective = {
            "kind": updates.get("kind") if updates.get("kind") is not None else finding.kind,
            "anchors": list(updates["anchors"]) if updates.get("anchors") is not None else list(finding.anchors),
            "detail": str(updates["detail"]).strip() if updates.get("detail") is not None else finding.detail,
            "confidence": updates.get("confidence") or finding.confidence,
        }
        normalized, error = state.validate_finding(**prospective)
        if error:
            raise ValueError(error)

        if updates.get("detail") is not None and normalized["detail"] != finding.detail:
            changed.append("说明")
        if updates.get("anchors") is not None and normalized["anchors"] != finding.anchors:
            changed.append("锚点")
        if normalized["kind"] != finding.kind:
            changed.append(f"类型→{normalized['kind']}")
        if normalized["confidence"] != finding.confidence:
            changed.append(f"置信度→{normalized['confidence']}")

        finding.detail = normalized["detail"]
        finding.anchors = normalized["anchors"]
        finding.kind = normalized["kind"]
        finding.confidence = normalized["confidence"]
        finding.edited_by_user = True

        get_database().upsert_analysis_finding(self.run_id, finding.to_dict())
        self._push({"type": "finding_edited", **finding.to_dict()})

        control = self.control
        if control and not self.done:
            control.intervene(
                f"用户修改了结论 {finding.id}（{'/'.join(changed) or '内容'}），"
                f"以这一版为准：{finding.claim}"
                + (f"（证据 {' '.join(finding.anchors)}）" if finding.anchors else "")
                + "。后续引用和报告都要用改后的版本。"
            )
        return finding.to_dict()

    def rerun_todo(self, todo_id: str, note: str = "") -> Optional[dict]:
        """回退重跑某条待办：作废其下结论 + 置回 pending + 注入重做指令"""
        state = self.state
        control = self.control
        if not state or not control or self.done:
            return None
        todo = state.get_todo(todo_id)
        if not todo:
            return None

        dropped = [f for f in state.findings if f.todo_id == todo_id]
        state.findings = [f for f in state.findings if f.todo_id != todo_id]
        revoked = get_database().revoke_analysis_findings_by_todo(self.run_id, todo_id)

        todo.status = "pending"
        if note:
            todo.note = note
        get_database().save_analysis_todos(self.run_id, [t.to_dict() for t in state.todos])

        self._push({
            "type": "todo_rerun",
            "todo_id": todo_id,
            "revoked_findings": [f.id for f in dropped],
            "revoked_count": revoked,
        })
        self._push({"type": "todos_updated", "todos": [t.to_dict() for t in state.todos]})

        control.intervene(
            f"重做待办 {todo_id}「{todo.text}」。之前这条下面的结论"
            f"（{', '.join(f.id for f in dropped) or '无'}）已作废，不要再引用。"
            + (f"注意：{note}" if note else "重新定位原文证据后再提交 record_finding。")
        )
        return todo.to_dict()


# run_id → 运行；同一篇论文同时只允许一个进行中的运行
_runs: dict[str, AnalysisRun] = {}


def _gc_runs() -> None:
    now = time.monotonic()
    for rid, run in list(_runs.items()):
        if run.done and run.finished_at and now - run.finished_at > _RUN_RETENTION_SEC:
            _runs.pop(rid, None)


def get_run(run_id: str) -> Optional[AnalysisRun]:
    _gc_runs()
    return _runs.get(run_id)


def get_active_run_for_paper(paper_id: str) -> Optional[AnalysisRun]:
    """取该论文进行中（或刚结束仍在保留期内）的运行"""
    _gc_runs()
    for run in _runs.values():
        if run.paper_id == paper_id and not run.done:
            return run
    latest = None
    for run in _runs.values():
        if run.paper_id == paper_id:
            if latest is None or (run.finished_at or 0) > (latest.finished_at or 0):
                latest = run
    return latest


def start_run(config: AnalysisConfig) -> AnalysisRun:
    """启动一次后台深度分析；该论文已有进行中的运行则直接复用"""
    _gc_runs()
    existing = get_active_run_for_paper(config.paper_id)
    if existing and not existing.done:
        return existing

    run_id = config.run_id or uuid.uuid4().hex
    config.run_id = run_id

    get_database().create_analysis_run(
        run_id=run_id,
        paper_id=config.paper_id,
        budget=config.budget,
        profile_id=config.profile_id,
        config={
            "self_refute": config.self_refute,
            "finalize_at_budget": config.finalize_at_budget,
            "web_search": config.web_search,
            "skills": config.skills,
            "code_exec": config.code_exec,
            "history_search": config.history_search,
            "history_top_k": config.history_top_k,
            "reasoning_effort": config.reasoning_effort,
            "knowledge_base_ids": config.knowledge_base_ids,
            "mcp_mode": config.mcp_mode,
            "mcp_servers": config.mcp_servers,
            "provider_id": config.provider_id,
            "model_id": config.model_id,
        },
    )

    run = AnalysisRun(run_id, config.paper_id, config)
    _runs[run_id] = run
    run.task = asyncio.create_task(run._pump())
    return run


__all__ = [
    "AnalysisRun",
    "get_active_run_for_paper",
    "get_run",
    "start_run",
]
