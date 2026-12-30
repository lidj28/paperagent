"""Document Library Service - 文档库分级分类服务

管理 PDF 文档库（pdf_chat_sessions）的用户自定义组织方式：

- **分级**：document_folders 可嵌套文件夹树，一个文档最多属于一个文件夹（folder_id）
- **分类**：tags_json 标签，一个文档可有多个标签
- 另含置顶 / 归档两个开关

设计约束：
- 删除文件夹**绝不删除文档**：子文件夹与文档一律上移到父级（父为空则回到"未分类"）
- 移动文件夹必须做环检测，禁止移到自身或自身后代之下
"""

import json
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Optional

from src.services.database import get_database


def generate_folder_id() -> str:
    return f"fld_{uuid.uuid4().hex[:12]}"


class FolderError(ValueError):
    """文件夹操作非法（重名、环、不存在等），路由层转 400/404"""


def parse_tags(raw: Any) -> list[str]:
    """tags_json → list[str]（容忍 NULL / 脏数据）"""
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(t) for t in raw]
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [str(t) for t in data if str(t).strip()]


def _dump_tags(tags: list[str]) -> str:
    """去重保序后序列化"""
    seen: list[str] = []
    for t in tags:
        t = str(t).strip()
        if t and t not in seen:
            seen.append(t)
    return json.dumps(seen, ensure_ascii=False)


class DocumentLibraryService:
    """文档库文件夹 / 标签服务"""

    def __init__(self):
        self.db = get_database()

    # ==================== 查询 ====================

    def list_tree(self) -> dict:
        """文件夹扁平列表 + 标签统计 + 未分类/归档计数

        除 archived_count 外的计数都**不含归档文档**（归档是独立的一档，
        前端"全部/未分类/文件夹"列表也都把归档排除在外，计数必须对得上）。
        folders 里的 doc_count 是**直属**未归档文档数，子树聚合交给前端。
        标签计数是全局的（含归档），否则只存在于归档文档上的标签会消失。
        """
        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("""
                SELECT f.id, f.name, f.parent_id, f.color, f.icon, f.sort_order,
                       f.created_at, f.updated_at,
                       (SELECT COUNT(*) FROM pdf_chat_sessions s
                         WHERE s.folder_id = f.id AND COALESCE(s.archived, 0) = 0) AS doc_count
                FROM document_folders f
                ORDER BY f.sort_order ASC, f.created_at ASC
            """)
            folders = [dict(row) for row in cursor.fetchall()]

            cursor.execute("SELECT tags_json, folder_id, archived FROM pdf_chat_sessions")
            rows = cursor.fetchall()

        tag_counts: dict[str, int] = {}
        uncategorized = 0
        archived = 0
        total = 0
        for row in rows:
            for tag in parse_tags(row["tags_json"]):
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
            if row["archived"]:
                archived += 1
                continue
            total += 1
            if not row["folder_id"]:
                uncategorized += 1

        return {
            "folders": folders,
            "tags": [
                {"name": name, "count": count}
                for name, count in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            ],
            "uncategorized_count": uncategorized,
            "archived_count": archived,
            "total_count": total,
        }

    def get_folder(self, folder_id: str) -> Optional[dict]:
        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM document_folders WHERE id = ?", (folder_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    # ==================== 文件夹 CRUD ====================

    def create_folder(
        self,
        name: str,
        parent_id: Optional[str] = None,
        color: str = "",
        icon: str = "",
    ) -> dict:
        name = (name or "").strip()
        if not name:
            raise FolderError("文件夹名称不能为空")

        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            if parent_id:
                cursor.execute("SELECT id FROM document_folders WHERE id = ?", (parent_id,))
                if not cursor.fetchone():
                    raise FolderError("父文件夹不存在")

            self._assert_name_free(cursor, name, parent_id, exclude_id=None)

            cursor.execute(
                "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM document_folders WHERE parent_id IS ?",
                (parent_id,),
            )
            sort_order = cursor.fetchone()[0]

            folder_id = generate_folder_id()
            now = datetime.now().isoformat()
            cursor.execute("""
                INSERT INTO document_folders (id, name, parent_id, color, icon, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (folder_id, name, parent_id, color or "", icon or "", sort_order, now, now))
            conn.commit()

        return {
            "id": folder_id,
            "name": name,
            "parent_id": parent_id,
            "color": color or "",
            "icon": icon or "",
            "sort_order": sort_order,
            "created_at": now,
            "updated_at": now,
            "doc_count": 0,
        }

    def update_folder(
        self,
        folder_id: str,
        name: Optional[str] = None,
        parent_id: Optional[str] = None,
        move_to_root: bool = False,
        color: Optional[str] = None,
        icon: Optional[str] = None,
        sort_order: Optional[int] = None,
    ) -> dict:
        """重命名 / 移动 / 改色 / 排序（部分更新）

        move_to_root=True 表示显式把 parent_id 置空（与"不传 parent_id"区分开）。
        """
        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM document_folders WHERE id = ?", (folder_id,))
            current = cursor.fetchone()
            if not current:
                raise FolderError("文件夹不存在")

            new_parent = current["parent_id"]
            if move_to_root:
                new_parent = None
            elif parent_id is not None:
                if parent_id == folder_id:
                    raise FolderError("不能把文件夹移动到自身之下")
                cursor.execute("SELECT id FROM document_folders WHERE id = ?", (parent_id,))
                if not cursor.fetchone():
                    raise FolderError("目标文件夹不存在")
                if parent_id in self._descendant_ids(cursor, folder_id):
                    raise FolderError("不能把文件夹移动到自己的子文件夹之下")
                new_parent = parent_id

            new_name = current["name"] if name is None else (name or "").strip()
            if not new_name:
                raise FolderError("文件夹名称不能为空")

            if new_name != current["name"] or new_parent != current["parent_id"]:
                self._assert_name_free(cursor, new_name, new_parent, exclude_id=folder_id)

            sets = ["name = ?", "parent_id = ?", "updated_at = ?"]
            params: list[Any] = [new_name, new_parent, datetime.now().isoformat()]
            if color is not None:
                sets.append("color = ?")
                params.append(color)
            if icon is not None:
                sets.append("icon = ?")
                params.append(icon)
            if sort_order is not None:
                sets.append("sort_order = ?")
                params.append(sort_order)
            params.append(folder_id)

            cursor.execute(f"UPDATE document_folders SET {', '.join(sets)} WHERE id = ?", params)
            conn.commit()

        folder = self.get_folder(folder_id)
        assert folder is not None
        return folder

    def delete_folder(self, folder_id: str) -> dict:
        """删除文件夹本身，子文件夹与直属文档上移到父级（不删任何文档）"""
        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM document_folders WHERE id = ?", (folder_id,))
            current = cursor.fetchone()
            if not current:
                raise FolderError("文件夹不存在")

            parent_id = current["parent_id"]
            now = datetime.now().isoformat()

            cursor.execute(
                "UPDATE document_folders SET parent_id = ?, updated_at = ? WHERE parent_id = ?",
                (parent_id, now, folder_id),
            )
            moved_folders = cursor.rowcount

            cursor.execute(
                "UPDATE pdf_chat_sessions SET folder_id = ?, updated_at = ? WHERE folder_id = ?",
                (parent_id, now, folder_id),
            )
            moved_documents = cursor.rowcount

            cursor.execute("DELETE FROM document_folders WHERE id = ?", (folder_id,))
            conn.commit()

        return {
            "deleted": folder_id,
            "moved_to": parent_id,
            "moved_folders": moved_folders,
            "moved_documents": moved_documents,
        }

    def reorder_folders(self, parent_id: Optional[str], ordered_ids: list[str]) -> int:
        """同层重排：按给定顺序重写 sort_order"""
        now = datetime.now().isoformat()
        with self.db._connect() as conn:
            cursor = conn.cursor()
            updated = 0
            for index, fid in enumerate(ordered_ids):
                cursor.execute(
                    "UPDATE document_folders SET sort_order = ?, updated_at = ? WHERE id = ? AND parent_id IS ?",
                    (index, now, fid, parent_id),
                )
                updated += cursor.rowcount
            conn.commit()
        return updated

    # ==================== 文档归属 ====================

    def set_document_meta(
        self,
        session_id: str,
        folder_id: Optional[str] = None,
        clear_folder: bool = False,
        tags: Optional[list[str]] = None,
        pinned: Optional[bool] = None,
        archived: Optional[bool] = None,
    ) -> dict:
        """部分更新单个文档的归属信息

        clear_folder=True 表示移出文件夹（回到"未分类"）。
        """
        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("SELECT id FROM pdf_chat_sessions WHERE id = ?", (session_id,))
            if not cursor.fetchone():
                raise FolderError("文档不存在")

            sets: list[str] = []
            params: list[Any] = []

            if clear_folder:
                sets.append("folder_id = NULL")
            elif folder_id is not None:
                cursor.execute("SELECT id FROM document_folders WHERE id = ?", (folder_id,))
                if not cursor.fetchone():
                    raise FolderError("目标文件夹不存在")
                sets.append("folder_id = ?")
                params.append(folder_id)

            if tags is not None:
                sets.append("tags_json = ?")
                params.append(_dump_tags(tags))
            if pinned is not None:
                sets.append("pinned = ?")
                params.append(1 if pinned else 0)
            if archived is not None:
                sets.append("archived = ?")
                params.append(1 if archived else 0)

            if sets:
                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(session_id)
                cursor.execute(
                    f"UPDATE pdf_chat_sessions SET {', '.join(sets)} WHERE id = ?", params
                )
                conn.commit()

            cursor.execute(
                "SELECT id, folder_id, tags_json, pinned, archived FROM pdf_chat_sessions WHERE id = ?",
                (session_id,),
            )
            row = cursor.fetchone()

        return {
            "id": row["id"],
            "folder_id": row["folder_id"],
            "tags": parse_tags(row["tags_json"]),
            "pinned": bool(row["pinned"]),
            "archived": bool(row["archived"]),
        }

    def batch_update(
        self,
        session_ids: list[str],
        folder_id: Optional[str] = None,
        clear_folder: bool = False,
        add_tags: Optional[list[str]] = None,
        remove_tags: Optional[list[str]] = None,
        pinned: Optional[bool] = None,
        archived: Optional[bool] = None,
    ) -> int:
        """批量移动 / 增删标签 / 置顶 / 归档，返回受影响文档数"""
        if not session_ids:
            return 0

        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            if folder_id and not clear_folder:
                cursor.execute("SELECT id FROM document_folders WHERE id = ?", (folder_id,))
                if not cursor.fetchone():
                    raise FolderError("目标文件夹不存在")

            now = datetime.now().isoformat()
            affected = 0
            for sid in session_ids:
                cursor.execute(
                    "SELECT tags_json FROM pdf_chat_sessions WHERE id = ?", (sid,)
                )
                row = cursor.fetchone()
                if not row:
                    continue

                sets: list[str] = []
                params: list[Any] = []

                if clear_folder:
                    sets.append("folder_id = NULL")
                elif folder_id is not None:
                    sets.append("folder_id = ?")
                    params.append(folder_id)

                if add_tags or remove_tags:
                    tags = parse_tags(row["tags_json"])
                    for t in (add_tags or []):
                        t = str(t).strip()
                        if t and t not in tags:
                            tags.append(t)
                    if remove_tags:
                        drop = {str(t).strip() for t in remove_tags}
                        tags = [t for t in tags if t not in drop]
                    sets.append("tags_json = ?")
                    params.append(_dump_tags(tags))

                if pinned is not None:
                    sets.append("pinned = ?")
                    params.append(1 if pinned else 0)
                if archived is not None:
                    sets.append("archived = ?")
                    params.append(1 if archived else 0)

                if not sets:
                    continue

                sets.append("updated_at = ?")
                params.append(now)
                params.append(sid)
                cursor.execute(
                    f"UPDATE pdf_chat_sessions SET {', '.join(sets)} WHERE id = ?", params
                )
                affected += cursor.rowcount

            conn.commit()
        return affected

    # ==================== 标签全局管理 ====================

    def rename_tag(self, old: str, new: str) -> int:
        """全局重命名标签（已含新标签的文档只做去重）"""
        old = (old or "").strip()
        new = (new or "").strip()
        if not old or not new:
            raise FolderError("标签名不能为空")
        if old == new:
            return 0
        return self._rewrite_tags(lambda tags: [new if t == old else t for t in tags], match=old)

    def delete_tag(self, tag: str) -> int:
        """从所有文档移除该标签"""
        tag = (tag or "").strip()
        if not tag:
            raise FolderError("标签名不能为空")
        return self._rewrite_tags(lambda tags: [t for t in tags if t != tag], match=tag)

    def _rewrite_tags(self, transform, match: str) -> int:
        now = datetime.now().isoformat()
        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, tags_json FROM pdf_chat_sessions WHERE tags_json LIKE ?",
                (f"%{match}%",),
            )
            rows = cursor.fetchall()

            affected = 0
            for row in rows:
                tags = parse_tags(row["tags_json"])
                if match not in tags:
                    continue  # LIKE 只是粗筛，避免子串误伤
                new_tags = transform(tags)
                cursor.execute(
                    "UPDATE pdf_chat_sessions SET tags_json = ?, updated_at = ? WHERE id = ?",
                    (_dump_tags(new_tags), now, row["id"]),
                )
                affected += 1
            conn.commit()
        return affected

    # ==================== localStorage 迁移 ====================

    def import_local_meta(self, items: list[dict]) -> dict:
        """一次性导入前端 localStorage 里的旧标签/置顶/归档

        幂等：只写入"后端仍是干净状态"（无标签、未置顶、未归档）的文档，
        避免重复导入覆盖用户之后在后端做的修改。
        """
        imported = 0
        skipped = 0
        now = datetime.now().isoformat()

        with self.db._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            for item in items:
                sid = item.get("fileId") or item.get("sessionId") or item.get("id")
                if not sid:
                    skipped += 1
                    continue

                cursor.execute(
                    "SELECT tags_json, pinned, archived FROM pdf_chat_sessions WHERE id = ?",
                    (sid,),
                )
                row = cursor.fetchone()
                if not row:
                    skipped += 1
                    continue
                if parse_tags(row["tags_json"]) or row["pinned"] or row["archived"]:
                    skipped += 1
                    continue

                tags = _dump_tags(item.get("tags") or [])
                pinned = 1 if item.get("pinned") else 0
                archived = 1 if item.get("archived") else 0
                if tags == "[]" and not pinned and not archived:
                    skipped += 1
                    continue

                cursor.execute("""
                    UPDATE pdf_chat_sessions
                    SET tags_json = ?, pinned = ?, archived = ?, updated_at = ?
                    WHERE id = ?
                """, (tags, pinned, archived, now, sid))
                imported += 1
            conn.commit()

        return {"imported": imported, "skipped": skipped}

    # ==================== 内部工具 ====================

    @staticmethod
    def _assert_name_free(
        cursor: sqlite3.Cursor,
        name: str,
        parent_id: Optional[str],
        exclude_id: Optional[str],
    ) -> None:
        """同层禁止重名（大小写不敏感）"""
        if exclude_id:
            cursor.execute(
                "SELECT id FROM document_folders WHERE parent_id IS ? AND LOWER(name) = LOWER(?) AND id != ?",
                (parent_id, name, exclude_id),
            )
        else:
            cursor.execute(
                "SELECT id FROM document_folders WHERE parent_id IS ? AND LOWER(name) = LOWER(?)",
                (parent_id, name),
            )
        if cursor.fetchone():
            raise FolderError(f"同级已存在同名文件夹：{name}")

    @staticmethod
    def _descendant_ids(cursor: sqlite3.Cursor, folder_id: str) -> set[str]:
        """收集所有后代 id（环检测用）"""
        cursor.execute("SELECT id, parent_id FROM document_folders")
        children: dict[Optional[str], list[str]] = {}
        for row in cursor.fetchall():
            children.setdefault(row[1], []).append(row[0])

        result: set[str] = set()
        stack = list(children.get(folder_id, []))
        while stack:
            current = stack.pop()
            if current in result:
                continue
            result.add(current)
            stack.extend(children.get(current, []))
        return result


# 全局实例
_document_library_service: Optional[DocumentLibraryService] = None


def get_document_library_service() -> DocumentLibraryService:
    """获取全局文档库服务"""
    global _document_library_service
    if _document_library_service is None:
        _document_library_service = DocumentLibraryService()
    return _document_library_service
