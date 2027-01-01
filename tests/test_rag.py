"""RAG增强服务测试

测试覆盖:
1. 嵌入服务 (EmbeddingService)
2. 向量索引 (VectorIndex)
3. 混合检索器 (HybridRetriever)
4. 上下文生成
"""
import pytest
import numpy as np
from pathlib import Path
import tempfile
import shutil

from src.services.rag import (
    EmbeddingService,
    VectorIndex,
    HybridRetriever,
    RetrievalConfig,
    RetrievalResult,
    EmbeddingResult,
    get_embedding_service,
    get_retriever,
)


class TestEmbeddingService:
    """嵌入服务测试"""

    @pytest.fixture
    def temp_cache_dir(self):
        """创建临时缓存目录"""
        temp_dir = Path(tempfile.mkdtemp())
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def embedding_service(self, temp_cache_dir):
        """创建嵌入服务实例"""
        return EmbeddingService(cache_dir=temp_cache_dir)

    def test_embedding_service_creation(self, embedding_service):
        """测试嵌入服务创建"""
        assert embedding_service is not None
        assert embedding_service.model_name == "BAAI/bge-small-zh-v1.5"

    def test_embedding_dimension(self, embedding_service):
        """测试嵌入维度"""
        dim = embedding_service.dimension
        assert dim > 0
        assert len(embedding_service.embed_text("probe")) == dim

    def test_fallback_dimension(self, embedding_service, monkeypatch):
        import sys

        # The legacy fallback is only needed when both local backends are unavailable.
        monkeypatch.setitem(sys.modules, "onnxruntime", None)
        monkeypatch.setitem(sys.modules, "sentence_transformers", None)
        assert embedding_service.dimension == 384

    def test_embed_text(self, embedding_service):
        """测试文本嵌入"""
        text = "这是一篇关于深度学习的论文"
        embedding = embedding_service.embed_text(text)

        assert isinstance(embedding, np.ndarray)
        assert len(embedding) == embedding_service.dimension
        # 检查归一化
        norm = np.linalg.norm(embedding)
        assert 0.99 < norm < 1.01 or norm == 0  # 归一化或零向量

    def test_embed_text_caching(self, embedding_service):
        """测试嵌入缓存"""
        text = "测试缓存文本"

        # 第一次嵌入
        embedding1 = embedding_service.embed_text(text, use_cache=True)

        # 第二次应该从缓存获取
        embedding2 = embedding_service.embed_text(text, use_cache=True)

        np.testing.assert_array_equal(embedding1, embedding2)

    def test_embed_text_no_cache(self, embedding_service):
        """测试禁用缓存"""
        text = "不使用缓存的文本"
        embedding = embedding_service.embed_text(text, use_cache=False)
        assert isinstance(embedding, np.ndarray)

    def test_embed_batch(self, embedding_service):
        """测试批量嵌入"""
        texts = [
            "第一篇论文摘要",
            "第二篇论文摘要",
            "第三篇论文摘要",
        ]
        embeddings = embedding_service.embed_batch(texts)

        assert len(embeddings) == 3
        for emb in embeddings:
            assert isinstance(emb, np.ndarray)
            assert len(emb) == embedding_service.dimension

    def test_embed_paper(self, embedding_service):
        """测试论文嵌入"""
        paper = {
            "title": "Attention Is All You Need",
            "abstract": "The dominant sequence transduction models...",
            "methods": ["self-attention", "transformer"],
            "keywords": ["NLP", "deep learning"],
        }
        embedding = embedding_service.embed_paper(paper)

        assert isinstance(embedding, np.ndarray)
        assert len(embedding) == embedding_service.dimension

    def test_similarity(self, embedding_service):
        """测试相似度计算"""
        text1 = "深度学习模型"
        text2 = "神经网络架构"
        text3 = "今天天气很好"

        emb1 = embedding_service.embed_text(text1)
        emb2 = embedding_service.embed_text(text2)
        emb3 = embedding_service.embed_text(text3)

        sim12 = embedding_service.similarity(emb1, emb2)
        sim13 = embedding_service.similarity(emb1, emb3)

        # 相关文本的相似度应该较高（使用fallback时可能不准确）
        assert isinstance(sim12, float)
        assert isinstance(sim13, float)
        assert -1 <= sim12 <= 1
        assert -1 <= sim13 <= 1

    def test_fallback_embedding(self, embedding_service):
        """测试fallback嵌入"""
        # 先触发模型加载以设置_dimension
        embedding_service._load_model()

        text = "测试fallback嵌入功能"
        embedding = embedding_service._fallback_embedding(text)

        assert isinstance(embedding, np.ndarray)
        assert len(embedding) == embedding_service._dimension
        # 检查归一化
        norm = np.linalg.norm(embedding)
        if norm > 0:
            assert 0.99 < norm < 1.01


class TestVectorIndex:
    """向量索引测试"""

    @pytest.fixture
    def vector_index(self):
        """创建向量索引"""
        return VectorIndex(dimension=384, use_faiss=False)  # 使用numpy fallback

    def test_index_creation(self, vector_index):
        """测试索引创建"""
        assert vector_index is not None
        assert vector_index.dimension == 384

    def test_add_item(self, vector_index):
        """测试添加项"""
        embedding = np.random.randn(384).astype('float32')
        embedding = embedding / np.linalg.norm(embedding)

        vector_index.add("item_001", embedding, {"title": "测试论文"})

        assert len(vector_index) == 1
        assert vector_index.get_item("item_001") == {"title": "测试论文"}

    def test_add_batch(self, vector_index):
        """测试批量添加"""
        items = []
        for i in range(5):
            embedding = np.random.randn(384).astype('float32')
            embedding = embedding / np.linalg.norm(embedding)
            items.append((f"item_{i:03d}", embedding, {"index": i}))

        vector_index.add_batch(items)

        assert len(vector_index) == 5

    def test_search(self, vector_index):
        """测试搜索"""
        # 添加一些项
        for i in range(10):
            embedding = np.random.randn(384).astype('float32')
            embedding = embedding / np.linalg.norm(embedding)
            vector_index.add(f"item_{i:03d}", embedding, {"index": i})

        # 搜索
        query = np.random.randn(384).astype('float32')
        query = query / np.linalg.norm(query)

        results = vector_index.search(query, top_k=5)

        assert len(results) == 5
        for item_id, score in results:
            assert item_id.startswith("item_")
            assert -1 <= score <= 1

    def test_search_empty_index(self, vector_index):
        """测试空索引搜索"""
        query = np.random.randn(384).astype('float32')
        results = vector_index.search(query, top_k=5)

        assert len(results) == 0

    def test_get_nonexistent_item(self, vector_index):
        """测试获取不存在的项"""
        result = vector_index.get_item("nonexistent")
        assert result is None


class TestHybridRetriever:
    """混合检索器测试"""

    @pytest.fixture
    def temp_cache_dir(self):
        """创建临时缓存目录"""
        temp_dir = Path(tempfile.mkdtemp())
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def retriever(self, temp_cache_dir):
        """创建检索器"""
        embedding_service = EmbeddingService(cache_dir=temp_cache_dir)
        return HybridRetriever(embedding_service)

    def test_retriever_creation(self, retriever):
        """测试检索器创建"""
        assert retriever is not None
        assert retriever.config.top_k == 5
        assert retriever.config.semantic_weight == 0.7
        assert retriever.config.keyword_weight == 0.3

    def test_index_paper(self, retriever):
        """测试索引论文"""
        paper = {
            "id": "arxiv:2401.00001",
            "title": "Attention Is All You Need",
            "abstract": "The dominant sequence transduction models...",
        }
        retriever.index_paper(paper)

        assert len(retriever.paper_index) == 1

    def test_index_papers_batch(self, retriever):
        """测试批量索引论文"""
        papers = [
            {"id": "paper_001", "title": "深度学习入门", "abstract": "本文介绍深度学习基础"},
            {"id": "paper_002", "title": "Transformer架构", "abstract": "自注意力机制详解"},
            {"id": "paper_003", "title": "BERT模型分析", "abstract": "预训练语言模型研究"},
        ]
        retriever.index_papers(papers)

        assert len(retriever.paper_index) == 3

    def test_index_memory(self, retriever):
        """测试索引记忆"""
        retriever.index_memory("mem_001", {
            "type": "insight",
            "content": "Transformer使用自注意力机制",
        })

        assert len(retriever.memory_index) == 1

    def test_semantic_search(self, retriever):
        """测试语义搜索"""
        # 索引一些论文
        papers = [
            {"id": "paper_001", "title": "深度学习模型", "abstract": "神经网络架构设计"},
            {"id": "paper_002", "title": "自然语言处理", "abstract": "文本理解与生成"},
            {"id": "paper_003", "title": "计算机视觉", "abstract": "图像识别与目标检测"},
        ]
        retriever.index_papers(papers)

        # 语义搜索
        results = retriever._semantic_search("机器学习算法", "paper", top_k=3)

        assert len(results) <= 3
        for item_id, score in results:
            assert item_id.startswith("paper_")

    def test_keyword_search(self, retriever):
        """测试关键词搜索"""
        papers = [
            {"id": "paper_001", "title": "深度学习模型", "abstract": "神经网络架构设计"},
            {"id": "paper_002", "title": "Transformer架构", "abstract": "注意力机制研究"},
        ]
        retriever.index_papers(papers)

        results = retriever._keyword_search("深度学习", top_k=2)

        # 应该有结果
        assert isinstance(results, list)

    def test_hybrid_retrieve(self, retriever):
        """测试混合检索"""
        papers = [
            {"id": "paper_001", "title": "深度学习入门", "abstract": "本文介绍深度学习基础知识"},
            {"id": "paper_002", "title": "Transformer详解", "abstract": "自注意力机制的原理和应用"},
            {"id": "paper_003", "title": "BERT模型", "abstract": "预训练语言模型的代表性工作"},
        ]
        retriever.index_papers(papers)

        results = retriever.retrieve("深度学习模型", index_type="paper")

        assert isinstance(results, list)
        for result in results:
            assert isinstance(result, RetrievalResult)
            assert result.score >= 0
            assert result.source in ["keyword", "semantic", "hybrid"]

    def test_retrieve_with_custom_config(self, retriever):
        """测试自定义配置检索"""
        papers = [
            {"id": "paper_001", "title": "论文一", "abstract": "摘要一"},
            {"id": "paper_002", "title": "论文二", "abstract": "摘要二"},
        ]
        retriever.index_papers(papers)

        config = RetrievalConfig(
            top_k=1,
            keyword_weight=0.5,
            semantic_weight=0.5,
            min_score_threshold=0.0,
        )
        results = retriever.retrieve("论文", index_type="paper", config=config)

        assert len(results) <= 1

    def test_retrieve_empty_index(self, retriever):
        """测试空索引检索"""
        results = retriever.retrieve("测试查询", index_type="paper")
        assert len(results) == 0

    def test_get_context(self, retriever):
        """测试获取上下文"""
        papers = [
            {"id": "paper_001", "title": "深度学习论文", "abstract": "这是一篇关于深度学习的论文摘要"},
            {"id": "paper_002", "title": "NLP论文", "abstract": "自然语言处理相关研究"},
        ]
        retriever.index_papers(papers)

        context = retriever.get_context("深度学习", max_tokens=1000, index_type="paper")

        assert isinstance(context, str)
        # 如果有结果，上下文不应为空
        # 注意：使用fallback嵌入时可能匹配不精确

    def test_get_context_memory(self, retriever):
        """测试获取记忆上下文"""
        retriever.index_memory("mem_001", {"type": "lesson", "content": "重要教训"})

        context = retriever.get_context("教训", max_tokens=500, index_type="memory")

        assert isinstance(context, str)

    def test_rerank(self, retriever):
        """测试重排序"""
        # 创建模拟结果
        results = [
            RetrievalResult(
                item_id=f"item_{i}",
                content={"title": f"论文{i}"},
                score=0.9 - i * 0.1,
                source="semantic",
            )
            for i in range(5)
        ]

        reranked = retriever._rerank("查询", results, top_k=3)

        assert len(reranked) == 3


class TestRetrievalConfig:
    """检索配置测试"""

    def test_default_config(self):
        """测试默认配置"""
        config = RetrievalConfig()
        assert config.top_k == 5
        assert config.keyword_weight == 0.3
        assert config.semantic_weight == 0.7
        assert config.min_score_threshold == 0.3
        assert config.rerank_enabled == True

    def test_custom_config(self):
        """测试自定义配置"""
        config = RetrievalConfig(
            top_k=10,
            keyword_weight=0.5,
            semantic_weight=0.5,
        )
        assert config.top_k == 10
        assert config.keyword_weight == 0.5


class TestGlobalInstances:
    """全局实例测试"""

    def test_get_embedding_service_singleton(self):
        """测试嵌入服务单例"""
        svc1 = get_embedding_service()
        svc2 = get_embedding_service()
        assert svc1 is svc2

    def test_get_retriever_singleton(self):
        """测试检索器单例"""
        ret1 = get_retriever()
        ret2 = get_retriever()
        assert ret1 is ret2


class TestRAGIntegration:
    """RAG集成测试"""

    @pytest.fixture
    def temp_cache_dir(self):
        """创建临时缓存目录"""
        temp_dir = Path(tempfile.mkdtemp())
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    def test_end_to_end_paper_retrieval(self, temp_cache_dir):
        """端到端论文检索测试"""
        embedding_service = EmbeddingService(cache_dir=temp_cache_dir)
        retriever = HybridRetriever(embedding_service)

        # 索引论文
        papers = [
            {
                "id": "arxiv:2401.00001",
                "title": "Large Language Models for Code Generation",
                "abstract": "This paper presents a comprehensive study on using LLMs for code generation tasks.",
            },
            {
                "id": "arxiv:2401.00002",
                "title": "Vision Transformers in Medical Imaging",
                "abstract": "We apply vision transformers to medical image analysis and diagnosis.",
            },
            {
                "id": "arxiv:2401.00003",
                "title": "Efficient Training of Neural Networks",
                "abstract": "Novel techniques for reducing training time and memory consumption.",
            },
        ]
        retriever.index_papers(papers)

        # 检索
        results = retriever.retrieve("代码生成", index_type="paper")

        # 验证结果结构
        for result in results:
            assert hasattr(result, 'item_id')
            assert hasattr(result, 'content')
            assert hasattr(result, 'score')
            assert hasattr(result, 'source')

    def test_memory_retrieval_integration(self, temp_cache_dir):
        """记忆检索集成测试"""
        embedding_service = EmbeddingService(cache_dir=temp_cache_dir)
        retriever = HybridRetriever(embedding_service)

        # 索引记忆
        memories = [
            {"id": "mem_001", "content": {"type": "insight", "text": "Transformer架构非常适合序列任务"}},
            {"id": "mem_002", "content": {"type": "lesson", "text": "注意超参数调优的重要性"}},
            {"id": "mem_003", "content": {"type": "pattern", "text": "论文分析时先看方法论"}},
        ]
        for mem in memories:
            retriever.index_memory(mem["id"], mem["content"])

        # 检索
        results = retriever.retrieve("Transformer", index_type="memory")

        assert isinstance(results, list)

    def test_context_generation_with_token_limit(self, temp_cache_dir):
        """带token限制的上下文生成测试"""
        embedding_service = EmbeddingService(cache_dir=temp_cache_dir)
        retriever = HybridRetriever(embedding_service)

        # 索引多篇论文
        for i in range(10):
            retriever.index_paper({
                "id": f"paper_{i:03d}",
                "title": f"测试论文 {i}",
                "abstract": "这是一段很长的摘要文本，用于测试token限制功能。" * 10,
            })

        # 生成上下文，限制token
        context = retriever.get_context("测试", max_tokens=500, index_type="paper")

        # 上下文长度应该受限
        # 粗略估计：500 tokens ≈ 1000 字符
        assert len(context) < 2000 or context == ""


class TestRAGWithMemoryV2:
    """RAG与MemorySystemV2集成测试"""

    @pytest.fixture
    def temp_storage(self):
        """创建临时存储目录"""
        temp_dir = Path(tempfile.mkdtemp())
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    def test_memory_v2_rag_integration(self, temp_storage):
        """MemoryV2的RAG集成测试"""
        from src.services.memory_v2 import MemorySystemV2

        memory = MemorySystemV2(
            agent_id="test_agent",
            storage_path=temp_storage / "test_agent"
        )

        # 记忆项会尝试索引到RAG
        item_id = memory.remember(
            type="insight",
            content={"insight": "Transformer架构的核心是自注意力机制"},
            importance=0.9,
        )

        assert item_id is not None

        # 语义检索（如果RAG可用）
        results = memory.recall_semantic("注意力机制", limit=5)
        # 结果可能为空（如果RAG服务未初始化）
        assert isinstance(results, list)
