"""Web Routes Package

Phase 2 重构：从 app.py 提取的路由模块。
"""
from src.web.routes import health, crawl, papers, reports, agents, settings, scheduler, observability, lectures, skills, providers, llm, rendering

__all__ = ["health", "crawl", "papers", "reports", "agents", "settings", "scheduler", "observability", "lectures", "skills", "providers", "llm", "rendering"]