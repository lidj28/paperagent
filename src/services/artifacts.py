"""Artifact Persistence Service

渲染服务：Artifact 持久化与版本管理。

提供：
1. Artifact CRUD 操作（HTML/React/SVG/Mermaid 制品）
2. 版本管理（自动创建版本快照）
3. 按会话/消息查询
"""
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional
from uuid import uuid4

from src.config import get_settings

logger = logging.getLogger(__name__)


class ArtifactService:
    """Artifact 持久化服务"""

    def __init__(self, db_path: Optional[Path] = None):
        settings = get_settings()
        self.db_path = db_path or (settings.data_dir / "paperagent.db")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # ===================== Artifact CRUD =====================

    def create_artifact(
        self,
        session_id: str,
        message_id: str,
        content: str,
        *,
        title: str = "Untitled",
        artifact_type: str = "html",
        metadata: Optional[str] = None,
    ) -> dict:
        """创建新的 Artifact

        Args:
            session_id: 会话ID
            message_id: 消息ID
            content: 制品源码
            title: 标题
            artifact_type: 类型 (html, react, svg, mermaid)
            metadata: JSON 元数据字符串

        Returns:
            创建的 artifact 记录
        """
        artifact_id = str(uuid4())
        now = datetime.utcnow().isoformat()

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO artifacts
                   (id, session_id, message_id, title, type, content, version, status, metadata, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, 'active', ?, ?, ?)""",
                (artifact_id, session_id, message_id, title, artifact_type, content, metadata, now, now),
            )
            # 同时写入 v1 版本记录
            conn.execute(
                """INSERT INTO artifact_versions
                   (id, artifact_id, version, content, change_summary, created_at)
                   VALUES (?, ?, 1, ?, 'Initial version', ?)""",
                (str(uuid4()), artifact_id, content, now),
            )
            conn.commit()

        logger.info("Created artifact %s (%s) for session %s", artifact_id, artifact_type, session_id)
        return self.get_artifact(artifact_id)  # type: ignore[return-value]

    def get_artifact(self, artifact_id: str) -> Optional[dict]:
        """获取 Artifact"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM artifacts WHERE id = ?", (artifact_id,)
            ).fetchone()
        return dict(row) if row else None

    def update_artifact(
        self,
        artifact_id: str,
        content: str,
        *,
        change_summary: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Optional[dict]:
        """更新 Artifact（自动创建新版本）

        Args:
            artifact_id: Artifact ID
            content: 新的源码内容
            change_summary: 变更说明
            title: 新标题（可选）

        Returns:
            更新后的 artifact，不存在返回 None
        """
        current = self.get_artifact(artifact_id)
        if not current:
            return None

        new_version = current["version"] + 1
        now = datetime.utcnow().isoformat()

        with self._connect() as conn:
            # 更新主记录
            if title:
                conn.execute(
                    "UPDATE artifacts SET content = ?, version = ?, title = ?, updated_at = ? WHERE id = ?",
                    (content, new_version, title, now, artifact_id),
                )
            else:
                conn.execute(
                    "UPDATE artifacts SET content = ?, version = ?, updated_at = ? WHERE id = ?",
                    (content, new_version, now, artifact_id),
                )
            # 写入版本记录
            conn.execute(
                """INSERT INTO artifact_versions
                   (id, artifact_id, version, content, change_summary, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (str(uuid4()), artifact_id, new_version, content, change_summary or f"Version {new_version}", now),
            )
            conn.commit()

        logger.info("Updated artifact %s to v%d", artifact_id, new_version)
        return self.get_artifact(artifact_id)

    def delete_artifact(self, artifact_id: str) -> bool:
        """软删除 Artifact"""
        now = datetime.utcnow().isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE artifacts SET status = 'deleted', updated_at = ? WHERE id = ? AND status != 'deleted'",
                (now, artifact_id),
            )
            conn.commit()
        return cursor.rowcount > 0

    # ===================== 查询 =====================

    def list_by_session(self, session_id: str, *, include_deleted: bool = False) -> list[dict]:
        """按会话列出 Artifacts"""
        with self._connect() as conn:
            if include_deleted:
                rows = conn.execute(
                    "SELECT * FROM artifacts WHERE session_id = ? ORDER BY created_at", (session_id,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM artifacts WHERE session_id = ? AND status != 'deleted' ORDER BY created_at",
                    (session_id,),
                ).fetchall()
        return [dict(r) for r in rows]

    def list_by_message(self, message_id: str) -> list[dict]:
        """按消息列出 Artifacts"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM artifacts WHERE message_id = ? AND status != 'deleted' ORDER BY created_at",
                (message_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ===================== 版本管理 =====================

    def get_versions(self, artifact_id: str) -> list[dict]:
        """获取 Artifact 的所有版本"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM artifact_versions WHERE artifact_id = ? ORDER BY version",
                (artifact_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_version(self, artifact_id: str, version: int) -> Optional[dict]:
        """获取指定版本"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM artifact_versions WHERE artifact_id = ? AND version = ?",
                (artifact_id, version),
            ).fetchone()
        return dict(row) if row else None

    def rollback_to_version(self, artifact_id: str, version: int) -> Optional[dict]:
        """回滚到指定版本"""
        version_data = self.get_version(artifact_id, version)
        if not version_data:
            return None

        return self.update_artifact(
            artifact_id,
            version_data["content"],
            change_summary=f"Rolled back to v{version}",
        )
