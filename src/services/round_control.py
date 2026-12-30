"""每轮工具循环的控制钩子

工具循环（chat_generation 的原生 / XML 两条路径）在每轮开始前调用
`RoundControl.before_round()`，据返回值决定：继续、往对话里追加一段指令、
还是终止。

有了这一个钩子，以下四件事共用同一条通道，不需要各自改引擎：
- 分析 harness 的阶段推进（追加「现在做规划」「现在收尾」等指令块）
- 用户插话（追加 <user_interjection>）
- 暂停/继续（before_round 内部 await 一个 Event，天然阻塞在轮次边界）
- 终止（返回 abort）

默认 control=None 时引擎行为与改造前完全一致。
"""

from dataclasses import dataclass
from typing import Optional

# 每条工具结果后追加给模型的话。默认这一句里带着「够了就收尾」——
# 对聊天是对的（用户在等回答），对深度分析是反向的：一轮里调 20 次工具
# 就等于被催了 20 次收工，而 harness 只在轮首注入一次「再查深一点」。
DEFAULT_TOOL_RESULT_SUFFIX = (
    "Please continue based on the tool result. If you need another tool, you MUST emit "
    "the <tool_use> block in THIS very response — never merely announce that you are "
    "going to search or fetch. If you already have enough information, give your final answer now."
)


@dataclass
class RoundDirective:
    """一轮开始前的指令"""
    abort: bool = False
    # 追加进对话的文本；XML 路径贴到 enhanced_prompt 尾部，
    # 原生路径作为一条 user 消息插入
    inject: Optional[str] = None
    # 终止原因，回给前端作 notice
    reason: Optional[str] = None


CONTINUE = RoundDirective()


class RoundControl:
    """控制钩子基类；默认实现等价于不做任何干预"""

    async def before_round(self, round_num: int) -> RoundDirective:
        return CONTINUE

    async def on_idle_round(self, round_num: int, round_text: str) -> RoundDirective:
        """本轮没有任何工具调用时调用（引擎默认在这里结束整轮循环）

        返回带 inject 的指令可以让循环继续 —— 分析 harness 用它推进阶段：
        模型「说完了」不等于「分析完了」，报告还没写就该被叫回去干活。
        默认返回 CONTINUE（无 inject），引擎照旧结束。
        """
        return CONTINUE

    def tool_result_suffix(self) -> str:
        """每条工具结果后面追加的话；覆写它可以改掉「够了就收尾」的默认催促"""
        return DEFAULT_TOOL_RESULT_SUFFIX


__all__ = [
    "CONTINUE",
    "DEFAULT_TOOL_RESULT_SUFFIX",
    "RoundControl",
    "RoundDirective",
]
