"""Qdrant 向量索引后端

兼容 VectorIndex 接口，使用 qdrant-client 库。
支持嵌入式模式（无需 Docker）和远程模式。
"""

import logging
import uuid
from pathlib import Path
from typing import Optional

import numpy as np

from src.config import get_settings

logger = logging.getLogger(__name__)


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

        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        if qdrant_url:
            # 远程模式
            self._client = QdrantClient(
                url=qdrant_url,
                api_key=qdrant_api_key or None,
                timeout=30,
            )
            logger.info(f"[Qdrant] 远程模式: url={qdrant_url}, collection={collection_name}")
        else:
            # 嵌入式模式（本地磁盘持久化）
            storage_path = str(get_settings().data_dir / "qdrant_storage")
            self._client = QdrantClient(path=storage_path)
            logger.info(f"[Qdrant] 嵌入式模式: path={storage_path}, collection={collection_name}")

        # 确保 collection 存在
        try:
            self._client.get_collection(collection_name)
        except Exception:
            self._client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(
                    size=dimension,
                    distance=Distance.COSINE,
                ),
            )
            logger.info(f"[Qdrant] 创建 collection: {collection_name}, dim={dimension}")

    def _point_id(self, item_id: str) -> str:
        """将 item_id 转为 Qdrant 兼容的 UUID（确定性）"""
        return str(uuid.uuid5(uuid.NAMESPACE_URL, item_id))

    def add(self, item_id: str, embedding: np.ndarray, data: dict) -> None:
        """添加项到索引"""
        from qdrant_client.models import PointStruct

        point_id = self._point_id(item_id)
        payload = {"item_id": item_id, **data}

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
            payload = {"item_id": item_id, **data}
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
            item_id = point.payload.get("item_id", "")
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
                payload.pop("item_id", None)  # 移除内部字段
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
