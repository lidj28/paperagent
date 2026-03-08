"""Storage Helper Functions - Data Access Layer

Phase 2 重构：从 app.py 提取的数据访问函数。
提供统一的存储服务访问接口。
"""
from typing import Optional


def get_storage():
    """获取存储服务"""
    try:
        from src.services.storage import get_storage as _get_storage
        return _get_storage()
    except Exception:
        return None


def get_real_stats() -> dict:
    """获取真实统计数据"""
    storage = get_storage()
    if storage:
        stats = storage.get_stats()

        # 计算 trending_topics
        if not stats.get("trending_topics"):
            stats["trending_topics"] = _calculate_trending_topics(storage)

        return stats

    # 备用空数据
    return {
        "total_papers": 0,
        "today_papers": 0,
        "analyzed_papers": 0,
        "reports_generated": 0,
        "trending_topics": [],
    }


def _calculate_trending_topics(storage) -> list[dict]:
    """从论文数据计算热门主题"""
    try:
        papers = storage.get_papers(limit=100)
        if not papers:
            return []

        # 统计主题频率
        topic_counts: dict[str, int] = {}
        for paper in papers:
            topics = paper.topics or []
            for topic in topics:
                # 标准化主题名
                normalized = _normalize_topic(topic)
                if normalized:
                    topic_counts[normalized] = topic_counts.get(normalized, 0) + 1

        # 排序取前5
        sorted_topics = sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)[:5]

        return [
            {"name": name, "count": count}
            for name, count in sorted_topics
        ]
    except Exception:
        return []


def _normalize_topic(topic: str) -> str:
    """标准化主题名称"""
    topic = topic.strip().lower()

    # 常见主题映射
    topic_map = {
        "cs.lg": "机器学习",
        "cs.cl": "自然语言处理",
        "cs.cv": "计算机视觉",
        "cs.ai": "人工智能",
        "cs.ne": "神经网络",
        "cs.ir": "信息检索",
        "stat.ml": "统计学习",
        "machine learning": "机器学习",
        "natural language processing": "自然语言处理",
        "computer vision": "计算机视觉",
        "deep learning": "深度学习",
        "nlp": "自然语言处理",
        "llm": "大语言模型",
        "transformer": "Transformer",
        "diffusion": "扩散模型",
        "reinforcement learning": "强化学习",
    }

    return topic_map.get(topic, topic.title() if len(topic) > 2 else "")


def get_real_papers(limit: int = 20, offset: int = 0, filter_type: str = "all") -> list:
    """获取真实论文列表，合并用户阅读状态"""
    storage = get_storage()
    if storage:
        papers = storage.get_papers(limit=limit, offset=offset, filter_type=filter_type)
        result = [p.model_dump() for p in papers]
        # 批量加载用户状态，避免 N+1
        paper_ids = [d['id'] for d in result]
        states = storage.db.get_paper_user_states_batch(paper_ids) if paper_ids else {}
        for d in result:
            state = states.get(d['id'])
            d['reading_status'] = (state or {}).get('reading_status', 'unread')
        return result
    return []


def get_paper_count(filter_type: str = "all") -> int:
    """获取论文总数"""
    storage = get_storage()
    if storage:
        return storage.get_paper_count(filter_type)
    return 0


def get_real_paper(paper_id: str) -> Optional[dict]:
    """获取单篇论文"""
    storage = get_storage()
    if storage:
        paper = storage.get_paper(paper_id)
        if paper:
            return paper.model_dump()
    return None


def get_real_reports() -> list:
    """获取真实报告列表"""
    storage = get_storage()
    if storage:
        reports = storage.get_reports()
        return [
            {
                "id": r.id,
                "title": r.title,
                "type": r.report_type,
                "created_at": r.created_at[:16].replace("T", " "),
                "paper_count": r.paper_count,
                "status": r.status,
            }
            for r in reports
        ]
    return []


def get_agents_status() -> list:
    """获取Agent真实状态"""
    try:
        from src.main import get_system
        system = get_system()
        status = system.coordinator.get_system_status()

        agents_list = []
        agents_dict = status.get("agents", {})

        # 如果没有注册的 agents，从 system 直接获取
        if not agents_dict:
            # 直接从 system 获取 agent 状态
            for agent in [
                system.crawler,
                system.reader,
                system.analyst,
                system.critic,
                system.evaluator,
                system.reporter,
                system.publisher,
            ]:
                agent_status = agent.get_status()
                name = agent.id.replace("_main", "").replace("_", " ").title()
                if "crawler" in agent.id.lower():
                    name = "Crawler"

                agents_list.append({
                    "id": agent.id,
                    "name": name,
                    "role": agent_status.get("role", "unknown"),
                    "status": agent_status.get("state", "idle"),
                    "tasks_completed": agent_status.get("tasks_completed", 0),
                    "last_active": agent_status.get("last_active"),
                })
            return agents_list

        for agent_id, agent_status in agents_dict.items():
            # 提取友好的名称
            name = agent_id.replace("_main", "").replace("_", " ").title()
            if "arxiv" in agent_id.lower():
                name = "ArXiv Crawler"
            elif "semantic" in agent_id.lower():
                name = "Semantic Scholar Crawler"
            elif "huggingface" in agent_id.lower() or "hf_" in agent_id.lower():
                name = "HuggingFace Crawler"
            elif "crawler" in agent_id.lower():
                name = "Crawler"

            agents_list.append({
                "id": agent_id,
                "name": name,
                "role": agent_status.get("role", "unknown"),
                "status": agent_status.get("state", "idle"),
                "tasks_completed": agent_status.get("tasks_completed", 0),
                "last_active": agent_status.get("last_active"),
            })

        return agents_list if agents_list else _get_default_agents_status()

    except Exception as e:
        print(f"[ERROR] get_agents_status: {e}")
        return _get_default_agents_status()


def _get_default_agents_status() -> list:
    """默认Agent状态（后备）"""
    return [
        {"id": "coordinator_main", "name": "Coordinator", "role": "coordinator", "status": "idle", "tasks_completed": 0},
        {"id": "arxiv_crawler", "name": "ArXiv Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"id": "hf_crawler", "name": "HuggingFace Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"id": "reader_main", "name": "Reader", "role": "reader", "status": "idle", "tasks_completed": 0},
        {"id": "analyst_main", "name": "Analyst", "role": "analyst", "status": "idle", "tasks_completed": 0},
        {"id": "critic_main", "name": "Critic", "role": "critic", "status": "idle", "tasks_completed": 0},
        {"id": "evaluator_main", "name": "Evaluator", "role": "evaluator", "status": "idle", "tasks_completed": 0},
        {"id": "reporter_main", "name": "Reporter", "role": "reporter", "status": "idle", "tasks_completed": 0},
    ]


def get_obs():
    """获取可观测性服务"""
    try:
        from src.services.observability import get_observability_service
        return get_observability_service()
    except Exception:
        return None
