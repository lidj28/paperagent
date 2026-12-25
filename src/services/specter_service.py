"""SPECTER2 Embedding 服务 - 论文向量相似度计算与缓存

使用 Semantic Scholar API 获取预计算的 SPECTER2 embedding（768d），
缓存到本地 SQLite，支持相似度计算和最近邻搜索。

设计依据：
- SPECTER2 (Allen AI, 2023) 是学术论文专用多任务 embedding
- 直接通过 S2 API 获取预计算 embedding，无需本地模型
- 缓存到 paper_embeddings 表避免重复请求
"""

import json
import logging
import math
import sqlite3
import struct
from typing import Optional

from src.tools.academic_db import get_paper_details_s2

logger = logging.getLogger(__name__)


class SpecterService:
    """SPECTER2 论文 embedding 服务"""

    EMBEDDING_DIM = 768  # SPECTER2 维度

    def __init__(self, db):
        """
        Args:
            db: DatabaseService 实例
        """
        self.db = db

    # =========================================================================
    # Embedding 获取与缓存
    # =========================================================================

    async def get_embedding(self, paper_id: str) -> Optional[list[float]]:
        """获取论文 SPECTER2 embedding，优先从缓存读取

        Args:
            paper_id: 论文 ID（S2 ID, DOI, arXiv ID 等）

        Returns:
            768 维 float 向量，或 None
        """
        # 先查缓存
        cached = self._load_from_cache(paper_id)
        if cached is not None:
            return cached

        # 从 S2 API 获取
        details = await get_paper_details_s2(paper_id)
        if not details or not details.get("embedding"):
            logger.debug(f"No embedding available for paper {paper_id}")
            return None

        embedding = details["embedding"]

        # 缓存
        self._save_to_cache(paper_id, embedding)

        return embedding

    async def batch_embeddings(
        self, paper_ids: list[str]
    ) -> dict[str, list[float]]:
        """批量获取 embedding

        Args:
            paper_ids: 论文 ID 列表

        Returns:
            {paper_id: embedding} 字典
        """
        results = {}
        for pid in paper_ids:
            emb = await self.get_embedding(pid)
            if emb is not None:
                results[pid] = emb
        return results

    # =========================================================================
    # 相似度计算
    # =========================================================================

    async def compute_similarity(
        self, paper_id_a: str, paper_id_b: str
    ) -> Optional[float]:
        """计算两篇论文的余弦相似度

        Returns:
            0-1 相似度分数，或 None（无法获取 embedding）
        """
        emb_a = await self.get_embedding(paper_id_a)
        emb_b = await self.get_embedding(paper_id_b)

        if emb_a is None or emb_b is None:
            return None

        return self._cosine_similarity(emb_a, emb_b)

    async def find_nearest(
        self,
        query_embedding: list[float],
        top_k: int = 10,
        exclude_ids: Optional[set[str]] = None,
    ) -> list[tuple[str, float]]:
        """在本地缓存中找最近邻

        Args:
            query_embedding: 查询向量
            top_k: 返回数量
            exclude_ids: 排除的论文 ID

        Returns:
            [(paper_id, similarity)] 按相似度降序
        """
        exclude_ids = exclude_ids or set()

        # 加载所有缓存的 embedding
        all_embeddings = self._load_all_cached()

        scored = []
        for pid, emb in all_embeddings.items():
            if pid in exclude_ids:
                continue
            sim = self._cosine_similarity(query_embedding, emb)
            scored.append((pid, sim))

        # 按相似度降序排序
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    async def find_similar_papers(
        self, paper_id: str, top_k: int = 10
    ) -> list[tuple[str, float]]:
        """查找与指定论文最相似的论文

        Args:
            paper_id: 目标论文 ID
            top_k: 返回数量

        Returns:
            [(paper_id, similarity)]
        """
        emb = await self.get_embedding(paper_id)
        if emb is None:
            return []

        return await self.find_nearest(emb, top_k=top_k, exclude_ids={paper_id})

    # =========================================================================
    # 缓存操作
    # =========================================================================

    def _load_from_cache(self, paper_id: str) -> Optional[list[float]]:
        """从 SQLite 缓存加载 embedding"""
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                row = conn.execute(
                    "SELECT embedding FROM paper_embeddings WHERE paper_id = ?",
                    (paper_id,),
                ).fetchone()

            if row and row[0]:
                return self._bytes_to_vector(row[0])
        except Exception as e:
            logger.debug(f"Cache load error for {paper_id}: {e}")

        return None

    def _save_to_cache(self, paper_id: str, embedding: list[float]):
        """保存 embedding 到 SQLite 缓存"""
        from datetime import datetime

        try:
            blob = self._vector_to_bytes(embedding)
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute(
                    """INSERT OR REPLACE INTO paper_embeddings
                       (paper_id, embedding, model_version, created_at)
                       VALUES (?, ?, 'specter2', ?)""",
                    (paper_id, blob, datetime.now().isoformat()),
                )
                conn.commit()
        except Exception as e:
            logger.error(f"Cache save error for {paper_id}: {e}")

    def cached_embeddings(self, paper_ids: list[str]) -> dict[str, list[float]]:
        """批量读取本地已缓存的 embedding（单条 SQL IN，不打网络）

        用于推荐等延迟敏感路径：缓存未命中的论文直接跳过，
        网络补齐交给分析管道的 prefetch。
        """
        result: dict[str, list[float]] = {}
        if not paper_ids:
            return result
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                placeholders = ",".join("?" for _ in paper_ids)
                rows = conn.execute(
                    f"SELECT paper_id, embedding FROM paper_embeddings "
                    f"WHERE paper_id IN ({placeholders})",
                    list(paper_ids),
                ).fetchall()
            for pid, blob in rows:
                if blob:
                    result[pid] = self._bytes_to_vector(blob)
        except Exception as e:
            logger.debug(f"Bulk cache load error: {e}")
        return result

    def _load_all_cached(self) -> dict[str, list[float]]:
        """加载所有缓存的 embedding"""
        result = {}
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                rows = conn.execute(
                    "SELECT paper_id, embedding FROM paper_embeddings"
                ).fetchall()

            for pid, blob in rows:
                if blob:
                    result[pid] = self._bytes_to_vector(blob)
        except Exception as e:
            logger.error(f"Failed to load cached embeddings: {e}")

        return result

    def get_cache_stats(self) -> dict:
        """获取缓存统计"""
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                count = conn.execute(
                    "SELECT COUNT(*) FROM paper_embeddings"
                ).fetchone()[0]
            return {"cached_count": count}
        except Exception:
            return {"cached_count": 0}

    # =========================================================================
    # 向量工具函数
    # =========================================================================

    @staticmethod
    def _cosine_similarity(a: list[float], b: list[float]) -> float:
        """余弦相似度"""
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))

        if norm_a == 0 or norm_b == 0:
            return 0.0

        return dot / (norm_a * norm_b)

    @staticmethod
    def _vector_to_bytes(vector: list[float]) -> bytes:
        """将 float 向量序列化为 bytes（紧凑存储）"""
        return struct.pack(f"{len(vector)}f", *vector)

    @staticmethod
    def _bytes_to_vector(data: bytes) -> list[float]:
        """从 bytes 反序列化为 float 向量"""
        count = len(data) // 4  # float32 = 4 bytes
        return list(struct.unpack(f"{count}f", data))
