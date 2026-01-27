"""Knowledge Base Routes

API endpoints for knowledge base management.
"""
from typing import Optional

from fastapi import APIRouter

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


@router.get("/stats")
async def api_get_stats():
    """Get knowledge base statistics"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()
        return {"success": True, "stats": kb.get_stats()}
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/papers")
async def api_list_papers(limit: int = 50, offset: int = 0):
    """List papers in knowledge base"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        papers = list(kb._papers.values())
        papers.sort(key=lambda p: p.analyzed_at, reverse=True)

        total = len(papers)
        papers = papers[offset:offset + limit]

        return {
            "success": True,
            "papers": [
                {
                    "paper_id": p.paper_id,
                    "title": p.title,
                    "authors": p.authors[:3],
                    "research_area": p.research_area,
                    "methods": p.methods[:5],
                    "key_contributions": p.key_contributions[:3],
                    "quality_score": p.quality_score,
                    "recommendation": p.recommendation,
                    "user_rating": p.user_rating,
                    "analyzed_at": p.analyzed_at.isoformat(),
                }
                for p in papers
            ],
            "total": total,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "papers": [], "total": 0}


@router.get("/papers/{paper_id}")
async def api_get_paper(paper_id: str):
    """Get paper knowledge details"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        paper = kb.get_paper_knowledge(paper_id)
        if not paper:
            return {"success": False, "error": "Paper not found"}

        return {
            "success": True,
            "paper": paper.model_dump(mode="json"),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/papers/{paper_id}/similar")
async def api_get_similar_papers(paper_id: str, limit: int = 5):
    """Get similar papers"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        similar = kb.search_similar_papers(paper_id, limit=limit)

        return {
            "success": True,
            "similar_papers": [
                {
                    "paper_id": p.paper_id,
                    "title": p.title,
                    "research_area": p.research_area,
                    "methods": p.methods[:3],
                    "quality_score": p.quality_score,
                }
                for p in similar
            ],
        }
    except Exception as e:
        return {"success": False, "error": str(e), "similar_papers": []}


@router.get("/topics")
async def api_list_topics(limit: int = 20):
    """List research topics"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        topics = kb.get_trending_topics(limit=limit)

        return {
            "success": True,
            "topics": [
                {
                    "name": t.name,
                    "description": t.description,
                    "paper_count": t.paper_count,
                    "trend": t.trend,
                    "key_papers": t.key_papers[:5],
                    "related_methods": t.related_methods[:5],
                }
                for t in topics
            ],
        }
    except Exception as e:
        return {"success": False, "error": str(e), "topics": []}


@router.get("/topics/{topic_name}/papers")
async def api_get_topic_papers(topic_name: str, limit: int = 20):
    """Get papers in a topic"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        papers = kb.get_topic_papers(topic_name)[:limit]

        return {
            "success": True,
            "papers": [
                {
                    "paper_id": p.paper_id,
                    "title": p.title,
                    "quality_score": p.quality_score,
                    "recommendation": p.recommendation,
                }
                for p in papers
            ],
        }
    except Exception as e:
        return {"success": False, "error": str(e), "papers": []}


@router.get("/recommendations")
async def api_get_recommendations(limit: int = 10):
    """Get personalized paper recommendations"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        recommendations = kb.get_recommended_papers(limit=limit)

        return {
            "success": True,
            "recommendations": [
                {
                    "paper_id": p.paper_id,
                    "title": p.title,
                    "research_area": p.research_area,
                    "recommendation": p.recommendation,
                    "personalized_score": score,
                }
                for p, score in recommendations
            ],
        }
    except Exception as e:
        return {"success": False, "error": str(e), "recommendations": []}


@router.get("/preferences")
async def api_get_preferences():
    """Get user preferences"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        prefs = kb._user_prefs

        # Get top interests
        top_topics = sorted(prefs.interested_topics.items(), key=lambda x: x[1], reverse=True)[:10]
        top_methods = sorted(prefs.interested_methods.items(), key=lambda x: x[1], reverse=True)[:10]
        top_authors = sorted(prefs.interested_authors.items(), key=lambda x: x[1], reverse=True)[:10]

        return {
            "success": True,
            "preferences": {
                "top_topics": [{"name": n, "weight": w} for n, w in top_topics],
                "top_methods": [{"name": n, "weight": w} for n, w in top_methods],
                "top_authors": [{"name": n, "weight": w} for n, w in top_authors],
                "papers_read": len(prefs.read_papers),
                "papers_liked": len(prefs.liked_papers),
                "papers_disliked": len(prefs.disliked_papers),
                "feedback_count": prefs.feedback_count,
                "preferred_depth": prefs.preferred_depth,
                "daily_paper_limit": prefs.daily_paper_limit,
            },
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.post("/feedback")
async def api_record_feedback(paper_id: str, action: str, rating: Optional[float] = None):
    """Record user feedback on a paper"""
    try:
        from src.services.knowledge import get_knowledge_base
        kb = get_knowledge_base()

        if action not in ["like", "dislike", "read", "skip"]:
            return {"success": False, "error": "Invalid action. Must be: like, dislike, read, skip"}

        kb.record_user_feedback(paper_id, action, rating)

        return {"success": True, "message": f"Feedback recorded: {action}"}
    except Exception as e:
        return {"success": False, "error": str(e)}
