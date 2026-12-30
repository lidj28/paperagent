"""快筛 —— 采集回来几十篇时，先花一次便宜的调用决定哪几篇值得深读

与深度分析（harness.py）的分工是成本划出来的：
- 深读一篇要翻原文、查被引文献、跑代码核对，二三十次工具调用起步。几十篇
  全跑等于把预算烧光，而其中大半篇根本不该读。
- 快筛只吃标题 / 摘要 / 来源引用数 / 用户偏好画像，单次 LLM、不给工具、
  看不到原文，产出「值不值得深读 + 为什么 + 先核实哪一点」。

所以定时任务只跑快筛，深读只在用户点「深读」时启动 —— 判断权留给用户，
系统只负责把几十篇压成几篇候选。

诚实说明：快筛看不到原文，它的判断本质是「这篇声称做了什么」与「用户关心
什么」的匹配度，不是对论文质量的鉴定。提示词里已经把这条边界写死，避免它
拿摘要里的自夸当已核实的事实。
"""

import asyncio
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional

from src.services.analysis import prompts
from src.services.database import get_database
from src.services.llm import get_llm_service
from src.services.llm_adapters import RateLimitError
from src.services.model_runtime import ModelSettingsError

logger = logging.getLogger(__name__)

# 并发上限：本地代理扛不住太多并发长 prompt，一次四条足够把几十篇压到分钟级
DEFAULT_CONCURRENCY = 4
# 摘要之外不再喂东西，输出也就三四个字段，512 足够
MAX_TOKENS = 600


@dataclass
class TriageVerdict:
    """一篇论文的快筛结论"""

    paper_id: str
    worth_reading: bool
    confidence: float
    reason: str
    focus: str = ""
    model: str = ""
    triaged_at: str = field(default_factory=lambda: datetime.now().isoformat())
    # 调用失败时置位：这条不是判断，是「没筛成」。前端要区分开，
    # 否则一次代理抽风会被读成「模型认为这几十篇都不值得读」
    failed: bool = False
    rate_limited: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _parse_verdict(text: str) -> Optional[dict]:
    """从模型输出里抠出那个 JSON 对象

    容三种情况：干净 JSON、```json 围栏、前后带解说文字。
    嵌套花括号用括号配平扫，正则 `\\{[^{}]*\\}` 那种写法遇到 focus 里带
    花括号就会截断。
    """
    if not text:
        return None
    raw = text.strip()

    fence = re.search(r"```(?:json)?\s*(.+?)```", raw, re.DOTALL)
    if fence:
        raw = fence.group(1).strip()

    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    start = raw.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(raw)):
            if raw[i] == "{":
                depth += 1
            elif raw[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        data = json.loads(raw[start:i + 1])
                        if isinstance(data, dict):
                            return data
                    except json.JSONDecodeError:
                        break
        start = raw.find("{", start + 1)
    return None


def _coerce_bool(value) -> bool | None:
    """An absent or ambiguous verdict must remain retryable."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        label = value.strip().lower()
        if label in ("true", "yes", "1", "值得", "值得读", "值得深读"):
            return True
        if label in ("false", "no", "0", "不值得", "不值得读", "暂缓", "跳过"):
            return False
    return None


def _coerce_confidence(value) -> float:
    try:
        conf = float(value)
    except (TypeError, ValueError):
        return 0.5
    if conf > 1:  # 有的模型给 0-100
        conf = conf / 100
    return max(0.0, min(1.0, conf))


class TriageService:
    """批量快筛

    偏好画像一次取好、所有论文共享 —— 每篇都去查一遍纯属浪费，而且画像
    在一次批量里不会变。
    """

    def __init__(self, db=None):
        self.db = db or get_database()

    async def _preference_text(self) -> str:
        try:
            from src.services.preference_manager import PreferenceManager
            text = await PreferenceManager(self.db).get_preference_context()
            return text.strip() or "（尚未建立用户偏好画像 —— 按领域价值判断）"
        except Exception as e:
            logger.warning(f"[triage] 偏好画像读取失败: {e}")
            return "（偏好画像不可用 —— 按领域价值判断）"

    def _model_label(self, model_id: Optional[str]) -> str:
        """记下这条结论是谁给的

        没显式指定就落活跃模型名，而不是空串 —— 换模型后回头看时，
        「这批是旧模型筛的」是唯一能解释判断风格突变的线索。
        """
        if model_id:
            return model_id
        try:
            active = self.db.get_active_model() or {}
            return active.get("modelId") or ""
        except Exception:
            return ""

    async def triage_paper(
        self,
        paper: dict,
        preference_text: str,
        *,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
    ) -> TriageVerdict:
        """筛一篇。失败时返回 failed=True 而不是假装判断"""
        paper_id = paper.get("id") or paper.get("paper_id") or ""
        used_model = self._model_label(model_id)
        llm = get_llm_service()
        try:
            response = await llm.generate(
                prompt=prompts.triage_user(paper=paper, preference_text=preference_text),
                system_prompt=prompts.TRIAGE_SYSTEM,
                max_tokens=MAX_TOKENS,
                temperature=0.2,
                paper_id=paper_id or None,
                provider_id=provider_id,
                model_id=model_id,
            )
        except Exception as e:
            # A provider rejection is not a negative verdict. Keep raw provider
            # messages out of run status and user-facing scheduler history.
            cause = getattr(e.__cause__, "last_error", e)
            limited = isinstance(cause, RateLimitError) or getattr(cause, "status_code", None) == 429
            reason = f"快筛调用失败：{type(e).__name__}"
            if limited:
                retry = getattr(cause, "retry_after", None)
                reason = "模型服务限流（429）" + (f"，建议 {retry} 秒后重试" if retry else "，请稍后重试")
            elif isinstance(e, ModelSettingsError):
                reason = str(e)
            logger.warning("[triage] %s %s", paper_id, reason)
            return TriageVerdict(
                paper_id=paper_id,
                worth_reading=False,
                confidence=0.0,
                reason=reason,
                model=used_model,
                failed=True,
                rate_limited=limited,
            )

        data = _parse_verdict(response)
        worth = _coerce_bool((data or {}).get("worth_reading"))
        reason = (data or {}).get("reason")
        if worth is None or not isinstance(reason, str) or not reason.strip():
            logger.warning("[triage] %s 输出缺少可用的快筛结论或理由", paper_id)
            return TriageVerdict(
                paper_id=paper_id,
                worth_reading=False,
                confidence=0.0,
                reason="快筛缺少有效判断或理由，可重试",
                model=used_model,
                failed=True,
            )

        return TriageVerdict(
            paper_id=paper_id,
            worth_reading=worth,
            confidence=_coerce_confidence(data.get("confidence")),
            reason=reason.strip()[:500],
            focus=str(data.get("focus") or "").strip()[:500],
            model=used_model,
        )

    async def triage_papers(
        self,
        paper_ids: list[str],
        *,
        force: bool = False,
        concurrency: int = DEFAULT_CONCURRENCY,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        preference_text: Optional[str] = None,
    ) -> list[TriageVerdict]:
        """批量快筛；已筛过的默认跳过（force=True 时重筛）

        失败的那几篇不落库 —— 落了就会被当成「筛过了」，下次批量再也不碰它。
        """
        if not paper_ids:
            return []

        existing = {} if force else self.db.get_paper_triage_batch(paper_ids)
        todo = [pid for pid in paper_ids if pid not in existing]
        if not todo:
            return []

        if preference_text is None:
            preference_text = await self._preference_text()
        sem = asyncio.Semaphore(max(1, int(concurrency)))
        throttled = False

        async def one(pid: str) -> Optional[TriageVerdict]:
            nonlocal throttled
            paper = self.db.get_paper(pid)
            if not paper or (paper.get("is_analyzed") and not force):
                return None
            async with sem:
                if throttled:
                    return TriageVerdict(pid, False, 0, "模型服务限流，尚未发送本篇",
                                         failed=True, rate_limited=True)
                verdict = await self.triage_paper(
                    paper, preference_text, provider_id=provider_id, model_id=model_id
                )
                if verdict.rate_limited:
                    throttled = True
            if not verdict.failed and not self.db.upsert_paper_triage(pid, verdict.to_dict()):
                return TriageVerdict(
                    paper_id=pid, worth_reading=False, confidence=0.0,
                    reason="快筛结果保存失败，请检查本地存储", failed=True,
                )
            return verdict

        results = await asyncio.gather(*[one(pid) for pid in todo], return_exceptions=True)

        verdicts: list[TriageVerdict] = []
        for pid, item in zip(todo, results):
            if isinstance(item, BaseException):
                logger.warning(f"[triage] {pid} 意外异常: {type(item).__name__}: {item}")
                verdicts.append(TriageVerdict(
                    paper_id=pid, worth_reading=False, confidence=0.0,
                    reason=f"快筛异常：{type(item).__name__}", failed=True,
                ))
            elif item is not None:
                verdicts.append(item)

        passed = sum(1 for v in verdicts if v.worth_reading and not v.failed)
        failed = sum(1 for v in verdicts if v.failed)
        logger.info(
            f"[triage] 完成 {len(verdicts)} 篇：{passed} 篇值得深读，"
            f"{len(verdicts) - passed - failed} 篇可跳过，{failed} 篇失败"
        )
        return verdicts

    async def triage_pending(
        self,
        limit: int = 50,
        **kwargs,
    ) -> list[TriageVerdict]:
        """筛还没筛过的（定时任务用）"""
        return await self.triage_papers(self.db.list_untriaged_paper_ids(limit), **kwargs)


_service: Optional[TriageService] = None


def get_triage_service() -> TriageService:
    global _service
    if _service is None:
        _service = TriageService()
    return _service


__all__ = ["TriageService", "TriageVerdict", "get_triage_service"]
