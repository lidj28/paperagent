"""知识库核心服务

提供知识库 CRUD、文档处理 pipeline（解析→分块→embedding→存储）和语义搜索。

复用:
- src.services.rag.EmbeddingService / VectorIndex
- src.services.pdf_chat.chunk_text
- src.services.document_parser.DocumentParser
"""

import asyncio
import hashlib
import json
import logging
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

from src.config import get_settings
from src.services.database import get_database
from src.services.rag import EmbeddingService, VectorIndex, get_embedding_service, create_embedding_service
from src.services.qdrant_index import QdrantVectorIndex
from src.services.pdf_chat import chunk_text

logger = logging.getLogger(__name__)

_TEXT_EXTENSIONS = frozenset({
    '.txt', '.md', '.csv', '.json', '.yaml', '.yml', '.py', '.js', '.ts',
})
_IMPORT_EXTENSIONS = _TEXT_EXTENSIONS | {
    '.pdf', '.docx', '.pptx', '.xlsx', '.html', '.htm', '.epub',
}


class ProcessingQueue:
    """异步处理队列，限制并发数和内存占用"""

    def __init__(self, max_concurrent: int = 3, max_bytes: int = 80 * 1024 * 1024):
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max_bytes = max_bytes
        self._current_bytes = 0
        self._queue: asyncio.Queue[tuple[asyncio.coroutines, int]] = asyncio.Queue()
        self._running = False

    async def submit(self, coro, file_size: int = 0):
        """提交协程到队列"""
        await self._queue.put((coro, file_size))
        if not self._running:
            self._running = True
            asyncio.create_task(self._worker())

    async def _worker(self):
        """消费队列，受信号量和内存限制"""
        try:
            while not self._queue.empty():
                coro, size = await self._queue.get()
                # 等待内存余量
                while self._current_bytes + size > self._max_bytes and self._current_bytes > 0:
                    await asyncio.sleep(1)
                async with self._semaphore:
                    self._current_bytes += size
                    try:
                        await coro
                    finally:
                        self._current_bytes -= size
        finally:
            self._running = False


class KnowledgeBaseService:
    """知识库服务

    功能:
    1. 知识库 CRUD
    2. 文档添加 / 删除（文件、URL、笔记）
    3. 后台异步处理 pipeline
    4. 混合搜索（BM25 关键词 + 向量语义，加权融合）
    """

    def __init__(self):
        self.settings = get_settings()
        self.db = get_database()
        self.embedding: EmbeddingService = get_embedding_service()

        # 知识库文件存储根目录
        self.storage_dir: Path = self.settings.data_dir / "knowledge"
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        # 向量索引 LRU 缓存  base_id -> VectorIndex
        from collections import OrderedDict
        self._index_cache: OrderedDict[str, VectorIndex | QdrantVectorIndex] = OrderedDict()
        # BM25 缓存  base_id -> (bm25_index, corpus_ids, corpus)
        # 使用 OrderedDict 实现真正的 LRU（最近最少使用淘汰）
        self._bm25_cache: OrderedDict[str, tuple] = OrderedDict()
        # 每 KB 的 Embedding 实例缓存  base_id -> EmbeddingService
        self._embedding_cache: OrderedDict[str, EmbeddingService] = OrderedDict()
        self._MAX_CACHE = 10
        # search() 经 asyncio.to_thread 并发进入后，缓存会被多线程访问：
        # _cache_lock 保护三个 OrderedDict 的结构操作（微秒级持有）；
        # _build_locks 按 base_id 串行化索引构建，防止并发 miss 时重复构建（秒级重活在字典锁外执行）
        self._cache_lock = threading.RLock()
        self._build_locks: dict[str, threading.Lock] = {}
        # 处理队列（限制并发 & 内存）
        self._processing_queue = ProcessingQueue(max_concurrent=3, max_bytes=80 * 1024 * 1024)

        # SSE 进度通知: item_id -> asyncio.Event
        # _process_item 更新进度时 set()，SSE 端点 await 后 clear()
        self._progress_events: dict[str, asyncio.Event] = {}

    def close(self) -> None:
        """应用关闭后不再有新的查询，显式释放嵌入式向量库持有的文件。"""
        with self._cache_lock:
            indexes = list(self._index_cache.values())
            self._index_cache.clear()
            self._bm25_cache.clear()
            self._embedding_cache.clear()
        for index in indexes:
            if isinstance(index, QdrantVectorIndex):
                index.close_for_shutdown()

    def _get_build_lock(self, base_id: str) -> threading.Lock:
        """获取 base 对应的构建锁（同一 base 的索引/BM25 构建串行，不同 base 并行）"""
        with self._cache_lock:
            return self._build_locks.setdefault(base_id, threading.Lock())

    def _invalidate_caches(self, base_id: str, include_embedding: bool = False) -> None:
        """失效 base 的索引/BM25（可选 embedding）缓存，线程安全"""
        with self._get_build_lock(base_id), self._cache_lock:
            self._index_cache.pop(base_id, None)
            self._bm25_cache.pop(base_id, None)
            if include_embedding:
                self._embedding_cache.pop(base_id, None)

    def _notify_progress(self, item_id: str) -> None:
        """通知 SSE 端点有进度更新"""
        event = self._progress_events.get(item_id)
        if event:
            event.set()

    def get_progress_event(self, item_id: str) -> asyncio.Event:
        """获取（或创建）item 的进度通知事件，供 SSE 端点 await"""
        if item_id not in self._progress_events:
            self._progress_events[item_id] = asyncio.Event()
        return self._progress_events[item_id]

    def remove_progress_event(self, item_id: str) -> None:
        """SSE 连接结束后清理事件"""
        self._progress_events.pop(item_id, None)

    # ================================================================
    # Embedding 实例管理
    # ================================================================

    def _get_embedding_for_kb(self, base_id: str) -> EmbeddingService:
        """获取知识库对应的 Embedding 实例（支持每 KB 独立配置，LRU 缓存）

        如果 KB 配置了 embedding_provider_id 和 embedding_model_id，
        则使用工厂创建对应的远程 Embedding 实例并缓存。
        否则回退到默认的本地 Embedding。
        """
        # LRU: 如果已缓存，移到末尾
        with self._cache_lock:
            if base_id in self._embedding_cache:
                self._embedding_cache.move_to_end(base_id)
                return self._embedding_cache[base_id]

        kb = self.db.get_knowledge_base(base_id)
        if not kb:
            return self.embedding

        provider = kb.get('embedding_provider_id', '')
        model_id = kb.get('embedding_model_id', '')

        # 如果没有配置远程提供商，使用默认本地 embedding
        if not provider or provider == 'local' or not model_id:
            return self.embedding

        base_url = kb.get('embedding_base_url', '')
        api_key = kb.get('embedding_api_key', '')
        dimensions = kb.get('dimensions')

        try:
            instance = create_embedding_service(
                provider=provider,
                model_id=model_id,
                base_url=base_url,
                api_key=api_key,
                dimensions=dimensions,
            )
            with self._cache_lock:
                # LRU eviction
                if len(self._embedding_cache) >= self._MAX_CACHE:
                    oldest = next(iter(self._embedding_cache))
                    del self._embedding_cache[oldest]
                    logger.debug(f"[KB] Embedding 缓存淘汰: {oldest}")
                self._embedding_cache[base_id] = instance
            logger.info(f"[KB] 创建 Embedding 实例: base={base_id}, provider={provider}, model={model_id}")
            return instance
        except Exception as e:
            logger.error(f"[KB] 创建 Embedding 实例失败, 回退到默认: {e}")
            return self.embedding

    # ================================================================
    # 知识库 CRUD
    # ================================================================

    def create_knowledge_base(self, data: dict) -> dict:
        """创建知识库"""
        # 检查名称是否已存在
        existing = self.db.get_knowledge_base_by_name(data.get('name', ''))
        if existing:
            raise ValueError(f"知识库名称 '{data['name']}' 已存在")

        base_id = f"kb_{uuid.uuid4().hex[:12]}"
        data['id'] = base_id
        result = self.db.add_knowledge_base(data)
        logger.info(f"[KB] 创建知识库: id={base_id}, name={data.get('name')}")
        return result

    def get_knowledge_base(self, base_id: str) -> Optional[dict]:
        """获取知识库详情"""
        return self.db.get_knowledge_base(base_id)

    def list_knowledge_bases(self, limit: int = 50, offset: int = 0) -> list[dict]:
        """列出知识库"""
        return self.db.list_knowledge_bases(limit, offset)

    def update_knowledge_base(self, base_id: str, updates: dict) -> bool:
        """更新知识库配置"""
        ok = self.db.update_knowledge_base(base_id, updates)
        if ok:
            # 配置变更时清除索引缓存，下次搜索重建
            self._invalidate_caches(base_id, include_embedding=True)
            logger.info(f"[KB] 更新知识库: id={base_id}")
        return ok

    def delete_knowledge_base(self, base_id: str) -> bool:
        """删除知识库（含所有文档和文件）"""
        # 如果是 Qdrant 后端，删除 collection
        kb = self.db.get_knowledge_base(base_id)
        if kb and (kb.get('vector_backend', 'faiss') or 'faiss').lower() == 'qdrant':
            try:
                qdrant_url = kb.get('qdrant_url', '') or ''
                qdrant_api_key = kb.get('qdrant_api_key', '') or ''
                embedding_svc = self._get_embedding_for_kb(base_id)
                idx = QdrantVectorIndex(
                    dimension=embedding_svc.dimension,
                    collection_name=base_id,
                    qdrant_url=qdrant_url or None,
                    qdrant_api_key=qdrant_api_key or None,
                )
                idx.delete_collection()
            except Exception as e:
                logger.warning(f"[KB] Qdrant collection 删除失败: {e}")

        # 清除索引缓存
        self._invalidate_caches(base_id, include_embedding=True)
        base_dir = self.storage_dir / base_id
        if base_dir.exists():
            import shutil
            shutil.rmtree(base_dir, ignore_errors=True)

        ok = self.db.delete_knowledge_base(base_id)
        if ok:
            logger.info(f"[KB] 删除知识库: id={base_id}")
        return ok

    # ================================================================
    # 文档管理
    # ================================================================

    async def add_document(
        self,
        base_id: str,
        file_content: bytes,
        filename: str,
        mime_type: str = "",
    ) -> dict:
        """添加文件文档并启动后台处理

        Args:
            base_id: 知识库 ID
            file_content: 文件字节
            filename: 文件名
            mime_type: MIME 类型

        Returns:
            新建的 knowledge_item 字典
        """
        item_id = f"ki_{uuid.uuid4().hex[:12]}"
        file_hash = hashlib.sha256(file_content).hexdigest()

        # 保存文件
        base_dir = self.storage_dir / base_id
        base_dir.mkdir(parents=True, exist_ok=True)
        file_path = base_dir / f"{item_id}_{filename}"
        file_path.write_bytes(file_content)

        item_data = {
            'id': item_id,
            'base_id': base_id,
            'type': 'file',
            'content': '',
            'filename': filename,
            'file_path': str(file_path),
            'file_size': len(file_content),
            'mime_type': mime_type,
            'status': 'pending',
            'progress': 0,
            'hash': file_hash,
        }
        self.db.add_knowledge_item(item_data)
        logger.info(f"[KB] 添加文档: item={item_id}, file={filename}, base={base_id}")

        # 后台处理（通过队列限制并发）
        await self._processing_queue.submit(
            self._process_item(base_id, item_id),
            file_size=len(file_content),
        )
        return item_data

    async def add_directory(
        self,
        base_id: str,
        dir_path: str,
        recursive: bool = True,
    ) -> dict:
        """扫描目录并导入所有支持的文件

        Args:
            base_id: 知识库 ID
            dir_path: 目录路径
            recursive: 是否递归子目录

        Returns:
            {"queued": N, "skipped": N, "files": [...]}
        """
        # 安全检查：防止路径遍历攻击
        try:
            directory = Path(dir_path).resolve()
        except Exception as e:
            raise ValueError(f"无效的路径: {e}")

        # 限制可访问的目录范围（仅允许数据目录下的路径）
        allowed_base = self.settings.data_dir.resolve()
        try:
            # 检查是否在允许的目录内
            directory.relative_to(allowed_base)
        except ValueError:
            raise PermissionError(
                f"安全限制：只能导入 {allowed_base} 目录下的文件。"
                f"请将文件移动到该目录或使用文件上传功能。"
            )

        if not directory.exists():
            raise FileNotFoundError(f"目录不存在: {dir_path}")
        if not directory.is_dir():
            raise ValueError(f"路径不是目录: {dir_path}")

        pattern = '**/*' if recursive else '*'
        queued = 0
        skipped = 0
        files = []

        for file_path in sorted(directory.glob(pattern)):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in _IMPORT_EXTENSIONS:
                skipped += 1
                continue

            try:
                file_content = file_path.read_bytes()
                if not file_content:
                    skipped += 1
                    continue

                # 100MB limit per file
                if len(file_content) > 100 * 1024 * 1024:
                    skipped += 1
                    continue

                # Guess MIME type
                import mimetypes
                mime_type = mimetypes.guess_type(str(file_path))[0] or ''

                item = await self.add_document(
                    base_id=base_id,
                    file_content=file_content,
                    filename=file_path.name,
                    mime_type=mime_type,
                )
                queued += 1
                files.append({
                    'filename': file_path.name,
                    'path': str(file_path),
                    'size': len(file_content),
                    'item_id': item['id'],
                })
            except Exception as e:
                logger.warning(f"[KB] 目录导入跳过文件 {file_path}: {e}")
                skipped += 1

        logger.info(f"[KB] 目录导入完成: base={base_id}, dir={dir_path}, queued={queued}, skipped={skipped}")
        return {"queued": queued, "skipped": skipped, "files": files}

    async def add_url(self, base_id: str, url: str, title: Optional[str] = None) -> dict:
        """添加 URL 文档"""
        item_id = f"ki_{uuid.uuid4().hex[:12]}"
        item_data = {
            'id': item_id,
            'base_id': base_id,
            'type': 'url',
            'content': url,
            'filename': title or url[:100],
            'status': 'pending',
            'progress': 0,
            'hash': hashlib.sha256(url.encode()).hexdigest(),
        }
        self.db.add_knowledge_item(item_data)
        logger.info(f"[KB] 添加URL: item={item_id}, url={url[:80]}, base={base_id}")
        await self._processing_queue.submit(self._process_item(base_id, item_id))
        return item_data

    async def add_note(self, base_id: str, title: str, content: str) -> dict:
        """添加纯文本笔记"""
        item_id = f"ki_{uuid.uuid4().hex[:12]}"
        item_data = {
            'id': item_id,
            'base_id': base_id,
            'type': 'note',
            'content': content,
            'filename': title,
            'file_size': len(content.encode()),
            'status': 'pending',
            'progress': 0,
            'hash': hashlib.sha256(content.encode()).hexdigest(),
        }
        self.db.add_knowledge_item(item_data)
        logger.info(f"[KB] 添加笔记: item={item_id}, title={title}, base={base_id}")
        await self._processing_queue.submit(
            self._process_item(base_id, item_id),
            file_size=len(content.encode()),
        )
        return item_data

    def get_items(self, base_id: str) -> list[dict]:
        """获取知识库的所有文档条目"""
        return self.db.get_knowledge_items(base_id)

    def get_item(self, item_id: str) -> Optional[dict]:
        """获取单个文档条目"""
        return self.db.get_knowledge_item(item_id)

    def delete_item(self, item_id: str) -> bool:
        """删除文档条目及关联 chunks"""
        item = self.db.get_knowledge_item(item_id)
        if not item:
            return False

        base_id = item['base_id']

        # 删除本地文件
        file_path = item.get('file_path')
        if file_path and Path(file_path).exists():
            try:
                Path(file_path).unlink()
            except OSError:
                pass

        self.db.delete_knowledge_item(item_id)

        # 更新知识库统计
        self._refresh_base_stats(base_id)
        # 清除索引缓存
        self._invalidate_caches(base_id)

        logger.info(f"[KB] 删除文档: item={item_id}, base={base_id}")
        return True

    # ================================================================
    # 搜索
    # ================================================================

    async def search(
        self,
        base_id: str,
        query: str,
        top_k: Optional[int] = None,
        threshold: Optional[float] = None,
        keyword_weight: Optional[float] = None,
        semantic_weight: Optional[float] = None,
        retrieval: Optional[dict[str, str]] = None,
    ) -> list[dict]:
        """混合搜索（BM25 关键词 + 向量语义，加权融合）

        Args:
            base_id: 知识库 ID
            query: 查询文本
            top_k: 返回数量（None 使用知识库配置）
            threshold: 相似度阈值（None 使用知识库配置）
            keyword_weight: BM25 关键词搜索权重（None 使用知识库配置）
            semantic_weight: 语义向量搜索权重（None 使用知识库配置）

        Returns:
            搜索结果列表 [{chunk_id, item_id, source_name, content, score, page, metadata}]
        """
        kb = self.db.get_knowledge_base(base_id)
        if not kb:
            return []

        top_k = top_k or kb.get('top_k', 5)
        threshold = threshold if threshold is not None else kb.get('threshold', 0.5)
        semantic_weight = semantic_weight if semantic_weight is not None else kb.get('semantic_weight', 0.7)
        keyword_weight = keyword_weight if keyword_weight is not None else kb.get('keyword_weight', 0.3)

        fetch_k = top_k * 3  # fetch more candidates for fusion

        # 索引加载/构建与 embedding 编码是同步重活（首载可达秒级），
        # 放线程池执行，避免阻塞事件循环。
        # 向量链路依赖本地 embedding 模型（torch），加载失败（如页面文件/显存不足
        # 报 WinError 1455）时不能让整个检索报废——降级为纯 BM25 关键词检索。
        index = None
        query_embedding = None
        semantic_results: dict[str, float] = {}
        try:
            index = await asyncio.to_thread(self._get_or_build_index, base_id)
        except Exception as e:
            logger.warning("[KB] 向量索引不可用，降级纯关键词检索 (%s)", type(e).__name__)

        # 1. Semantic (vector) search
        if index is not None and len(index) > 0 and semantic_weight > 0:
            try:
                query_embedding = await asyncio.to_thread(
                    self._get_embedding_for_kb(base_id).embed_text, query
                )
                semantic_raw = await asyncio.to_thread(index.search, query_embedding, fetch_k)

                # Normalize semantic scores to [0, 1]
                if semantic_raw:
                    max_sem = max(s for _, s in semantic_raw) or 1.0
                    min_sem = min(s for _, s in semantic_raw)
                    denom = max_sem - min_sem
                    if denom > 0:
                        for chunk_id, score in semantic_raw:
                            semantic_results[chunk_id] = (score - min_sem) / denom
                    else:
                        # All scores equal (or single result): treat as equally relevant
                        for chunk_id, score in semantic_raw:
                            semantic_results[chunk_id] = 1.0
            except Exception as e:
                query_embedding = None
                semantic_results = {}
                logger.warning("[KB] 语义检索失败，降级纯关键词检索 (%s)", type(e).__name__)

        # 语义链路失效时，关键词检索强制启用并成为唯一评分来源
        semantic_ok = bool(semantic_results)
        if retrieval is not None:
            if not semantic_ok:
                retrieval[base_id] = "keyword"
            elif isinstance(index, QdrantVectorIndex):
                retrieval[base_id] = "qdrant"
            else:
                retrieval[base_id] = "faiss" if index.use_faiss else "numpy"
        effective_semantic_weight = semantic_weight if semantic_ok else 0.0
        effective_keyword_weight = keyword_weight if semantic_ok else 1.0

        # 2. BM25 keyword search（首次构建 BM25 索引为同步重活，放线程池）
        keyword_results: dict[str, float] = {}
        if effective_keyword_weight > 0:
            keyword_results = await asyncio.to_thread(
                self._bm25_search, base_id, query, fetch_k
            )

        # 3. Fuse scores
        all_ids = set(semantic_results.keys()) | set(keyword_results.keys())
        fused: list[tuple[str, float]] = []
        for chunk_id in all_ids:
            sem = semantic_results.get(chunk_id, 0.0)
            kw = keyword_results.get(chunk_id, 0.0)
            score = effective_semantic_weight * sem + effective_keyword_weight * kw
            if score >= threshold:
                fused.append((chunk_id, score))

        fused.sort(key=lambda x: x[1], reverse=True)

        # 4. Optional external reranker（依赖索引内文档文本，降级模式跳过）
        rerank = kb.get('rerank_strategy', 'none')
        if rerank == 'reranker' and len(fused) > 0 and index is not None:
            fused = await self._external_rerank(kb, query, fused, index)

        # 5. Optional MMR reranking for diversity（需要查询向量，降级模式跳过）
        if rerank == 'mmr' and len(fused) > top_k and query_embedding is not None and index is not None:
            fused = self._mmr_rerank(query_embedding, index, fused, top_k)

        fused = fused[:top_k]

        # 6. Graph RAG enhancement (optional)
        graph_chunk_ids = set()
        if kb.get('enable_graph_rag'):
            try:
                from src.services.graph_rag import graph_enhanced_search
                hit_chunk_ids = [cid for cid, _ in fused]
                expanded = graph_enhanced_search(base_id, hit_chunk_ids, max_expand=top_k)
                graph_chunk_ids = set(expanded)
                # Add graph-expanded chunks with a lower score
                if expanded:
                    min_score = fused[-1][1] if fused else threshold
                    for i, ecid in enumerate(expanded):
                        if ecid not in {cid for cid, _ in fused}:
                            # Assign decaying score below the lowest fused score
                            graph_score = max(min_score * 0.9 - i * 0.01, threshold)
                            fused.append((ecid, graph_score))
                    fused.sort(key=lambda x: x[1], reverse=True)
                    fused = fused[:top_k * 2]  # Allow more results when graph-expanded
            except Exception as ge:
                logger.warning(f"[KB] Graph RAG 搜索增强失败: {ge}")

        # 7. Chunk 数据查找：索引优先，DB 兜底
        # （降级模式 index 为 None；graph 扩展的 chunk 也可能不在索引里）
        def _chunk_lookup(chunk_id: str) -> Optional[dict]:
            if index is not None:
                data = index.get_item(chunk_id)
                if data:
                    return data
            db_chunk = self.db.get_knowledge_chunk_by_id(chunk_id)
            if db_chunk:
                return {
                    'item_id': db_chunk.get('item_id', ''),
                    'content': db_chunk.get('content', ''),
                    'page': db_chunk.get('page'),
                    'metadata_json': db_chunk.get('metadata_json', '{}'),
                }
            return None

        # Build item_id -> source_name lookup
        item_ids = set()
        for chunk_id, _ in fused:
            chunk_data = _chunk_lookup(chunk_id)
            if chunk_data:
                item_ids.add(chunk_data.get('item_id', ''))
        item_name_map = self._get_item_names(item_ids)

        # 8. Build results
        results = []
        for chunk_id, score in fused:
            chunk_data = _chunk_lookup(chunk_id)
            if not chunk_data:
                continue
            item_id = chunk_data.get('item_id', '')
            if item_id and item_id not in item_name_map:
                item_name_map.update(self._get_item_names({item_id}))
            result_entry = {
                'chunk_id': chunk_id,
                'item_id': item_id,
                'source_name': item_name_map.get(item_id, ''),
                'content': chunk_data.get('content', ''),
                'score': round(float(score), 4),
                'page': chunk_data.get('page'),
                'metadata': json.loads(chunk_data.get('metadata_json', '{}')),
            }
            if chunk_id in graph_chunk_ids:
                result_entry['graph_enhanced'] = True
            results.append(result_entry)

        logger.info(f"[KB] 混合搜索: base={base_id}, query={query[:40]}..., "
                     f"sem={len(semantic_results)}, kw={len(keyword_results)}, results={len(results)}")
        return results

    async def search_with_rewrite(
        self,
        base_id: str,
        query: str,
        top_k: Optional[int] = None,
        threshold: Optional[float] = None,
        conversation_history: Optional[list[dict]] = None,
    ) -> list[dict]:
        """带 LLM 查询改写的多查询检索

        1. 调用 QueryRewriter 分析、改写、分解查询
        2. 对每个子查询并发调用 search()
        3. 合并结果，按 chunk_id 去重，保留最高分

        Args:
            base_id: 知识库 ID
            query: 用户原始查询
            top_k: 返回数量
            threshold: 相似度阈值
            conversation_history: 对话历史

        Returns:
            搜索结果列表
        """
        kb = self.db.get_knowledge_base(base_id)
        if not kb:
            return []

        top_k = top_k or kb.get('top_k', 5)

        # 检查是否启用查询改写
        if not kb.get('query_rewrite_enabled', True):
            return await self.search(base_id, query, top_k, threshold)

        # 1. 调用 LLM 查询改写
        from src.services.query_rewriter import get_query_rewriter
        rewriter = get_query_rewriter()

        try:
            rewrite_result = await rewriter.rewrite(query, conversation_history)
        except Exception as e:
            logger.warning(f"[KB] 查询改写失败, 回退到原始查询: {e}")
            return await self.search(base_id, query, top_k, threshold)

        if not rewrite_result.need_search:
            logger.info(f"[KB] 查询改写判断无需搜索: query={query[:40]}")
            return []

        questions = rewrite_result.questions
        if not questions:
            questions = [query]

        # 2. 对每个子查询并发搜索
        # 每个子查询获取 top_k 个结果，之后去重合并
        search_tasks = [
            self.search(base_id, q, top_k, threshold)
            for q in questions
        ]
        all_results_lists = await asyncio.gather(*search_tasks, return_exceptions=True)

        # 3. 合并去重（按 chunk_id，保留最高分）
        seen: dict[str, dict] = {}  # chunk_id -> result dict
        total_before_dedup = 0
        for result_list in all_results_lists:
            if isinstance(result_list, BaseException):
                logger.warning(f"[KB] 子查询搜索失败: {result_list}")
                continue
            results_list: list[dict] = result_list
            total_before_dedup += len(results_list)
            for result in results_list:
                cid = result['chunk_id']
                if cid not in seen or result['score'] > seen[cid]['score']:
                    seen[cid] = result

        # 4. 排序截断
        merged = sorted(seen.values(), key=lambda r: r['score'], reverse=True)
        merged = merged[:top_k]

        logger.info(
            f"[KB] 多查询检索: base={base_id}, query='{query[:40]}', "
            f"子查询={len(questions)}, 去重前={total_before_dedup}, "
            f"去重后={len(merged)}"
        )
        return merged

    # ================================================================
    # 内部: BM25 / 混合搜索辅助
    # ================================================================

    def _get_or_build_bm25(self, base_id: str):
        """获取或构建 BM25 索引（懒加载，LRU 缓存，线程安全）

        并发 miss 时经 per-base 构建锁串行化（与向量索引共用同一把锁），
        jieba 分词等重活在字典锁外执行。

        Returns:
            (bm25_index_or_"fallback", corpus_ids: list[str], corpus: list[str])
        """
        with self._cache_lock:
            if base_id in self._bm25_cache:
                self._bm25_cache.move_to_end(base_id)
                return self._bm25_cache[base_id]

        with self._get_build_lock(base_id):
            # 双重检查：等锁期间可能已被其他线程构建
            with self._cache_lock:
                if base_id in self._bm25_cache:
                    self._bm25_cache.move_to_end(base_id)
                    return self._bm25_cache[base_id]

            chunks = self.db.get_knowledge_chunks(base_id)
            corpus: list[str] = []
            corpus_ids: list[str] = []
            for chunk in chunks:
                content = chunk.get('content', '')
                if content.strip():
                    corpus.append(content)
                    corpus_ids.append(chunk['id'])

            if not corpus:
                result = (None, [], [])
            else:
                try:
                    from rank_bm25 import BM25Okapi
                    import jieba
                    tokenized = [list(jieba.cut(doc)) for doc in corpus]
                    bm25 = BM25Okapi(tokenized)
                except ImportError:
                    # Fallback: simple word overlap
                    bm25 = "fallback"
                result = (bm25, corpus_ids, corpus)

            with self._cache_lock:
                # LRU: 淘汰最旧的缓存
                if len(self._bm25_cache) >= self._MAX_CACHE:
                    oldest_key = next(iter(self._bm25_cache))
                    del self._bm25_cache[oldest_key]
                    logger.info(f"[KB] BM25 缓存已满，淘汰: {oldest_key}")
                self._bm25_cache[base_id] = result
                logger.info(f"[KB] BM25索引构建: base={base_id}, docs={len(corpus)}, 缓存大小={len(self._bm25_cache)}/{self._MAX_CACHE}")
            return result

    def _bm25_search(self, base_id: str, query: str, top_k: int) -> dict[str, float]:
        """BM25 关键词搜索，返回 {chunk_id: normalized_score}"""
        cache = self._get_or_build_bm25(base_id)
        bm25_obj = cache[0]
        if bm25_obj is None:
            return {}

        corpus_ids = cache[1]

        if bm25_obj == "fallback":
            corpus = cache[2]
            query_words = set(query.lower().split())
            scores = []
            for i, doc in enumerate(corpus):
                doc_words = set(doc.lower().split())
                overlap = len(query_words & doc_words)
                scores.append((corpus_ids[i], overlap / max(len(query_words), 1)))
        else:
            try:
                import jieba
                tokenized_query = list(jieba.cut(query))
            except ImportError:
                tokenized_query = query.lower().split()
            raw_scores = bm25_obj.get_scores(tokenized_query)
            scores = list(zip(corpus_ids, raw_scores))

        # Normalize to [0, 1]
        if not scores:
            return {}

        max_s = max(s for _, s in scores)
        if max_s <= 0:
            return {}

        results = {}
        for cid, s in sorted(scores, key=lambda x: x[1], reverse=True)[:top_k]:
            if s > 0:
                results[cid] = s / max_s
        return results

    async def _external_rerank(
        self,
        kb: dict,
        query: str,
        candidates: list[tuple[str, float]],
        index: VectorIndex,
    ) -> list[tuple[str, float]]:
        """使用外部 Reranker API 对候选结果重排序"""
        provider = kb.get('reranker_provider_id', '')
        model = kb.get('reranker_model_id', '')
        base_url = kb.get('reranker_base_url', '')
        api_key = kb.get('reranker_api_key', '')

        if not model or not base_url:
            logger.warning("[KB] Reranker 配置不完整 (缺少 model 或 base_url), 跳过重排")
            return candidates

        # Collect document texts
        documents: list[str] = []
        valid_candidates: list[tuple[str, float]] = []
        for chunk_id, score in candidates:
            chunk_data = index.get_item(chunk_id)
            if chunk_data:
                documents.append(chunk_data.get('content', ''))
                valid_candidates.append((chunk_id, score))

        if not documents:
            return candidates

        try:
            from src.services.reranker import create_reranker
            reranker = create_reranker(
                provider=provider or 'default',
                model=model,
                base_url=base_url,
                api_key=api_key,
            )
            rerank_results = await reranker.rerank(query, documents)

            # Map reranker scores back to chunk_ids
            reranked: list[tuple[str, float]] = []
            for r in rerank_results:
                if 0 <= r.index < len(valid_candidates):
                    chunk_id = valid_candidates[r.index][0]
                    reranked.append((chunk_id, r.relevance_score))

            logger.info(f"[KB] 外部 Reranker 完成: provider={provider}, "
                        f"model={model}, input={len(documents)}, output={len(reranked)}")
            return reranked

        except Exception as e:
            logger.error(f"[KB] 外部 Reranker 失败, 回退到原始排序: {e}")
            return candidates

    def _mmr_rerank(
        self,
        query_embedding: np.ndarray,
        index: VectorIndex,
        candidates: list[tuple[str, float]],
        top_k: int,
        lambda_param: float = 0.7,
    ) -> list[tuple[str, float]]:
        """MMR (Maximal Marginal Relevance) 多样性重排序"""
        selected: list[tuple[str, float]] = []
        remaining = list(candidates)

        # Pre-compute embeddings for candidates from index
        # We'll use content text embeddings
        emb_cache: dict[str, np.ndarray] = {}

        while len(selected) < top_k and remaining:
            best_idx = 0
            best_mmr = -float('inf')

            for i, (cid, score) in enumerate(remaining):
                relevance = score

                if selected:
                    # Compute similarity to already selected
                    if cid not in emb_cache:
                        chunk_data = index.get_item(cid)
                        if chunk_data:
                            emb_cache[cid] = self.embedding.embed_text(chunk_data.get('content', ''))
                        else:
                            emb_cache[cid] = query_embedding

                    max_sim = 0.0
                    for sel_id, _ in selected:
                        if sel_id not in emb_cache:
                            sel_data = index.get_item(sel_id)
                            if sel_data:
                                emb_cache[sel_id] = self.embedding.embed_text(sel_data.get('content', ''))
                            else:
                                emb_cache[sel_id] = query_embedding
                        sim = float(np.dot(emb_cache[cid], emb_cache[sel_id]))
                        if sim > max_sim:
                            max_sim = sim
                    diversity_penalty = max_sim
                else:
                    diversity_penalty = 0.0

                mmr = lambda_param * relevance - (1 - lambda_param) * diversity_penalty
                if mmr > best_mmr:
                    best_mmr = mmr
                    best_idx = i

            selected.append(remaining.pop(best_idx))

        return selected

    def _get_item_names(self, item_ids: set[str]) -> dict[str, str]:
        """批量获取 item_id -> filename 映射"""
        if not item_ids:
            return {}
        result = {}
        for item_id in item_ids:
            item = self.db.get_knowledge_item(item_id)
            if item:
                result[item_id] = item.get('filename', '') or ''
        return result

    # ================================================================
    # 内部: 文档处理 pipeline
    # ================================================================

    async def _process_item(self, base_id: str, item_id: str) -> None:
        """后台处理文档: 解析 → 分块 → embedding → 存储"""
        try:
            self.db.update_knowledge_item(item_id, {'status': 'processing', 'progress': 0.1})
            self._notify_progress(item_id)

            item = self.db.get_knowledge_item(item_id)
            if not item:
                return

            kb = self.db.get_knowledge_base(base_id)
            chunk_size = kb.get('chunk_size', 500) if kb else 500
            chunk_overlap = kb.get('chunk_overlap', 50) if kb else 50
            chunk_method = kb.get('chunk_method', 'recursive') if kb else 'recursive'

            # Step 1: 提取文本（同时获取页码边界和章节标题）
            extract_result = await self._extract_text_with_metadata(item)
            text = extract_result['text']
            page_boundaries = extract_result.get('page_boundaries', [])
            section_titles = extract_result.get('section_titles', [])

            if not text.strip():
                self.db.update_knowledge_item(item_id, {
                    'status': 'error', 'error': '无法提取文本内容',
                })
                self._notify_progress(item_id)
                return

            self.db.update_knowledge_item(item_id, {'content': text, 'progress': 0.3})
            self._notify_progress(item_id)

            # Step 2: 分块
            embedding_svc = self._get_embedding_for_kb(base_id) if chunk_method == 'semantic' else None
            chunks = chunk_text(text, chunk_size=chunk_size, overlap=chunk_overlap, method=chunk_method, embedding_service=embedding_svc)
            if not chunks:
                self.db.update_knowledge_item(item_id, {
                    'status': 'error', 'error': '分块结果为空',
                })
                self._notify_progress(item_id)
                return

            # Step 2.5: 为每个 chunk 附加元数据（页码、章节路径）
            chunks = self._enrich_chunks_metadata(chunks, page_boundaries, section_titles)

            self.db.update_knowledge_item(item_id, {'progress': 0.5})
            self._notify_progress(item_id)

            # Step 3: Embedding (在线程池中执行，避免阻塞 event loop)
            texts_to_embed = [c['text'] for c in chunks]
            loop = asyncio.get_event_loop()
            embedding_svc = self._get_embedding_for_kb(base_id)
            embeddings = await loop.run_in_executor(None, embedding_svc.embed_batch, texts_to_embed)
            self.db.update_knowledge_item(item_id, {'progress': 0.8})
            self._notify_progress(item_id)

            # Step 4: 存储 chunks（含丰富元数据）
            now = datetime.now().isoformat()
            chunk_records = []
            for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
                metadata = chunk.get('metadata', {})
                content_hash = hashlib.md5(chunk['text'].encode()).hexdigest()
                chunk_records.append({
                    'id': f"{item_id}_c{i}",
                    'item_id': item_id,
                    'base_id': base_id,
                    'chunk_index': i,
                    'content': chunk['text'],
                    'content_hash': content_hash,
                    'embedding': emb.astype(np.float32).tobytes() if emb is not None else None,
                    'page': metadata.get('page'),
                    'metadata_json': json.dumps(metadata, ensure_ascii=False) if metadata else '{}',
                    'created_at': now,
                })

            self.db.add_knowledge_chunks(chunk_records)

            # Step 5: 更新条目和知识库统计
            self.db.update_knowledge_item(item_id, {
                'status': 'completed',
                'progress': 1.0,
                'chunk_count': len(chunk_records),
            })
            self._notify_progress(item_id)
            self._refresh_base_stats(base_id)

            # 清除索引缓存让下次搜索重建
            self._invalidate_caches(base_id)

            # Step 6 (optional): Graph RAG — 实体与关系抽取
            if kb and kb.get('enable_graph_rag'):
                try:
                    from src.services.graph_rag import build_graph_for_chunks
                    graph_chunks = [{'id': c['id'], 'content': c['content']} for c in chunk_records]
                    graph_result = await build_graph_for_chunks(base_id, graph_chunks)
                    logger.info(f"[KB] Graph RAG 构建: item={item_id}, "
                                f"entities={graph_result.get('entities_count', 0)}, "
                                f"relations={graph_result.get('relations_count', 0)}")
                except Exception as ge:
                    logger.warning(f"[KB] Graph RAG 构建失败（不影响主流程）: {ge}")

            logger.info(
                f"[KB] 文档处理完成: item={item_id}, chunks={len(chunk_records)}"
            )

        except Exception as e:
            logger.error(f"[KB] 文档处理失败: item={item_id}, error={e}", exc_info=True)
            # Auto-retry: if retry_count < 1, increment and requeue
            item = self.db.get_knowledge_item(item_id)
            retry_count = (item or {}).get('retry_count', 0) or 0
            if retry_count < 1:
                logger.info(f"[KB] 自动重试: item={item_id}, retry_count={retry_count}")
                self.db.update_knowledge_item(item_id, {
                    'status': 'pending',
                    'progress': 0,
                    'error': None,
                    'retry_count': retry_count + 1,
                })
                self._notify_progress(item_id)
                await self._processing_queue.submit(
                    self._process_item(base_id, item_id),
                    file_size=(item or {}).get('file_size', 0) or 0,
                )
            else:
                self.db.update_knowledge_item(item_id, {
                    'status': 'error',
                    'error': str(e)[:500],
                })
                self._notify_progress(item_id)

    async def _extract_text_with_metadata(self, item: dict) -> dict:
        """提取文本，同时返回页码边界和章节标题信息

        Returns:
            {
                'text': str,
                'page_boundaries': [(start_offset, page_num), ...],
                'section_titles': [(offset, title, level), ...],
            }
        """

        item_type = item.get('type', 'file')

        if item_type == 'note':
            text = item.get('content', '')
            return {'text': text, 'page_boundaries': [], 'section_titles': []}

        if item_type == 'url':
            text = await self._extract_url_text(item.get('content', ''))
            return {'text': text, 'page_boundaries': [], 'section_titles': []}

        # 文件类型
        file_path = item.get('file_path', '')
        if not file_path or not Path(file_path).exists():
            return {'text': '', 'page_boundaries': [], 'section_titles': []}

        mime = item.get('mime_type', '') or ''
        filename = item.get('filename', '') or ''

        # PDF: 提取文本并记录页码边界
        if 'pdf' in mime or filename.lower().endswith('.pdf'):
            return await self._extract_pdf_text_with_pages(Path(file_path))

        # 非 PDF 文件: 使用原有提取方法
        text = await self._extract_text(item)
        # 对非 PDF 文件，尝试从文本中识别章节标题
        section_titles = self._detect_section_titles(text)
        return {'text': text, 'page_boundaries': [], 'section_titles': section_titles}

    async def _extract_pdf_text_with_pages(self, pdf_path: Path) -> dict:
        """提取 PDF 文本，同时记录每页的字符偏移边界

        使用 pdfplumber 优先提取文本，保留页码信息。如果失败则回退到 PyPDF2。

        Args:
            pdf_path: PDF 文件路径

        Returns:
            {
                'text': str,  # 完整文本内容
                'page_boundaries': [(start_offset, page_num), ...],  # 每页起始位置和页码映射
                'section_titles': [(offset, title, level), ...]  # 检测到的章节标题（启发式）
            }

        注意:
            - page_boundaries 用于分块时定位每个 chunk 所属页码
            - section_titles 用于为 chunk 添加章节上下文元数据
            - 如果 PDF 为扫描件或文本提取失败，返回空文本
        """
        page_boundaries = []
        section_titles = []

        # 优先使用 pdfplumber
        try:
            import pdfplumber
            texts = []
            offset = 0
            with pdfplumber.open(str(pdf_path)) as doc:
                for i, page in enumerate(doc.pages):
                    page_num = i + 1
                    t = page.extract_text()
                    if t and t.strip():
                        page_boundaries.append((offset, page_num))
                        texts.append(t)
                        offset += len(t) + 2  # +2 for "\n\n" separator
            if texts:
                full_text = "\n\n".join(texts)
                section_titles = self._detect_section_titles(full_text)
                return {'text': full_text, 'page_boundaries': page_boundaries, 'section_titles': section_titles}
        except Exception as e:
            logger.debug(f"[KB] pdfplumber with pages 失败: {e}")

        # 降级 PyMuPDF
        try:
            import fitz
            doc = fitz.open(str(pdf_path))
            texts = []
            offset = 0
            for i in range(len(doc)):
                page_num = i + 1
                t = doc[i].get_text()
                if t.strip():
                    page_boundaries.append((offset, page_num))
                    texts.append(t)
                    offset += len(t) + 2
            doc.close()
            full_text = "\n\n".join(texts)
            section_titles = self._detect_section_titles(full_text)
            return {'text': full_text, 'page_boundaries': page_boundaries, 'section_titles': section_titles}
        except Exception as e:
            logger.warning(f"[KB] PyMuPDF with pages 失败: {e}")
            return {'text': '', 'page_boundaries': [], 'section_titles': []}

    def _detect_section_titles(self, text: str) -> list[tuple[int, str, int]]:
        """从文本中启发式检测章节标题

        使用正则匹配检测常见标题模式：
        - 数字编号标题：1. Introduction, 2.1 Methods
        - Markdown 标题：# Title, ## Subtitle
        - 中文标题：第一章、第二节

        Args:
            text: 待检测的文本

        Returns:
            [(char_offset, title_text, level), ...]
            - char_offset: 标题在文本中的起始位置
            - title_text: 标题文本内容
            - level: 标题层级（1=章、2=节、3=小节等）

        注意:
            - 仅检测行首的标题模式，避免误匹配正文
            - level 用于构建标题层级结构
        """
        import re as _re
        titles = []
        # 匹配常见标题模式：数字编号标题、Markdown 标题
        patterns = [
            # "1. Introduction", "2.1 Methods", "第一章 xxx"
            (_re.compile(r'^(\d+(?:\.\d+)*)\s+(.{2,80})$', _re.MULTILINE), None),
            # Markdown headers
            (_re.compile(r'^(#{1,4})\s+(.{2,80})$', _re.MULTILINE), 'md'),
            # 中文标题: "第X章", "第X节"
            (_re.compile(r'^(第[一二三四五六七八九十\d]+[章节])\s*(.{0,60})$', _re.MULTILINE), 'zh'),
        ]
        for pattern, ptype in patterns:
            for m in pattern.finditer(text):
                offset = m.start()
                if ptype == 'md':
                    level = len(m.group(1))
                    title = m.group(2).strip()
                elif ptype == 'zh':
                    level = 1 if '章' in m.group(1) else 2
                    title = (m.group(1) + ' ' + m.group(2)).strip()
                else:
                    # 根据编号层级推断
                    num_parts = m.group(1).split('.')
                    level = len(num_parts)
                    title = (m.group(1) + ' ' + m.group(2)).strip()
                titles.append((offset, title, level))

        # 按偏移排序
        titles.sort(key=lambda x: x[0])
        return titles

    def _enrich_chunks_metadata(
        self,
        chunks: list[dict],
        page_boundaries: list[tuple[int, int]],
        section_titles: list[tuple[int, str, int]],
    ) -> list[dict]:
        """为每个 chunk 附加元数据: page, page_end, section_path, chunk_index

        根据 chunk 的起始和结束偏移，通过二分查找匹配所属页码和章节信息。

        Args:
            chunks: chunk_text() 返回的 [{id, text, start, end}, ...]
            page_boundaries: [(start_offset, page_num), ...] 每页起始位置
            section_titles: [(offset, title, level), ...] 章节标题信息

        Returns:
            enriched chunks with 'metadata' dict，包含:
            - page: int - 起始页码
            - page_end: int - 结束页码（跨页时）
            - section_path: str - 章节路径（如 "第一章 > 1.1 背景"）
            - chunk_index: int - 在文档中的序号

        注意:
            - 使用二分查找提高性能（O(log n) vs O(n)）
            - 章节路径构建时保留标题层级关系
        """
        import bisect

        # 预处理页码边界用于二分查找
        if page_boundaries:
            boundary_offsets = [b[0] for b in page_boundaries]
            boundary_pages = [b[1] for b in page_boundaries]
        else:
            boundary_offsets = []
            boundary_pages = []

        # 预处理章节标题
        title_offsets = [t[0] for t in section_titles]

        for i, chunk in enumerate(chunks):
            metadata = {}
            start = chunk.get('start', 0)
            end = chunk.get('end', start + len(chunk.get('text', '')))

            # 页码
            if boundary_offsets:
                idx = bisect.bisect_right(boundary_offsets, start) - 1
                if idx >= 0:
                    metadata['page'] = boundary_pages[idx]
                # 结束页
                idx_end = bisect.bisect_right(boundary_offsets, end - 1) - 1
                if idx_end >= 0 and boundary_pages[idx_end] != metadata.get('page'):
                    metadata['page_end'] = boundary_pages[idx_end]

            # 章节路径
            if title_offsets:
                # 找到 chunk 起始位置之前的所有标题，构建层级路径
                title_idx = bisect.bisect_right(title_offsets, start) - 1
                if title_idx >= 0:
                    # 向前回溯构建完整路径
                    current_levels = {}
                    for j in range(title_idx + 1):
                        _, title_text, level = section_titles[j]
                        # 清除同级及以下
                        for lvl in list(current_levels.keys()):
                            if lvl >= level:
                                del current_levels[lvl]
                        current_levels[level] = title_text
                    section_path = [current_levels[k] for k in sorted(current_levels.keys())]
                    if section_path:
                        metadata['section_path'] = section_path

            # chunk 位置
            metadata['chunk_index'] = i
            metadata['char_start'] = start
            metadata['char_end'] = end

            chunk['metadata'] = metadata

        return chunks

    async def _extract_text(self, item: dict) -> str:
        """根据条目类型提取文本"""
        item_type = item.get('type', 'file')

        if item_type == 'note':
            return item.get('content', '')

        if item_type == 'url':
            return await self._extract_url_text(item.get('content', ''))

        # 文件类型
        file_path = item.get('file_path', '')
        if not file_path or not Path(file_path).exists():
            return ''

        mime = item.get('mime_type', '') or ''
        filename = item.get('filename', '') or ''

        # PDF
        if 'pdf' in mime or filename.lower().endswith('.pdf'):
            return await self._extract_pdf_text(Path(file_path))

        # DOCX
        if filename.lower().endswith('.docx') or 'wordprocessingml' in mime:
            return await self._extract_docx_text(Path(file_path))

        # PPTX
        if filename.lower().endswith('.pptx') or 'presentationml' in mime:
            return await self._extract_pptx_text(Path(file_path))

        # XLSX
        if filename.lower().endswith('.xlsx') or 'spreadsheetml' in mime:
            return await self._extract_xlsx_text(Path(file_path))

        # EPUB
        if filename.lower().endswith('.epub') or 'epub' in mime:
            return await self._extract_epub_text(Path(file_path))

        # HTML
        if filename.lower().endswith(('.html', '.htm')) or 'text/html' in mime:
            return await self._extract_html_text(Path(file_path))

        # 纯文本 / Markdown / CSV 等
        if Path(filename or file_path).suffix.lower() in _TEXT_EXTENSIONS:
            try:
                return Path(file_path).read_text(encoding='utf-8', errors='replace')
            except Exception as e:
                logger.warning(f"[KB] 读取文本文件失败: {e}")
                return ''

        # 尝试用 document_parser 解析
        try:
            from src.services.document_parser import get_document_parser
            parser = get_document_parser()
            doc = await parser.parse_pdf(file_path, strategy='auto')
            return doc.full_text
        except Exception as e:
            logger.warning(f"[KB] document_parser 失败: {e}")
            return ''

    async def _extract_docx_text(self, path: Path) -> str:
        """提取 DOCX 文本"""
        try:
            from docx import Document
            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception as e:
            logger.warning(f"[KB] DOCX 提取失败: {e}")
            return ''

    async def _extract_pptx_text(self, path: Path) -> str:
        """提取 PPTX 文本"""
        try:
            from pptx import Presentation
            prs = Presentation(str(path))
            texts = []
            for i, slide in enumerate(prs.slides, 1):
                slide_texts = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for para in shape.text_frame.paragraphs:
                            if para.text.strip():
                                slide_texts.append(para.text)
                if slide_texts:
                    texts.append(f"--- Slide {i} ---\n" + "\n".join(slide_texts))
            return "\n\n".join(texts)
        except Exception as e:
            logger.warning(f"[KB] PPTX 提取失败: {e}")
            return ''

    async def _extract_xlsx_text(self, path: Path) -> str:
        """提取 XLSX 文本"""
        try:
            from openpyxl import load_workbook
            wb = load_workbook(str(path), read_only=True, data_only=True)
            texts = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows = []
                for row in ws.iter_rows(values_only=True):
                    cells = [str(c) if c is not None else '' for c in row]
                    if any(cells):
                        rows.append("\t".join(cells))
                if rows:
                    texts.append(f"--- {sheet_name} ---\n" + "\n".join(rows))
            wb.close()
            return "\n\n".join(texts)
        except Exception as e:
            logger.warning(f"[KB] XLSX 提取失败: {e}")
            return ''

    async def _extract_epub_text(self, path: Path) -> str:
        """提取 EPUB 文本"""
        try:
            import ebooklib
            from ebooklib import epub
            from bs4 import BeautifulSoup

            book = epub.read_epub(str(path), options={'ignore_ncx': True})
            texts = []
            for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
                html_content = item.get_content().decode('utf-8', errors='replace')
                soup = BeautifulSoup(html_content, 'html.parser')
                for tag in soup(['script', 'style', 'nav', 'footer', 'header']):
                    tag.decompose()
                text = soup.get_text(separator='\n', strip=True)
                if text.strip():
                    texts.append(text)
            return "\n\n".join(texts)
        except Exception as e:
            logger.warning(f"[KB] EPUB 提取失败: {e}")
            return ''

    async def _extract_html_text(self, path: Path) -> str:
        """提取 HTML 文件文本"""
        try:
            from bs4 import BeautifulSoup

            html = path.read_text(encoding='utf-8', errors='replace')
            soup = BeautifulSoup(html, 'html.parser')
            for tag in soup(['script', 'style', 'nav', 'footer', 'header']):
                tag.decompose()
            return soup.get_text(separator='\n', strip=True)
        except Exception as e:
            logger.warning(f"[KB] HTML 提取失败: {e}")
            return ''

    async def _extract_pdf_text(self, pdf_path: Path) -> str:
        """提取 PDF 文本"""
        # 优先 pdfplumber
        try:
            import pdfplumber
            texts = []
            with pdfplumber.open(str(pdf_path)) as doc:
                for page in doc.pages:
                    t = page.extract_text()
                    if t and t.strip():
                        texts.append(t)
            if texts:
                return "\n\n".join(texts)
        except Exception as e:
            logger.debug(f"[KB] pdfplumber 失败: {e}")

        # 降级 PyMuPDF
        try:
            import fitz
            doc = fitz.open(str(pdf_path))
            texts = []
            for page in doc:
                t = page.get_text()
                if t.strip():
                    texts.append(t)
            doc.close()
            return "\n\n".join(texts)
        except Exception as e:
            logger.warning(f"[KB] PyMuPDF 失败: {e}")
            return ''

    async def _extract_url_text(self, url: str) -> str:
        """提取 URL 文本内容"""
        try:
            import httpx
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                html = resp.text

            # 简单 HTML → 纯文本
            try:
                from bs4 import BeautifulSoup
                soup = BeautifulSoup(html, 'html.parser')
                # 移除 script/style
                for tag in soup(['script', 'style', 'nav', 'footer', 'header']):
                    tag.decompose()
                return soup.get_text(separator='\n', strip=True)
            except ImportError:
                import re
                text = re.sub(r'<[^>]+>', ' ', html)
                text = re.sub(r'\s+', ' ', text)
                return text.strip()
        except Exception as e:
            logger.warning(f"[KB] URL 抓取失败: {url}, error={e}")
            return ''

    # ================================================================
    # 内部: 向量索引管理
    # ================================================================

    def _get_or_build_index(self, base_id: str):
        """获取或从 DB 构建向量索引（LRU 缓存，线程安全）

        根据知识库配置的 vector_backend 选择 FAISS 或 Qdrant 后端。
        首次访问或失效时，从 SQLite 对齐 Qdrant，覆盖切换与增量更新。
        并发 miss 时经 per-base 构建锁串行化，避免重复构建（构建重活在字典锁外）。
        """
        with self._cache_lock:
            if base_id in self._index_cache:
                self._index_cache.move_to_end(base_id)
                return self._index_cache[base_id]

        with self._get_build_lock(base_id):
            # 双重检查：等锁期间可能已被其他线程构建
            with self._cache_lock:
                if base_id in self._index_cache:
                    self._index_cache.move_to_end(base_id)
                    return self._index_cache[base_id]

            index = self._build_index(base_id)

            with self._cache_lock:
                # LRU 驱逐（淘汰最旧的）
                if len(self._index_cache) >= self._MAX_CACHE:
                    oldest_key = next(iter(self._index_cache))
                    del self._index_cache[oldest_key]
                    logger.info(f"[KB] 向量索引缓存已满，淘汰: {oldest_key}")
                self._index_cache[base_id] = index
                logger.debug(f"[KB] 索引缓存: {base_id}, 缓存大小={len(self._index_cache)}/{self._MAX_CACHE}")
            return index

    def _build_index(self, base_id: str):
        """实际构建索引（重活，调用方需持有 per-base 构建锁）"""
        kb = self.db.get_knowledge_base(base_id)
        embedding_svc = self._get_embedding_for_kb(base_id)
        dimension = embedding_svc.dimension
        vector_backend = (kb.get('vector_backend', 'faiss') if kb else 'faiss').lower()

        def chunks():
            for chunk in self.db.get_knowledge_chunks(base_id):
                if not chunk.get("embedding"):
                    continue
                vector = np.frombuffer(chunk["embedding"], dtype=np.float32)
                if len(vector) == dimension:
                    yield chunk["id"], vector, {
                        "item_id": chunk["item_id"], "content": chunk["content"],
                        "page": chunk.get("page"), "metadata_json": chunk.get("metadata_json", "{}"),
                    }

        if vector_backend == 'qdrant':
            qdrant_url = (kb.get('qdrant_url', '') if kb else '') or ''
            qdrant_api_key = (kb.get('qdrant_api_key', '') if kb else '') or ''
            index = QdrantVectorIndex(
                dimension=dimension,
                collection_name=base_id,
                qdrant_url=qdrant_url or None,
                qdrant_api_key=qdrant_api_key or None,
            )
            index.sync_chunks(chunks())
            logger.info(f"[KB] Qdrant 索引: base={base_id}, vectors={len(index)}")
        else:
            # FAISS 后端：从 DB 加载 chunks 重建索引
            index = VectorIndex(dimension, index_type=kb.get('index_type', 'auto') if kb else 'auto')

            for chunk_id, vector, data in chunks():
                index.add(chunk_id, vector, data)
            logger.info(f"[KB] FAISS 索引构建: base={base_id}, vectors={len(index)}")

        return index

    def _refresh_base_stats(self, base_id: str) -> None:
        """刷新知识库统计数据"""
        items = self.db.get_knowledge_items(base_id)
        doc_count = len(items)
        total_chunks = self.db.count_knowledge_chunks(base_id)
        self.db.update_knowledge_base(base_id, {
            'document_count': doc_count,
            'total_chunks': total_chunks,
        })

    async def _process_item_incremental(self, base_id: str, item_id: str) -> None:
        """增量处理文档: 只重新 embedding 变化的 chunks，保留未变化的"""
        try:
            self.db.update_knowledge_item(item_id, {'status': 'processing', 'progress': 0.1})
            self._notify_progress(item_id)

            item = self.db.get_knowledge_item(item_id)
            if not item:
                return

            kb = self.db.get_knowledge_base(base_id)
            chunk_size = kb.get('chunk_size', 500) if kb else 500
            chunk_overlap = kb.get('chunk_overlap', 50) if kb else 50
            chunk_method = kb.get('chunk_method', 'recursive') if kb else 'recursive'

            # Step 1: 提取文本
            extract_result = await self._extract_text_with_metadata(item)
            text = extract_result['text']
            page_boundaries = extract_result.get('page_boundaries', [])
            section_titles = extract_result.get('section_titles', [])

            if not text.strip():
                self.db.update_knowledge_item(item_id, {
                    'status': 'error', 'error': '无法提取文本内容',
                })
                self._notify_progress(item_id)
                return

            self.db.update_knowledge_item(item_id, {'content': text, 'progress': 0.3})
            self._notify_progress(item_id)

            # Step 2: 分块
            embedding_svc = self._get_embedding_for_kb(base_id) if chunk_method == 'semantic' else None
            chunks = chunk_text(text, chunk_size=chunk_size, overlap=chunk_overlap, method=chunk_method, embedding_service=embedding_svc)
            if not chunks:
                self.db.update_knowledge_item(item_id, {
                    'status': 'error', 'error': '分块结果为空',
                })
                self._notify_progress(item_id)
                return

            chunks = self._enrich_chunks_metadata(chunks, page_boundaries, section_titles)

            self.db.update_knowledge_item(item_id, {'progress': 0.4})
            self._notify_progress(item_id)

            # Step 3: 计算新 chunks 的 content_hash
            new_hashes = {}  # hash -> chunk
            for chunk in chunks:
                h = hashlib.md5(chunk['text'].encode()).hexdigest()
                new_hashes[h] = chunk

            # Step 4: 获取旧 chunks 的 hash
            old_chunks = self.db.get_knowledge_chunks_by_item(item_id)
            old_hash_map = {}  # hash -> chunk_record
            for oc in old_chunks:
                h = oc.get('content_hash') or hashlib.md5(oc['content'].encode()).hexdigest()
                old_hash_map[h] = oc

            # Step 5: 差量计算
            new_hash_set = set(new_hashes.keys())
            old_hash_set = set(old_hash_map.keys())

            to_add_hashes = new_hash_set - old_hash_set
            to_remove_hashes = old_hash_set - new_hash_set
            unchanged_hashes = new_hash_set & old_hash_set

            logger.info(
                f"[KB] 增量更新统计: item={item_id}, "
                f"+{len(to_add_hashes)} -{len(to_remove_hashes)} ={len(unchanged_hashes)}"
            )

            self.db.update_knowledge_item(item_id, {'progress': 0.5})
            self._notify_progress(item_id)

            # Step 6: 删除变化的旧 chunks
            if to_remove_hashes:
                ids_to_remove = [old_hash_map[h]['id'] for h in to_remove_hashes]
                self.db.delete_knowledge_chunks_by_ids(ids_to_remove)

            # Step 7: Embedding 新 chunks
            if to_add_hashes:
                to_add_chunks = [new_hashes[h] for h in to_add_hashes]
                texts_to_embed = [c['text'] for c in to_add_chunks]
                loop = asyncio.get_event_loop()
                embedding_svc = self._get_embedding_for_kb(base_id)
                embeddings = await loop.run_in_executor(None, embedding_svc.embed_batch, texts_to_embed)

                self.db.update_knowledge_item(item_id, {'progress': 0.8})
                self._notify_progress(item_id)

                # 生成新的 chunk ID（使用 uuid 避免与旧 ID 冲突）
                now = datetime.now().isoformat()
                chunk_records = []
                for i, (chunk, emb) in enumerate(zip(to_add_chunks, embeddings)):
                    metadata = chunk.get('metadata', {})
                    content_hash = hashlib.md5(chunk['text'].encode()).hexdigest()
                    chunk_records.append({
                        'id': f"{item_id}_ic{uuid.uuid4().hex[:8]}",
                        'item_id': item_id,
                        'base_id': base_id,
                        'chunk_index': i,
                        'content': chunk['text'],
                        'content_hash': content_hash,
                        'embedding': emb.astype(np.float32).tobytes() if emb is not None else None,
                        'page': metadata.get('page'),
                        'metadata_json': json.dumps(metadata, ensure_ascii=False) if metadata else '{}',
                        'created_at': now,
                    })
                self.db.add_knowledge_chunks(chunk_records)

            # Step 8: 更新统计
            total_chunks = len(unchanged_hashes) + len(to_add_hashes)
            incremental_stats = {
                'added': len(to_add_hashes),
                'removed': len(to_remove_hashes),
                'unchanged': len(unchanged_hashes),
            }
            # 将增量统计存入 item 的 metadata_json
            existing_meta = json.loads(item.get('metadata_json', '{}') or '{}')
            existing_meta['last_incremental'] = incremental_stats
            self.db.update_knowledge_item(item_id, {
                'status': 'completed',
                'progress': 1.0,
                'chunk_count': total_chunks,
                'metadata_json': json.dumps(existing_meta, ensure_ascii=False),
            })
            self._notify_progress(item_id)
            self._refresh_base_stats(base_id)

            # 清除索引缓存
            self._invalidate_caches(base_id)

            logger.info(
                f"[KB] 增量处理完成: item={item_id}, "
                f"+{len(to_add_hashes)} -{len(to_remove_hashes)} ={len(unchanged_hashes)}"
            )

        except Exception as e:
            logger.error(f"[KB] 增量处理失败: item={item_id}, error={e}", exc_info=True)
            self.db.update_knowledge_item(item_id, {
                'status': 'error',
                'error': str(e)[:500],
            })
            self._notify_progress(item_id)

    async def reprocess_item(self, base_id: str, item_id: str) -> bool:
        """重新处理文档（增量更新）：对已完成的文档重新解析分块，只更新变化部分"""
        item = self.db.get_knowledge_item(item_id)
        if not item or item.get('base_id') != base_id:
            return False

        # 如果已有 chunks，走增量路径；否则走全量路径
        existing_chunks = self.db.get_knowledge_chunks_by_item(item_id)
        use_incremental = len(existing_chunks) > 0

        # 重置状态
        self.db.update_knowledge_item(item_id, {
            'status': 'pending',
            'progress': 0,
            'error': None,
        })

        # 清除索引缓存
        self._invalidate_caches(base_id)

        if use_incremental:
            coro = self._process_item_incremental(base_id, item_id)
        else:
            coro = self._process_item(base_id, item_id)

        await self._processing_queue.submit(
            coro,
            file_size=item.get('file_size', 0) or 0,
        )
        logger.info(f"[KB] 重新处理: item={item_id}, base={base_id}, incremental={use_incremental}")
        return True

    async def retry_item(self, base_id: str, item_id: str) -> bool:
        """手动重试失败的条目：重置状态、retry_count，删除旧 chunks 并重新处理"""
        item = self.db.get_knowledge_item(item_id)
        if not item or item.get('base_id') != base_id:
            return False
        if item.get('status') not in ('error', 'failed'):
            return False

        # 删除旧的 chunks（如果有残留）
        self.db.delete_knowledge_chunks_by_item(item_id)

        # 重置状态
        self.db.update_knowledge_item(item_id, {
            'status': 'pending',
            'progress': 0,
            'error': None,
            'retry_count': 0,
            'chunk_count': 0,
        })

        # 清除索引缓存
        self._invalidate_caches(base_id)

        # 重新入队
        await self._processing_queue.submit(
            self._process_item(base_id, item_id),
            file_size=item.get('file_size', 0) or 0,
        )
        logger.info(f"[KB] 手动重试: item={item_id}, base={base_id}")
        return True

# ============================================================================
# 全局单例
# ============================================================================

_service: Optional[KnowledgeBaseService] = None


def get_knowledge_base_service() -> KnowledgeBaseService:
    """获取知识库服务单例"""
    global _service
    if _service is None:
        _service = KnowledgeBaseService()
    return _service


def close_knowledge_base_service() -> None:
    global _service
    if _service is not None:
        _service.close()
        _service = None
