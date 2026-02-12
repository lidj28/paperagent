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
import uuid
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from src.config import get_settings
from src.services.database import get_database
from src.services.rag import EmbeddingService, VectorIndex, get_embedding_service
from src.services.pdf_chat import chunk_text

logger = logging.getLogger(__name__)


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
        self._index_cache: dict[str, VectorIndex] = {}
        # BM25 缓存  base_id -> (bm25_index, corpus_ids)
        self._bm25_cache: dict[str, tuple] = {}
        self._MAX_CACHE = 10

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
            self._index_cache.pop(base_id, None)
            self._bm25_cache.pop(base_id, None)
            logger.info(f"[KB] 更新知识库: id={base_id}")
        return ok

    def delete_knowledge_base(self, base_id: str) -> bool:
        """删除知识库（含所有文档和文件）"""
        # 清除索引缓存
        self._index_cache.pop(base_id, None)
        self._bm25_cache.pop(base_id, None)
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

        # 后台处理
        asyncio.create_task(self._process_item(base_id, item_id))
        return item_data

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
        asyncio.create_task(self._process_item(base_id, item_id))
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
        asyncio.create_task(self._process_item(base_id, item_id))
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
        self._index_cache.pop(base_id, None)
        self._bm25_cache.pop(base_id, None)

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
        keyword_weight: float = 0.3,
        semantic_weight: float = 0.7,
    ) -> list[dict]:
        """混合搜索（BM25 关键词 + 向量语义，加权融合）

        Args:
            base_id: 知识库 ID
            query: 查询文本
            top_k: 返回数量（None 使用知识库配置）
            threshold: 相似度阈值（None 使用知识库配置）
            keyword_weight: BM25 关键词搜索权重
            semantic_weight: 语义向量搜索权重

        Returns:
            搜索结果列表 [{chunk_id, item_id, source_name, content, score, page, metadata}]
        """
        kb = self.db.get_knowledge_base(base_id)
        if not kb:
            return []

        top_k = top_k or kb.get('top_k', 5)
        threshold = threshold if threshold is not None else kb.get('threshold', 0.5)

        index = self._get_or_build_index(base_id)
        if len(index) == 0:
            return []

        fetch_k = top_k * 3  # fetch more candidates for fusion

        # 1. Semantic (vector) search
        query_embedding = self.embedding.embed_text(query)
        semantic_raw = index.search(query_embedding, fetch_k)

        # Normalize semantic scores to [0, 1]
        semantic_results: dict[str, float] = {}
        if semantic_raw:
            max_sem = max(s for _, s in semantic_raw) or 1.0
            min_sem = min(s for _, s in semantic_raw)
            denom = (max_sem - min_sem) if max_sem > min_sem else 1.0
            for chunk_id, score in semantic_raw:
                semantic_results[chunk_id] = (score - min_sem) / denom

        # 2. BM25 keyword search
        keyword_results: dict[str, float] = {}
        if keyword_weight > 0:
            keyword_results = self._bm25_search(base_id, query, fetch_k)

        # 3. Fuse scores
        all_ids = set(semantic_results.keys()) | set(keyword_results.keys())
        fused: list[tuple[str, float]] = []
        for chunk_id in all_ids:
            sem = semantic_results.get(chunk_id, 0.0)
            kw = keyword_results.get(chunk_id, 0.0)
            score = semantic_weight * sem + keyword_weight * kw
            if score >= threshold:
                fused.append((chunk_id, score))

        fused.sort(key=lambda x: x[1], reverse=True)

        # 4. Optional MMR reranking for diversity
        rerank = kb.get('rerank_strategy', 'none')
        if rerank == 'mmr' and len(fused) > top_k:
            fused = self._mmr_rerank(query_embedding, index, fused, top_k)

        fused = fused[:top_k]

        # 5. Build item_id -> source_name lookup
        item_ids = set()
        for chunk_id, _ in fused:
            chunk_data = index.get_item(chunk_id)
            if chunk_data:
                item_ids.add(chunk_data.get('item_id', ''))
        item_name_map = self._get_item_names(item_ids)

        # 6. Build results
        results = []
        for chunk_id, score in fused:
            chunk_data = index.get_item(chunk_id)
            if not chunk_data:
                continue
            item_id = chunk_data.get('item_id', '')
            results.append({
                'chunk_id': chunk_id,
                'item_id': item_id,
                'source_name': item_name_map.get(item_id, ''),
                'content': chunk_data.get('content', ''),
                'score': round(float(score), 4),
                'page': chunk_data.get('page'),
                'metadata': json.loads(chunk_data.get('metadata_json', '{}')),
            })

        logger.info(f"[KB] 混合搜索: base={base_id}, query={query[:40]}..., "
                     f"sem={len(semantic_results)}, kw={len(keyword_results)}, results={len(results)}")
        return results

    # ================================================================
    # 内部: BM25 / 混合搜索辅助
    # ================================================================

    def _get_or_build_bm25(self, base_id: str):
        """获取或构建 BM25 索引（懒加载，缓存）

        Returns:
            (bm25_index_or_"fallback", corpus_ids: list[str])
        """
        if base_id in self._bm25_cache:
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
            result = (None, [])
            self._bm25_cache[base_id] = result
            return result

        try:
            from rank_bm25 import BM25Okapi
            import jieba
            tokenized = [list(jieba.cut(doc)) for doc in corpus]
            bm25 = BM25Okapi(tokenized)
        except ImportError:
            # Fallback: simple word overlap
            bm25 = "fallback"

        result = (bm25, corpus_ids, corpus)
        # LRU eviction
        if len(self._bm25_cache) >= self._MAX_CACHE:
            oldest = next(iter(self._bm25_cache))
            del self._bm25_cache[oldest]
        self._bm25_cache[base_id] = result
        logger.info(f"[KB] BM25索引构建: base={base_id}, docs={len(corpus)}")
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

            item = self.db.get_knowledge_item(item_id)
            if not item:
                return

            kb = self.db.get_knowledge_base(base_id)
            chunk_size = kb.get('chunk_size', 500) if kb else 500
            chunk_overlap = kb.get('chunk_overlap', 50) if kb else 50

            # Step 1: 提取文本
            text = await self._extract_text(item)
            if not text.strip():
                self.db.update_knowledge_item(item_id, {
                    'status': 'error', 'error': '无法提取文本内容',
                })
                return

            self.db.update_knowledge_item(item_id, {'content': text, 'progress': 0.3})

            # Step 2: 分块
            chunks = chunk_text(text, chunk_size=chunk_size, overlap=chunk_overlap)
            if not chunks:
                self.db.update_knowledge_item(item_id, {
                    'status': 'error', 'error': '分块结果为空',
                })
                return

            self.db.update_knowledge_item(item_id, {'progress': 0.5})

            # Step 3: Embedding (在线程池中执行，避免阻塞 event loop)
            texts_to_embed = [c['text'] for c in chunks]
            loop = asyncio.get_event_loop()
            embeddings = await loop.run_in_executor(None, self.embedding.embed_batch, texts_to_embed)
            self.db.update_knowledge_item(item_id, {'progress': 0.8})

            # Step 4: 存储 chunks
            now = datetime.now().isoformat()
            chunk_records = []
            for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
                chunk_records.append({
                    'id': f"{item_id}_c{i}",
                    'item_id': item_id,
                    'base_id': base_id,
                    'chunk_index': i,
                    'content': chunk['text'],
                    'embedding': emb.astype(np.float32).tobytes() if emb is not None else None,
                    'page': chunk.get('page'),
                    'metadata_json': '{}',
                    'created_at': now,
                })

            self.db.add_knowledge_chunks(chunk_records)

            # Step 5: 更新条目和知识库统计
            self.db.update_knowledge_item(item_id, {
                'status': 'completed',
                'progress': 1.0,
                'chunk_count': len(chunk_records),
            })
            self._refresh_base_stats(base_id)

            # 清除索引缓存让下次搜索重建
            self._index_cache.pop(base_id, None)
            self._bm25_cache.pop(base_id, None)

            logger.info(
                f"[KB] 文档处理完成: item={item_id}, chunks={len(chunk_records)}"
            )

        except Exception as e:
            logger.error(f"[KB] 文档处理失败: item={item_id}, error={e}", exc_info=True)
            self.db.update_knowledge_item(item_id, {
                'status': 'error',
                'error': str(e)[:500],
            })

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

        # 纯文本 / Markdown / CSV 等
        if any(ext in filename.lower() for ext in ['.txt', '.md', '.csv', '.json', '.py', '.js']):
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

    def _get_or_build_index(self, base_id: str) -> VectorIndex:
        """获取或从 DB 构建向量索引（LRU 缓存）"""
        if base_id in self._index_cache:
            return self._index_cache[base_id]

        dimension = self.embedding.dimension
        index = VectorIndex(dimension)

        chunks = self.db.get_knowledge_chunks(base_id)
        for chunk in chunks:
            emb_bytes = chunk.get('embedding')
            if not emb_bytes:
                continue
            embedding = np.frombuffer(emb_bytes, dtype=np.float32)
            if len(embedding) != dimension:
                continue
            index.add(chunk['id'], embedding, {
                'item_id': chunk['item_id'],
                'content': chunk['content'],
                'page': chunk.get('page'),
                'metadata_json': chunk.get('metadata_json', '{}'),
            })

        # LRU 驱逐
        if len(self._index_cache) >= self._MAX_CACHE:
            oldest_key = next(iter(self._index_cache))
            del self._index_cache[oldest_key]

        self._index_cache[base_id] = index
        logger.info(f"[KB] 索引构建: base={base_id}, vectors={len(index)}")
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
