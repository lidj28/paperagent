"""论文域工具 —— 分析 agent 的原文读取与产出入口

只读三件套，配合 grounding 把「引 p.7」变成可执行的动作：
- paper_outline：先看目录，决定读哪几页（避免全文灌进上下文）
- read_pages   ：按页读，每页带 [p.N] 前缀，模型抄下来就是锚点
- search_paper ：找关键词落在哪页

写入三件套，产出挂在运行态（state.py）上，前端三栏据此渲染：
- update_todos   ：模型自列的调查清单
- record_finding ：一条带锚点的结论；无锚点直接拒收
- write_report   ：收尾报告 + 五维评分，每维必须引用已存在的 finding

注册进 GovernedToolExecutor，走与其它内置工具同一套审计/去重/权限。
"""

import json
import logging
import re

from src.services.analysis import grounding
from src.services.analysis.state import FINDING_KINDS, current_state
from src.services.tools import (
    FunctionTool,
    ToolCategory,
    ToolParameter,
    ToolSecurityLevel,
)

logger = logging.getLogger(__name__)

#: claim 是否写了中文。读的人是中文用户，全英文只是软提醒，不拒收
_CJK_RE = re.compile(r"[一-鿿]")

#: 收尾闸门的逃生口：烧过这一成预算还凑不够实质核查，就放行并如实记账。
#: 绑预算而不是绑重试次数 —— 绑次数等于「连调两次就放行」，可被直接绕过
SUBSTANCE_WAIVE_AT = 0.85


async def _paper_outline(paper_id: str) -> dict:
    outline = grounding.build_outline(paper_id)
    return {
        "page_count": outline.page_count,
        "char_count": outline.char_count,
        "outline_source": outline.source,
        "sections": [
            {
                "title": s.title,
                "pages": f"{s.start_page + 1}-{s.end_page + 1}",
                "level": s.level,
            }
            for s in outline.sections
        ],
        "figures_tables": outline.figures,
        "hint": "用 read_pages(paper_id, start, end) 按页读原文；页码为 1-based。",
    }


async def _read_pages(paper_id: str, start: int, end: int = 0) -> dict:
    start = max(1, int(start))
    end = int(end) if end else start
    if end < start:
        end = start
    # 一次最多 6 页：XML 工具模式把整段对话拼在一个 prompt 里持续增长，
    # 「先整篇读完再说」会在三四轮内把上下文撑爆。按需翻页也正是证据纪律要的。
    capped = min(end, start + 5)
    text = grounding.read_pages(paper_id, start, capped)
    result = {"pages": f"{start}-{capped}", "text": text}
    if capped < end:
        result["note"] = (
            f"单次最多 6 页，本次只返回 {start}-{capped}。"
            f"需要后面的内容请再调一次 read_pages(start={capped + 1})；"
            "先用 paper_outline / search_paper 定位到具体章节会更省事。"
        )
    return result


async def _search_paper(paper_id: str, query: str, max_hits: int = 8) -> dict:
    hits = grounding.search_paper(paper_id, query, max_hits=int(max_hits))
    result = {
        "query": query,
        "hit_count": len(hits),
        "hits": [{"page": h.page_index + 1, "anchor": h.label, "snippet": h.snippet} for h in hits],
    }
    if not hits:
        result["note"] = (
            "没有命中。本工具是字面子串匹配，多个词按 AND（每个词都要出现在同一页），"
            "不支持 OR / 引号 / 正则。请换成更短的关键词分多次检索，"
            '例如把 \'first OR novel OR BuPO\' 拆成 \'BuPO\'、\'first\' 分别查。'
        )
    return result


# ---------------------------------------------------------------- 写入工具

SCORE_DIMENSIONS = ("innovation", "rigor", "clarity", "impact", "practicality")


def _require_state():
    state = current_state()
    if state is None:
        raise ValueError(
            "当前不在一次论文分析运行中，无法使用该工具。"
            "update_todos / record_finding / write_report 只在深度分析 harness 里可用。"
        )
    return state


def _as_list(value) -> list:
    """XML 工具调用里数组常以 JSON 串或逗号串传来，统一收成 list"""
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                pass
        return [p.strip() for p in text.split(",") if p.strip()]
    return [value]


def _as_obj(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


async def _update_todos(todos) -> dict:
    state = _require_state()
    items = []
    for raw in _as_list(todos):
        if isinstance(raw, dict):
            items.append(raw)
        elif isinstance(raw, str):
            items.append({"text": raw})
    if not items:
        raise ValueError(
            "todos 为空或格式不对。期望 JSON 数组，元素形如 "
            '{"id": "t1", "text": "核对 Table 2 中 GRPO 在 AIME24 的分数是否与原文一致", "status": "pending"}。'
        )
    saved = state.apply_todos(items)
    return {
        "todo_count": len(saved),
        "todos": [t.to_dict() for t in saved],
    }


async def _record_finding(
    claim: str,
    anchors,
    kind: str = "",
    confidence: str = "medium",
    todo_id: str = "",
    detail: str = "",
) -> dict:
    state = _require_state()
    claim = (claim or "").strip()
    if not claim:
        raise ValueError("claim 不能为空：请写清这条结论说的是什么。")

    normalized, error = state.validate_finding(
        kind=kind,
        anchors=_as_list(anchors),
        detail=detail or "",
        confidence=(confidence or "medium").strip().lower(),
    )
    if error:
        raise ValueError(error)

    warnings: list[str] = []

    unknown_todo = bool(todo_id) and not state.get_todo(todo_id)
    if unknown_todo:
        # 不因为对不上待办就丢掉一条已经查证过的结论 —— 记下来，只是不挂待办
        warnings.append(
            f"todo_id={todo_id} 不存在（现有待办：{[t.id for t in state.todos]}），"
            "已按「不属于任何待办」收下这条结论。如果它确实对应某条待办，用 update_todos 补一条再说。"
        )

    finding = state.add_finding(
        claim=claim,
        anchors=normalized["anchors"],
        confidence=normalized["confidence"],
        todo_id="" if unknown_todo else (todo_id or ""),
        detail=normalized["detail"],
        kind=normalized["kind"],
    )

    if normalized["confidence"] != (confidence or "medium").strip().lower():
        warnings.append(
            f"confidence 已从 {confidence} 下调为 {finding.confidence}："
            "存在性否定要穷尽全文才能成立，只读了几页最高只能给 medium。"
        )
    if finding.near_duplicate_of:
        warnings.append(
            f"这条与 {finding.near_duplicate_of} 高度重复。已收下（可能是修正版），"
            "但如果只是重说一遍，请改去查点新的东西。"
        )
    if not _CJK_RE.search(claim) and len(claim) > 20:
        warnings.append("claim 请用中文写（论文里的术语、表号、数字、模型名照抄原文即可）。")

    count, required, sufficient = state.substance_status()
    result = {
        "finding_id": finding.id,
        "kind": finding.kind,
        "anchors": finding.anchors,
        "confidence": finding.confidence,
        "total_findings": len(state.findings),
        "substantive": f"{count}/{required}",
        "hint": "写报告时用 finding id 引用它。",
    }
    if not finding.is_substantive:
        result["note"] = (
            "kind=context 是背景信息，不计入实质核查，也不能作为评分依据。"
            f"目前实质核查 {count}/{required} 条，收尾前还要再查出 {required - count} 条。"
        )
    elif not sufficient:
        result["note"] = f"实质核查 {count}/{required} 条，还差 {required - count} 条才能收尾。"
    if warnings:
        result["warning"] = " ".join(warnings)
    return result


async def _write_report(markdown: str = "", scores=None, recommendation: str = "") -> dict:
    state = _require_state()
    markdown = (markdown or "").strip()
    if not markdown:
        raise ValueError(
            "markdown 参数缺失或为空。write_report 需要三个参数："
            "markdown（报告正文）、scores（五维评分对象）、recommendation（一句话推荐）。"
        )

    if not state.findings:
        raise ValueError(
            "还没有任何 finding，不能写报告。请先用 read_pages / search_paper 查证，"
            "再用 record_finding 提交结论。"
        )

    # 实质性闸门：凑几条 context 不能当作查过了。逃生口绑在预算上 ——
    # 烧过 85% 还凑不够就放行，但报告里如实记一笔，界面上挂横幅。
    # 不设逃生口的话会与「催报告」互相顶死，refute_required 踩过这个坑
    count, required, sufficient = state.substance_status()
    if not sufficient and state.rounds_used < state.budget * SUBSTANCE_WAIVE_AT:
        context_ids = [f.id for f in state.findings if not f.is_substantive]
        raise ValueError(
            f"实质核查只有 {count} 条，要求 {required} 条，现在收尾太早。"
            f"已提交的 {context_ids} 是 kind=context 的背景信息 —— "
            "论文自己跟自己对得上是常态，读者拿它做不了任何判断，所以不计数。\n"
            "还需要至少 "
            f"{required - count} 条属于 contradiction / recompute / external / gap 的结论："
            "把某个数字复算一遍、拿被引原文核对一遍、或者找出消融缺了哪个变量。\n"
            "确实查不出来就说明理由并把相关待办标 blocked，但不要拿 context 顶数。"
        )

    if state.refute_required and not state.refute_satisfied:
        # 反驳阶段刚开始，模型一次原文都没回头查就要收尾。放行的话
        # self_refute 这个开关就是纯装饰 —— 实跑里它正是这么被跳过的。
        # 义务随阶段自动解除，最多挡这一次。
        raise ValueError(
            "现在处于「写报告前先反驳自己」阶段，但你这一轮还没有回头查任何东西。"
            "请先挑 2-3 条最有把握的 finding，用 read_pages / search_paper 去找可能推翻它们的内容"
            "（附录、脚注、实验设置的小字）：反驳成立就提交修正版或改掉原结论，"
            "反驳不成立就说明你查了哪里。查完再调 write_report。"
        )

    blocking = state.pending_todos
    if state.todos and len(blocking) > len(state.todos) / 2:
        raise ValueError(
            f"还有 {len(blocking)}/{len(state.todos)} 条待办是 pending（"
            f"{[t.id for t in blocking]}），现在收尾太早。"
            "请先推进这些待办；确实查不动的，用 update_todos 标 blocked 并写明卡在哪。"
        )

    # 评分只能靠实质核查撑。context 类是背景，拿它当评分依据等于用复述打分
    known = {f.id for f in state.substantive_findings}
    context_ids = {f.id for f in state.findings} - known
    normalized: dict = {}
    dropped: list[str] = []
    context_cited: list[str] = []
    raw_scores = _as_obj(scores)
    for dim in SCORE_DIMENSIONS:
        entry = _as_obj(raw_scores.get(dim))
        cited = _as_list(entry.get("evidence"))
        evidence = [e for e in cited if e in known]
        context_cited.extend(e for e in cited if e in context_ids)
        reasoning = str(entry.get("reasoning") or "").strip()
        score = entry.get("score")
        if not evidence or score in (None, "", "null"):
            # 没有 finding 支撑的维度不给分 —— 宁可留空，不编一个数
            if score not in (None, "", "null") and not evidence:
                dropped.append(dim)
            normalized[dim] = {
                "score": None,
                "reasoning": reasoning or "缺少可引用的 finding 证据，未评分。",
                "evidence": [],
            }
            continue
        try:
            value = max(1, min(10, int(round(float(score)))))
        except (TypeError, ValueError):
            value = None
        normalized[dim] = {
            "score": value,
            "reasoning": reasoning,
            "evidence": evidence,
        }

    report = {
        "markdown": markdown,
        "scores": normalized,
        "recommendation": (recommendation or "").strip(),
        "finding_count": len(state.findings),
        # 依据够不够，报告自己交代 —— 不够也照样产出，但界面会挂横幅
        "substance": {
            "count": count,
            "required": required,
            "sufficient": sufficient,
            "by_kind": {
                k: len([f for f in state.findings if f.kind == k])
                for k in FINDING_KINDS
            },
        },
    }
    state.set_report(report)

    result = {"saved": True, "scores": normalized, "substance": report["substance"]}
    notes: list[str] = []
    if dropped:
        notes.append(
            f"以下维度给了分但引用的 finding 不存在或不是实质核查，已置为 null：{dropped}。"
        )
    if context_cited:
        notes.append(
            f"评分引用了 kind=context 的背景类结论 {sorted(set(context_cited))}，已忽略 —— "
            "背景信息不能给论文打分。"
        )
    if not sufficient:
        notes.append(
            f"本次实质核查只有 {count} 条（要求 {required} 条），报告已按「依据不足」标记产出。"
        )
    if notes:
        result["note"] = " ".join(notes)
    return result


def build_paper_tools() -> list[FunctionTool]:
    return [
        FunctionTool(
            name="paper_outline",
            description=(
                "获取论文的章节目录、总页数与图表清单。深度分析开始时先调它，"
                "据此决定要精读哪几页，而不是把全文一次读进来。"
            ),
            handler=_paper_outline,
            parameters=[
                ToolParameter("paper_id", "string", "论文 ID，如 arxiv:2401.12345"),
            ],
            category=ToolCategory.KNOWLEDGE,
            security_level=ToolSecurityLevel.SAFE,
        ),
        FunctionTool(
            name="read_pages",
            description=(
                "按页读取论文原文，每页以 [p.N] 标记开头（N 为 1-based 页码）。"
                "写结论时把 [p.N] 原样带上作为证据锚点。单次最多 6 页 —— "
                "先用 paper_outline / search_paper 定位，再按需翻页，不要试图整篇读完。"
            ),
            handler=_read_pages,
            parameters=[
                ToolParameter("paper_id", "string", "论文 ID"),
                ToolParameter("start", "number", "起始页码（1-based）"),
                ToolParameter("end", "number", "结束页码（含），省略则只读一页", required=False),
            ],
            category=ToolCategory.KNOWLEDGE,
            security_level=ToolSecurityLevel.SAFE,
        ),
        FunctionTool(
            name="search_paper",
            description=(
                "在论文全文里检索关键词，返回命中所在页码与上下文片段。"
                "用于快速定位某个数字、baseline 名称、数据集名等。"
            ),
            handler=_search_paper,
            parameters=[
                ToolParameter("paper_id", "string", "论文 ID"),
                ToolParameter("query", "string", "检索词；字面子串匹配，多个词按 AND，不支持 OR/正则"),
                ToolParameter("max_hits", "number", "最多返回命中数，默认 8", required=False),
            ],
            category=ToolCategory.KNOWLEDGE,
            security_level=ToolSecurityLevel.SAFE,
        ),
        FunctionTool(
            name="update_todos",
            description=(
                "提交/更新本篇论文的调查清单。按 id 合并 —— 只需发有变化的那几条，"
                "没提到的待办会原样保留；要删除某条就给它 status=\"deleted\"。"
                "待办要写成可证伪的具体动作，不是分析方法论。仅在论文深度分析运行中可用。"
            ),
            handler=_update_todos,
            parameters=[
                ToolParameter(
                    "todos",
                    "array",
                    'JSON 数组，元素形如 {"id":"t1","text":"核对 Table 2 的 baseline 分数是否与原文一致",'
                    '"status":"pending|doing|done|blocked|deleted","expect":"external","note":"可选，卡在哪"}。'
                    "id 省略时新建；已存在的 id 就地更新。"
                    "expect 声明这条待办打算产出哪类证据，取值："
                    + " / ".join(FINDING_KINDS) + "，用来自查计划里有几条是硬活。",
                ),
            ],
            category=ToolCategory.DATA,
            security_level=ToolSecurityLevel.SAFE,
        ),
        FunctionTool(
            name="record_finding",
            description=(
                "提交一条带证据锚点的结论。必须声明 kind（做的是哪一类核查），"
                "harness 会按 kind 校验证据形状 —— 声明了方法就得拿出那种方法该有的证据。"
                "论文内证据用 read_pages 返回的 [p.N] 原样抄下，外部证据给 URL 或 paper_id。"
                "注意：论文自己跟自己对得上（表与附录一致、公式与正文吻合）不构成判断，"
                "只能填 kind=context，不计入实质核查。仅在论文深度分析运行中可用。"
            ),
            handler=_record_finding,
            parameters=[
                ToolParameter("claim", "string", "结论本身，一句话说清；用中文写，不要复述摘要"),
                ToolParameter(
                    "kind",
                    "string",
                    "这条做的是哪一类核查：\n" + "\n".join(
                        f"- {k}：{desc}" for k, desc in FINDING_KINDS.items()
                    ),
                    enum=list(FINDING_KINDS),
                ),
                ToolParameter(
                    "anchors",
                    "array",
                    'JSON 数组，如 ["[p.7]", "https://arxiv.org/abs/2401.12345"]。至少一条。'
                    "contradiction 需要两个不同页的 [p.N]；external 需要页锚点 + 外部来源各至少一个。",
                ),
                ToolParameter(
                    "confidence", "string", "high / medium / low；gap 类最高只能 medium", required=False,
                    enum=["high", "medium", "low"],
                ),
                ToolParameter("todo_id", "string", "这条结论对应哪条待办；无对应留空", required=False),
                ToolParameter(
                    "detail", "string",
                    "展开说明：查了什么、怎么核对的。"
                    "recompute 必须写出算式；contradiction 要分别写清两处各说了什么（≥40 字）；"
                    "gap 要写明你读了哪几页、在这个范围内没发现什么",
                    required=False,
                ),
            ],
            category=ToolCategory.DATA,
            security_level=ToolSecurityLevel.SAFE,
        ),
        FunctionTool(
            name="write_report",
            description=(
                "收尾：产出 markdown 报告 + 五维评分 + 一句话推荐。"
                "每个维度的 evidence 必须是已提交的 finding id，"
                "拿不出证据的维度 score 填 null。仅在论文深度分析运行中可用。"
            ),
            handler=_write_report,
            parameters=[
                ToolParameter(
                    "markdown",
                    "string",
                    "报告正文。读者是「正在决定要不要读这篇」的研究者：先结论后依据，"
                    "每个判断后面带它依据的锚点。",
                ),
                ToolParameter(
                    "scores",
                    "object",
                    'JSON 对象，键为 innovation/rigor/clarity/impact/practicality，'
                    '值形如 {"score":8,"reasoning":"…","evidence":["f1","f3"]}；'
                    "没有 finding 支撑的维度 score 填 null。",
                    required=False,
                ),
                ToolParameter(
                    "recommendation", "string",
                    "值得精读 / 值得扫一眼 / 可以跳过 —— 并说明对谁而言", required=False,
                ),
            ],
            category=ToolCategory.DATA,
            security_level=ToolSecurityLevel.SAFE,
        ),
    ]


def register_paper_tools(executor) -> None:
    """注册论文域工具（由 ToolExecutor 初始化时调用）"""
    tools = build_paper_tools()
    for tool in tools:
        executor.register(tool)
    logger.info(f"Registered {len(tools)} paper analysis tools")


__all__ = ["build_paper_tools", "register_paper_tools"]
