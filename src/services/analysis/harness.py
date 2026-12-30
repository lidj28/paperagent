"""分析 harness —— 单篇论文深度分析的运行编排

不是写死的流水线：模型自己列待办、自己决定调什么工具。harness 只做三件事
代码能确定的事：
1. S0 交底（论文元数据 + 结构大纲 + 历史积累 + 用户偏好 + 预算）在启动时拼好，
   不耗轮次；
2. 在**轮次边界**按条件注入阶段指令块（规划 / 调查 / 自我反驳 / 收尾），
   条件由代码判定 —— 待办是否提交、是否还有 pending、findings 够不够、
   预算烧到几成；
3. 预算用尽时挂起而不是硬停，把决定权交回用户。

引擎复用 ChatGenerationMixin._generate_response_with_tools，因此原生 tool
calling 与 XML Prompt Tool Use 两条路、审批中断、SSE 事件格式全部现成。
阶段推进与用户插话共用 RoundControl 这一个钩子（见 round_control.py）。
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import AsyncGenerator, Awaitable, Callable, Optional

from src.services.analysis import grounding, prompts
from src.services.analysis.state import (
    SUBSTANTIVE_KINDS,
    AnalysisRunState,
    reset_state,
    use_state,
)
from src.services.analysis.tools_paper import SUBSTANCE_WAIVE_AT
from src.services.chat_generation import LLM_FAILURE_MARKER, ChatGenerationMixin
from src.services.database import get_database
from src.services.llm import get_llm_service
from src.services.round_control import CONTINUE, RoundControl, RoundDirective

logger = logging.getLogger(__name__)

# 六个论文域工具常驻；其余（联网/技能/沙箱/知识库/MCP）按配置注入
PAPER_TOOL_NAMES = (
    "paper_outline",
    "read_pages",
    "search_paper",
    "update_todos",
    "record_finding",
    "write_report",
)

# 自提升：检索自己分析过的历史论文，用于跨论文对比
HISTORY_TOOL_NAMES = ("search_analyzed_papers", "compare_papers")

# 文献核查：查被引原文、查引用数。走 arXiv / Semantic Scholar，不需要 API key
#
# 少了这两个，「核对 Table 1 的 baseline 与它引用的原文是否一致」这类待办就没法做完 ——
# 实跑里模型只能拿 web_search 去搜 arXiv 论文，而免费档的 DuckDuckGo 一被风控
# （HTTP 202）就全军覆没，接着它开始拿 fetch_url 猜 ar5iv 链接、超时、加大
# max_length 重试，一整轮预算烧完一条结论都没提交。工具缺位不是模型偷懒。
LOOKUP_TOOL_NAMES = ("search_papers", "get_citations")

STAGE_PLAN = "plan"
STAGE_INVESTIGATE = "investigate"
STAGE_REFUTE = "refute"
STAGE_FINALIZE = "finalize"
STAGE_DONE = "done"


@dataclass
class AnalysisConfig:
    """一次深度分析的配置

    默认值取自「让 agent 自行决定」的原则：工具全给，用不用它自己判断。
    """

    paper_id: str
    run_id: str = ""
    profile_id: Optional[str] = None
    # 轮次软上限；到点挂起询问，不是硬停
    budget: int = 30
    # S2.5 自我反驳阶段（用户可关）
    self_refute: bool = True
    web_search: bool = True
    skills: bool = True
    code_exec: bool = True
    history_search: bool = True
    knowledge_base_ids: list[str] = field(default_factory=list)
    mcp_mode: str = "off"
    mcp_servers: list[str] = field(default_factory=list)
    reasoning_effort: Optional[str] = None
    # 模型覆盖；为空时用全局 active model
    provider_id: Optional[str] = None
    model_id: Optional[str] = None
    # 历史论文检索的召回上限（避免无限查询烧 token）
    history_top_k: int = 5
    # 批量任务不等待追加预算，也不自动追加。单篇交互式分析仍可询问。
    finalize_at_budget: bool = False
    # 收尾前至少要有几条实质核查（contradiction/recompute/external/gap）。
    # 留空时按 budget 推（state.min_substantive）—— 快筛档硬要三条会一路空转
    min_substantive: Optional[int] = None


class AnalysisRoundControl(RoundControl):
    """阶段推进 + 插话 + 暂停 + 终止，全在轮次边界发生

    这一个类同时是 Step 3 可干预运行体的挂载点：intervene() / pause() /
    resume() / abort() 由 API 层调用，效果在下一轮开始时生效。
    """

    def __init__(
        self,
        state: AnalysisRunState,
        config: AnalysisConfig,
        emit: Callable[[str, dict], None],
        on_budget_exhausted: Optional[Callable[[int], Awaitable[Optional[int]]]] = None,
    ):
        self.state = state
        self.config = config
        self.emit = emit
        self.on_budget_exhausted = on_budget_exhausted

        self.stage = STAGE_PLAN
        self.plan_nudges = 0
        self.refute_rounds = 0
        self.idle_rounds = 0
        # 「这份清单没有硬活」只提醒一次 —— harness 是引导者，规划归模型自己拿主意
        self.expect_nudged = False
        # LLM 调用本身失败的轮次，与空转分开计。混在一起的话，代理抽风几次
        # 就会以「模型连续空转」的名义终止一次本来正常的分析
        self.llm_errors = 0
        self._last_activity = (0, 0)
        self.budget = config.budget

        self._interjections: list[str] = []
        self._resume = asyncio.Event()
        self._resume.set()
        # 闸门落下 ≠ 已经停住：pause() 是随时可调的，真正停下要等这一轮工具
        # 调用跑完。两种状态得分开报，否则刚点完暂停拉一次快照，界面就会显示
        # 「已暂停」并给出「继续」按钮 —— 而模型其实还在输出
        self._paused_at_boundary = False
        self._aborted = False
        self._abort_reason: Optional[str] = None

    # ---------------------------------------------------------- 外部干预
    def intervene(self, message: str) -> None:
        if message and message.strip():
            self._interjections.append(message.strip())

    def pause(self) -> None:
        self._resume.clear()

    def resume(self) -> None:
        self._resume.set()

    def abort(self, reason: str = "用户终止") -> None:
        self._aborted = True
        self._abort_reason = reason
        self._resume.set()

    def grant_budget(self, extra_rounds: int) -> None:
        self.budget += max(0, int(extra_rounds))

    @property
    def is_paused(self) -> bool:
        return not self._resume.is_set()

    @property
    def is_pause_effective(self) -> bool:
        """已经停在轮次边界上了（而不只是闸门落下、还在跑当前这一轮）"""
        return self._paused_at_boundary

    # ---------------------------------------------------------- 轮次钩子
    async def before_round(self, round_num: int) -> RoundDirective:
        # The model loop passes a zero-based index. Count the active batch turn
        # and reserve its last turn for writing the report.
        if self.config.finalize_at_budget and self.state.report is None:
            self.state.rounds_used = min(round_num + 1, self.config.budget)
        else:
            self.state.rounds_used = round_num

        # 上一轮真干了活（提了待办或结论）→ 空转计数清零
        activity = (len(self.state.todos), len(self.state.findings))
        if activity != self._last_activity:
            self._last_activity = activity
            self.idle_rounds = 0
            # 连接恢复了：重连计数也归零，否则一次长跑里零星几次抽风
            # 会累加到上限，把后半程直接掐掉
            self.llm_errors = 0

        if self._aborted:
            return RoundDirective(abort=True, reason=self._abort_reason)

        # 暂停：阻塞在轮次边界，天然不会打断进行中的工具调用
        if self.is_paused:
            self._paused_at_boundary = True
            self.emit("paused", {"round": round_num})
            try:
                await self._resume.wait()
            finally:
                self._paused_at_boundary = False
            self.emit("resumed", {"round": round_num})
            if self._aborted:
                return RoundDirective(abort=True, reason=self._abort_reason)

        # 模型已交报告 → 收工
        if self.state.report is not None:
            self.stage = STAGE_DONE
            self.emit("stage", {"stage": STAGE_DONE, "round": round_num})
            return RoundDirective(abort=True, reason="报告已产出，分析结束")

        if self.config.finalize_at_budget and self.state.rounds_used >= self.config.budget:
            if not self.state.findings:
                return RoundDirective(abort=True, reason="批量深读未取得可核查的结论")
            self.stage = STAGE_FINALIZE
            self.state.refute_required = False
            self.emit("stage", {"stage": STAGE_FINALIZE, "round": round_num, "reason": "budget"})
            return RoundDirective(inject=prompts.FINALIZE)

        # 交互式分析的预算用尽后可询问用户。
        if round_num >= self.budget:
            granted = None
            if self.on_budget_exhausted:
                self.emit("budget_exhausted", {"round": round_num, "budget": self.budget})
                granted = await self.on_budget_exhausted(round_num)
            else:
                self.emit("budget_exhausted", {"round": round_num, "budget": self.budget})
            if granted is not None:
                # 干预层可能已经当场加过了（那时回传 0），这里再加一次是空操作。
                # 判 `is not None` 而不是判真假：0 表示「已经加好了，继续跑」，
                # 只有 None 才是「没人应答 / 用户选择收尾」
                self.grant_budget(granted)
            elif self.state.findings:
                # 无人应答但已有结论 → 直接进收尾，别浪费已查到的东西
                self.stage = STAGE_FINALIZE
                # 预算是在反驳阶段烧完的话，反驳义务还挂着 —— 不摘掉就成了
                # 死结：这边催着要报告，那边 write_report 一调就被闸门打回，
                # 而预算已经没了，再也没机会去履行它
                self.state.refute_required = False
                self.emit("stage", {"stage": STAGE_FINALIZE, "round": round_num, "reason": "budget"})
                return RoundDirective(inject=prompts.FINALIZE)
            else:
                return RoundDirective(abort=True, reason=f"轮次预算 {self.budget} 用尽，且尚无任何结论")

        # 插话优先于阶段推进：用户的指令先于我的调度
        if self._interjections:
            text = "\n".join(self._interjections)
            self._interjections.clear()
            self.emit("interjection_applied", {"round": round_num, "message": text})
            return RoundDirective(
                inject=f"<user_interjection>\n用户中途追加了指令，优先处理：\n{text}\n</user_interjection>"
            )

        return self._advance_stage(round_num)

    # ---------------------------------------------------------- 空转轮
    async def on_idle_round(self, round_num: int, round_text: str) -> RoundDirective:
        """模型这一轮只说话没干活

        「说完了」不等于「分析完了」：报告没写就把它叫回去。但也不能无限叫 ——
        连续三次空转仍不动手，就认了，停下来把已有结论交出去。

        但要先分清这一轮为什么没动静：LLM 调用被掐断（本地代理对长 prompt
        直接 reset）同样表现为「没有工具调用」，那不是模型偷懒，催它没用，
        计进空转更会把一次正常的分析冤枉成「连续空转」提前终止。
        """
        if self._aborted or self.state.report is not None:
            return CONTINUE

        if LLM_FAILURE_MARKER in round_text:
            self.llm_errors += 1
            if self.llm_errors > 3:
                self.emit("notice", {
                    "content": "LLM 调用连续失败（模型服务或代理不可用），停止本次分析。"
                               "已产出的待办与结论都保留，恢复后可重跑。",
                })
                return RoundDirective(abort=True, reason="LLM 调用连续失败")
            self.emit("notice", {
                "content": f"LLM 调用失败（第 {self.llm_errors} 次），本轮不计入空转，正在重试。",
            })
            # 必须带 inject 才能再来一轮（空 CONTINUE 会让引擎收工）。
            # 顺带声明那条错误不是模型自己说的，免得它把报错当成上下文去回应
            return RoundDirective(
                inject=(
                    "## 上一轮连接中断\n\n"
                    "上一条消息里的「LLM 调用失败」是模型服务连接被掐断时由系统写入的，"
                    "不是你的输出，也不代表任何工具的执行结果 —— 忽略它。\n"
                    "按当前待办继续推进，这一轮直接给出工具调用。"
                )
            )

        self.idle_rounds += 1
        if self.idle_rounds > 3:
            self.emit("notice", {"content": "模型连续空转，停止本次分析"})
            return CONTINUE

        # 阶段还没走完 → 直接推进到下一阶段
        directive = self._advance_stage(round_num)
        if directive.inject:
            return directive

        if self.stage in (STAGE_PLAN, STAGE_INVESTIGATE):
            return RoundDirective(
                inject=(
                    "## 继续\n\n"
                    "刚才这一轮你没有调用任何工具。分析还没结束：待办没推完就接着查，"
                    "查完了就调 write_report 收尾。只描述打算做什么不算数，"
                    "这一轮就要给出工具调用。"
                )
            )
        # 反驳/收尾阶段空转 → 直接要报告。义务一并摘掉：既然已经决定
        # 只要报告了，就不能再拿「你还没回头查」把 write_report 挡在门外，
        # 否则催报告与拒报告互相顶着，一路空转到上限
        self.state.refute_required = False
        return RoundDirective(inject=prompts.FINALIZE)

    # ---------------------------------------------------------- 阶段判定
    def _advance_stage(self, round_num: int) -> RoundDirective:
        state = self.state

        if self.stage == STAGE_PLAN:
            if state.todos:
                return self._enter_investigate(round_num)
            # 没交待办 —— 两级追问，不是无限催
            self.plan_nudges += 1
            if self.plan_nudges == 1:
                return RoundDirective(inject=prompts.PLAN_NUDGE)
            if self.plan_nudges == 2:
                return RoundDirective(inject=prompts.PLAN_NUDGE_HARD)
            # 催两次仍无待办：不再纠缠，直接让它去查
            return self._enter_investigate(round_num)

        if self.stage == STAGE_INVESTIGATE:
            if not self._investigation_done(round_num):
                return CONTINUE
            if self.config.self_refute and len(state.substantive_findings) >= 2:
                return self._enter(STAGE_REFUTE, prompts.REFUTE, round_num)
            return self._enter(STAGE_FINALIZE, prompts.FINALIZE, round_num)

        if self.stage == STAGE_REFUTE:
            self.refute_rounds += 1
            if self.refute_rounds >= 2:
                return self._enter(STAGE_FINALIZE, prompts.FINALIZE, round_num)
            return CONTINUE

        return CONTINUE

    def _enter_investigate(self, round_num: int) -> RoundDirective:
        """进调查阶段，顺带看一眼这份清单打算做多少硬活

        只在交界处看一次、只提醒一次、不阻塞：清单该列什么是模型的判断，
        harness 只负责把「全是 context 等于什么都没查」这件事说出来。
        """
        state = self.state
        text = prompts.investigate(state.min_substantive)
        if (
            not self.expect_nudged
            and state.todos
            and not any(t.expect in SUBSTANTIVE_KINDS for t in state.todos)
        ):
            self.expect_nudged = True
            text = f"{prompts.EXPECT_NUDGE}\n{text}"
        return self._enter(STAGE_INVESTIGATE, text, round_num)

    def _investigation_done(self, round_num: int) -> bool:
        """调查阶段的退出条件：待办清空，或预算烧到 70% 且实质核查够了

        判据从「有 2 条 finding」换成实质条数 —— 前者凑两条自证一致性复述
        就能一路走到报告，这正是实测里 78% 产出是复述的原因
        """
        state = self.state
        _, _, sufficient = state.substance_status()
        if not sufficient:
            # 门槛没到就别急着推进，但也不能把预算全耗在这儿：
            # 逃生口与 write_report 用同一条线（85% 预算），保持两处判据一致
            if round_num < int(self.budget * SUBSTANCE_WAIVE_AT):
                return False
            if not state.findings:
                # 一条结论都没有，推进到收尾也只是空手写报告
                return False
        if state.todos and not state.pending_todos:
            return True
        return round_num >= int(self.budget * 0.7)

    def _enter(self, stage: str, text: str, round_num: int) -> RoundDirective:
        self.stage = stage
        # 反驳义务只在 refute 阶段生效：进去时挂上，离开时摘掉，
        # 所以最坏情况也就是被挡一轮，不会把运行卡死
        self.state.refute_required = stage == STAGE_REFUTE
        if stage == STAGE_REFUTE:
            self.state.refute_satisfied = False
        self.emit("stage", {"stage": stage, "round": round_num})
        return RoundDirective(inject=text)

    def note_tool_call(self, name: str) -> None:
        """记一次工具调用

        反驳阶段真去查了东西（读原文/检索/联网），才算履行了反驳义务。
        只发一次 write_report 不算 —— 那正是现在这个阶段被跳过的方式。
        """
        if self.state.refute_required and name not in ("write_report", "update_todos"):
            self.state.refute_satisfied = True

    def tool_result_suffix(self) -> str:
        """删掉默认那句「够了就直接给最终答案」

        深度分析里这句话是反向的：一轮调 20 次工具就等于被催了 20 次收工，
        而阶段指令一轮才注入一次 —— 频次上压根不是一个量级。前半句必须原样
        留着，grok-4.5 少了它就会「只宣告不调用」。
        """
        return (
            "Please continue based on the tool result. If you need another tool, you MUST emit "
            "the <tool_use> block in THIS very response — never merely announce that you are "
            "going to search or fetch."
        )


class AnalysisHarness(ChatGenerationMixin):
    """深度分析运行体（生成管线复用 ChatGenerationMixin）"""

    def __init__(self):
        self.llm = get_llm_service()
        self.db = get_database()

    # ---------------------------------------------------------- 模型 / 工具
    def _resolve_model(self, config: AnalysisConfig) -> Optional[dict]:
        provider_id, model_id = config.provider_id, config.model_id
        if not (provider_id and model_id):
            active = self.db.get_active_model()
            if active:
                provider_id = provider_id or active.get("providerId")
                model_id = model_id or active.get("modelId")
        if not (provider_id and model_id):
            return None
        provider = self.db.get_llm_provider(provider_id)
        if not provider or provider.get("enabled") is False:
            return None
        return {
            "providerId": provider_id,
            "modelId": model_id,
            "providerType": provider.get("type"),
            "apiHost": provider.get("apiHost"),
            "apiKey": provider.get("apiKey"),
        }

    async def _build_tools(
        self, config: AnalysisConfig
    ) -> tuple[list[dict], Optional[str], list[str]]:
        """组装工具清单

        提示词里不点名该用哪个 —— 清单给全，模型自行取用（项目定位要求）。

        返回 (工具定义, MCP Hub 系统提示, 交底补充)。Hub 提示只在 mcp_mode='auto'
        时非空，调用方要把它拼到 system 前面，否则模型不知道 Hub 那两个聚合工具
        怎么用。交底补充是「工具真实可用性」的实情（如搜索降级），拼进 user 段。
        """
        from src.services.tools import get_tool_executor

        executor = get_tool_executor()
        tools: list[dict] = []
        seen: set[str] = set()
        notes: list[str] = []

        def add(name: str) -> None:
            if name in seen:
                return
            tool = executor.get(name)
            if not tool:
                logger.warning(f"[analysis] 工具未注册，跳过：{name}")
                return
            tools.append(tool.to_claude_tool_schema())
            seen.add(name)

        for name in PAPER_TOOL_NAMES:
            add(name)

        if config.history_search:
            for name in HISTORY_TOOL_NAMES:
                add(name)

        if config.web_search:
            add("web_search")
            # 文献查证与网页搜索共用「允许联网」这个开关：查被引原文属于外部取证
            for name in LOOKUP_TOOL_NAMES:
                add(name)
            try:
                from src.services.web_search import get_web_search_service
                svc = get_web_search_service()
                if svc.is_fetch_url_enabled():
                    add("fetch_url")
                # external 类核查要靠这条路。没配 key 就只有 DuckDuckGo，
                # 一被风控整批失败 —— 与其让模型排满查不成的待办，不如先说清楚
                _, keyed = svc.active_provider()
                if not keyed:
                    notes.append(prompts.SEARCH_DEGRADED)
            except Exception as e:
                logger.warning(f"[analysis] 搜索工具探测失败: {e}")

        if config.skills:
            try:
                from src.services.skill_tool import get_skill_tool_definitions
                for tool_def in get_skill_tool_definitions():
                    if tool_def["name"] not in seen:
                        tools.append(tool_def)
                        seen.add(tool_def["name"])
            except Exception as e:
                logger.warning(f"[analysis] 技能工具注入失败: {e}")

        if config.code_exec:
            try:
                from src.services.sandbox import sandbox_runtime_info
                if sandbox_runtime_info().get("available"):
                    add("execute_code")
                    if config.skills:
                        add("run_skill_script")
                else:
                    logger.info("[analysis] 沙箱运行时未安装，跳过代码执行工具")
            except Exception as e:
                logger.warning(f"[analysis] 代码执行工具注入失败: {e}")

        # 知识库：选了库才给工具。只传 kb_tool_ids 而不给工具定义等于把库挂在那儿
        # 没人能查 —— 执行期的 scope 参数和模型看得见的工具是两回事。
        if config.knowledge_base_ids:
            try:
                from src.services.kb_tool import get_kb_tool_definition
                from src.services.knowledge_base import get_knowledge_base_service
                kb_svc = get_knowledge_base_service()
                kb_names = [
                    (kb_svc.get_knowledge_base(kid) or {}).get("name", kid)
                    for kid in config.knowledge_base_ids
                ]
                kb_def = get_kb_tool_definition(kb_names)
                if kb_def["name"] not in seen:
                    tools.append(kb_def)
                    seen.add(kb_def["name"])
            except Exception as e:
                logger.warning(f"[analysis] 知识库工具注入失败: {e}")

        # MCP：auto 走 Hub 聚合，manual 只上选中的服务器
        hub_system_prompt: Optional[str] = None
        if config.mcp_mode and config.mcp_mode != "off":
            try:
                server_tools, hub_system_prompt = await self._get_mcp_tools(
                    config.mcp_mode, config.mcp_servers
                )
                for t in server_tools:
                    if t.get("name") not in seen:
                        tools.append(t)
                        seen.add(t.get("name"))
            except Exception as e:
                logger.warning(f"[analysis] MCP 工具注入失败: {e}")

        return tools, hub_system_prompt, notes

    # ---------------------------------------------------------- S0 交底
    def _format_outline(self, outline: grounding.Outline) -> str:
        lines = [f"共 {outline.page_count} 页，{outline.char_count} 字符（目录来源：{outline.source}）"]
        if outline.sections:
            lines.append("")
            for s in outline.sections[:60]:
                indent = "  " * max(0, s.level - 1)
                lines.append(f"{indent}- {s.title}  → p.{s.start_page + 1}-{s.end_page + 1}")
        else:
            lines.append("（未能识别章节结构，请自行用 read_pages 翻页定位）")
        if outline.figures:
            lines.append("")
            lines.append("图表：")
            lines.extend(f"- {f}" for f in outline.figures)
        return "\n".join(lines)

    async def _history_context(self, paper: dict, config: AnalysisConfig) -> str:
        """检索自己分析过的历史论文 —— 有阈值有上限，不做无限查询"""
        if not config.history_search:
            return "（本次未启用历史论文检索）"
        try:
            from src.services.tools import get_tool_executor
            tool = get_tool_executor().get("search_analyzed_papers")
            if not tool:
                return "（历史检索工具不可用）"
            query = f"{paper.get('title') or ''} {(paper.get('abstract') or '')[:300]}".strip()
            result = await tool.execute(query=query, top_k=config.history_top_k, threshold=0.6,
                                        exclude_id=config.paper_id)
            if not result.success:
                return "（历史论文检索失败，本次没有可对比的历史基线）"
            items = []
            if result.success and isinstance(result.data, dict):
                items = result.data.get("papers") or result.data.get("results") or []
            elif result.success and isinstance(result.data, list):
                items = result.data
            if not items:
                return "分析库里还没有相关论文，本次没有可对比的历史基线。"
            lines = []
            for it in items[: config.history_top_k]:
                if not isinstance(it, dict):
                    continue
                title = it.get("title") or it.get("paper_id") or "(无标题)"
                score = it.get("overall_score") or it.get("score")
                summary = (it.get("summary") or it.get("content_preview") or it.get("conclusion") or "")[:120]
                label = f"[{it['paper_id']}] " if it.get("paper_id") else ""
                lines.append(f"- {label}{title}" + (f"（{score} 分）" if score else "") + (f"：{summary}" if summary else ""))
            return "\n".join(lines) or "分析库里还没有相关论文，本次没有可对比的历史基线。"
        except Exception as e:
            logger.warning(f"[analysis] 历史论文检索失败: {e}")
            return "（历史论文检索失败，本次没有可对比的历史基线）"

    async def _preference_context(self) -> str:
        try:
            from src.services.preference_manager import PreferenceManager
            text = await PreferenceManager(self.db).get_preference_context()
            return text.strip() or "（尚未建立用户偏好画像）"
        except Exception as e:
            logger.warning(f"[analysis] 偏好画像读取失败: {e}")
            return "（偏好画像不可用）"

    async def build_briefing(self, config: AnalysisConfig) -> tuple[str, dict, int]:
        """返回 (交底文本, paper 行, 页数)；PDF/文本层不可用时抛 GroundingError"""
        paper = self.db.get_paper(config.paper_id)
        if not paper:
            raise grounding.GroundingError(f"论文不存在：{config.paper_id}")

        from src.services.paper_pdf import ensure_pdf

        await ensure_pdf(self.db, config.paper_id)
        outline = await asyncio.to_thread(grounding.build_outline, config.paper_id)
        history_text = await self._history_context(paper, config)
        preference_text = await self._preference_context()

        text = prompts.briefing(
            paper=paper,
            outline_text=self._format_outline(outline),
            history_text=history_text,
            preference_text=preference_text,
            budget=config.budget,
        )
        return text, paper, outline.page_count

    # ---------------------------------------------------------- 主流程
    async def run(
        self,
        config: AnalysisConfig,
        control_ref: Optional[dict] = None,
        on_budget_exhausted: Optional[Callable[[int], Awaitable[Optional[int]]]] = None,
        emit_sink: Optional[Callable[[dict], None]] = None,
    ) -> AsyncGenerator[dict, None]:
        """跑一次深度分析，产出 SSE 事件流

        control_ref: 传入一个 dict，harness 会把 control / state 放进去，
                     供 API 层做暂停/插话/终止（Step 3 用）。
        emit_sink:   control / state 产生的事件（paused、budget_exhausted、
                     stage、finding…）的直投通道。不传时这些事件先攒在
                     buffer 里，等内层生成器下一次 yield 才随流带出 ——
                     而 before_round 恰恰会**在阻塞前**发 paused /
                     budget_exhausted，那时内层不会再 yield，事件就困在
                     buffer 里，等于「挂起时用户什么也看不到」。可干预运行
                     体必须传这个 sink（见 intervention.AnalysisRun._push）。
        """
        model = self._resolve_model(config)
        if not model:
            yield {"type": "error", "content": "没有可用的模型配置，请先在设置里选择模型"}
            return

        try:
            briefing_text, paper, page_count = await self.build_briefing(config)
        except grounding.GroundingError as e:
            yield {"type": "error", "content": str(e)}
            return

        state = AnalysisRunState(
            paper_id=config.paper_id,
            run_id=config.run_id,
            page_count=page_count,
            # 工具层的实质性闸门要按预算算逃生口，这里把两个旋钮同步过去
            budget=config.budget,
            min_substantive_override=config.min_substantive,
            history_top_k=config.history_top_k if config.history_search else 0,
        )

        # 工具回调是同步的，没有直投通道时先落缓冲区，主循环每次 yield 前后抽干。
        # 有 emit_sink 就直投 —— buffer 全程为空，下面两处抽干自然成了空转。
        buffer: list[dict] = []

        def emit(kind: str, payload: dict) -> None:
            ev = {"type": kind, **payload}
            if emit_sink is not None:
                emit_sink(ev)
            else:
                buffer.append(ev)

        state.on_change = emit

        control = AnalysisRoundControl(state, config, emit, on_budget_exhausted)
        if control_ref is not None:
            # state 先放：写 control 这一下会触发调用方补发空窗期攒下的干预
            # （intervention._ControlRef），补发时可能要读 state
            control_ref["state"] = state
            control_ref["control"] = control

        tools, hub_system_prompt, tool_notes = await self._build_tools(config)
        system_text = prompts.SYSTEM
        if hub_system_prompt:
            system_text = f"{hub_system_prompt}\n\n---\n\n{system_text}"
        # 工具可用性的实情跟着交底一起给 —— 它属于「你手上有什么」，不是纪律
        briefing_full = briefing_text + ("\n" + "\n".join(tool_notes) if tool_notes else "")
        user_text = f"{briefing_full}\n\n{prompts.PLAN}"
        prompt = f"{system_text}\n\n{user_text}"

        yield {"type": "run_started", "paper_id": config.paper_id, "page_count": page_count,
               "budget": config.budget, "tool_count": len(tools)}
        yield {"type": "stage", "stage": STAGE_PLAN, "round": 0}

        token = use_state(state)
        try:
            async for event in self._generate_response_with_tools(
                prompt,
                model["providerId"],
                model["modelId"],
                model["providerType"],
                model["apiHost"],
                model["apiKey"],
                tools,
                config.mcp_mode,
                system_prompt=system_text,
                user_prompt=user_text,
                reasoning_effort=config.reasoning_effort,
                kb_tool_ids=config.knowledge_base_ids,
                max_tool_rounds=(
                    config.budget if config.finalize_at_budget
                    else max(config.budget * 3, config.budget + 5)
                ),
                control=control,
            ):
                while buffer:
                    yield buffer.pop(0)
                if event.get("type") == "tool_call":
                    control.note_tool_call(str(event.get("tool") or ""))
                yield event
        except Exception as e:
            logger.exception(f"[analysis] 运行失败: {e}")
            yield {"type": "error", "content": f"分析运行失败：{e}"}
        finally:
            reset_state(token)

        while buffer:
            yield buffer.pop(0)

        yield {
            "type": "run_finished",
            "rounds_used": state.rounds_used,
            "todo_count": len(state.todos),
            "finding_count": len(state.findings),
            "has_report": state.report is not None,
        }


_harness: Optional[AnalysisHarness] = None


def get_harness() -> AnalysisHarness:
    global _harness
    if _harness is None:
        _harness = AnalysisHarness()
    return _harness


__all__ = [
    "AnalysisConfig",
    "AnalysisHarness",
    "AnalysisRoundControl",
    "get_harness",
]
