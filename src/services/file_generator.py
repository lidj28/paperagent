"""File Generator Service

渲染服务：AI 生成文件的管理与存储。

提供：
1. 文件元数据管理（generated_files 表）
2. 文件存储路径管理
3. 按会话/消息查询
4. 文件下载与清理
"""
import logging
import mimetypes
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional
from uuid import uuid4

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

    def _get_storage_path(self, session_id: str, filename: str) -> Path:
        """获取文件存储路径（按会话分目录）"""
        session_dir = self.storage_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        return session_dir / filename

    def _ensure_unique_filename(self, session_id: str, filename: str) -> str:
        """确保文件名唯一"""
        base_path = self._get_storage_path(session_id, filename)
        if not base_path.exists():
            return filename

        stem = base_path.stem
        suffix = base_path.suffix
        counter = 1
        while True:
            new_name = f"{stem}_{counter}{suffix}"
            if not self._get_storage_path(session_id, new_name).exists():
                return new_name
            counter += 1

    # ===================== 文件创建 =====================

    def register_file(
        self,
        session_id: str,
        message_id: str,
        filename: str,
        content: bytes,
        *,
        mime_type: Optional[str] = None,
        generator: str = "ai_generate",
        metadata: Optional[str] = None,
    ) -> dict:
        """注册新生成的文件

        Args:
            session_id: 会话ID
            message_id: 消息ID
            filename: 文件名
            content: 文件内容（字节）
            mime_type: MIME 类型（自动推断）
            generator: 生成来源 (code_exec, export, ai_generate)
            metadata: JSON 元数据

        Returns:
            文件记录
        """
        # 确保文件名唯一
        unique_filename = self._ensure_unique_filename(session_id, filename)
        file_path = self._get_storage_path(session_id, unique_filename)

        # 推断 MIME 类型
        if not mime_type:
            guessed_type, _ = mimetypes.guess_type(unique_filename)
            mime_type = guessed_type or "application/octet-stream"

        # 写入文件
        file_path.write_bytes(content)
        file_size = len(content)

        # 写入数据库
        file_id = str(uuid4())
        now = datetime.utcnow().isoformat()

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO generated_files
                   (id, session_id, message_id, filename, mime_type, file_path, file_size, generator, metadata, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (file_id, session_id, message_id, unique_filename, mime_type, str(file_path), file_size, generator, metadata, now),
            )
            conn.commit()

        logger.info("Registered file %s (%s, %d bytes) for session %s", unique_filename, mime_type, file_size, session_id)
        return self.get_file(file_id)  # type: ignore[return-value]

    def register_file_from_path(
        self,
        session_id: str,
        message_id: str,
        source_path: Path,
        *,
        new_filename: Optional[str] = None,
        generator: str = "code_exec",
        metadata: Optional[str] = None,
    ) -> dict:
        """从现有文件注册（用于代码执行产出）

        Args:
            session_id: 会话ID
            message_id: 消息ID
            source_path: 源文件路径
            new_filename: 新文件名（默认使用源文件名）
            generator: 生成来源
            metadata: JSON 元数据

        Returns:
            文件记录
        """
        if not source_path.exists():
            raise FileNotFoundError(f"Source file not found: {source_path}")

        filename = new_filename or source_path.name
        unique_filename = self._ensure_unique_filename(session_id, filename)
        dest_path = self._get_storage_path(session_id, unique_filename)

        # 复制文件
        shutil.copy2(source_path, dest_path)

        # 获取文件信息
        file_size = dest_path.stat().st_size
        guessed_type, _ = mimetypes.guess_type(unique_filename)
        mime_type = guessed_type or "application/octet-stream"

        # 写入数据库
        file_id = str(uuid4())
        now = datetime.utcnow().isoformat()

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO generated_files
                   (id, session_id, message_id, filename, mime_type, file_path, file_size, generator, metadata, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (file_id, session_id, message_id, unique_filename, mime_type, str(dest_path), file_size, generator, metadata, now),
            )
            conn.commit()

        logger.info("Registered file from path %s -> %s", source_path, dest_path)
        return self.get_file(file_id)  # type: ignore[return-value]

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
