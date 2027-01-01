"""RAG增强服务 - 语义检索与混合搜索

这个模块实现了增强的RAG机制：
1. 向量嵌入服务（支持多种嵌入模型）
2. 混合检索（关键词 + 语义）
3. 智能重排序
4. 上下文压缩与优化
"""

import json
import hashlib
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Literal
from dataclasses import dataclass, field
import numpy as np
from pydantic import BaseModel, Field

from src.config import get_settings


# =============================================================================
# 数据模型
# =============================================================================

@dataclass
class EmbeddingResult:
    """嵌入结果"""
    text: str
    embedding: np.ndarray
    model: str
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class RetrievalResult:
    """检索结果"""
    item_id: str
    content: dict
    score: float
    source: Literal["keyword", "semantic", "hybrid"]
    metadata: dict = field(default_factory=dict)


class RetrievalConfig(BaseModel):
    """检索配置"""
    top_k: int = 5
    keyword_weight: float = 0.3
    semantic_weight: float = 0.7
    min_score_threshold: float = 0.3
    rerank_enabled: bool = True
    context_window: int = 4096  # 最大上下文长度


# =============================================================================
# 嵌入服务
# =============================================================================

class EmbeddingService:
    """向量嵌入服务

    支持多种嵌入模型：
    - sentence-transformers (本地)
    - OpenAI embeddings (API)
    - 自定义模型
    """

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-zh-v1.5",
        use_gpu: bool = False,
        cache_dir: Optional[Path] = None
    ):
        self.model_name = model_name
        self.use_gpu = use_gpu
        self.cache_dir = cache_dir or get_settings().data_dir / "embeddings_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self._load_lock = threading.Lock()
        self._model = None
        self._dimension: Optional[int] = None
        self._cache: dict[str, np.ndarray] = {}

        # 延迟加载模型
        self._load_cache()

    def _load_model(self):
        """Initialize once even if multiple KB searches start at the same time."""
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is None:
                model = self._make_model()
                self._dimension = 384 if model == "fallback" else model.get_sentence_embedding_dimension()
                self._model = model

    def _make_model(self):
        directory = Path(__file__).resolve().parents[2] / "models" / "bge-small-zh-v1.5"
        snapshots = directory / "models--BAAI--bge-small-zh-v1.5" / "snapshots"
        if snapshots.is_dir():
            directory = next((d for d in sorted(snapshots.iterdir()) if d.is_dir()), directory)
        if (not self.use_gpu and self.model_name == "BAAI/bge-small-zh-v1.5"
                and (directory / "encoder.onnx").is_file()):
            try:
                from src.services.bge import BgeEncoder
                return BgeEncoder(directory)
            except Exception:
                logging.getLogger(__name__).warning(
                    "BGE CPU graph unavailable, using the local Transformer", exc_info=True,
                )

        try:
            from sentence_transformers import SentenceTransformer
            return SentenceTransformer(
                str(directory) if (directory / "config.json").exists() else self.model_name,
                device="cuda" if self.use_gpu else "cpu",
                local_files_only=True,
                trust_remote_code=False,
            )
        except ImportError:
            return "fallback"

    def _load_cache(self):
        """加载嵌入缓存（二进制格式：cache_index.json + cache_embeddings.npy）

        向下兼容：如果旧 JSON 缓存存在，自动迁移到新格式。
        """
        index_file = self.cache_dir / "cache_index.json"
        data_file = self.cache_dir / "cache_embeddings.npy"
        legacy_file = self.cache_dir / "embedding_cache.json"

        # 优先加载新格式
        if index_file.exists() and data_file.exists():
            try:
                index_map: dict[str, int] = json.loads(
                    index_file.read_text(encoding="utf-8")
                )
                embeddings = np.load(str(data_file))
                self._cache = {
                    k: embeddings[row] for k, row in index_map.items()
                    if row < len(embeddings)
                }
                return
            except Exception:
                self._cache = {}

        # 迁移旧 JSON 缓存
        if legacy_file.exists():
            try:
                data = json.loads(legacy_file.read_text(encoding="utf-8"))
                self._cache = {k: np.array(v) for k, v in data.items()}
                # 立即保存为新格式并删除旧文件
                self._save_cache()
                legacy_file.unlink(missing_ok=True)
                return
            except Exception:
                self._cache = {}

    def _save_cache(self):
        """保存嵌入缓存（二进制格式：cache_index.json + cache_embeddings.npy）"""
        if not self._cache:
            return

        index_file = self.cache_dir / "cache_index.json"
        data_file = self.cache_dir / "cache_embeddings.npy"

        keys = list(self._cache.keys())
        index_map = {k: i for i, k in enumerate(keys)}
        embeddings = np.stack([self._cache[k] for k in keys])

        np.save(str(data_file), embeddings)
        index_file.write_text(
            json.dumps(index_map, ensure_ascii=False),
            encoding="utf-8"
        )

    def _text_hash(self, text: str) -> str:
        """计算文本哈希用于缓存"""
        return hashlib.md5(text.encode()).hexdigest()

    @property
    def dimension(self) -> int:
        """获取嵌入维度"""
        self._load_model()
        return self._dimension or 384

    def embed_text(self, text: str, use_cache: bool = True) -> np.ndarray:
        """生成文本嵌入

        Args:
            text: 输入文本
            use_cache: 是否使用缓存

        Returns:
            归一化的嵌入向量
        """
        # 检查缓存
        text_hash = self._text_hash(text)
        if use_cache and text_hash in self._cache:
            return self._cache[text_hash]

        self._load_model()

        if self._model == "fallback":
            # Fallback: 简单的词袋嵌入
            embedding = self._fallback_embedding(text)
        else:
            embedding = self._model.encode(
                text,
                normalize_embeddings=True,
                show_progress_bar=False
            )

        # 缓存结果
        if use_cache:
            self._cache[text_hash] = embedding
            # 定期保存缓存
            if len(self._cache) % 100 == 0:
                self._save_cache()

        return embedding

    def _fallback_embedding(self, text: str) -> np.ndarray:
        """简单的词袋嵌入作为fallback"""
        # 简单的字符级嵌入
        embedding = np.zeros(self._dimension)
        for i, char in enumerate(text[:self._dimension]):
            embedding[i % self._dimension] += ord(char) / 65536
        # 归一化
        norm = np.linalg.norm(embedding)
        if norm > 0:
            embedding = embedding / norm
        return embedding

    def embed_batch(self, texts: list[str], use_cache: bool = True) -> list[np.ndarray]:
        """批量生成嵌入"""
        results = []
        uncached_texts = []
        uncached_indices = []

        # 分离缓存命中和未命中
        for i, text in enumerate(texts):
            text_hash = self._text_hash(text)
            if use_cache and text_hash in self._cache:
                results.append(self._cache[text_hash])
            else:
                results.append(None)
                uncached_texts.append(text)
                uncached_indices.append(i)

        # 批量计算未缓存的
        if uncached_texts:
            self._load_model()
            if self._model == "fallback":
                embeddings = [self._fallback_embedding(t) for t in uncached_texts]
            else:
                embeddings = self._model.encode(
                    uncached_texts,
                    normalize_embeddings=True,
                    show_progress_bar=False
                )

            for idx, embedding in zip(uncached_indices, embeddings):
                results[idx] = embedding
                if use_cache:
                    text_hash = self._text_hash(texts[idx])
                    self._cache[text_hash] = embedding

        return results

    def embed_paper(self, paper: dict) -> np.ndarray:
        """生成论文嵌入

        使用标题 + 摘要 + 方法作为输入
        """
        text_parts = [
            paper.get("title", ""),
            paper.get("abstract", ""),
            " ".join(paper.get("methods", [])),
            " ".join(paper.get("keywords", [])),
        ]
        text = " ".join(filter(None, text_parts))
        return self.embed_text(text)

    def similarity(self, embedding1: np.ndarray, embedding2: np.ndarray) -> float:
        """计算两个嵌入的相似度（余弦相似度）"""
        return float(np.dot(embedding1, embedding2))


# =============================================================================
# 远程 Embedding 提供商
# =============================================================================

class OpenAIEmbeddingService(EmbeddingService):
    """OpenAI 兼容的远程 Embedding API

    支持 OpenAI、Azure OpenAI 及所有兼容 /v1/embeddings 接口的提供商。
    """

    def __init__(
        self,
        model_name: str = "text-embedding-3-small",
        base_url: str = "https://api.openai.com",
        api_key: str = "",
        dimensions: Optional[int] = None,
        cache_dir: Optional[Path] = None,
    ):
        # 不调用 super().__init__ 的模型加载逻辑
        self.model_name = model_name
        self.use_gpu = False
        self.cache_dir = cache_dir or get_settings().data_dir / "embeddings_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._model = "remote_openai"
        self._dimension = dimensions
        self._cache: dict[str, np.ndarray] = {}
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._load_cache()

    def _load_model(self):
        pass  # 远程模型，无需加载

    @property
    def dimension(self) -> int:
        return self._dimension or 1536

    def embed_text(self, text: str, use_cache: bool = True) -> np.ndarray:
        text_hash = self._text_hash(text)
        if use_cache and text_hash in self._cache:
            return self._cache[text_hash]

        embeddings = self._call_api([text])
        embedding = np.array(embeddings[0], dtype=np.float32)
        # 归一化
        norm = np.linalg.norm(embedding)
        if norm > 0:
            embedding = embedding / norm

        if use_cache:
            self._cache[text_hash] = embedding
            if len(self._cache) % 100 == 0:
                self._save_cache()
        return embedding

    def embed_batch(self, texts: list[str], use_cache: bool = True) -> list[np.ndarray]:
        results: list[Optional[np.ndarray]] = []
        uncached_texts = []
        uncached_indices = []

        for i, text in enumerate(texts):
            text_hash = self._text_hash(text)
            if use_cache and text_hash in self._cache:
                results.append(self._cache[text_hash])
            else:
                results.append(None)
                uncached_texts.append(text)
                uncached_indices.append(i)

        if uncached_texts:
            # 分批（API 一般限制 2048 个输入）
            batch_size = 100
            all_embeddings = []
            for i in range(0, len(uncached_texts), batch_size):
                batch = uncached_texts[i:i + batch_size]
                all_embeddings.extend(self._call_api(batch))

            for idx, emb_data in zip(uncached_indices, all_embeddings):
                embedding = np.array(emb_data, dtype=np.float32)
                norm = np.linalg.norm(embedding)
                if norm > 0:
                    embedding = embedding / norm
                results[idx] = embedding
                if use_cache:
                    text_hash = self._text_hash(texts[idx])
                    self._cache[text_hash] = embedding

        return results  # type: ignore

    def _call_api(self, texts: list[str]) -> list[list[float]]:
        """调用 OpenAI-compatible /v1/embeddings API"""
        import httpx
        import logging
        logger = logging.getLogger(__name__)

        api_root = self._base_url.removesuffix("/v1")
        url = f"{api_root}/v1/embeddings"
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        body: dict = {"model": self.model_name, "input": texts}
        if self._dimension:
            body["dimensions"] = self._dimension

        try:
            resp = httpx.post(url, headers=headers, json=body, timeout=60.0)
            resp.raise_for_status()
            data = resp.json()
            # 按 index 排序
            sorted_data = sorted(data["data"], key=lambda x: x["index"])
            return [item["embedding"] for item in sorted_data]
        except Exception as e:
            logger.error(f"[OpenAI Embedding] API error: {e}")
            raise


class OllamaEmbeddingService(EmbeddingService):
    """Ollama 本地 Embedding API"""

    def __init__(
        self,
        model_name: str = "nomic-embed-text",
        base_url: str = "http://localhost:11434",
        dimensions: Optional[int] = None,
        cache_dir: Optional[Path] = None,
    ):
        self.model_name = model_name
        self.use_gpu = False
        self.cache_dir = cache_dir or get_settings().data_dir / "embeddings_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._model = "remote_ollama"
        self._dimension = dimensions
        self._cache: dict[str, np.ndarray] = {}
        self._base_url = base_url.rstrip("/")
        self._load_cache()

    def _load_model(self):
        pass

    @property
    def dimension(self) -> int:
        return self._dimension or 768

    def embed_text(self, text: str, use_cache: bool = True) -> np.ndarray:
        text_hash = self._text_hash(text)
        if use_cache and text_hash in self._cache:
            return self._cache[text_hash]

        embedding = np.array(self._call_api(text), dtype=np.float32)
        norm = np.linalg.norm(embedding)
        if norm > 0:
            embedding = embedding / norm

        if use_cache:
            self._cache[text_hash] = embedding
            if len(self._cache) % 100 == 0:
                self._save_cache()
        return embedding

    def embed_batch(self, texts: list[str], use_cache: bool = True) -> list[np.ndarray]:
        # Ollama doesn't support batch, call one by one
        return [self.embed_text(t, use_cache) for t in texts]

    def _call_api(self, text: str) -> list[float]:
        """调用 Ollama /api/embed API"""
        import httpx
        import logging
        logger = logging.getLogger(__name__)

        url = f"{self._base_url}/api/embed"
        body = {"model": self.model_name, "input": text}

        try:
            resp = httpx.post(url, json=body, timeout=60.0)
            resp.raise_for_status()
            data = resp.json()
            # Ollama 返回 {embeddings: [[...]]}
            return data["embeddings"][0]
        except Exception as e:
            logger.error(f"[Ollama Embedding] API error: {e}")
            raise


# =============================================================================
# Embedding 工厂
# =============================================================================

def create_embedding_service(
    provider: str = "local",
    model_id: str = "",
    base_url: str = "",
    api_key: str = "",
    dimensions: Optional[int] = None,
) -> EmbeddingService:
    """根据 provider 创建对应的 EmbeddingService 实例

    Args:
        provider: "local", "openai", "ollama"
        model_id: 模型名/ID
        base_url: API 地址
        api_key: API Key
        dimensions: 向量维度
    """
    provider = (provider or "local").lower().strip()

    if provider == "openai" and base_url and model_id:
        return OpenAIEmbeddingService(
            model_name=model_id,
            base_url=base_url,
            api_key=api_key,
            dimensions=dimensions,
        )
    elif provider == "ollama" and base_url and model_id:
        return OllamaEmbeddingService(
            model_name=model_id,
            base_url=base_url,
            dimensions=dimensions,
        )
    else:
        # Default: local sentence-transformers
        return EmbeddingService(
            model_name=model_id or "BAAI/bge-small-zh-v1.5",
        )


# =============================================================================
# 向量索引
# =============================================================================

class VectorIndex:
    """向量索引，支持高效的相似度搜索

    支持三种索引类型：
    - "flat": 始终使用 IndexFlatIP（精确搜索，适合小规模数据）
    - "hnsw": 始终使用 IndexHNSWFlat（近似搜索，适合大规模数据）
    - "auto": 初始使用 Flat，当向量数 > 10000 时自动升级为 HNSW
    """

    # HNSW 参数
    HNSW_M = 32
    HNSW_EF_CONSTRUCTION = 200
    HNSW_EF_SEARCH = 64
    # auto 模式升级阈值
    AUTO_UPGRADE_THRESHOLD = 10000

    def __init__(
        self,
        dimension: int,
        use_faiss: bool = True,
        index_type: str = "auto",
    ):
        self.dimension = dimension
        self.use_faiss = use_faiss
        self.index_type = index_type.lower()  # "flat", "hnsw", "auto"

        self._index = None
        self._id_map: list[str] = []  # index -> item_id
        self._item_data: dict[str, dict] = {}  # item_id -> data
        self._current_index_type: str = "flat"  # 实际使用的索引类型

        self._matrix_lock = threading.Lock()
        self._matrix: Optional[np.ndarray] = None
        self._init_index()

    def _init_index(self):
        """初始化索引"""
        if self.use_faiss:
            try:
                import faiss

                if self.index_type == "hnsw":
                    self._index = self._create_hnsw_index()
                    self._current_index_type = "hnsw"
                else:
                    # "flat" 或 "auto"（auto 初始用 flat）
                    self._index = faiss.IndexFlatIP(self.dimension)
                    self._current_index_type = "flat"
            except ImportError:
                self.use_faiss = False

        if not self.use_faiss:
            # Fallback: 简单的numpy实现
            self._embeddings: list[np.ndarray] = []

    def _create_hnsw_index(self):
        """创建 HNSW 索引"""
        import faiss
        index = faiss.IndexHNSWFlat(self.dimension, self.HNSW_M, faiss.METRIC_INNER_PRODUCT)
        index.hnsw.efConstruction = self.HNSW_EF_CONSTRUCTION
        index.hnsw.efSearch = self.HNSW_EF_SEARCH
        return index

    def _maybe_upgrade_index(self):
        """auto 模式下检查是否需要从 Flat 升级为 HNSW

        当向量数超过阈值时，将所有向量重建到 HNSW 索引中。
        """
        if self.index_type != "auto":
            return
        if self._current_index_type != "flat":
            return
        if not self.use_faiss:
            return
        if len(self._id_map) <= self.AUTO_UPGRADE_THRESHOLD:
            return

        import faiss
        import logging
        logger = logging.getLogger(__name__)

        logger.info(
            f"[VectorIndex] auto 升级: flat → hnsw "
            f"(vectors={len(self._id_map)}, threshold={self.AUTO_UPGRADE_THRESHOLD})"
        )

        # 从旧索引提取所有向量
        n = self._index.ntotal
        all_vectors = faiss.rev_swig_ptr(
            self._index.get_xb(), n * self.dimension
        ).reshape(n, self.dimension).copy()

        # 创建 HNSW 索引并批量添加
        new_index = self._create_hnsw_index()
        new_index.add(all_vectors.astype('float32'))

        self._index = new_index
        self._current_index_type = "hnsw"
        logger.info(f"[VectorIndex] auto 升级完成: hnsw index ntotal={new_index.ntotal}")

    def add(self, item_id: str, embedding: np.ndarray, data: dict) -> None:
        """添加项到索引"""
        self.add_batch([(item_id, embedding, data)])

    def add_batch(self, items: list[tuple[str, np.ndarray, dict]]) -> None:
        """批量更新，一次失效 NumPy 快照或检查 FAISS 升级。"""
        with self._matrix_lock:
            self._matrix = None
            for item_id, embedding, data in items:
                if item_id in self._item_data:
                    if not self.use_faiss:
                        self._embeddings[self._id_map.index(item_id)] = embedding
                else:
                    self._id_map.append(item_id)
                    if self.use_faiss:
                        self._index.add(embedding.reshape(1, -1).astype('float32'))
                    else:
                        self._embeddings.append(embedding)
                self._item_data[item_id] = data
            self._maybe_upgrade_index()

    def search(
        self,
        query_embedding: np.ndarray,
        top_k: int = 5
    ) -> list[tuple[str, float]]:
        """搜索最相似的项

        对 Flat 和 HNSW 索引类型透明，接口一致。

        Returns:
            [(item_id, score), ...]
        """
        if len(self._id_map) == 0:
            return []

        if self.use_faiss:
            query = query_embedding.reshape(1, -1).astype('float32')
            scores, indices = self._index.search(query, min(top_k, len(self._id_map)))
            results = [
                (self._id_map[idx], float(score))
                for idx, score in zip(indices[0], scores[0])
                if idx >= 0
            ]
        else:
            # 共享只读快照，避免每次查询复制整个文档库。显式归约避免在
            # Windows 并发检索时为每个工作线程申请 OpenBLAS 工作区。
            with self._matrix_lock:
                if self._matrix is None:
                    self._matrix = np.stack(self._embeddings)
                    self._matrix.setflags(write=False)
                    self._embeddings = list(self._matrix)
                matrix = self._matrix
            scores = np.einsum("ij,j->i", matrix, query_embedding, optimize=False)
            top_indices = np.argsort(scores)[::-1][:top_k]
            results = [
                (self._id_map[idx], float(scores[idx]))
                for idx in top_indices
            ]

        return results

    @property
    def current_index_type(self) -> str:
        """当前实际使用的索引类型（flat 或 hnsw）"""
        return self._current_index_type

    def get_item(self, item_id: str) -> Optional[dict]:
        """获取项数据"""
        return self._item_data.get(item_id)

    def __len__(self) -> int:
        return len(self._id_map)


# =============================================================================
# 混合检索器
# =============================================================================

class HybridRetriever:
    """混合检索器：关键词 + 语义

    结合BM25关键词检索和语义向量检索，
    实现更准确的相关文档检索。
    """

    def __init__(
        self,
        embedding_service: EmbeddingService,
        config: Optional[RetrievalConfig] = None
    ):
        self.embedding = embedding_service
        self.config = config or RetrievalConfig()

        # 向量索引
        self.paper_index = VectorIndex(embedding_service.dimension)
        self.memory_index = VectorIndex(embedding_service.dimension)

        # BM25索引（延迟初始化）
        self._bm25_corpus: list[str] = []
        self._bm25_index = None
        self._corpus_ids: list[str] = []

    def index_paper(self, paper: dict) -> None:
        """索引论文"""
        paper_id = paper.get("id", "")
        if not paper_id:
            return

        # 向量索引
        embedding = self.embedding.embed_paper(paper)
        self.paper_index.add(paper_id, embedding, paper)

        # BM25索引
        text = f"{paper.get('title', '')} {paper.get('abstract', '')}"
        self._bm25_corpus.append(text)
        self._corpus_ids.append(paper_id)
        self._bm25_index = None  # 标记需要重建

    def index_papers(self, papers: list[dict]) -> None:
        """批量索引论文"""
        for paper in papers:
            self.index_paper(paper)

    def index_memory(self, memory_id: str, content: dict) -> None:
        """索引记忆项"""
        text = json.dumps(content, ensure_ascii=False)
        embedding = self.embedding.embed_text(text)
        self.memory_index.add(memory_id, embedding, content)

    def _build_bm25_index(self):
        """构建BM25索引"""
        if self._bm25_index is not None:
            return

        try:
            from rank_bm25 import BM25Okapi
            tokenized_corpus = [doc.lower().split() for doc in self._bm25_corpus]
            self._bm25_index = BM25Okapi(tokenized_corpus)
        except ImportError:
            # Fallback: 简单的TF匹配
            self._bm25_index = "fallback"

    def _keyword_search(self, query: str, top_k: int) -> list[tuple[str, float]]:
        """BM25关键词搜索"""
        if not self._bm25_corpus:
            return []

        self._build_bm25_index()

        if self._bm25_index == "fallback":
            # 简单的关键词匹配
            query_words = set(query.lower().split())
            scores = []
            for i, doc in enumerate(self._bm25_corpus):
                doc_words = set(doc.lower().split())
                overlap = len(query_words & doc_words)
                score = overlap / max(len(query_words), 1)
                scores.append((self._corpus_ids[i], score))
            scores.sort(key=lambda x: x[1], reverse=True)
            return scores[:top_k]
        else:
            tokenized_query = query.lower().split()
            scores = self._bm25_index.get_scores(tokenized_query)

            # 归一化
            max_score = max(scores) if max(scores) > 0 else 1
            results = [
                (self._corpus_ids[i], score / max_score)
                for i, score in enumerate(scores)
            ]
            results.sort(key=lambda x: x[1], reverse=True)
            return results[:top_k]

    def _semantic_search(
        self,
        query: str,
        index_type: Literal["paper", "memory"],
        top_k: int
    ) -> list[tuple[str, float]]:
        """语义向量搜索"""
        query_embedding = self.embedding.embed_text(query)

        index = self.paper_index if index_type == "paper" else self.memory_index
        return index.search(query_embedding, top_k)

    def retrieve(
        self,
        query: str,
        index_type: Literal["paper", "memory"] = "paper",
        config: Optional[RetrievalConfig] = None
    ) -> list[RetrievalResult]:
        """混合检索

        Args:
            query: 查询文本
            index_type: 索引类型
            config: 检索配置

        Returns:
            排序后的检索结果
        """
        cfg = config or self.config

        # 1. 关键词搜索
        keyword_results = {}
        if cfg.keyword_weight > 0 and index_type == "paper":
            for item_id, score in self._keyword_search(query, cfg.top_k * 2):
                keyword_results[item_id] = score

        # 2. 语义搜索
        semantic_results = {}
        if cfg.semantic_weight > 0:
            for item_id, score in self._semantic_search(query, index_type, cfg.top_k * 2):
                semantic_results[item_id] = score

        # 3. 融合分数
        all_ids = set(keyword_results.keys()) | set(semantic_results.keys())
        fused_results = []

        for item_id in all_ids:
            kw_score = keyword_results.get(item_id, 0)
            sem_score = semantic_results.get(item_id, 0)
            final_score = cfg.keyword_weight * kw_score + cfg.semantic_weight * sem_score

            if final_score >= cfg.min_score_threshold:
                index = self.paper_index if index_type == "paper" else self.memory_index
                content = index.get_item(item_id) or {}

                source = "hybrid"
                if kw_score > 0 and sem_score == 0:
                    source = "keyword"
                elif sem_score > 0 and kw_score == 0:
                    source = "semantic"

                fused_results.append(RetrievalResult(
                    item_id=item_id,
                    content=content,
                    score=final_score,
                    source=source,
                    metadata={
                        "keyword_score": kw_score,
                        "semantic_score": sem_score
                    }
                ))

        # 4. 排序
        fused_results.sort(key=lambda x: x.score, reverse=True)

        # 5. 重排序（可选）
        if cfg.rerank_enabled and len(fused_results) > cfg.top_k:
            fused_results = self._rerank(query, fused_results, cfg.top_k)

        return fused_results[:cfg.top_k]

    def _rerank(
        self,
        query: str,
        results: list[RetrievalResult],
        top_k: int
    ) -> list[RetrievalResult]:
        """重排序（可以使用更精细的模型）

        这里使用简单的多样性重排序
        """
        if len(results) <= top_k:
            return results

        # 使用MMR（Maximal Marginal Relevance）增加多样性
        selected = []
        candidates = results.copy()

        query_embedding = self.embedding.embed_text(query)

        while len(selected) < top_k and candidates:
            best_idx = 0
            best_mmr = -float('inf')

            for i, candidate in enumerate(candidates):
                # 相关性分数
                relevance = candidate.score

                # 多样性分数（与已选择的文档的平均相似度）
                if selected:
                    content_text = json.dumps(candidate.content, ensure_ascii=False)
                    candidate_embedding = self.embedding.embed_text(content_text)
                    avg_similarity = np.mean([
                        self.embedding.similarity(
                            candidate_embedding,
                            self.embedding.embed_text(json.dumps(s.content, ensure_ascii=False))
                        )
                        for s in selected
                    ])
                else:
                    avg_similarity = 0

                # MMR分数
                lambda_param = 0.7  # 相关性权重
                mmr = lambda_param * relevance - (1 - lambda_param) * avg_similarity

                if mmr > best_mmr:
                    best_mmr = mmr
                    best_idx = i

            selected.append(candidates.pop(best_idx))

        return selected

    def get_context(
        self,
        query: str,
        max_tokens: int = 2000,
        index_type: Literal["paper", "memory"] = "paper"
    ) -> str:
        """获取用于LLM的上下文

        Args:
            query: 查询
            max_tokens: 最大token数（粗略估计）
            index_type: 索引类型

        Returns:
            格式化的上下文字符串
        """
        results = self.retrieve(query, index_type)

        if not results:
            return ""

        context_parts = []
        current_tokens = 0

        for i, result in enumerate(results):
            # 格式化单个结果
            if index_type == "paper":
                content = result.content
                text = f"""[论文 {i+1}] {content.get('title', 'Unknown')}
相关度: {result.score:.2f}
摘要: {content.get('abstract', '')[:500]}...
"""
            else:
                text = f"""[记忆 {i+1}] (相关度: {result.score:.2f})
{json.dumps(result.content, ensure_ascii=False, indent=2)[:500]}
"""

            # 粗略估计token数（中英混合约2字符/token）
            estimated_tokens = len(text) // 2

            if current_tokens + estimated_tokens > max_tokens:
                break

            context_parts.append(text)
            current_tokens += estimated_tokens

        return "\n---\n".join(context_parts)


# =============================================================================
# 全局实例
# =============================================================================

_embedding_lock = threading.Lock()
_embedding_service: Optional[EmbeddingService] = None
_hybrid_retriever: Optional[HybridRetriever] = None


def get_embedding_service() -> EmbeddingService:
    """获取嵌入服务单例"""
    global _embedding_service
    with _embedding_lock:
        if _embedding_service is None:
            _embedding_service = EmbeddingService()
    return _embedding_service


def get_retriever() -> HybridRetriever:
    """获取检索器单例"""
    global _hybrid_retriever
    if _hybrid_retriever is None:
        _hybrid_retriever = HybridRetriever(get_embedding_service())
    return _hybrid_retriever
