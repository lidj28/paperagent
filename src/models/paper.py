"""Paper data models"""
from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class PaperSource(str, Enum):
    """Paper source"""
    ARXIV = "arxiv"
    SEMANTIC_SCHOLAR = "semantic_scholar"
    PAPERS_WITH_CODE = "papers_with_code"
    HUGGINGFACE = "huggingface"
    DBLP = "dblp"
    GOOGLE_SCHOLAR = "google_scholar"
    OPENREVIEW = "openreview"
    ACL_ANTHOLOGY = "acl_anthology"
    CVF = "cvf"  # CVPR/ICCV/ECCV
    OTHER = "other"


class PaperStatus(str, Enum):
    """Paper processing status"""
    DISCOVERED = "discovered"      # 刚发现
    METADATA_FETCHED = "metadata"  # 元数据已获取
    PDF_DOWNLOADED = "pdf_ready"   # PDF已下载
    ANALYZED = "analyzed"          # 已分析
    REVIEWED = "reviewed"          # 已评审（质量检验通过）
    PUBLISHED = "published"        # 已发布到报告


class Paper(BaseModel):
    """Paper model"""
    id: str = Field(..., description="Unique identifier (e.g., arxiv:2401.12345)")
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str = ""

    # Source info
    source: PaperSource
    source_id: str = Field(..., description="ID in source system")
    url: str = ""
    pdf_url: Optional[str] = None

    # Metadata
    venue: str = ""  # 发表场所（会议/期刊名称）
    categories: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    published_date: Optional[datetime] = None
    citation_count: int = 0  # 引用量

    # Related links
    code_url: Optional[str] = None
    project_url: Optional[str] = None

    # Processing status
    status: PaperStatus = PaperStatus.DISCOVERED

    # Timestamps
    discovered_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    # Quality flags
    is_duplicate: bool = False
    relevance_score: float = 0.0  # 0-1, 与用户关注领域的相关度

    class Config:
        use_enum_values = True


class PaperBrief(BaseModel):
    """Brief paper info for listings"""
    id: str
    title: str
    authors: list[str]
    source: str
    published_date: Optional[datetime]
    relevance_score: float = 0.0
