"""Crawler adapters package (v2.0)"""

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


__all__ = [
    # v2.0 基类
    "RobustAdapter",
    # v2.0 适配器
    "ArxivAdapter",
    "SemanticScholarAdapter",
    "PapersWithCodeAdapter",
    "HuggingFaceAdapter",
    "DBLPAdapter",
    "OpenReviewAdapter",
    "ACLAnthologyAdapter",
    "CVFAdapter",
]
