"""Web Helpers Package

Phase 2 重构：从 app.py 提取的辅助函数模块。
"""
from src.web.helpers.storage import (
    get_storage,
    get_real_stats,
    get_real_papers,
    get_paper_count,
    get_real_paper,
    get_real_reports,
    get_agents_status,
    get_obs,
)

__all__ = [
    "get_storage",
    "get_real_stats",
    "get_real_papers",
    "get_paper_count",
    "get_real_paper",
    "get_real_reports",
    "get_agents_status",
    "get_obs",
]
