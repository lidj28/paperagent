"""Crawler agents package"""
from src.agents.crawlers.base_crawler import BaseCrawler
from src.agents.crawlers.arxiv import ArxivCrawler
from src.agents.crawlers.semantic_scholar import SemanticScholarCrawler
from src.agents.crawlers.papers_with_code import PapersWithCodeCrawler
from src.agents.crawlers.huggingface import HuggingFaceCrawler
from src.agents.crawlers.dblp import DBLPCrawler

__all__ = [
    "BaseCrawler",
    "ArxivCrawler",
    "SemanticScholarCrawler",
    "PapersWithCodeCrawler",
    "HuggingFaceCrawler",
    "DBLPCrawler",
]
