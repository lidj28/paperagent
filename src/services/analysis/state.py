"""单次分析运行的可变状态（待办 / 结论 / 报告）

工具是注册在全局 `ToolExecutor` 上的单例，拿不到「当前是哪次运行」。
所以用 contextvars 把运行态挂在执行上下文里：harness 在启动一次运行时
`use_state(state)`，其后该协程树里所有工具调用都能 `current_state()` 拿到它。
并发跑多篇论文时互不串台（contextvars 随 task 复制）。

状态只在内存里；落库（analysis_todos / analysis_findings）是 Step 3 的事，
这里通过 on_change 回调把变更抛出去，不在本模块里碰数据库。
"""

import contextvars
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

# 论文内锚点：[p.7]
ANCHOR_RE = re.compile(r"\[p\.(\d+)\]")
# 外部锚点：URL 或 paper_id（arxiv:2401.12345 / 纯 arxiv_xxx 之类）
URL_RE = re.compile(r"https?://\S+")
PAPER_ID_RE = re.compile(r"\b[a-zA-Z]+[:_]\d{4}\.\d{4,5}(v\d+)?\b")

TODO_STATUSES = ("pending", "doing", "done", "blocked")
CONFIDENCES = ("high", "medium", "low")

# ---------------------------------------------------------------- 核查类型
#
# 锚点闸门管的是**形式**（有没有出处），这一层管的是**内容**（做的是哪一类核查）。
# 实测 58 条 findings 里约 78% 是「表 2 的超参与附录 A.2 一致」这类自证一致性
# 复述 —— 它们锚点齐全、完全合规，但读者拿它做不了任何判断。
#
# 直接校验「结论深不深刻」做不到；能校验的是「证据形状配不配得上声明的方法」。
# 所以让模型先声明 kind，再按 kind 查证据形状。
#
# 关键区分：**跨源**核对即使结果一致也算实质（它本来可能不一致），
# 论文**自证**一致性不算（论文自己排版时就对齐了，不可证伪）。
# 后者没有专属 kind，只能落进 context —— 不拒收，但不计实质、不能撑评分。
FINDING_KINDS: dict[str, str] = {
    "contradiction": "论文内部对不上：两处说法/数字互相冲突",
    "recompute": "从原始数值复算，与论文声称的不符或口径被放大",
    "external": "与外部来源核对（被引原文 / 历史分析库 / 联网结果），一致或不一致都算",
    "gap": "缺口：消融缺了某变量、用到但未声明的前提、适用范围比叙述窄",
    "context": "背景事实（用了什么方法/数据集/设置），不构成判断",
}

#: 计入「实质核查」的类型；context 之外全算
SUBSTANTIVE_KINDS = tuple(k for k in FINDING_KINDS if k != "context")


def _kind_menu() -> str:
    """给模型看的类型清单 —— 拒收信息里原样附上，省得它去猜"""
    return "\n".join(f"  - {k}：{desc}" for k, desc in FINDING_KINDS.items())

#: 复算的 detail 至少要有两个数和一个运算符 —— 没有算式的「复算」是空话
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_OP_RE = re.compile(r"[+\-−*×/÷=]")

#: 判重用：去标点后的字符 2-gram。中英混排都能用，不依赖分词
_PUNCT_RE = re.compile(r"[\s,.;:!?，。；：！？、（）()\[\]「」“”\"'`~—\-_/\\|]+")


def min_substantive(budget: int) -> int:
    """按预算推「至少要有几条实质核查」

    快筛档只跑十来轮，硬要三条会一路空转；深读档给三条是合理下限。
    这三个数是拍的，跑几篇之后应该按实际调。
    """
    if budget < 16:
        return 1
    if budget < 40:
        return 2
    return 3


def claim_signature(claim: str) -> set[str]:
    """归一化后的字符 2-gram 集合，用于近重复判定"""
    text = _PUNCT_RE.sub("", (claim or "").lower())
    if len(text) < 2:
        return {text} if text else set()
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass
class Todo:
    id: str
    text: str
    status: str = "pending"
    note: str = ""
    # 这条待办打算产出哪类证据（取值同 FINDING_KINDS）。纯引导，不设闸门 ——
    # 作用是让「可证伪的具体动作」在规划阶段就有可检查的形式
    expect: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "status": self.status,
            "note": self.note,
            "expect": self.expect,
        }


@dataclass
class Finding:
    id: str
    claim: str
    anchors: list[str]
    confidence: str = "medium"
    todo_id: str = ""
    detail: str = ""
    edited_by_user: bool = False
    kind: str = "context"
    #: 与哪条已有结论高度重复（不拒收，只标记 —— 判重会误伤修正版）
    near_duplicate_of: str = ""

    @property
    def is_substantive(self) -> bool:
        return self.kind in SUBSTANTIVE_KINDS

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "claim": self.claim,
            "anchors": self.anchors,
            "confidence": self.confidence,
            "todo_id": self.todo_id,
            "detail": self.detail,
            "edited_by_user": self.edited_by_user,
            "kind": self.kind,
            "near_duplicate_of": self.near_duplicate_of,
            "is_substantive": self.is_substantive,
        }


@dataclass
class AnalysisRunState:
    """一次深度分析运行的全部可变状态"""

    paper_id: str
    run_id: str = ""
    page_count: int = 0
    # 轮次软上限的副本。实质性闸门的逃生口按「烧到几成预算」判定，
    # 工具层拿不到 config，所以在这儿留一份
    budget: int = 0
    # 实质核查门槛的显式覆盖（AnalysisConfig.min_substantive）；留空按预算推
    min_substantive_override: Optional[int] = None
    history_top_k: int = 5
    todos: list[Todo] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    report: Optional[dict] = None
    rounds_used: int = 0
    # 已发放过的结论编号。用单调计数器而不是 len(findings)+1 —— 回退重跑会从
    # findings 里摘掉几条，按长度算下一个号就会撞上还活着的旧结论，
    # 于是 get_finding / 落库 upsert / 前端按 id 替换三处一起认错人
    _finding_seq: int = 0
    # 反驳阶段的义务：进入 refute 时置 True，模型真去查了东西才置 satisfied。
    # 没有这个闸门，反驳阶段就是纯装饰 —— 实跑里注入 REFUTE 提示词后，
    # 模型下一轮直接 write_report，self_refute 开关等于没开
    refute_required: bool = False
    refute_satisfied: bool = False
    # 变更回调：(kind, payload) —— harness 据此推 SSE 事件并落库
    on_change: Optional[Callable[[str, dict], None]] = None

    # ------------------------------------------------------------ 内部
    def _emit(self, kind: str, payload: dict) -> None:
        if self.on_change:
            self.on_change(kind, payload)

    def _next_finding_id(self) -> str:
        self._finding_seq += 1
        return f"f{self._finding_seq}"

    def get_todo(self, todo_id: str) -> Optional[Todo]:
        return next((t for t in self.todos if t.id == todo_id), None)

    def get_finding(self, finding_id: str) -> Optional[Finding]:
        return next((f for f in self.findings if f.id == finding_id), None)

    @property
    def pending_todos(self) -> list[Todo]:
        return [t for t in self.todos if t.status == "pending"]

    @property
    def substantive_findings(self) -> list[Finding]:
        """真做了核查的那些；context 类不算（见 FINDING_KINDS 的说明）"""
        return [f for f in self.findings if f.is_substantive]

    @property
    def min_substantive(self) -> int:
        if self.min_substantive_override is not None:
            return max(0, int(self.min_substantive_override))
        return min_substantive(self.budget) if self.budget else 1

    def substance_status(self) -> tuple[int, int, bool]:
        """(实质条数, 要求条数, 是否达标)"""
        count = len(self.substantive_findings)
        required = self.min_substantive
        return count, required, count >= required

    # ------------------------------------------------------------ 锚点校验
    def validate_anchors(self, anchors: list[str]) -> tuple[list[str], Optional[str]]:
        """返回 (规范化后的锚点, 错误信息)；错误信息非空表示这条结论不该被接受"""
        cleaned: list[str] = []
        for raw in anchors:
            a = (raw or "").strip()
            if not a:
                continue
            m = ANCHOR_RE.search(a)
            if m:
                page = int(m.group(1))
                if self.page_count and not (1 <= page <= self.page_count):
                    return [], (
                        f"锚点 [p.{page}] 超出范围：这篇论文只有 {self.page_count} 页。"
                        "请用 read_pages 返回的页码标记，不要自己推算。"
                    )
                cleaned.append(f"[p.{page}]")
                continue
            if URL_RE.search(a) or PAPER_ID_RE.search(a):
                cleaned.append(a)
                continue
            # 既不是页码也不是外部来源 —— 不算证据
        if not cleaned:
            return [], (
                "缺少锚点：这条结论既没有 [p.N] 也没有外部来源。"
                "请先用 read_pages / search_paper 定位到具体位置，再重新提交。"
            )
        # 去重且保序
        seen = set()
        return [a for a in cleaned if not (a in seen or seen.add(a))], None

    # ------------------------------------------------------------ 类型校验
    def validate_finding(
        self,
        kind: str,
        anchors: list[str],
        detail: str = "",
        confidence: str = "medium",
    ) -> tuple[dict, Optional[str]]:
        """校验「证据形状」配不配得上声明的核查类型

        返回 (规范化字段, 错误信息)。错误信息非空表示这条结论不该被接受。

        这里挡不住谎报 —— 模型完全可以把自证一致性填成 contradiction 再硬凑
        两个页锚点。能保证的只是「声明了什么方法，就得拿出那种方法该有的证据」，
        剩下的靠 kind 徽章暴露在界面上，让谎报可见。
        """
        kind = (kind or "").strip().lower()
        if kind not in FINDING_KINDS:
            return {}, (
                (f"kind 缺失。" if not kind else f"kind={kind!r} 不是有效类型。")
                + "每条结论必须声明它做的是哪一类核查：\n"
                + _kind_menu()
                + "\n自证一致性（论文自己跟自己对得上）没有专属类型 —— "
                "它只能填 context，不计入实质核查。"
            )

        cleaned, error = self.validate_anchors(anchors)
        if error:
            return {}, error

        detail = (detail or "").strip()
        pages = {a for a in cleaned if ANCHOR_RE.search(a)}
        externals = [a for a in cleaned if a not in pages]

        if kind == "contradiction":
            if len(pages) < 2:
                return {}, (
                    f"kind=contradiction 要指出两处互相冲突的内容，但你只给了 {len(pages)} 个页锚点。"
                    "请把冲突的两处分别定位到页码（如 [\"[p.4]\", \"[p.11]\"]）后重新提交；"
                    "如果这条其实是论文内部一致（不是冲突），那不构成判断，请改用 kind=context。"
                )
            if len(detail) < 40:
                return {}, (
                    "kind=contradiction 的 detail 太短（少于 40 字）。"
                    "请分别写清这两处各自说了什么、冲突在哪 —— 只给两个页码看不出矛盾在哪里。"
                )

        elif kind == "recompute":
            if not pages:
                return {}, "kind=recompute 需要至少一个 [p.N] 页锚点，指明原始数值取自哪一页。"
            if len(_NUM_RE.findall(detail)) < 2 or not _OP_RE.search(detail):
                return {}, (
                    "kind=recompute 的 detail 里没有算式。请把复算过程写出来："
                    "原始数值分别是多少、怎么算的、算出来与论文声称的差在哪，"
                    "例如「Table 1: 13.9→54.2，54.2-13.9=40.3pp；摘要写成 54.5% 是把百分点当了百分比」。"
                )

        elif kind == "external":
            if not pages:
                return {}, "kind=external 需要一个 [p.N] 锚点指明论文这边的出处。"
            if not externals:
                return {}, (
                    "kind=external 还需要外部来源的锚点（URL 或 paper_id），"
                    "否则无法追回你跟什么核对的。"
                    "如果这次没查成外部来源，就不要声明 external —— "
                    "改用 gap 并写明未能验证什么，或用 context 记下背景。"
                )

        elif kind == "gap":
            if not pages:
                return {}, "kind=gap 需要至少一个 [p.N] 页锚点，指明你是在哪一段看出这个缺口的。"
            if len(detail) < 20:
                return {}, (
                    "kind=gap 的 detail 太短。存在性否定要交代范围："
                    "写清你读了哪几页、在这个范围内没有发现什么，"
                    "而不是直接断言「论文没有 X」。"
                )
            # 存在性否定要穷尽全文才成立，只读了几页就断言的最多算 medium
            if confidence == "high":
                confidence = "medium"

        return {
            "kind": kind,
            "anchors": cleaned,
            "confidence": confidence if confidence in CONFIDENCES else "medium",
            "detail": detail,
        }, None

    def find_near_duplicate(self, claim: str, threshold: float = 0.8) -> Optional[Finding]:
        """找出与这条 claim 高度重复的已有结论（字符 2-gram Jaccard）"""
        sig = claim_signature(claim)
        if not sig:
            return None
        for existing in self.findings:
            if _jaccard(sig, claim_signature(existing.claim)) >= threshold:
                return existing
        return None

    # ------------------------------------------------------------ 写入
    def apply_todos(self, items: list[dict]) -> list[Todo]:
        """按 id 合并提交的待办

        刻意**不做整表覆盖**：模型推进到一半时往往只重发有变化的那几条，
        整表覆盖会把没提到的待办连同它们的进度一起抹掉（真实跑测里因此
        丢过一条已核对完的结论）。所以这里是 upsert：
        - 已有 id → 更新文本/状态/备注
        - 新 id   → 追加
        - 要删除  → 显式给 status="deleted"
        """
        by_id = {t.id: t for t in self.todos}
        order = [t.id for t in self.todos]

        for i, item in enumerate(items):
            tid = str(item.get("id") or "").strip()
            text = str(item.get("text") or "").strip()
            status = str(item.get("status") or "").strip().lower()

            if not tid:
                # order 会随本次追加增长，不能再叠加 i，否则 id 变成 t1/t3/t5
                n = len(order) + 1
                while f"t{n}" in by_id:
                    n += 1
                tid = f"t{n}"

            if status in ("deleted", "delete", "removed", "remove"):
                if tid in by_id:
                    by_id.pop(tid)
                    order.remove(tid)
                continue

            existing = by_id.get(tid)
            if existing:
                if text:
                    existing.text = text
                if status in TODO_STATUSES:
                    existing.status = status
                if item.get("note") is not None:
                    existing.note = str(item.get("note") or "")
                expect = str(item.get("expect") or "").strip().lower()
                if expect in FINDING_KINDS:
                    existing.expect = expect
                continue

            if not text:
                continue
            expect = str(item.get("expect") or "").strip().lower()
            by_id[tid] = Todo(
                id=tid,
                text=text,
                status=status if status in TODO_STATUSES else "pending",
                note=str(item.get("note") or ""),
                expect=expect if expect in FINDING_KINDS else "",
            )
            order.append(tid)

        self.todos = [by_id[t] for t in order if t in by_id]
        self._emit("todos_updated", {"todos": [t.to_dict() for t in self.todos]})
        return self.todos

    def add_finding(
        self,
        claim: str,
        anchors: list[str],
        confidence: str = "medium",
        todo_id: str = "",
        detail: str = "",
        kind: str = "context",
    ) -> Finding:
        # 判重在入库前做：近重复不拒收（可能是修正版），只标出来给用户看
        duplicate = self.find_near_duplicate(claim)
        finding = Finding(
            id=self._next_finding_id(),
            claim=claim.strip(),
            anchors=anchors,
            confidence=confidence if confidence in CONFIDENCES else "medium",
            todo_id=todo_id,
            detail=detail.strip(),
            kind=kind if kind in FINDING_KINDS else "context",
            near_duplicate_of=duplicate.id if duplicate else "",
        )
        self.findings.append(finding)
        self._emit("finding", finding.to_dict())
        return finding

    def set_report(self, report: dict) -> None:
        self.report = report
        self._emit("report", report)


# ---------------------------------------------------------------- 上下文
_current: contextvars.ContextVar[Optional[AnalysisRunState]] = contextvars.ContextVar(
    "analysis_run_state", default=None
)


def current_state() -> Optional[AnalysisRunState]:
    return _current.get()


def use_state(state: Optional[AnalysisRunState]):
    """把运行态绑进当前执行上下文，返回 token 供 reset"""
    return _current.set(state)


def reset_state(token) -> None:
    _current.reset(token)


__all__ = [
    "ANCHOR_RE",
    "AnalysisRunState",
    "CONFIDENCES",
    "FINDING_KINDS",
    "Finding",
    "SUBSTANTIVE_KINDS",
    "TODO_STATUSES",
    "Todo",
    "claim_signature",
    "current_state",
    "min_substantive",
    "reset_state",
    "use_state",
]
