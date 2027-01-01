"""知识库 Pydantic 模型"""

from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator


# ============================================================================
# 请求模型
# ============================================================================


class CreateKnowledgeBaseRequest(BaseModel):
    """创建知识库请求"""
    name: str = Field(..., min_length=1, max_length=200, description="知识库名称")
    description: str = Field(default="", max_length=2000, description="描述")
    embedding_model_id: str = Field(default="", description="Embedding 模型 ID")
    embedding_provider_id: str = Field(default="", description="Embedding Provider ID")
    embedding_base_url: str = Field(default="", description="Embedding API 地址")
    embedding_api_key: str = Field(default="", description="Embedding API Key")
    dimensions: int = Field(default=384, ge=1, description="向量维度")
    chunk_size: int = Field(default=500, ge=50, le=10000, description="分块大小")
    chunk_overlap: int = Field(default=50, ge=0, le=500, description="分块重叠")
    chunk_method: str = Field(default="recursive", description="分块方法: recursive | sliding_window | semantic")
    top_k: int = Field(default=5, ge=1, le=50, description="检索 top-k")
    threshold: float = Field(default=0.5, ge=0.0, le=1.0, description="相似度阈值")
    semantic_weight: float = Field(default=0.7, ge=0.0, le=1.0, description="语义搜索权重")
    keyword_weight: float = Field(default=0.3, ge=0.0, le=1.0, description="关键词搜索权重")
    rerank_strategy: str = Field(default="none", description="重排策略")
    reranker_model_id: str = Field(default="", description="Reranker 模型 ID")
    reranker_provider_id: str = Field(default="", description="Reranker 提供商 ID")
    reranker_base_url: str = Field(default="", description="Reranker API 地址")
    reranker_api_key: str = Field(default="", description="Reranker API Key")
    query_rewrite_enabled: bool = Field(default=True, description="是否启用 LLM 查询改写")
    index_type: str = Field(default="auto", description="向量索引类型: flat | hnsw | auto")
    enable_graph_rag: bool = Field(default=False, description="是否启用 Graph RAG 知识图谱增强检索")
    vector_backend: Literal["faiss", "qdrant"] = "faiss"
    qdrant_url: str = Field(default="", description="Qdrant 服务器地址（空表示嵌入式模式）")
    qdrant_api_key: str = Field(default="", description="Qdrant API Key")


class UpdateKnowledgeBaseRequest(BaseModel):
    """更新知识库请求"""
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    embedding_model_id: Optional[str] = None
    embedding_provider_id: Optional[str] = None
    embedding_base_url: Optional[str] = None
    embedding_api_key: Optional[str] = None
    dimensions: Optional[int] = Field(default=None, ge=1)
    chunk_size: Optional[int] = Field(default=None, ge=50, le=10000)
    chunk_overlap: Optional[int] = Field(default=None, ge=0, le=500)
    chunk_method: Optional[str] = None
    top_k: Optional[int] = Field(default=None, ge=1, le=50)
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    semantic_weight: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    keyword_weight: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    rerank_strategy: Optional[str] = None
    reranker_model_id: Optional[str] = None
    reranker_provider_id: Optional[str] = None
    reranker_base_url: Optional[str] = None
    reranker_api_key: Optional[str] = None
    query_rewrite_enabled: Optional[bool] = None
    index_type: Optional[str] = None
    enable_graph_rag: Optional[bool] = None
    vector_backend: Optional[Literal["faiss", "qdrant"]] = None
    qdrant_url: Optional[str] = None
    qdrant_api_key: Optional[str] = None


class AddUrlRequest(BaseModel):
    """添加 URL 请求"""
    url: str = Field(..., description="网页 URL")
    title: Optional[str] = Field(default=None, description="自定义标题")


class AddNoteRequest(BaseModel):
    """添加笔记/文本请求"""
    title: str = Field(default="未命名笔记", description="笔记标题")
    content: str = Field(..., min_length=1, description="笔记内容")


class ImportDirectoryRequest(BaseModel):
    """导入目录请求"""
    path: str = Field(..., description="目录路径")
    recursive: bool = Field(default=True, description="是否递归子目录")


class SearchRequest(BaseModel):
    """搜索请求"""
    query: str = Field(..., min_length=1, description="搜索查询")
    base_ids: list[str] = Field(..., min_items=1, description="知识库 ID 列表")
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
    embedding_base_url: str = ""
    embedding_api_key_configured: bool = False
    dimensions: int = 384
    chunk_size: int = 500
    chunk_overlap: int = 50
    chunk_method: str = "recursive"
    top_k: int = 5
    threshold: float = 0.5
    semantic_weight: float = 0.7
    keyword_weight: float = 0.3
    rerank_strategy: str = "none"
    reranker_model_id: str = ""
    reranker_provider_id: str = ""
    reranker_base_url: str = ""
    reranker_api_key_configured: bool = False
    query_rewrite_enabled: bool = True
    index_type: str = "auto"
    enable_graph_rag: bool = False
    vector_backend: str = "faiss"  # 向量后端：faiss 或 qdrant
    qdrant_url: str = ""  # Qdrant 服务器地址（空表示嵌入式模式）
    qdrant_api_key_configured: bool = False
    document_count: int = 0
    total_chunks: int = 0
    created_at: str
    updated_at: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def key_status(cls, data):
        if isinstance(data, dict):
            data = data.copy()
            for key in ("embedding_api_key", "reranker_api_key", "qdrant_api_key"):
                if key in data:
                    data[key + "_configured"] = bool(data.pop(key))
        return data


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
    can_resume: bool = False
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
    graph_enhanced: bool = False


class SearchResponse(BaseModel):
    """搜索响应"""
    query: str
    results: list[SearchResult] = []
    total: int = 0
    retrieval: dict[str, Literal["qdrant", "faiss", "numpy", "keyword"]] = Field(default_factory=dict)
