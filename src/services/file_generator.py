"""File Generator Service

渲染服务：AI 生成文件的管理与存储。

提供：
1. 文件元数据管理（generated_files 表）
2. 文件存储路径管理
3. 按会话/消息查询
4. 文件下载与清理
"""
import logging
import sqlite3
from pathlib import Path
from typing import Optional

from src.config import get_settings

logger = logging.getLogger(__name__)


class FileGeneratorService:
    """AI 生成文件管理服务"""

    def __init__(self, db_path: Optional[Path] = None, storage_dir: Optional[Path] = None):
        settings = get_settings()
        self.db_path = db_path or (settings.data_dir / "paperagent.db")
        self.storage_dir = storage_dir or (settings.data_dir / "generated_files")
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # ===================== 查询 =====================

    def get_file(self, file_id: str) -> Optional[dict]:
        """获取文件记录"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM generated_files WHERE id = ?", (file_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_by_session(self, session_id: str) -> list[dict]:
        """按会话列出文件"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM generated_files WHERE session_id = ? ORDER BY created_at",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_by_message(self, message_id: str) -> list[dict]:
        """按消息列出文件"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM generated_files WHERE message_id = ? ORDER BY created_at",
                (message_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ===================== 文件操作 =====================

    def get_file_content(self, file_id: str) -> Optional[bytes]:
        """获取文件内容"""
        file_info = self.get_file(file_id)
        if not file_info:
            return None

        file_path = Path(file_info["file_path"])
        if not file_path.exists():
            logger.warning("File not found on disk: %s", file_path)
            return None

        return file_path.read_bytes()

    def delete_file(self, file_id: str) -> bool:
        """删除文件（物理删除）"""
        file_info = self.get_file(file_id)
        if not file_info:
            return False

        # 删除物理文件
        file_path = Path(file_info["file_path"])
        if file_path.exists():
            file_path.unlink()

        # 删除数据库记录
        with self._connect() as conn:
            conn.execute("DELETE FROM generated_files WHERE id = ?", (file_id,))
            conn.commit()

        logger.info("Deleted file %s", file_id)
        return True

    def cleanup_session(self, session_id: str) -> int:
        """清理会话的所有文件"""
        files = self.list_by_session(session_id)
        count = 0
        for f in files:
            if self.delete_file(f["id"]):
                count += 1

        # 尝试删除会话目录
        session_dir = self.storage_dir / session_id
        if session_dir.exists() and not any(session_dir.iterdir()):
            session_dir.rmdir()

        logger.info("Cleaned up %d files for session %s", count, session_id)
        return count
