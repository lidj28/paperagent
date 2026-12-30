"""Subscription Models - 论文订阅配置"""
import uuid
from typing import Optional

from pydantic import BaseModel, Field


def generate_subscription_id() -> str:
    return f"sub_{uuid.uuid4().hex[:12]}"


class CrawlResult(BaseModel):
    """爬取结果"""
    subscription_id: Optional[str] = None
    papers_fetched: int = 0
    papers_stored: int = 0
    papers_duplicated: int = 0
    papers_filtered: int = 0
    paper_ids: list[str] = Field(default_factory=list)
    sources_used: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    duration_seconds: float = 0.0
