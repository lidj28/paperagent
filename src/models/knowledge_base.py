"""知识库 Pydantic 模型"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


# ============================================================================
# 请求模型
# ============================================================================


class CreateKnowledgeBaseRequest(BaseModel):
    """创建知识库请求"""
    name: str = Field(..., min_length=1, max_length=200, description="知识库名称")
    description: str = Field(default="", max_length=2000, description="描述")
    embedding_model_id: str = Field(default="", description="Embedding 模型 ID")
    embedding_provider_id: str = Field(default="", description="Embedding Provider ID")
    dimensions: int = Field(default=384, ge=1, description="向量维度")
    chunk_size: int = Field(default=500, ge=50, le=10000, description="分块大小")
    chunk_overlap: int = Field(default=50, ge=0, le=500, description="分块重叠")
    top_k: int = Field(default=5, ge=1, le=50, description="检索 top-k")
    threshold: float = Field(default=0.5, ge=0.0, le=1.0, description="相似度阈值")
    rerank_strategy: str = Field(default="none", description="重排策略")


class UpdateKnowledgeBaseRequest(BaseModel):
    """更新知识库请求"""
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    embedding_model_id: Optional[str] = None
    embedding_provider_id: Optional[str] = None
    dimensions: Optional[int] = Field(default=None, ge=1)
    chunk_size: Optional[int] = Field(default=None, ge=50, le=10000)
    chunk_overlap: Optional[int] = Field(default=None, ge=0, le=500)
    top_k: Optional[int] = Field(default=None, ge=1, le=50)
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    rerank_strategy: Optional[str] = None


class AddDocumentRequest(BaseModel):
    """添加文档请求（文件上传通过 multipart/form-data）"""
    pass  # 文件通过 UploadFile 传入


class AddUrlRequest(BaseModel):
    """添加 URL 请求"""
    url: str = Field(..., description="网页 URL")
    title: Optional[str] = Field(default=None, description="自定义标题")


class AddNoteRequest(BaseModel):
    """添加笔记/文本请求"""
    title: str = Field(default="未命名笔记", description="笔记标题")
    content: str = Field(..., min_length=1, description="笔记内容")


class SearchRequest(BaseModel):
    """搜索请求"""
    query: str = Field(..., min_length=1, description="搜索查询")
    base_id: Optional[str] = Field(default=None, description="知识库 ID（单个）")
    base_ids: Optional[list[str]] = Field(default=None, description="知识库 ID 列表（多个）")
    top_k: Optional[int] = Field(default=None, ge=1, le=50, description="返回数量")
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="相似度阈值")


# ============================================================================
# 响应模型
# ============================================================================


class KnowledgeBaseResponse(BaseModel):
    """知识库响应"""
    id: str
    name: str
    description: str = ""
    embedding_model_id: str = ""
    embedding_provider_id: str = ""
    dimensions: int = 384
    chunk_size: int = 500
    chunk_overlap: int = 50
    top_k: int = 5
    threshold: float = 0.5
    rerank_strategy: str = "none"
    document_count: int = 0
    total_chunks: int = 0
    created_at: str
    updated_at: Optional[str] = None


class KnowledgeItemResponse(BaseModel):
    """知识库文档条目响应"""
    id: str
    base_id: str
    type: str = "file"
    content: str = ""
    filename: Optional[str] = None
    file_path: Optional[str] = None
    file_size: int = 0
    mime_type: Optional[str] = None
    status: str = "pending"
    progress: float = 0
    error: Optional[str] = None
    chunk_count: int = 0
    hash: Optional[str] = None
    metadata_json: str = "{}"
    created_at: str
    updated_at: Optional[str] = None


class SearchResult(BaseModel):
    """单条搜索结果"""
    chunk_id: str
    item_id: str
    source_name: str = ""
    content: str
    score: float
    page: Optional[int] = None
    metadata: dict = {}


class SearchResponse(BaseModel):
    """搜索响应"""
    query: str
    results: list[SearchResult] = []
    total: int = 0
