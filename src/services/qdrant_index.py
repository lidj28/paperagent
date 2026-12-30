"""Qdrant 向量索引后端

兼容 VectorIndex 接口，使用 qdrant-client 库。
支持嵌入式模式（无需 Docker）和远程模式。
"""

import hashlib
import logging
import threading
import uuid
from typing import Optional
from weakref import WeakValueDictionary

import numpy as np

from src.config import get_settings

logger = logging.getLogger(__name__)

# 嵌入式 Qdrant 对目录加独占锁。多个知识库及并发重建必须共享同一个客户端。
_local_clients = WeakValueDictionary()
_local_lock = threading.Lock()


class QdrantVectorIndex:
    """基于 Qdrant 的向量索引

    兼容 VectorIndex 的接口：add, add_batch, search, get_item, remove, __len__

    Qdrant 自行管理索引类型（HNSW），无需手动选择 flat/hnsw/auto。
    数据持久化在 Qdrant 中，无需从 DB 重建索引。
    """

    def __init__(
        self,
        dimension: int,
        collection_name: str,
        qdrant_url: Optional[str] = None,
        qdrant_api_key: Optional[str] = None,
    ):
        self.dimension = dimension
        self.collection_name = collection_name
        self._count: Optional[int] = None
        self._documents: Optional[dict[str, dict]] = None
        self._storage_path: Optional[str] = None

        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        if qdrant_url:
            # 远程模式
            self._client = QdrantClient(
                url=qdrant_url,
                api_key=qdrant_api_key or None,
                timeout=30,
            )
            logger.info(f"[Qdrant] 远程模式: collection={collection_name}")
        else:
            # 嵌入式模式（本地磁盘持久化）
            storage_path = str((get_settings().data_dir / "qdrant_storage").resolve())
            self._storage_path = storage_path
            with _local_lock:
                self._client = _local_clients.get(storage_path)
                if self._client is None:
                    self._client = QdrantClient(path=storage_path)
                    _local_clients[storage_path] = self._client
            logger.info(f"[Qdrant] 嵌入式模式: path={storage_path}, collection={collection_name}")

        # 确保 collection 存在
        if not self._client.collection_exists(collection_name):
            self._client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(
                    size=dimension,
                    distance=Distance.COSINE,
                ),
            )
            logger.info(f"[Qdrant] 创建 collection: {collection_name}, dim={dimension}")

    def close_for_shutdown(self) -> None:
        """应用退出时释放目录锁。单个知识库失效时不能关闭共用连接。"""
        if self._storage_path is None:
            self._client.close()
            return
        with _local_lock:
            if _local_clients.get(self._storage_path) is self._client:
                self._client.close()
                del _local_clients[self._storage_path]

    def _point_id(self, item_id: str) -> str:
        """将 item_id 转为 Qdrant 兼容的 UUID（确定性）"""
        return str(uuid.uuid5(uuid.NAMESPACE_URL, item_id))

    def add(self, item_id: str, embedding: np.ndarray, data: dict) -> None:
        """添加项到索引"""
        from qdrant_client.models import PointStruct

        point_id = self._point_id(item_id)
        payload = {**data, "_chunk_id": item_id}

        self._client.upsert(
            collection_name=self.collection_name,
            points=[
                PointStruct(
                    id=point_id,
                    vector=embedding.astype(np.float32).tolist(),
                    payload=payload,
                )
            ],
        )
        self._count = None  # 清除计数缓存

    def add_batch(self, items: list[tuple[str, np.ndarray, dict]]) -> None:
        """批量添加"""
        if not items:
            return

        from qdrant_client.models import PointStruct

        points = []
        for item_id, embedding, data in items:
            point_id = self._point_id(item_id)
            payload = {**data, "_chunk_id": item_id}
            points.append(
                PointStruct(
                    id=point_id,
                    vector=embedding.astype(np.float32).tolist(),
                    payload=payload,
                )
            )

        # 分批 upsert（每批最多 100 个）
        batch_size = 100
        for i in range(0, len(points), batch_size):
            self._client.upsert(
                collection_name=self.collection_name,
                points=points[i:i + batch_size],
            )

        self._count = None
        logger.debug(f"[Qdrant] batch upsert: {len(items)} points")

    def sync_chunks(self, items) -> None:
        """Use SQLite as the source of truth. Only send vectors, IDs and revisions to Qdrant."""
        from qdrant_client.models import PointIdsList

        stored = {}
        offset = None
        while True:
            points, offset = self._client.scroll(
                self.collection_name, offset=offset, limit=256, with_vectors=False,
                with_payload=["_chunk_id", "_revision"],
            )
            for point in points:
                payload = point.payload or {}
                if payload.get("_chunk_id"):
                    stored[str(point.id)] = payload.get("_revision")
            if offset is None:
                break

        self._documents = {}
        batch = []
        for chunk_id, vector, data in items:
            self._documents[chunk_id] = data
            revision = hashlib.sha256(vector.tobytes()).hexdigest()
            if stored.pop(self._point_id(chunk_id), None) != revision:
                batch.append((chunk_id, vector, {"_revision": revision}))
                if len(batch) == 100:
                    self.add_batch(batch)
                    batch.clear()
        self.add_batch(batch)
        if stored:
            self._client.delete(
                self.collection_name, points_selector=PointIdsList(points=list(stored))
            )
            self._count = None

    def search(
        self,
        query_embedding: np.ndarray,
        top_k: int = 5,
        filters: Optional[dict] = None,
    ) -> list[tuple[str, float]]:
        """搜索最相似的项

        Args:
            query_embedding: 查询向量
            top_k: 返回数量
            filters: Qdrant payload filter（可选）

        Returns:
            [(item_id, score), ...]
        """
        from qdrant_client.models import Filter, FieldCondition, MatchValue

        query_filter = None
        if filters:
            conditions = []
            for key, value in filters.items():
                conditions.append(FieldCondition(key=key, match=MatchValue(value=value)))
            query_filter = Filter(must=conditions)

        results = self._client.query_points(
            collection_name=self.collection_name,
            query=query_embedding.astype(np.float32).tolist(),
            limit=top_k,
            query_filter=query_filter,
        )

        output = []
        for point in results.points:
            item_id = point.payload.get("_chunk_id") or point.payload.get("item_id", "")
            if self._documents is not None and item_id not in self._documents:
                continue
            output.append((item_id, float(point.score)))

        return output

    def remove(self, item_id: str) -> None:
        """删除项"""
        from qdrant_client.models import PointIdsList

        point_id = self._point_id(item_id)
        self._client.delete(
            collection_name=self.collection_name,
            points_selector=PointIdsList(points=[point_id]),
        )
        self._count = None

    def get_item(self, item_id: str) -> Optional[dict]:
        """获取项数据"""
        if self._documents is not None:
            return self._documents.get(item_id)
        point_id = self._point_id(item_id)
        try:
            points = self._client.retrieve(
                collection_name=self.collection_name,
                ids=[point_id],
                with_payload=True,
                with_vectors=False,
            )
            if points:
                payload = dict(points[0].payload)
                payload.pop("_chunk_id", None)
                return payload
        except Exception:
            pass
        return None

    @property
    def current_index_type(self) -> str:
        """Qdrant 使用 HNSW，始终返回 'qdrant'"""
        return "qdrant"

    def __len__(self) -> int:
        if self._count is None:
            try:
                info = self._client.get_collection(self.collection_name)
                self._count = info.points_count or 0
            except Exception:
                self._count = 0
        return self._count

    def delete_collection(self) -> None:
        """删除整个 collection"""
        try:
            self._client.delete_collection(self.collection_name)
            logger.info(f"[Qdrant] 删除 collection: {self.collection_name}")
        except Exception as e:
            logger.warning(f"[Qdrant] 删除 collection 失败: {e}")
