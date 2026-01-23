"""Pydantic Request Models for API Input Validation

Phase 1 重构：添加 API 输入验证，防止无效参数和资源耗尽攻击。
"""
from typing import Literal, Optional
from pydantic import BaseModel, Field


class CrawlRequest(BaseModel):
    """爬取请求模型"""
    source: Literal["all", "arxiv", "semantic_scholar", "huggingface", "papers_with_code", "dblp"] = Field(
        default="all",
        description="数据源，默认爬取所有源"
    )
    max_results: int = Field(
        default=20,
        ge=1,
        le=100,
        description="每个源的最大获取数量，限制 1-100"
    )


class SearchRequest(BaseModel):
    """搜索请求模型"""
    query: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="搜索关键词"
    )
    sources: Optional[str] = Field(
        default="all",
        description="逗号分隔的数据源列表，或 'all'"
    )
    max_results: int = Field(
        default=20,
        ge=1,
        le=100,
        description="每个源的最大获取数量"
    )


class AnalyzeRequest(BaseModel):
    """分析请求模型"""
    paper_id: str = Field(
        ...,
        min_length=1,
        max_length=100,
        pattern=r'^[a-zA-Z0-9:._-]+$',
        description="论文ID，格式如 arxiv:2401.12345"
    )
    depth: Literal["quick", "standard", "deep"] = Field(
        default="standard",
        description="分析深度"
    )
    use_pdf: bool = Field(
        default=False,
        description="是否使用 PDF 原生分析（包含图表，费用更高）"
    )


class ReportRequest(BaseModel):
    """报告生成请求模型"""
    report_type: Literal["daily", "weekly", "digest", "summary", "trend"] = Field(
        default="daily",
        description="报告类型"
    )
    paper_ids: Optional[list[str]] = Field(
        default=None,
        max_length=50,
        description="指定论文ID列表，最多50篇"
    )


class PaginationParams(BaseModel):
    """分页参数模型"""
    limit: int = Field(
        default=20,
        ge=1,
        le=100,
        description="每页数量"
    )
    offset: int = Field(
        default=0,
        ge=0,
        description="偏移量"
    )


class PaperFilterParams(BaseModel):
    """论文过滤参数"""
    filter: Literal["all", "analyzed", "unanalyzed", "favorite", "recommended"] = Field(
        default="all",
        description="过滤类型"
    )
    source: Optional[str] = Field(
        default=None,
        description="数据源过滤"
    )
    sort: Literal["date", "score", "title"] = Field(
        default="date",
        description="排序方式"
    )


class SettingsUpdateRequest(BaseModel):
    """设置更新请求"""
    api_key: Optional[str] = Field(
        default=None,
        max_length=200,
        description="API Key (前端应加密传输)"
    )
    default_sources: Optional[list[str]] = Field(
        default=None,
        max_length=10,
        description="默认数据源列表"
    )
    auto_analyze: Optional[bool] = Field(
        default=None,
        description="是否自动分析新论文"
    )
    analysis_depth: Optional[Literal["quick", "standard", "deep"]] = Field(
        default=None,
        description="默认分析深度"
    )
