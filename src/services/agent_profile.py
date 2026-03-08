"""Agent Profile Service - 管理分析 Agent 配置"""
import logging
from typing import Optional

from src.services.database import get_database
from src.services.pipeline import PipelineConfig

logger = logging.getLogger(__name__)


class AgentProfileService:
    """Agent Profile 业务逻辑"""

    def __init__(self, db=None):
        self.db = db or get_database()

    def list_profiles(self) -> list[dict]:
        return self.db.get_agent_profiles()

    def get_profile(self, profile_id: str) -> Optional[dict]:
        return self.db.get_agent_profile(profile_id)

    def create_profile(self, data: dict) -> Optional[dict]:
        return self.db.add_agent_profile(data)

    def update_profile(self, profile_id: str, data: dict) -> Optional[dict]:
        return self.db.update_agent_profile(profile_id, data)

    def delete_profile(self, profile_id: str) -> bool:
        return self.db.delete_agent_profile(profile_id)

    def duplicate_profile(self, profile_id: str, new_name: str) -> Optional[dict]:
        return self.db.duplicate_agent_profile(profile_id, new_name)

    def resolve_pipeline_config(self, profile_id: str) -> PipelineConfig:
        """将 profile 的 pipeline_params 合并到全局默认 PipelineConfig"""
        profile = self.get_profile(profile_id)
        if not profile:
            return PipelineConfig()

        params = profile.get("pipeline_params", {})
        config = PipelineConfig()

        # 覆盖 PipelineConfig 中存在的字段
        config_fields = {
            "enable_triage", "triage_threshold", "critic_threshold",
            "enable_critic", "enable_recommendation", "enable_quality_gates",
            "enable_reflexion", "reflexion_max_rounds",
            "enable_collaboration", "collaboration_score_threshold",
            "specter_similarity_weight", "stage_timeout", "max_retries",
            "max_parallel",
        }
        for field in config_fields:
            if field in params:
                setattr(config, field, params[field])

        return config

    def resolve_model_for_stage(self, profile_id: str, stage_key: str) -> tuple:
        """获取 profile 中某阶段的 (provider_id, model_id)，返回 None 表示使用默认"""
        profile = self.get_profile(profile_id)
        if not profile:
            return (None, None)

        model_config = profile.get("model_config", {})
        stage_config = model_config.get(stage_key, {})
        return (stage_config.get("provider_id"), stage_config.get("model_id"))


# 全局实例
_service: Optional[AgentProfileService] = None


def get_agent_profile_service() -> AgentProfileService:
    global _service
    if _service is None:
        _service = AgentProfileService()
    return _service
