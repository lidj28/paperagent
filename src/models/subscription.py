"""Subscription Models - 论文订阅配置"""
import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


def generate_subscription_id() -> str:
    return f"sub_{uuid.uuid4().hex[:12]}"


class Subscription(BaseModel):
    """论文订阅配置"""
    id: str
    name: str
    description: str = ""
    keywords: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    arxiv_categories: list[str] = Field(default_factory=list)
    crawl_frequency: str = "daily"  # daily / twice_daily / weekly
    max_results_per_source: int = 20
    enabled: bool = True
    last_crawl_at: Optional[str] = None
    total_papers_found: int = 0
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: Optional[str] = None


class SubscriptionCreate(BaseModel):
    """创建订阅请求"""
    name: str
    description: str = ""
    keywords: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    arxiv_categories: list[str] = Field(default_factory=list)
    crawl_frequency: str = "daily"
    max_results_per_source: int = 20
    enabled: bool = True


class SubscriptionUpdate(BaseModel):
    """更新订阅请求"""
    name: Optional[str] = None
    description: Optional[str] = None
    keywords: Optional[list[str]] = None
    sources: Optional[list[str]] = None
    arxiv_categories: Optional[list[str]] = None
    crawl_frequency: Optional[str] = None
    max_results_per_source: Optional[int] = None
    enabled: Optional[bool] = None


class CrawlResult(BaseModel):
    """爬取结果"""
    subscription_id: Optional[str] = None
    papers_fetched: int = 0
    papers_stored: int = 0
    papers_duplicated: int = 0
    paper_ids: list[str] = Field(default_factory=list)
    sources_used: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    duration_seconds: float = 0.0
