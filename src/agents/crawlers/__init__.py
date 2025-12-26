"""Crawler agents package"""
import warnings

from src.agents.crawlers.base_crawler import BaseCrawler
from src.agents.crawlers.base_adapter import RobustAdapter

# v2.0 适配器
from src.agents.crawlers.arxiv import ArxivAdapter
from src.agents.crawlers.semantic_scholar import SemanticScholarAdapter
from src.agents.crawlers.papers_with_code import PapersWithCodeAdapter
from src.agents.crawlers.huggingface import HuggingFaceAdapter
from src.agents.crawlers.dblp import DBLPAdapter
from src.agents.crawlers.openreview import OpenReviewAdapter
from src.agents.crawlers.acl_anthology import ACLAnthologyAdapter
from src.agents.crawlers.cvf import CVFAdapter


# ==================== 废弃的爬虫类 ====================
# 这些类已废弃，请使用 v2.0 的适配器和统一 Crawler

def __getattr__(name: str):
    """延迟导入废弃的爬虫类并发出警告"""
    deprecated_crawlers = {
        "ArxivCrawler": ("arxiv", "ArxivAdapter"),
        "SemanticScholarCrawler": ("semantic_scholar", "SemanticScholarAdapter"),
        "PapersWithCodeCrawler": ("papers_with_code", "PapersWithCodeAdapter"),
        "HuggingFaceCrawler": ("huggingface", "HuggingFaceAdapter"),
        "DBLPCrawler": ("dblp", "DBLPAdapter"),
    }

    if name in deprecated_crawlers:
        module, adapter = deprecated_crawlers[name]
        warnings.warn(
            f"{name} 已废弃，请使用 {adapter} 配合统一 Crawler。"
            "示例: from src.agents.crawler import Crawler, create_default_crawler",
            DeprecationWarning,
            stacklevel=2,
        )
        if name == "ArxivCrawler":
            from src.agents.crawlers.arxiv import ArxivCrawler
            return ArxivCrawler
        elif name == "SemanticScholarCrawler":
            from src.agents.crawlers.semantic_scholar import SemanticScholarCrawler
            return SemanticScholarCrawler
        elif name == "PapersWithCodeCrawler":
            from src.agents.crawlers.papers_with_code import PapersWithCodeCrawler
            return PapersWithCodeCrawler
        elif name == "HuggingFaceCrawler":
            from src.agents.crawlers.huggingface import HuggingFaceCrawler
            return HuggingFaceCrawler
        elif name == "DBLPCrawler":
            from src.agents.crawlers.dblp import DBLPCrawler
            return DBLPCrawler

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    # Base (legacy)
    "BaseCrawler",
    # v2.0 基类 (推荐)
    "RobustAdapter",
    # v2.0 适配器 (推荐)
    "ArxivAdapter",
    "SemanticScholarAdapter",
    "PapersWithCodeAdapter",
    "HuggingFaceAdapter",
    "DBLPAdapter",
    "OpenReviewAdapter",
    "ACLAnthologyAdapter",
    "CVFAdapter",
    # 废弃的爬虫类 (仍可用但会发出警告)
    "ArxivCrawler",
    "SemanticScholarCrawler",
    "PapersWithCodeCrawler",
    "HuggingFaceCrawler",
    "DBLPCrawler",
]
