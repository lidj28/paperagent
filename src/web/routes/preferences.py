"""偏好 API 路由 - 用户偏好学习与个性化推荐

端点：
- GET  /api/preferences                获取偏好画像
- POST /api/preferences/interaction    记录交互
- GET  /api/preferences/stats          偏好学习统计
- GET  /api/preferences/recommendations 获取 S2 个性化推荐
- POST /api/preferences/onboarding     冷启动引导
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


# =========================================================================
# 请求模型
# =========================================================================

class InteractionRequest(BaseModel):
    paper_id: str
    interaction_type: str  # view | read | favorite | dismiss | rate | import_pdf | note
    value: Optional[str] = None
    duration_seconds: Optional[float] = None


class OnboardingAnswer(BaseModel):
    paper_id: str
    interested: bool


class OnboardingRequest(BaseModel):
    answers: list[OnboardingAnswer]


# =========================================================================
# 辅助
# =========================================================================

def _get_preference_manager():
    from src.services.paper_service import get_paper_service
    from src.services.preference_manager import PreferenceManager
    service = get_paper_service()
    return PreferenceManager(service.db)


# =========================================================================
# 端点
# =========================================================================

@router.get("")
async def get_preferences():
    """获取用户偏好画像"""
    pref = _get_preference_manager()
    profile = await pref.compute_preference_profile()
    context = await pref.get_preference_context()
    return {
        "profile": profile,
        "context_preview": context[:500],
    }


@router.post("/interaction")
async def record_interaction(req: InteractionRequest):
    """记录用户与论文的交互"""
    pref = _get_preference_manager()

    try:
        interaction_id = await pref.record_interaction(
            paper_id=req.paper_id,
            interaction_type=req.interaction_type,
            value=req.value,
            duration_seconds=req.duration_seconds,
        )
        return {"success": True, "interaction_id": interaction_id}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/stats")
async def get_preference_stats():
    """获取偏好学习统计"""
    pref = _get_preference_manager()
    stats = await pref.get_preference_stats()
    return stats


@router.get("/recommendations")
async def get_s2_recommendations(limit: int = 20):
    """获取基于 S2 的个性化推荐

    使用用户收藏的论文作为 positive，忽略的论文作为 negative，
    调用 Semantic Scholar Recommendations API。
    """
    pref = _get_preference_manager()

    positive_ids = await pref.get_favorite_paper_ids(limit=50)
    if not positive_ids:
        return {
            "recommendations": [],
            "message": "No favorites yet. Favorite some papers to get personalized recommendations.",
        }

    negative_ids = await pref.get_dismissed_paper_ids(limit=50)

    from src.tools.academic_db import get_recommendations_s2
    recommendations = await get_recommendations_s2(
        positive_ids=positive_ids,
        negative_ids=negative_ids,
        limit=limit,
    )

    return {
        "recommendations": recommendations,
        "total": len(recommendations),
        "based_on": {
            "positive_count": len(positive_ids),
            "negative_count": len(negative_ids),
        },
    }


@router.get("/onboarding")
async def get_onboarding_questions(n: int = 5):
    """获取冷启动引导问题"""
    pref = _get_preference_manager()
    stats = await pref.get_preference_stats()

    # 已有足够数据则不需要引导
    if stats.get("has_sufficient_data"):
        return {
            "needed": False,
            "questions": [],
            "message": "Sufficient preference data already exists.",
        }

    questions = await pref.get_onboarding_questions(n=n)
    return {
        "needed": True,
        "questions": questions,
    }


@router.post("/onboarding")
async def submit_onboarding(req: OnboardingRequest):
    """提交冷启动引导答案"""
    if not req.answers:
        raise HTTPException(status_code=400, detail="No answers provided")

    pref = _get_preference_manager()
    await pref.process_onboarding_answers(
        [a.model_dump() for a in req.answers]
    )

    return {
        "success": True,
        "processed": len(req.answers),
    }
