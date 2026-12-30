"""读取内置和已保存的分析方案，解析实际运行参数。"""
import logging
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.services.database import get_database

logger = logging.getLogger(__name__)

# complexity_level → 轮次软上限。profile 里显式写了 budget 就以那个为准，
# 这里只是「没写时按档位给个合理起点」。到点仍然是询问而不是硬停。
_COMPLEXITY_BUDGET = {
    "quick": 12,
    "standard": 30,
    "deep": 60,
    "research": 100,
}


# 只允许已识别的运行参数进入 AnalysisConfig，兼容旧记录中的额外字段。
class AnalysisParameters(BaseModel):
    """Validate supported switches without discarding legacy metadata in storage."""

    model_config = ConfigDict(strict=True)
    budget: int | None = Field(None, ge=4, le=200)
    self_refute: bool | None = None
    web_search: bool | None = None
    skills: bool | None = None
    code_exec: bool | None = None
    history_search: bool | None = None
    history_top_k: int | None = Field(None, ge=1, le=20)
    reasoning_effort: Literal["low", "medium", "high", "very_high", "xhigh"] | None = None
    mcp_mode: Literal["off", "manual", "auto"] | None = None


def require_available_model(db, provider_id: str | None, model_id: str | None) -> None:
    """A broken explicit binding must never be routed to the fallback model."""
    if not provider_id:
        return
    provider = db.get_llm_provider(provider_id)
    if not provider or provider.get("enabled") is False:
        raise ValueError("方案绑定的模型服务不存在或已停用，请重新选择")
    if not model_id or not any(
        (m.get("id") or m.get("name")) == model_id and m.get("enabled") is not False
        for m in provider.get("models") or []
    ):
        raise ValueError("方案绑定的模型已不可用，请重新选择")


def budget_for_complexity(level: Optional[str], default: Optional[int] = None) -> Optional[int]:
    """档位 → 轮次软上限；不认识的档位返回 default

    命令行的 --depth 和 profile 的 complexity_level 是同一套档位，
    换算只有这一张表，免得两边各写一份慢慢走偏。
    """
    return _COMPLEXITY_BUDGET.get(level or "", default)


class AgentProfileService:
    """Agent Profile 业务逻辑"""

    def __init__(self, db=None):
        self.db = db or get_database()

    def list_profiles(self) -> list[dict]:
        return self.db.get_agent_profiles()

    def get_profile(self, profile_id: str) -> Optional[dict]:
        return self.db.get_agent_profile(profile_id)

    def resolve_analysis_defaults(self, profile_id: str) -> dict[str, Any]:
        """把 profile 翻成 AnalysisConfig 的字段默认值

        只产出「这个 profile 明确设置过」的键；没设置的一律不出现，
        好让调用方用 AnalysisConfig 自己的默认值兜底，而不是被空列表覆盖掉。

        返回的是**默认值**：启动请求里显式带了同名字段的，以请求为准。
        """
        profile = self.get_profile(profile_id)
        if not profile:
            logger.warning(f"[agent_profile] profile 不存在，忽略：{profile_id}")
            return {}

        params = profile.get("pipeline_params") or {}
        defaults: dict[str, Any] = {}

        budget = _COMPLEXITY_BUDGET.get(profile.get("complexity_level") or "")
        if budget:
            defaults["budget"] = budget

        defaults.update(AnalysisParameters.model_validate(params).model_dump(exclude_none=True))

        kb_ids = profile.get("knowledge_base_ids") or []
        if kb_ids:
            defaults["knowledge_base_ids"] = list(kb_ids)

        mcp_ids = profile.get("mcp_server_ids") or []
        if mcp_ids:
            defaults["mcp_servers"] = list(mcp_ids)
            # 选了服务器却没说模式，默认按 manual 只上这几个 —— auto 会把所有
            # 启用的服务器都拉起来，那不是用户勾选这一份清单的意思
            defaults.setdefault("mcp_mode", "manual")

        provider_id, model_id = self.resolve_analysis_model(profile_id, profile=profile)
        if provider_id:
            defaults["provider_id"] = provider_id
        if model_id:
            defaults["model_id"] = model_id

        return defaults

    def resolve_analysis_model(
        self, profile_id: str, profile: Optional[dict] = None
    ) -> tuple[Optional[str], Optional[str]]:
        """取 profile 绑定的模型；返回 (None, None) 表示用全局活跃模型

        新 harness 是一个 agent 跑到底，没有「阶段」这一层，所以正式的键是 analysis。

        存量 profile 的 model_config 是按旧管线的阶段键存的（triage/read/analyze/…）。
        这些键现在没有对应物了，但用户当初确实选过模型，直接丢掉等于把他的设置
        无声抹掉。所以在没有 analysis 键时退到第一条填全了的阶段条目 ——
        旧 profile 一般四个阶段填的是同一个模型，取哪个都一样。
        """
        profile = profile if profile is not None else self.get_profile(profile_id)
        if not profile:
            return (None, None)

        model_config = profile.get("model_config") or {}
        entry = model_config.get("analysis") or {}
        if "analysis" in model_config:
            if not entry.get("model_id"):
                return (None, None)
            return (entry.get("provider_id"), entry.get("model_id"))

        for key, legacy in model_config.items():
            if key == "analysis" or not isinstance(legacy, dict):
                continue
            if legacy.get("model_id"):
                logger.info(
                    f"[agent_profile] {profile.get('id')} 沿用旧阶段键 {key} 的模型绑定："
                    f"{legacy.get('model_id')}"
                )
                return (legacy.get("provider_id"), legacy.get("model_id"))

        return (None, None)


# 全局实例
_service: Optional[AgentProfileService] = None


def get_agent_profile_service() -> AgentProfileService:
    global _service
    if _service is None:
        _service = AgentProfileService()
    return _service
