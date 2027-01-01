"""Database Service - SQLite数据库服务"""
import re
import sqlite3
import uuid
import logging
import threading
from copy import deepcopy
from collections.abc import Iterator
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from time import perf_counter_ns
from typing import Optional
import json

from src.config import get_settings
# 核查类型的单一定义源在 analysis.state（纯 dataclass 模块，不反向依赖本文件）
from src.services.analysis.state import SUBSTANTIVE_KINDS
from src.services.library_reads import LibraryReads
from src.services.paper_search import prepare_search_index, selective_match

logger = logging.getLogger(__name__)

# 数据库 schema 版本（存储于 SQLite PRAGMA user_version）
# ⚠️ 任何对 _init_database 中表结构/索引/迁移的改动，必须将此值 +1，
# 否则已有数据库会跳过初始化，新表/新列不会被创建。
# v2: _normalize_title 标点改为替换空格（连字符变体去重），迁移时全量重算 title_normalized
# v3: topics 表增加 last_message_at 列（助手话题按最近消息排序）
# v6: pdf_chat_messages 增加 kb_citations_json 列（刷新后重建"参考来源"面板）
# v7: document_folders 表 + pdf_chat_sessions 增加 folder_id/tags_json/pinned/archived（文档库分级分类）
# v8: 移除数据库侧 Skill —— DROP TABLE skills、assistants.skill_id、agent_profiles.skill_ids_json
# v9: paper_pages 表（逐页正文，分析 agent 的页码锚点地基）
# v10: analysis_runs / analysis_events / analysis_todos / analysis_findings（可干预的深度分析运行体）
# v11: paper_triage 表（快筛结论：值不值得花深读预算）
# v12: agent_profiles.pipeline_params 从旧管线阶段开关换成新 harness 旋钮
# v13: analysis_findings 增加 kind/near_duplicate_of、analysis_todos 增加 expect（核查类型闸门）
# v14: 采集与分析批次快照，无版本号的 arXiv 标识，不更改旧 ID 或合并旧记录
# v15: 订阅保存排除词与全文条件
# v16: 研究课题、论文摘录与独立的 PDF 续读页码
# v17: 自动研究方向开关、忽略列表与选区速答关键词指纹
# v18: 知识库后端及嵌入服务配置，通用设置
# v20: 按入库时间和 ID 稳定分页
# v21: 引用量分页索引和可选的 FTS5 三元组索引
SCHEMA_VERSION = 21

# 列表/去重路径的列投影：排除 full_text（单篇可达数百KB，列表读取放大的最大项）。
# analysis 保留 —— 论文列表接口需要从中提取维度分数。
PAPER_LIST_COLUMNS = (
    "id, title, authors, abstract, source, url, pdf_url, published_date, "
    "score, recommendation, topics, has_code, code_url, citation_count, "
    "is_analyzed, analysis, analyzed_at, pdf_local_path, pdf_downloaded, "
    "created_at, papers.updated_at, venue, source_id, status"
)
_PAPER_STATE_JOIN = "LEFT JOIN paper_user_state AS state ON state.paper_id = papers.id"
# The library exposes a single status. Keep a favorite's actual reading state in
# storage so removing the star can restore it even for papers without a PDF.
_PAPER_VISIBLE_STATUS = (
    "CASE WHEN state.is_favorited = 1 THEN 'favorite' "
    "ELSE COALESCE(state.reading_status, 'unread') END"
)


@dataclass(frozen=True)
class PaperScope:
    triage: str | None = None
    published_from: date | None = None
    published_to: date | None = None
    has_pdf: bool = False
    job_id: str | None = None
    subscription_id: str | None = None


def _arxiv_key(paper_id, source_id, pdf_url, url) -> str:
    """Canonicalize only explicit arXiv identifiers and arXiv URLs, never a DOI substring."""
    for raw in (paper_id, source_id, pdf_url, url):
        match = re.fullmatch(
            r"(?:arxiv:|https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/)?"
            r"(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?(?:[?#].*)?",
            str(raw or "").strip(), re.I,
        )
        if match:
            return match[1]
    return ""


def _normalize_title(title: str) -> str:
    """标题归一化：小写 + 标点替换为空格 + 合并空格

    标点替换为空格（而非删除）使连字符/空格变体归一化结果一致：
    "Self-Attention" 与 "Self Attention" 均 → "self attention"，
    跨源爬取（arXiv/DBLP）与 camera-ready 版本的连字符差异可被去重命中。
    改动此函数必须 bump SCHEMA_VERSION 触发 title_normalized 全列重算。
    """
    if not title:
        return ''
    t = title.lower()
    t = re.sub(r'[^\w\s]', ' ', t)  # 标点→空格
    t = re.sub(r'\s+', ' ', t).strip()  # 合并空格
    return t


class DatabaseService:
    """SQLite数据库服务"""

    def __init__(self, db_path: Optional[Path] = None):
        self.settings = get_settings()
        self.db_path = db_path or (self.settings.data_dir / "paperagent.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.readers = LibraryReads(self.db_path)
        self._has_search_index = False
        self._stats_lock = threading.Lock()
        self._stats_conn: sqlite3.Connection | None = None
        self._stats_cache: tuple[tuple[int, str], dict] | None = None
        self._stats_checked_at = 0

        self._init_database()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """sqlite3 的 with 只处理事务，另用 closing 保证成功和异常时都释放文件。"""
        with closing(sqlite3.connect(str(self.db_path), timeout=5.0)) as conn:
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                yield conn

    def _read(self):
        """Use the worker's request snapshot, or a short-lived connection for standalone calls."""
        conn = self.readers.current
        return nullcontext(conn) if conn is not None else self._connect()

    @staticmethod
    def _create_paging_index(cursor: sqlite3.Cursor) -> None:
        # 同一时间采集的论文以 id 升序打破平局，单列时间索引不能满足整个排序。
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_newest ON papers(created_at DESC, id)")
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_papers_citations
            ON papers(COALESCE(citation_count, 0) DESC, created_at DESC, id)
        """)

    def _init_database(self):
        """初始化数据库表结构

        通过 PRAGMA user_version 做版本门控：
        版本一致时跳过全部 DDL/迁移/种子数据（启动加速）。
        """
        with self._connect() as conn:
            cursor = conn.cursor()

            # 启用 WAL 模式（允许并发读写）
            cursor.execute("PRAGMA journal_mode=WAL")

            # 版本门控：schema 已是当前版本则直接跳过
            cursor.execute("PRAGMA user_version")
            version = cursor.fetchone()[0]
            if version >= SCHEMA_VERSION:
                if version == SCHEMA_VERSION:
                    self._has_search_index = prepare_search_index(cursor)
                return
            if 15 <= version <= 20:
                # Apply only the missing migrations. Preserve user data and custom profiles.
                cursor.execute("BEGIN IMMEDIATE")
                if version == 15:
                    self._create_research_tables(cursor)
                if version <= 16:
                    self._create_interest_tables(cursor)
                if version <= 18:
                    self._migrate_settings(cursor)
                    self._create_scheduled_screenings(cursor)
                if cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='papers'").fetchone():
                    self._create_paging_index(cursor)
                    self._has_search_index = prepare_search_index(cursor)
                cursor.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                return

            # 论文表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS papers (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    authors TEXT,  -- JSON array
                    abstract TEXT,
                    source TEXT,
                    url TEXT,
                    pdf_url TEXT,
                    published_date TEXT,

                    -- 评分和推荐
                    score REAL DEFAULT 0.0,
                    recommendation TEXT DEFAULT 'optional',
                    topics TEXT,  -- JSON array
                    has_code INTEGER DEFAULT 0,
                    code_url TEXT,
                    citation_count INTEGER DEFAULT 0,

                    -- 分析状态
                    is_analyzed INTEGER DEFAULT 0,
                    analysis TEXT,  -- JSON object
                    analyzed_at TEXT,

                    -- PDF全文
                    full_text TEXT,
                    pdf_local_path TEXT,
                    pdf_downloaded INTEGER DEFAULT 0,

                    -- 时间戳
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            # 报告表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    report_type TEXT NOT NULL,
                    content TEXT,
                    paper_count INTEGER DEFAULT 0,
                    paper_ids TEXT,  -- JSON array
                    status TEXT DEFAULT 'draft',
                    created_at TEXT NOT NULL
                )
            """)

            # 精讲报告表 (v2.0)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS lectures (
                    id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL,
                    document_id TEXT,
                    paper_title TEXT NOT NULL,
                    mode TEXT DEFAULT 'quick',
                    overview TEXT,  -- JSON object
                    sections TEXT,  -- JSON array
                    key_tables TEXT,  -- JSON array of element_ids
                    key_figures TEXT,  -- JSON array of element_ids
                    glossary TEXT,  -- JSON array
                    repro_checklist TEXT,  -- JSON array
                    summary TEXT,
                    prerequisites TEXT,  -- JSON array
                    difficulty_level TEXT DEFAULT 'intermediate',
                    estimated_reading_time INTEGER DEFAULT 30,
                    math_detail_enabled INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (paper_id) REFERENCES papers(id),
                    FOREIGN KEY (document_id) REFERENCES documents(document_id)
                )
            """)

            # 精讲问答会话表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS lecture_qa_sessions (
                    id TEXT PRIMARY KEY,
                    lecture_id TEXT NOT NULL,
                    messages TEXT,  -- JSON array
                    paper_context TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY (lecture_id) REFERENCES lectures(id)
                )
            """)

            # PDF问答会话表 (实际上是 PDF 文档表)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pdf_chat_sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    pdf_path TEXT NOT NULL,
                    full_text TEXT,
                    page_count INTEGER DEFAULT 0,
                    text_length INTEGER DEFAULT 0,
                    indexed_chunks INTEGER DEFAULT 0,
                    index_path TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    last_message_at TEXT
                )
            """)

            # PDF聊天线程表 (一个PDF文档可以有多个对话线程)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pdf_chat_threads (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    title TEXT,
                    message_count INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY (session_id) REFERENCES pdf_chat_sessions(id) ON DELETE CASCADE
                )
            """)

            # PDF问答消息表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pdf_chat_messages (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    thread_id TEXT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    ref_chunks TEXT,
                    blocks_json TEXT DEFAULT '[]',
                    timestamp TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES pdf_chat_sessions(id) ON DELETE CASCADE,
                    FOREIGN KEY (thread_id) REFERENCES pdf_chat_threads(id) ON DELETE CASCADE
                )
            """)

            # 文档库文件夹表（用户自定义分级：可嵌套，一个文档最多属于一个文件夹）
            # 注意：删除文件夹时子项上移，不级联删除文档 —— 见 document_library.delete_folder
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS document_folders (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    parent_id TEXT,
                    color TEXT DEFAULT '',
                    icon TEXT DEFAULT '',
                    sort_order INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY (parent_id) REFERENCES document_folders(id) ON DELETE SET NULL
                )
            """)

            # 索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_source ON papers(source)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_is_analyzed ON papers(is_analyzed)")
            self._create_paging_index(cursor)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_recommendation ON papers(recommendation)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_pdf_downloaded ON papers(pdf_downloaded)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lectures_paper_id ON lectures(paper_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lectures_status ON lectures(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_sessions_created ON pdf_chat_sessions(created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_threads_session ON pdf_chat_threads(session_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_messages_session ON pdf_chat_messages(session_id, timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_document_folders_parent ON document_folders(parent_id, sort_order)")
            # Note: idx_pdf_chat_messages_thread index is created after migration adds thread_id column

            # ==================== Module A: 文档契约表 ====================
            # documents 表 - 存储具体PDF文档版本 (document_id 为主键)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,  -- 'paper' 或 'upload'
                    paper_id TEXT,  -- 可空，论文ID如 'arxiv:2401.12345'
                    pdf_path TEXT NOT NULL,
                    pdf_sha256 TEXT NOT NULL,
                    source_url TEXT,
                    language TEXT DEFAULT 'en',
                    created_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    parse_status TEXT DEFAULT 'pending',  -- pending/parsing/completed/failed
                    parse_error TEXT,
                    element_count INTEGER DEFAULT 0,
                    page_count INTEGER DEFAULT 0
                )
            """)

            # paper_documents 表 - paper_id 与 document_id 的版本映射
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS paper_documents (
                    paper_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (paper_id, document_id),
                    FOREIGN KEY (document_id) REFERENCES documents(document_id)
                )
            """)

            # document_elements 表 - 元素级数据 (page+bbox)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS document_elements (
                    element_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    type TEXT NOT NULL,  -- paragraph/table/figure/title/heading...
                    page_index INTEGER NOT NULL,
                    bbox_json TEXT NOT NULL,  -- JSON: {x0,y0,x1,y1}
                    text TEXT,
                    html TEXT,
                    asset_path TEXT,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    source TEXT DEFAULT 'unknown',  -- pymupdf/unstructured
                    confidence REAL DEFAULT 1.0,
                    FOREIGN KEY (document_id) REFERENCES documents(document_id)
                )
            """)

            # paper_user_state 表 - 用户状态 (已读/评分/标签/笔记)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS paper_user_state (
                    paper_id TEXT PRIMARY KEY,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    user_rating REAL,  -- 0-10
                    is_favorited INTEGER NOT NULL DEFAULT 0,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT,
                    last_opened_at TEXT,
                    updated_at TEXT NOT NULL
                )
            """)

            # ==================== 渲染服务相关表 ====================

            # artifacts 表 - 存储 HTML/React 可交互制品
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT 'Untitled',
                    type TEXT NOT NULL DEFAULT 'html',  -- html, react, svg, mermaid
                    content TEXT NOT NULL,  -- 制品源码
                    version INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'active',  -- active, archived, deleted
                    metadata TEXT,  -- JSON: 额外元数据
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            # artifact_versions 表 - 制品版本历史
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS artifact_versions (
                    id TEXT PRIMARY KEY,
                    artifact_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    change_summary TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (artifact_id) REFERENCES artifacts(id) ON DELETE CASCADE
                )
            """)

            # generated_files 表 - AI 生成的文件（CSV/PDF/图片等）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS generated_files (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    file_path TEXT NOT NULL,  -- 本地存储路径
                    file_size INTEGER NOT NULL DEFAULT 0,
                    generator TEXT,  -- 生成来源: code_exec, export, ai_generate
                    metadata TEXT,  -- JSON: 额外元数据
                    created_at TEXT NOT NULL
                )
            """)

            # code_executions 表 - 代码执行记录
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS code_executions (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'python',
                    code TEXT NOT NULL,
                    stdout TEXT,
                    stderr TEXT,
                    exit_code INTEGER,
                    runtime_ms INTEGER,  -- 执行耗时(毫秒)
                    output_files TEXT,  -- JSON array: 产出文件ID列表
                    status TEXT NOT NULL DEFAULT 'pending',  -- pending, running, success, error, timeout
                    created_at TEXT NOT NULL
                )
            """)

            # user_preferences 表 - 用户渲染偏好设置
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,  -- JSON value
                    updated_at TEXT NOT NULL
                )
            """)

            # paper_pages 表 - 逐页正文（分析 agent 的页码锚点地基）
            # 与 document_elements 的关系：后者需要用户在 pdf-reader 里手动触发结构化
            # 解析才有数据，且不一定存在；paper_pages 由分析运行开始时按需自动构建，
            # 保证「引 p.7」这件事在任何一篇有文本层的 PDF 上都成立。
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS paper_pages (
                    paper_id TEXT NOT NULL,
                    page_index INTEGER NOT NULL,
                    text TEXT NOT NULL DEFAULT '',
                    char_count INTEGER NOT NULL DEFAULT 0,
                    pdf_sha256 TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (paper_id, page_index)
                )
            """)

            # Module A 新表索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_paper_id ON documents(paper_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_pdf_sha256 ON documents(pdf_sha256)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_parse_status ON documents(parse_status)")
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_kind_sha256 ON documents(kind, pdf_sha256)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_paper_documents_active ON paper_documents(paper_id, is_active)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_document_elements_doc_page ON document_elements(document_id, page_index)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_document_elements_doc_type ON document_elements(document_id, type)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_paper_pages_sha ON paper_pages(pdf_sha256)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_paper_user_state_is_read ON paper_user_state(is_read)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_paper_user_state_favorited ON paper_user_state(is_favorited)")

            # 渲染服务表索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_artifacts_session ON artifacts(session_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_artifacts_message ON artifacts(message_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_artifact_versions_artifact ON artifact_versions(artifact_id, version)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_generated_files_session ON generated_files(session_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_generated_files_message ON generated_files(message_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_code_executions_session ON code_executions(session_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_code_executions_status ON code_executions(status)")

            # ==================== 迁移：PDF Chat Threads ====================
            # 检查 pdf_chat_messages 是否有 thread_id 列，如果没有则添加
            cursor.execute("PRAGMA table_info(pdf_chat_messages)")
            columns = [col[1] for col in cursor.fetchall()]
            if 'thread_id' not in columns:
                cursor.execute("ALTER TABLE pdf_chat_messages ADD COLUMN thread_id TEXT")

            # 为有消息但没有线程的 session 创建默认线程
            cursor.execute("""
                INSERT OR IGNORE INTO pdf_chat_threads (id, session_id, title, message_count, created_at, updated_at)
                SELECT
                    'default_' || s.id,
                    s.id,
                    '默认对话',
                    (SELECT COUNT(*) FROM pdf_chat_messages m WHERE m.session_id = s.id),
                    s.created_at,
                    DATETIME('now')
                FROM pdf_chat_sessions s
                WHERE EXISTS (SELECT 1 FROM pdf_chat_messages m WHERE m.session_id = s.id)
                AND NOT EXISTS (SELECT 1 FROM pdf_chat_threads t WHERE t.session_id = s.id)
            """)

            # 将没有 thread_id 的消息关联到默认线程
            cursor.execute("""
                UPDATE pdf_chat_messages
                SET thread_id = 'default_' || session_id
                WHERE thread_id IS NULL
            """)

            # 创建 thread_id 索引（在列添加后）
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_messages_thread ON pdf_chat_messages(thread_id, timestamp)")

            # ==================== 迁移：PDF Chat Messages blocks_json ====================
            # 检查 pdf_chat_messages 是否有 blocks_json 列，如果没有则添加
            cursor.execute("PRAGMA table_info(pdf_chat_messages)")
            columns = [col[1] for col in cursor.fetchall()]
            if 'blocks_json' not in columns:
                cursor.execute("ALTER TABLE pdf_chat_messages ADD COLUMN blocks_json TEXT DEFAULT '[]'")

            # ==================== 迁移：PDF Chat Messages selections_json ====================
            if 'selections_json' not in columns:
                cursor.execute("ALTER TABLE pdf_chat_messages ADD COLUMN selections_json TEXT")

            # ==================== 迁移：PDF Chat Messages attachment_context ====================
            if 'attachment_context' not in columns:
                cursor.execute("ALTER TABLE pdf_chat_messages ADD COLUMN attachment_context TEXT")

            # ==================== 迁移：PDF Chat Messages 回答多版本 ====================
            # versions_json: [{content, blocks, timestamp}]；active_version 指向当前展示版本
            if 'versions_json' not in columns:
                cursor.execute("ALTER TABLE pdf_chat_messages ADD COLUMN versions_json TEXT DEFAULT '[]'")
            if 'active_version' not in columns:
                cursor.execute("ALTER TABLE pdf_chat_messages ADD COLUMN active_version INTEGER DEFAULT 0")

            # ==================== 迁移：PDF Chat Messages 知识库引用 ====================
            # kb_citations_json: [{source, kb_name, page, score, snippet}]，供刷新后重建"参考来源"面板
            if 'kb_citations_json' not in columns:
                cursor.execute("ALTER TABLE pdf_chat_messages ADD COLUMN kb_citations_json TEXT")

            # ==================== 迁移：PDF Structure 列 + 表 ====================
            cursor.execute("PRAGMA table_info(pdf_chat_sessions)")
            session_cols = [col[1] for col in cursor.fetchall()]
            if 'markdown_text' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN markdown_text TEXT")
            if 'structure_status' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN structure_status TEXT DEFAULT 'pending'")
            if 'current_parse_method' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN current_parse_method TEXT")
            if 'paper_id' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN paper_id TEXT")

            # ── 迁移：文档库分级分类（folder_id 单归属 + tags 多归属 + 置顶/归档） ──
            if 'folder_id' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN folder_id TEXT")
            if 'tags_json' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN tags_json TEXT DEFAULT '[]'")
            if 'pinned' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN pinned INTEGER DEFAULT 0")
            if 'archived' not in session_cols:
                cursor.execute("ALTER TABLE pdf_chat_sessions ADD COLUMN archived INTEGER DEFAULT 0")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_sessions_folder ON pdf_chat_sessions(folder_id)")

            # ── 迁移：paper_user_state 增加 reading_status 列 ──
            cursor.execute("PRAGMA table_info(paper_user_state)")
            pus_cols = [col[1] for col in cursor.fetchall()]
            if 'reading_status' not in pus_cols:
                cursor.execute("ALTER TABLE paper_user_state ADD COLUMN reading_status TEXT DEFAULT 'unread'")

            # ── 迁移：pdf_structure_elements 主键修复（v2） ──
            # 旧表主键是 id，不同 parse_method 解析同一区域会产生相同 id 导致主键冲突
            # 新表主键改为 (session_id, parse_method, id)
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='pdf_structure_elements'")
            old_table_exists = cursor.fetchone() is not None

            if old_table_exists:
                # 检查旧表是否是单列主键（需要迁移）
                cols_info = cursor.execute("PRAGMA table_info(pdf_structure_elements)").fetchall()
                pk_cols = [c for c in cols_info if c[5] > 0]  # pk > 0 表示是主键列
                needs_migration = len(pk_cols) == 1 and pk_cols[0][1] == 'id'

                if needs_migration:
                    logger.info("[DB] 迁移 pdf_structure_elements: 单主键 id -> 复合主键 (session_id, parse_method, id)")
                    # 1. 创建新表
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS pdf_structure_elements_v2 (
                            id TEXT NOT NULL,
                            session_id TEXT NOT NULL,
                            type TEXT NOT NULL,
                            page INTEGER NOT NULL,
                            bbox_json TEXT NOT NULL,
                            content TEXT,
                            html TEXT,
                            latex TEXT,
                            confidence REAL DEFAULT 1.0,
                            metadata_json TEXT DEFAULT '{}',
                            parse_method TEXT NOT NULL DEFAULT 'pymupdf',
                            PRIMARY KEY (session_id, parse_method, id),
                            FOREIGN KEY (session_id) REFERENCES pdf_chat_sessions(id) ON DELETE CASCADE
                        )
                    """)
                    # 2. 迁移旧数据，pymupdf4llm -> pymupdf
                    try:
                        cursor.execute("""
                            INSERT OR IGNORE INTO pdf_structure_elements_v2
                                (id, session_id, type, page, bbox_json, content, html, latex,
                                 confidence, metadata_json, parse_method)
                            SELECT
                                id, session_id, type, page, bbox_json, content, html, latex,
                                confidence, metadata_json,
                                CASE WHEN parse_method = 'pymupdf4llm' OR parse_method IS NULL
                                     THEN 'pymupdf' ELSE parse_method END
                            FROM pdf_structure_elements
                        """)
                    except Exception as mig_err:
                        logger.warning(f"[DB] 数据迁移失败（继续使用空表）: {mig_err}")
                    # 3. 替换旧表
                    cursor.execute("DROP TABLE pdf_structure_elements")
                    cursor.execute("ALTER TABLE pdf_structure_elements_v2 RENAME TO pdf_structure_elements")
                    logger.info("[DB] pdf_structure_elements 迁移完成")
            else:
                # 全新安装，直接创建新表
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS pdf_structure_elements (
                        id TEXT NOT NULL,
                        session_id TEXT NOT NULL,
                        type TEXT NOT NULL,
                        page INTEGER NOT NULL,
                        bbox_json TEXT NOT NULL,
                        content TEXT,
                        html TEXT,
                        latex TEXT,
                        confidence REAL DEFAULT 1.0,
                        metadata_json TEXT DEFAULT '{}',
                        parse_method TEXT NOT NULL DEFAULT 'pymupdf',
                        PRIMARY KEY (session_id, parse_method, id),
                        FOREIGN KEY (session_id) REFERENCES pdf_chat_sessions(id) ON DELETE CASCADE
                    )
                """)

            # 索引
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_structure_elements_session "
                "ON pdf_structure_elements(session_id, page)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_structure_elements_method "
                "ON pdf_structure_elements(session_id, parse_method)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_structure_elements_method_page "
                "ON pdf_structure_elements(session_id, parse_method, page)"
            )

            # ==================== LLM Providers 表 ====================
            # 存储 LLM Provider 配置（跨浏览器/客户端共享）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS llm_providers (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    api_host TEXT,
                    anthropic_api_host TEXT,
                    api_key TEXT,
                    api_version TEXT,
                    models_json TEXT NOT NULL DEFAULT '[]',
                    enabled INTEGER NOT NULL DEFAULT 0,
                    is_built_in INTEGER NOT NULL DEFAULT 0,
                    capabilities_json TEXT,
                    custom_headers_json TEXT,
                    timeout INTEGER,
                    sort_order INTEGER,
                    logo TEXT,
                    service_tier TEXT,
                    auth_type TEXT DEFAULT 'apiKey',
                    api_options_json TEXT,
                    rate_limit INTEGER,
                    notes TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            # Active model 设置表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS llm_active_model (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    provider_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            # Provider 相关索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_llm_providers_type ON llm_providers(type)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_llm_providers_enabled ON llm_providers(enabled)")

            # ==================== 助手与提示词管理 ====================

            # 助手表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS assistants (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    emoji TEXT DEFAULT '🤖',
                    description TEXT DEFAULT '',
                    system_prompt TEXT DEFAULT '',
                    model_provider_id TEXT,
                    model_id TEXT,
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    mcp_mode TEXT DEFAULT 'off',
                    mcp_servers_json TEXT DEFAULT '[]',
                    tags_json TEXT DEFAULT '[]',
                    is_built_in INTEGER DEFAULT 0,
                    is_default INTEGER DEFAULT 0,
                    sort_order INTEGER DEFAULT 0,
                    memory_enabled INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            # 话题表（助手内的对话）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS topics (
                    id TEXT PRIMARY KEY,
                    assistant_id TEXT NOT NULL,
                    name TEXT DEFAULT 'New Conversation',
                    prompt_override TEXT,
                    pinned INTEGER DEFAULT 0,
                    message_count INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    last_message_at TEXT,
                    FOREIGN KEY (assistant_id) REFERENCES assistants(id) ON DELETE CASCADE
                )
            """)

            # ── 迁移：topics 增加 last_message_at 列（话题按最近消息排序） ──
            cursor.execute("PRAGMA table_info(topics)")
            topic_cols = [col[1] for col in cursor.fetchall()]
            if 'last_message_at' not in topic_cols:
                cursor.execute("ALTER TABLE topics ADD COLUMN last_message_at TEXT")

            # 话题消息表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS topic_messages (
                    id TEXT PRIMARY KEY,
                    topic_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    blocks_json TEXT DEFAULT '[]',
                    timestamp TEXT NOT NULL,
                    FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE
                )
            """)

            # ── 迁移：topic_messages 增加多版本回答列 ──
            # versions_json: [{content, blocks, timestamp}]；active_version 指向当前展示版本，
            # content/blocks_json 始终镜像当前版本，其余读取逻辑无需改动。
            cursor.execute("PRAGMA table_info(topic_messages)")
            tmsg_cols = [col[1] for col in cursor.fetchall()]
            if 'versions_json' not in tmsg_cols:
                cursor.execute("ALTER TABLE topic_messages ADD COLUMN versions_json TEXT DEFAULT '[]'")
            if 'active_version' not in tmsg_cols:
                cursor.execute("ALTER TABLE topic_messages ADD COLUMN active_version INTEGER DEFAULT 0")

            # 全局提示词模板表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS prompt_templates (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    category TEXT DEFAULT 'Custom',
                    icon TEXT DEFAULT 'edit_note',
                    is_built_in INTEGER DEFAULT 0,
                    sort_order INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            # 跨会话记忆表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS memory_facts (
                    id TEXT PRIMARY KEY,
                    assistant_id TEXT,
                    category TEXT DEFAULT 'preference',
                    content TEXT NOT NULL,
                    source_topic_id TEXT,
                    source_message_id TEXT,
                    confidence REAL DEFAULT 1.0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            # 助手与提示词管理索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_assistants_is_default ON assistants(is_default)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_assistants_sort_order ON assistants(sort_order)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_topics_assistant ON topics(assistant_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_topics_pinned ON topics(assistant_id, pinned DESC, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_topic_messages_topic ON topic_messages(topic_id, timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_prompt_templates_category ON prompt_templates(category)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_memory_facts_assistant ON memory_facts(assistant_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_memory_facts_category ON memory_facts(category)")

            # ==================== 知识库相关表 ====================

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_bases (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    embedding_model_id TEXT DEFAULT '',
                    embedding_provider_id TEXT DEFAULT '',
                    dimensions INTEGER DEFAULT 384,
                    chunk_size INTEGER DEFAULT 500,
                    chunk_overlap INTEGER DEFAULT 50,
                    chunk_method TEXT DEFAULT 'recursive',
                    top_k INTEGER DEFAULT 5,
                    threshold REAL DEFAULT 0.5,
                    semantic_weight REAL DEFAULT 0.7,
                    keyword_weight REAL DEFAULT 0.3,
                    rerank_strategy TEXT DEFAULT 'none',
                    reranker_model_id TEXT DEFAULT '',
                    reranker_provider_id TEXT DEFAULT '',
                    reranker_base_url TEXT DEFAULT '',
                    reranker_api_key TEXT DEFAULT '',
                    query_rewrite_enabled INTEGER DEFAULT 1,
                    index_type TEXT DEFAULT 'auto',
                    document_count INTEGER DEFAULT 0,
                    total_chunks INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_items (
                    id TEXT PRIMARY KEY,
                    base_id TEXT NOT NULL,
                    type TEXT NOT NULL DEFAULT 'file',
                    content TEXT NOT NULL,
                    filename TEXT,
                    file_path TEXT,
                    file_size INTEGER DEFAULT 0,
                    mime_type TEXT,
                    status TEXT DEFAULT 'pending',
                    progress REAL DEFAULT 0,
                    error TEXT,
                    chunk_count INTEGER DEFAULT 0,
                    hash TEXT,
                    metadata_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY (base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_chunks (
                    id TEXT PRIMARY KEY,
                    item_id TEXT NOT NULL,
                    base_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    embedding BLOB,
                    page INTEGER,
                    metadata_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (item_id) REFERENCES knowledge_items(id) ON DELETE CASCADE,
                    FOREIGN KEY (base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE
                )
            """)

            # 知识库索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_items_base ON knowledge_items(base_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_items_status ON knowledge_items(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_items_hash ON knowledge_items(hash)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_item ON knowledge_chunks(item_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_base ON knowledge_chunks(base_id)")

            # ==================== Graph RAG 表 ====================

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_entities (
                    id TEXT PRIMARY KEY,
                    base_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    type TEXT NOT NULL,
                    chunk_ids TEXT NOT NULL DEFAULT '[]',
                    properties TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY (base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_relations (
                    id TEXT PRIMARY KEY,
                    base_id TEXT NOT NULL,
                    source_entity_id TEXT NOT NULL,
                    target_entity_id TEXT NOT NULL,
                    relation_type TEXT NOT NULL,
                    chunk_ids TEXT NOT NULL DEFAULT '[]',
                    properties TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE,
                    FOREIGN KEY (source_entity_id) REFERENCES knowledge_entities(id) ON DELETE CASCADE,
                    FOREIGN KEY (target_entity_id) REFERENCES knowledge_entities(id) ON DELETE CASCADE
                )
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_entities_base ON knowledge_entities(base_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_entities_name_type ON knowledge_entities(base_id, name, type)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_relations_base ON knowledge_relations(base_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_relations_source ON knowledge_relations(source_entity_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_relations_target ON knowledge_relations(target_entity_id)")

            # ==================== 迁移：knowledge_bases 搜索权重列 ====================
            cursor.execute("PRAGMA table_info(knowledge_bases)")
            kb_columns = [col[1] for col in cursor.fetchall()]
            if 'semantic_weight' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN semantic_weight REAL DEFAULT 0.7")
            if 'keyword_weight' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN keyword_weight REAL DEFAULT 0.3")
            if 'reranker_model_id' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN reranker_model_id TEXT DEFAULT ''")
            if 'reranker_provider_id' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN reranker_provider_id TEXT DEFAULT ''")
            if 'reranker_base_url' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN reranker_base_url TEXT DEFAULT ''")
            if 'reranker_api_key' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN reranker_api_key TEXT DEFAULT ''")
            if 'query_rewrite_enabled' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN query_rewrite_enabled INTEGER DEFAULT 1")
            if 'chunk_method' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN chunk_method TEXT DEFAULT 'recursive'")
            if 'index_type' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN index_type TEXT DEFAULT 'auto'")
            if 'enable_graph_rag' not in kb_columns:
                cursor.execute("ALTER TABLE knowledge_bases ADD COLUMN enable_graph_rag INTEGER DEFAULT 0")
            self._migrate_settings(cursor)

            # ==================== 迁移：knowledge_items retry_count 列 ====================
            cursor.execute("PRAGMA table_info(knowledge_items)")
            ki_columns = [col[1] for col in cursor.fetchall()]
            if 'retry_count' not in ki_columns:
                cursor.execute("ALTER TABLE knowledge_items ADD COLUMN retry_count INTEGER DEFAULT 0")

            # ==================== 迁移：knowledge_chunks content_hash 列 ====================
            cursor.execute("PRAGMA table_info(knowledge_chunks)")
            kc_columns = [col[1] for col in cursor.fetchall()]
            if 'content_hash' not in kc_columns:
                cursor.execute("ALTER TABLE knowledge_chunks ADD COLUMN content_hash TEXT")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_hash ON knowledge_chunks(item_id, content_hash)")

            # ==================== 迁移：移除数据库侧 Skill 遗留 ====================
            # 数据库侧 Skill（本质是"助手预设"）已并入「助手」，技能只剩
            # .claude/skills/ 磁盘技能包一种，由 load_skill / read_skill_file
            # 渐进式加载。这里一次性清掉遗留的表与外键列。
            try:
                cursor.execute("PRAGMA table_info(assistants)")
                asst_columns = [col[1] for col in cursor.fetchall()]
                if 'skill_id' in asst_columns:
                    cursor.execute("ALTER TABLE assistants DROP COLUMN skill_id")

                cursor.execute("PRAGMA table_info(agent_profiles)")
                prof_columns = [col[1] for col in cursor.fetchall()]
                if 'skill_ids_json' in prof_columns:
                    cursor.execute("ALTER TABLE agent_profiles DROP COLUMN skill_ids_json")

                cursor.execute("DROP TABLE IF EXISTS skills")
            except Exception as e:
                logger.warning(f"清理数据库侧 Skill 遗留失败（不影响启动）: {e}")

            # ==================== 订阅管理表 ====================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS subscriptions (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    keywords TEXT NOT NULL DEFAULT '[]',
                    sources TEXT NOT NULL DEFAULT '[]',
                    arxiv_categories TEXT DEFAULT '[]',
                    crawl_frequency TEXT DEFAULT 'daily',
                    max_results_per_source INTEGER DEFAULT 20,
                    enabled INTEGER DEFAULT 1,
                    last_crawl_at TEXT,
                    total_papers_found INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_subscriptions_enabled ON subscriptions(enabled)")

            # ==================== 调度器持久化表 ====================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scheduler_tasks (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    task_type TEXT NOT NULL,
                    enabled INTEGER DEFAULT 1,
                    cron TEXT,
                    interval_hours INTEGER,
                    params_json TEXT DEFAULT '{}',
                    subscription_id TEXT,
                    last_run_at TEXT,
                    next_run_at TEXT,
                    last_status TEXT,
                    last_error TEXT,
                    last_duration_ms INTEGER,
                    run_count INTEGER DEFAULT 0,
                    error_count INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_scheduler_tasks_enabled ON scheduler_tasks(enabled)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_scheduler_tasks_type ON scheduler_tasks(task_type)")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scheduler_logs (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    task_name TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    status TEXT NOT NULL,
                    duration_ms INTEGER,
                    result_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_scheduler_logs_task ON scheduler_logs(task_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_scheduler_logs_status ON scheduler_logs(status)")

            # ==================== 论文交互与偏好学习表 ====================
            # 用户交互记录（偏好学习数据源，事件溯源模式）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS paper_interactions (
                    id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL,
                    interaction_type TEXT NOT NULL,
                    value TEXT,
                    duration_seconds REAL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (paper_id) REFERENCES papers(id)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_paper_interactions_paper ON paper_interactions(paper_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_paper_interactions_type ON paper_interactions(interaction_type, created_at DESC)")

            # 用户偏好画像（聚合计算结果）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_preference_profile (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL DEFAULT '{}',
                    version INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                )
            """)

            # ==================== 深度分析运行（自主 agent harness） ====================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS analysis_runs (
                    id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL,
                    profile_id TEXT,
                    status TEXT NOT NULL DEFAULT 'running',
                    stage TEXT NOT NULL DEFAULT 'plan',
                    budget INTEGER NOT NULL DEFAULT 30,
                    rounds_used INTEGER NOT NULL DEFAULT 0,
                    config_json TEXT NOT NULL DEFAULT '{}',
                    report_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    finished_at TEXT,
                    FOREIGN KEY (paper_id) REFERENCES papers(id)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_runs_paper ON analysis_runs(paper_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_runs_status ON analysis_runs(status)")

            # 事件流：只落结构性事件（工具调用/结论/阶段/干预…），
            # 不落 chunk 与 thinking_delta —— 那是逐字增量，落库等于把一次运行
            # 写成几万行，且刷新页面时前端要的是「发生了什么」而不是打字过程。
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS analysis_events (
                    run_id TEXT NOT NULL,
                    idx INTEGER NOT NULL,
                    type TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, idx),
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(id) ON DELETE CASCADE
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS analysis_todos (
                    run_id TEXT NOT NULL,
                    id TEXT NOT NULL,
                    text TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    note TEXT NOT NULL DEFAULT '',
                    expect TEXT NOT NULL DEFAULT '',
                    position INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (run_id, id),
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(id) ON DELETE CASCADE
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS analysis_findings (
                    run_id TEXT NOT NULL,
                    id TEXT NOT NULL,
                    claim TEXT NOT NULL DEFAULT '',
                    anchors_json TEXT NOT NULL DEFAULT '[]',
                    confidence TEXT NOT NULL DEFAULT 'medium',
                    todo_id TEXT NOT NULL DEFAULT '',
                    detail TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'context',
                    near_duplicate_of TEXT NOT NULL DEFAULT '',
                    edited_by_user INTEGER NOT NULL DEFAULT 0,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, id),
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(id) ON DELETE CASCADE
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_findings_todo ON analysis_findings(run_id, todo_id)")

            # 快筛结论：一篇一行，覆盖式更新（重筛就是改这一行）。
            # 与深读分开存是因为两者的成本与语义都不一样 —— 快筛只看标题摘要，
            # 便宜、可全量跑；深读要翻原文交锚点，只在用户点进去时发生。
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS paper_triage (
                    paper_id TEXT PRIMARY KEY,
                    worth_reading INTEGER NOT NULL DEFAULT 0,
                    confidence REAL NOT NULL DEFAULT 0.5,
                    reason TEXT NOT NULL DEFAULT '',
                    focus TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (paper_id) REFERENCES papers(id)
                )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_paper_triage_worth "
                "ON paper_triage(worth_reading, created_at DESC)"
            )

            # ==================== SPECTER2 Embedding 缓存表 ====================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS paper_embeddings (
                    paper_id TEXT PRIMARY KEY,
                    embedding BLOB NOT NULL,
                    model_version TEXT DEFAULT 'specter2',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (paper_id) REFERENCES papers(id)
                )
            """)

            # ==================== Agent Profiles 表 ====================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS agent_profiles (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    icon TEXT DEFAULT 'science',
                    complexity_level TEXT NOT NULL DEFAULT 'standard',
                    is_default INTEGER DEFAULT 0,
                    is_system INTEGER DEFAULT 0,
                    model_config_json TEXT NOT NULL DEFAULT '{}',
                    mcp_server_ids_json TEXT NOT NULL DEFAULT '[]',
                    knowledge_base_ids_json TEXT NOT NULL DEFAULT '[]',
                    pipeline_params_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_agent_profiles_default ON agent_profiles(is_default)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_agent_profiles_complexity ON agent_profiles(complexity_level)")

            self._create_scheduled_screenings(cursor)

            # ==================== 爬虫基础设施 Schema 迁移 ====================

            # papers 表: 增加 venue, source_id, status, title_normalized
            cursor.execute("PRAGMA table_info(papers)")
            papers_cols = [col[1] for col in cursor.fetchall()]

            if 'venue' not in papers_cols:
                cursor.execute("ALTER TABLE papers ADD COLUMN venue TEXT DEFAULT ''")
            if 'source_id' not in papers_cols:
                cursor.execute("ALTER TABLE papers ADD COLUMN source_id TEXT DEFAULT ''")
            if 'status' not in papers_cols:
                cursor.execute("ALTER TABLE papers ADD COLUMN status TEXT DEFAULT 'discovered'")
            if 'title_normalized' not in papers_cols:
                cursor.execute("ALTER TABLE papers ADD COLUMN title_normalized TEXT DEFAULT ''")
            if 'arxiv_key' not in papers_cols:
                cursor.execute("ALTER TABLE papers ADD COLUMN arxiv_key TEXT DEFAULT ''")
                rows = cursor.execute("SELECT id, source_id, pdf_url, url FROM papers").fetchall()
                cursor.executemany(
                    "UPDATE papers SET arxiv_key = ? WHERE id = ?",
                    ((_arxiv_key(*row), row[0]) for row in rows),
                )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_arxiv_key ON papers(arxiv_key)")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS discovery_jobs (
                    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL,
                    payload TEXT NOT NULL
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_discovery_recent ON discovery_jobs(created_at DESC)")
            sub_cols = {row[1] for row in cursor.execute("PRAGMA table_info(subscriptions)")}
            if "exclude" not in sub_cols:
                cursor.execute("ALTER TABLE subscriptions ADD COLUMN exclude TEXT DEFAULT '[]'")
            if "pdf_only" not in sub_cols:
                cursor.execute("ALTER TABLE subscriptions ADD COLUMN pdf_only INTEGER DEFAULT 0")

            # title_normalized 全量重算：归一化算法随版本演进（v2 标点→空格），
            # 版本迁移仅在 SCHEMA_VERSION 变化时执行一次，重算保证列值与当前算法一致
            cursor.execute("SELECT id, title FROM papers")
            for row in cursor.fetchall():
                norm = _normalize_title(row[1]) if row[1] else ''
                cursor.execute("UPDATE papers SET title_normalized = ? WHERE id = ?", (norm, row[0]))

            # title_normalized 索引
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_papers_title_normalized
                ON papers(title_normalized)
            """)

            # subscription_papers 关联表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS subscription_papers (
                    subscription_id TEXT NOT NULL,
                    paper_id TEXT NOT NULL,
                    crawled_at TEXT NOT NULL,
                    PRIMARY KEY (subscription_id, paper_id),
                    FOREIGN KEY (subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE,
                    FOREIGN KEY (paper_id) REFERENCES papers(id) ON DELETE CASCADE
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_subscription_papers_sub
                ON subscription_papers(subscription_id)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_subscription_papers_paper
                ON subscription_papers(paper_id)
            """)

            # ============ 迁移：finding 的核查类型（v13）============
            # 老行默认 kind='context'：它们提交时没有声明类型，如实记为「未声明」而
            # 不是猜一个 —— 实测这批里约 78% 本来就是自证一致性复述，落 context 也对得上
            cursor.execute("PRAGMA table_info(analysis_findings)")
            finding_cols = [col[1] for col in cursor.fetchall()]
            if 'kind' not in finding_cols:
                cursor.execute(
                    "ALTER TABLE analysis_findings ADD COLUMN kind TEXT NOT NULL DEFAULT 'context'"
                )
            if 'near_duplicate_of' not in finding_cols:
                cursor.execute(
                    "ALTER TABLE analysis_findings ADD COLUMN near_duplicate_of TEXT NOT NULL DEFAULT ''"
                )

            cursor.execute("PRAGMA table_info(analysis_todos)")
            todo_cols = [col[1] for col in cursor.fetchall()]
            if 'expect' not in todo_cols:
                cursor.execute(
                    "ALTER TABLE analysis_todos ADD COLUMN expect TEXT NOT NULL DEFAULT ''"
                )

            # ==================== 迁移：agent_profiles 换新 harness 旋钮 ====================
            self._migrate_agent_profile_params(cursor)
            self._create_research_tables(cursor)
            self._create_interest_tables(cursor)

            self._has_search_index = prepare_search_index(cursor)
            # 打上 schema 版本标记，下次启动跳过上面全部 DDL/迁移
            cursor.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()

            # 种子数据
            self._seed_default_agent_profiles()

    @staticmethod
    def _migrate_settings(cursor):
        cursor.execute("""CREATE TABLE IF NOT EXISTS general_settings (
            id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL
        )""")
        columns = {row[1] for row in cursor.execute("PRAGMA table_info(knowledge_bases)")}
        for column, default in (
            ("vector_backend", "faiss"), ("qdrant_url", ""), ("qdrant_api_key", ""),
            ("embedding_base_url", ""), ("embedding_api_key", ""),
        ):
            if columns and column not in columns:
                cursor.execute(f"ALTER TABLE knowledge_bases ADD COLUMN {column} TEXT DEFAULT '{default}'")

    def general_settings(self) -> dict:
        """仅读取旧库保留的来源、通知、模型和调度偏好，禁止原样返回给客户端。"""
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM general_settings WHERE id=1").fetchone()
            return json.loads(row[0]) if row else {}

    def set_scheduler_autostart(self, enabled: bool) -> None:
        """只写入调度器启停状态，不覆盖旧设置和单个任务。"""
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO general_settings(id,payload) VALUES (1,?)
                   ON CONFLICT(id) DO UPDATE SET payload=json_patch(payload,excluded.payload)""",
                (json.dumps({"scheduler": {"enabled": enabled}}),),
            )

    @staticmethod
    def _create_interest_tables(cursor):
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS research_options (
                id INTEGER PRIMARY KEY CHECK(id=1),
                enabled INTEGER NOT NULL DEFAULT 1,
                recommend INTEGER NOT NULL DEFAULT 1,
                ignored TEXT NOT NULL DEFAULT '[]'
            )
        """)
        cursor.execute("INSERT OR IGNORE INTO research_options(id) VALUES(1)")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS research_signals (
                session_id TEXT NOT NULL REFERENCES pdf_chat_sessions(id) ON DELETE CASCADE,
                page INTEGER NOT NULL CHECK(page>0),
                selection_key TEXT NOT NULL,
                terms TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (session_id,page,selection_key)
            )
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_research_signals_updated
            ON research_signals(updated_at DESC)
        """)

    @staticmethod
    def _create_research_tables(cursor):
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS research_progress (
                session_id TEXT PRIMARY KEY REFERENCES pdf_chat_sessions(id) ON DELETE CASCADE,
                page INTEGER NOT NULL CHECK(page >= 1),
                finished INTEGER NOT NULL DEFAULT 0,
                opened_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS research_projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                question TEXT NOT NULL DEFAULT '',
                keywords_json TEXT NOT NULL DEFAULT '[]',
                active INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_research_active
            ON research_projects(active) WHERE active=1
        """)
        # Keep explicit user annotations if the cited PDF or run disappears.
        # Its live availability is checked on every read and recommendation.
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS research_memories (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK(kind IN ('excerpt','note','question','finding')),
                body TEXT NOT NULL DEFAULT '',
                quote TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                paper_id TEXT,
                session_id TEXT,
                page INTEGER CHECK(page >= 1),
                rects_json TEXT NOT NULL DEFAULT '[]',
                run_id TEXT,
                finding_id TEXT,
                anchors_json TEXT NOT NULL DEFAULT '[]',
                resolved INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_research_memories_project
            ON research_memories(project_id, updated_at DESC)
        """)

    def add_paper(self, paper_data: dict) -> bool:
        """添加论文"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()

                # REPLACE deletes the previous row. Fire its search-index delete trigger too.
                cursor.execute("PRAGMA recursive_triggers=ON")
                cursor.execute("""
                    INSERT OR REPLACE INTO papers (
                        id, title, authors, abstract, source, url, pdf_url,
                        published_date, score, recommendation, topics,
                        has_code, code_url, citation_count,
                        is_analyzed, analysis, analyzed_at,
                        full_text, pdf_local_path, pdf_downloaded,
                        created_at, updated_at,
                        venue, source_id, status, title_normalized, arxiv_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    paper_data.get('id'),
                    paper_data.get('title'),
                    json.dumps(paper_data.get('authors', []), ensure_ascii=False),
                    paper_data.get('abstract', ''),
                    paper_data.get('source', ''),
                    paper_data.get('url', ''),
                    paper_data.get('pdf_url', ''),
                    paper_data.get('published_date', ''),
                    paper_data.get('score', 0.0),
                    paper_data.get('recommendation', 'optional'),
                    json.dumps(paper_data.get('topics', []), ensure_ascii=False),
                    1 if paper_data.get('has_code', False) else 0,
                    paper_data.get('code_url', ''),
                    paper_data.get('citation_count', 0),
                    1 if paper_data.get('is_analyzed', False) else 0,
                    json.dumps(paper_data.get('analysis'), ensure_ascii=False) if paper_data.get('analysis') else None,
                    paper_data.get('analyzed_at'),
                    paper_data.get('full_text', ''),
                    paper_data.get('pdf_local_path', ''),
                    1 if paper_data.get('pdf_downloaded', False) else 0,
                    paper_data.get('created_at', datetime.now().isoformat()),
                    datetime.now().isoformat(),
                    paper_data.get('venue', ''),
                    paper_data.get('source_id', ''),
                    paper_data.get('status', 'discovered'),
                    _normalize_title(paper_data.get('title', '')),
                    _arxiv_key(*(paper_data.get(k) for k in ("id", "source_id", "pdf_url", "url"))),
                ))

                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding paper: {e}")
            return False

    def store_discoveries(self, rows: list[dict], subscription_id: str | None) -> tuple[int, int, list[str]]:
        """Deduplicate and link in one write transaction, preserving prior analysis and notes."""
        added = []
        links = []
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            pending: list[tuple] = []
            identities: set[tuple[str, str]] = set()
            # Each row binds 19 values, including two uses of created_at.
            batch_limit = min(250, conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER) // 19)

            def flush() -> None:
                if not pending:
                    return
                # FTS5 flushes pending index data at statement boundaries inside triggers.
                # One multi-row INSERT avoids a separate index segment per discovery.
                placeholders = "(" + ",".join("?" for _ in pending[0]) + ")"
                conn.execute(
                    """INSERT INTO papers (id, title, authors, abstract, source, url, pdf_url,
                           published_date, topics, has_code, code_url, citation_count, created_at,
                           updated_at, venue, source_id, status, title_normalized, arxiv_key)
                       VALUES """ + ",".join([placeholders] * len(pending)),
                    [value for row in pending for value in row],
                )
                pending.clear()
                identities.clear()

            for p in rows:
                pid = p["id"]
                key = _arxiv_key(pid, p["source_id"], p["pdf_url"], p["url"])
                title = _normalize_title(p["title"])
                # Keep the original SQL authoritative for all possible duplicate matches.
                keys = {("id", pid)}
                if key:
                    keys.add(("arxiv", key))
                if len(title) >= 16:
                    keys.add(("title", title))
                if len(pending) >= batch_limit or not identities.isdisjoint(keys):
                    flush()
                found = conn.execute("SELECT id FROM papers WHERE id = ?", (pid,)).fetchone()
                if not found and key:
                    found = conn.execute(
                        "SELECT id FROM papers WHERE arxiv_key = ? ORDER BY is_analyzed DESC, created_at LIMIT 1",
                        (key,),
                    ).fetchone()
                if not found and len(title) >= 16:
                    found = conn.execute(
                        "SELECT id FROM papers WHERE title_normalized = ? "
                        "AND (? = '' OR arxiv_key = '') ORDER BY is_analyzed DESC, created_at LIMIT 1",
                        (title, key),
                    ).fetchone()
                if found:
                    pid = found[0]
                    conn.execute(
                        "UPDATE papers SET pdf_url = COALESCE(NULLIF(pdf_url,''), ?), "
                        "arxiv_key = COALESCE(NULLIF(arxiv_key,''), ?) WHERE id = ?",
                        (p["pdf_url"], key, pid),
                    )
                else:
                    pending.append((
                        pid, p["title"], json.dumps(p["authors"], ensure_ascii=False),
                        p["abstract"], p["source"], p["url"], p["pdf_url"], p["published_date"],
                        json.dumps(p["topics"], ensure_ascii=False), p["has_code"], p["code_url"],
                        p["citation_count"], p["created_at"], p["created_at"], p["venue"],
                        p["source_id"], p["status"], title, key,
                    ))
                    identities.update(keys)
                    added.append(pid)
                if subscription_id:
                    links.append((subscription_id, pid, now))
            flush()
            if links:
                conn.executemany(
                    "INSERT OR IGNORE INTO subscription_papers"
                    """(subscription_id,paper_id,crawled_at)
                       VALUES (?,?,?)""",
                    links,
                )
        return len(added), len(rows) - len(added), added

    def get_paper(self, paper_id: str) -> Optional[dict]:
        """获取论文"""
        with self._read() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM papers WHERE id = ?", (paper_id,))
            row = cursor.fetchone()

            if row:
                return self._row_to_dict(row)
            return None

    def find_paper_by_title(self, title: str, threshold: float = 0.85) -> Optional[dict]:
        """根据标题查找论文（模糊匹配用于去重）

        委托给 find_paper_by_normalized_title：
        走 title_normalized 索引（精确 + 前缀LIKE限50候选），
        替代旧的 LIMIT 1000 全表扫描 + Python 逐行 Jaccard。

        Args:
            title: 论文标题
            threshold: 相似度阈值 (0-1)

        Returns:
            匹配的论文数据，如果没有找到则返回None
        """
        return self.find_paper_by_normalized_title(title, threshold)

    def _paper_filters(
        self, conn: sqlite3.Connection, filter_type: str, search: str,
        source: str | None, min_score: float,
        topic: str | None, reading_status: str | None, only_unanalyzed: bool = False,
        scope: PaperScope = PaperScope(),
    ) -> tuple[str, list]:
        """列表和总数复用同一组参数化条件，过滤先于排序及分页。"""
        filters = {
            "must_read": "recommendation = 'must_read'",
            "recommended": "recommendation IN ('must_read', 'recommended')",
            "has_code": "has_code = 1",
            "analyzed": "is_analyzed = 1",
            "unanalyzed": "is_analyzed = 0",
        }
        clauses = [filters[filter_type]] if filter_type in filters else []
        params = []
        if only_unanalyzed:
            clauses.append("is_analyzed = 0")
        if search and search.strip():
            term = search.strip().lower()
            match = selective_match(conn, term) if self._has_search_index else None
            if match:
                clauses.append(
                    "papers.rowid IN (SELECT rowid FROM paper_search WHERE paper_search MATCH ?)"
                )
                params.append(match)
            clauses.append("(instr(lower(title), ?) OR instr(lower(authors), ?) OR instr(lower(abstract), ?))")
            params.extend([term] * 3)
        if scope.triage == "pending":
            clauses.append("papers.is_analyzed = 0")
            clauses.append("NOT EXISTS (SELECT 1 FROM paper_triage t WHERE t.paper_id = papers.id)")
        elif scope.triage in ("worth", "skip"):
            clauses.append("EXISTS (SELECT 1 FROM paper_triage t WHERE t.paper_id = papers.id AND t.worth_reading = ?)")
            params.append(int(scope.triage == "worth"))
        if scope.has_pdf:
            clauses.append("(COALESCE(pdf_url, '') <> '' OR COALESCE(pdf_local_path, '') <> '')")
        if scope.job_id:
            clauses.append("""papers.id IN (
                SELECT json_extract(i.value, '$.paper_id')
                FROM discovery_jobs j, json_each(j.payload, '$.items') i WHERE j.id = ?
            )""")
            params.append(scope.job_id)
        if scope.subscription_id:
            clauses.append("papers.id IN (SELECT paper_id FROM subscription_papers WHERE subscription_id=?)")
            params.append(scope.subscription_id)
        if scope.published_from:
            clauses.append("date(substr(published_date,1,10)) >= ?")
            params.append(scope.published_from.isoformat())
        if scope.published_to:
            clauses.append("date(substr(published_date,1,10)) <= ?")
            params.append(scope.published_to.isoformat())
        if source and source != "all":
            clauses.append("source = ?")
            params.append(source)
        if min_score > 0:
            clauses.append("score >= ?")
            params.append(min_score)
        if topic:
            clauses.append("EXISTS (SELECT 1 FROM json_each(papers.topics) WHERE value = ?)")
            params.append(topic)
        if reading_status:
            clauses.append(f"{_PAPER_VISIBLE_STATUS} = ?")
            params.append(reading_status)
        return ("WHERE " + " AND ".join(clauses) if clauses else ""), params

    def get_papers(self, limit: int = 50, offset: int = 0,
                   filter_type: str = "all",
                   only_unanalyzed: bool = False,
                   search: str = "",
                   sort: str = "date",
                   columns: str = "*", *,
                   source: str | None = None, min_score: float = 0,
                   topic: str | None = None, reading_status: str | None = None,
                   include_status: bool = False, scope: PaperScope = PaperScope()) -> list[dict]:
        """获取论文列表，卡片视图通过状态表主键取阅读状态。"""
        with self._read() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            where_sql, params = self._paper_filters(
                conn, filter_type, search, source, min_score, topic, reading_status,
                only_unanalyzed, scope,
            )
            join = _PAPER_STATE_JOIN if include_status or reading_status else ""
            if include_status:
                columns += f", {_PAPER_VISIBLE_STATUS} AS reading_status"

            # Sort clause
            order_sql = "ORDER BY created_at DESC"
            if sort == "score_desc":
                order_sql = "ORDER BY COALESCE(score, 0) DESC, created_at DESC"
            elif sort == "score_asc":
                order_sql = "ORDER BY COALESCE(score, 0) ASC, created_at DESC"
            elif sort == "citations":
                order_sql = "ORDER BY COALESCE(citation_count, 0) DESC, created_at DESC"
            elif sort == "published":
                order_sql = "ORDER BY published_date DESC, created_at DESC"

            query = f"""
                SELECT {columns} FROM papers {join}
                {where_sql}
                {order_sql}, id
                LIMIT ? OFFSET ?
            """

            params.extend([limit, offset])
            cursor.execute(query, params)

            return [self._row_to_dict(row) for row in cursor.fetchall()]

    def update_paper_analysis(self, paper_id: str, analysis: dict,
                             score: float, recommendation: str) -> bool:
        """更新论文分析结果"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()

                # 序列化 analysis，处理 datetime 对象
                def json_serializer(obj):
                    if hasattr(obj, 'isoformat'):
                        return obj.isoformat()
                    if hasattr(obj, 'value'):  # Enum
                        return obj.value
                    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

                cursor.execute("""
                    UPDATE papers
                    SET is_analyzed = 1,
                        analysis = ?,
                        score = ?,
                        recommendation = ?,
                        analyzed_at = ?,
                        updated_at = ?
                    WHERE id = ?
                """, (
                    json.dumps(analysis, ensure_ascii=False, default=json_serializer),
                    score,
                    recommendation,
                    datetime.now().isoformat(),
                    datetime.now().isoformat(),
                    paper_id
                ))

                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating analysis: {e}")
            return False

    def update_paper_pdf(self, paper_id: str, pdf_path: str, full_text: str = "") -> bool:
        """更新论文PDF信息"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    UPDATE papers
                    SET pdf_downloaded = 1,
                        pdf_local_path = ?,
                        full_text = ?,
                        updated_at = ?
                    WHERE id = ?
                """, (
                    pdf_path,
                    full_text,
                    datetime.now().isoformat(),
                    paper_id
                ))

                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating PDF: {e}")
            return False

    def get_unanalyzed_papers(self, limit: int = 50) -> list[dict]:
        """获取未分析的论文"""
        return self.get_papers(limit=limit, only_unanalyzed=True)

    def get_paper_count(
        self, filter_type: str = "all", search: str = "", *,
        source: str | None = None, min_score: float = 0,
        topic: str | None = None, reading_status: str | None = None,
        scope: PaperScope = PaperScope(),
    ) -> int:
        join = _PAPER_STATE_JOIN if reading_status else ""
        with self._read() as conn:
            where_sql, params = self._paper_filters(
                conn, filter_type, search, source, min_score, topic, reading_status, scope=scope,
            )
            return conn.execute(
                f"SELECT COUNT(*) FROM papers {join} {where_sql}", params,
            ).fetchone()[0]

    def get_stats(self) -> dict:
        """Share an aggregate only while its SQLite snapshot and local date are current."""
        # data_version 只能在同一连接上比较。这个连接只读，所以包括其他进程
        # 在内的所有提交都能触发失效。锁还避免并发刷新重复扫描全表。
        requested_at = perf_counter_ns()
        with self._stats_lock:
            today = datetime.now().date().isoformat()
            # Only share a validation that started *after* this request arrived.
            # Calls arriving during a scan must still see any intervening commit.
            if (self._stats_cache is not None and self._stats_checked_at > requested_at
                    and self._stats_cache[0][1] == today):
                return deepcopy(self._stats_cache[1])
            if self._stats_conn is None:
                self._stats_conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
                self._stats_conn.execute("PRAGMA query_only=ON")
            checked_at = perf_counter_ns()
            with self._stats_conn as conn:
                conn.execute("BEGIN")
                revision = conn.execute("PRAGMA data_version").fetchone()[0]
                key = (revision, today)
                if self._stats_cache is None or self._stats_cache[0] != key:
                    self._stats_cache = (key, self._compute_stats(conn, today))
            self._stats_checked_at = checked_at
            return deepcopy(self._stats_cache[1])

    def close_readers(self) -> None:
        self.readers.close()
        with self._stats_lock:
            if self._stats_conn is not None:
                self._stats_conn.close()
                self._stats_conn = None
                self._stats_cache = None

    @staticmethod
    def _compute_stats(conn: sqlite3.Connection, today: str) -> dict:
        cursor = conn.cursor()
        total, today_count, analyzed, avg_score = cursor.execute("""
            SELECT COUNT(*), COUNT(*) FILTER (WHERE created_at LIKE ?),
                   COUNT(*) FILTER (WHERE is_analyzed = 1), AVG(score) FILTER (WHERE score > 0)
            FROM papers
        """, (f"{today}%",)).fetchone()
        avg_score = avg_score or 0.0

        # 相同主题组合只解码一次，保留重复主题的计数和同分时首次出现的顺序。
        topic_count = {}
        for encoded, occurrences in cursor.execute("""
            SELECT topics, COUNT(*) FROM papers
            WHERE topics IS NOT NULL AND topics != '[]'
            GROUP BY topics ORDER BY MIN(rowid)
        """):
            for topic in json.loads(encoded):
                topic_count[topic] = topic_count.get(topic, 0) + occurrences

        trending_topics = sorted(topic_count.items(), key=lambda x: x[1], reverse=True)[:5]
        sources = dict(cursor.execute("SELECT source, COUNT(*) FROM papers GROUP BY source"))
        pending, worth, later = cursor.execute("""
            SELECT COUNT(*) FILTER (WHERE t.paper_id IS NULL AND p.is_analyzed = 0),
                   COUNT(*) FILTER (WHERE t.worth_reading = 1 AND p.is_analyzed = 0),
                   COUNT(*) FILTER (WHERE s.reading_status = 'read-later' AND s.is_favorited = 0)
            FROM papers p LEFT JOIN paper_triage t ON t.paper_id = p.id
            LEFT JOIN paper_user_state s ON s.paper_id = p.id
        """).fetchone()

        return {
            "sources": sources,
            "triage_pending": pending,
            "worth_pending": worth,
            "read_later": later,
            "total_papers": total,
            "today_papers": today_count,
            "analyzed_papers": analyzed,
            "unanalyzed_papers": total - analyzed,
            "avg_score": round(avg_score, 2),
            "trending_topics": [
                {"name": name, "count": count}
                for name, count in trending_topics
            ],
        }

    def _row_to_dict(self, row: sqlite3.Row) -> dict:
        """将数据库行转换为字典"""
        d = dict(row)

        # 解析JSON字段
        if d.get('authors'):
            d['authors'] = json.loads(d['authors'])
        if d.get('topics'):
            d['topics'] = json.loads(d['topics'])
        if d.get('analysis'):
            d['analysis'] = json.loads(d['analysis'])

        # 转换布尔值
        d['has_code'] = bool(d.get('has_code'))
        d['is_analyzed'] = bool(d.get('is_analyzed'))
        d['pdf_downloaded'] = bool(d.get('pdf_downloaded'))

        return d

    # 报告相关方法
    def add_report(self, report_data: dict) -> bool:
        """添加报告"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT INTO reports (id, title, report_type, content, paper_count, paper_ids, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    report_data['id'],
                    report_data['title'],
                    report_data['report_type'],
                    report_data.get('content', ''),
                    report_data.get('paper_count', 0),
                    json.dumps(report_data.get('paper_ids', [])),
                    report_data.get('status', 'draft'),
                    report_data.get('created_at', datetime.now().isoformat())
                ))

                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding report: {e}")
            return False

    def get_reports(self, limit: int = 20) -> list[dict]:
        """获取报告列表"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("""
                SELECT * FROM reports
                ORDER BY created_at DESC
                LIMIT ?
            """, (limit,))

            reports = []
            for row in cursor.fetchall():
                d = dict(row)
                if d.get('paper_ids'):
                    d['paper_ids'] = json.loads(d['paper_ids'])
                reports.append(d)

            return reports

    def get_report(self, report_id: str) -> Optional[dict]:
        """获取单个报告"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM reports WHERE id = ?", (report_id,))
            row = cursor.fetchone()

            if row:
                d = dict(row)
                if d.get('paper_ids'):
                    d['paper_ids'] = json.loads(d['paper_ids'])
                return d
            return None

    def delete_report(self, report_id: str) -> bool:
        """删除报告"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM reports WHERE id = ?", (report_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting report: {e}")
            return False

    # ==================== 精讲相关方法 ====================

    def add_lecture(self, lecture_data: dict) -> bool:
        """添加精讲报告 (v2.0)"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO lectures (
                        id, paper_id, document_id, paper_title, mode,
                        overview, sections, key_tables, key_figures,
                        glossary, repro_checklist, summary, prerequisites,
                        difficulty_level, estimated_reading_time,
                        math_detail_enabled, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    lecture_data['id'],
                    lecture_data['paper_id'],
                    lecture_data.get('document_id'),
                    lecture_data['paper_title'],
                    lecture_data.get('mode', 'quick'),
                    json.dumps(lecture_data.get('overview'), ensure_ascii=False) if lecture_data.get('overview') else None,
                    json.dumps(lecture_data.get('sections', []), ensure_ascii=False),
                    json.dumps(lecture_data.get('key_tables', []), ensure_ascii=False),
                    json.dumps(lecture_data.get('key_figures', []), ensure_ascii=False),
                    json.dumps(lecture_data.get('glossary', []), ensure_ascii=False),
                    json.dumps(lecture_data.get('repro_checklist', []), ensure_ascii=False),
                    lecture_data.get('summary', ''),
                    json.dumps(lecture_data.get('prerequisites', []), ensure_ascii=False),
                    lecture_data.get('difficulty_level', 'intermediate'),
                    lecture_data.get('estimated_reading_time', 30),
                    1 if lecture_data.get('math_detail_enabled') else 0,
                    lecture_data.get('status', 'pending'),
                    lecture_data.get('created_at', datetime.now().isoformat())
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding lecture: {e}")
            return False

    def get_lecture(self, lecture_id: str) -> Optional[dict]:
        """获取精讲报告 (v2.0)"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                # 解析 JSON 字段
                json_fields = ['overview', 'sections', 'key_tables', 'key_figures',
                               'glossary', 'repro_checklist', 'prerequisites']
                for field in json_fields:
                    if d.get(field):
                        try:
                            d[field] = json.loads(d[field])
                        except json.JSONDecodeError:
                            pass
                # 转换布尔值
                d['math_detail_enabled'] = bool(d.get('math_detail_enabled', 0))
                return d
            return None

    def get_lectures(self, limit: int = 20, paper_id: str = None) -> list[dict]:
        """获取精讲列表 (v2.0)"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if paper_id:
                cursor.execute("""
                    SELECT * FROM lectures WHERE paper_id = ?
                    ORDER BY created_at DESC LIMIT ?
                """, (paper_id, limit))
            else:
                cursor.execute("""
                    SELECT * FROM lectures ORDER BY created_at DESC LIMIT ?
                """, (limit,))
            lectures = []
            json_fields = ['overview', 'sections', 'key_tables', 'key_figures',
                           'glossary', 'repro_checklist', 'prerequisites']
            for row in cursor.fetchall():
                d = dict(row)
                for field in json_fields:
                    if d.get(field):
                        try:
                            d[field] = json.loads(d[field])
                        except json.JSONDecodeError:
                            pass
                d['math_detail_enabled'] = bool(d.get('math_detail_enabled', 0))
                lectures.append(d)
            return lectures

    def update_lecture(self, lecture_id: str, update_data: dict) -> bool:
        """更新精讲报告"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []
                for key, value in update_data.items():
                    if key in ('sections', 'prerequisites'):
                        value = json.dumps(value, ensure_ascii=False)
                    sets.append(f"{key} = ?")
                    params.append(value)
                params.append(lecture_id)
                cursor.execute(f"UPDATE lectures SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating lecture: {e}")
            return False

    def delete_lecture(self, lecture_id: str) -> bool:
        """删除精讲报告"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM lectures WHERE id = ?", (lecture_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting lecture: {e}")
            return False

    def add_qa_session(self, session_data: dict) -> bool:
        """添加问答会话"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO lecture_qa_sessions (
                        id, lecture_id, messages, paper_context, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    session_data['id'],
                    session_data['lecture_id'],
                    json.dumps(session_data.get('messages', []), ensure_ascii=False),
                    session_data.get('paper_context', ''),
                    session_data.get('created_at', datetime.now().isoformat()),
                    datetime.now().isoformat()
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding QA session: {e}")
            return False

    def get_qa_session(self, session_id: str) -> Optional[dict]:
        """获取问答会话"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM lecture_qa_sessions WHERE id = ?", (session_id,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                if d.get('messages'):
                    d['messages'] = json.loads(d['messages'])
                return d
            return None

    def update_qa_session(self, session_id: str, messages: list) -> bool:
        """更新问答会话消息"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE lecture_qa_sessions
                    SET messages = ?, updated_at = ?
                    WHERE id = ?
                """, (
                    json.dumps(messages, ensure_ascii=False),
                    datetime.now().isoformat(),
                    session_id
                ))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating QA session: {e}")
            return False

    # ==================== PDF Chat 相关方法 ====================

    def add_pdf_chat_session(self, session_data: dict) -> bool:
        """添加PDF问答会话"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO pdf_chat_sessions (
                        id, title, filename, pdf_path, full_text,
                        page_count, text_length, indexed_chunks, index_path,
                        created_at, updated_at, last_message_at,
                        markdown_text, structure_status, paper_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    session_data['id'],
                    session_data['title'],
                    session_data['filename'],
                    session_data['pdf_path'],
                    session_data.get('full_text', ''),
                    session_data.get('page_count', 0),
                    session_data.get('text_length', 0),
                    session_data.get('indexed_chunks', 0),
                    session_data.get('index_path'),
                    session_data.get('created_at', datetime.now().isoformat()),
                    datetime.now().isoformat(),
                    None,
                    session_data.get('markdown_text', ''),
                    session_data.get('structure_status', 'pending'),
                    session_data.get('paper_id'),
                ))
                conn.commit()
                return True
        except Exception as e:
            import traceback
            print(f"Error adding PDF chat session: {e}")
            traceback.print_exc()
            return False

    def get_pdf_chat_session(self, session_id: str) -> Optional[dict]:
        """获取PDF问答会话"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM pdf_chat_sessions WHERE id = ?", (session_id,))
            row = cursor.fetchone()
            if row:
                return dict(row)
            return None

    def get_pdf_chat_metadata(self, session_id: str) -> dict | None:
        """阅读器速答只需文档标识和页信息，避免读取全文和 Markdown。"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT id, title, filename, pdf_path, page_count, text_length, "
                "indexed_chunks, created_at, updated_at, last_message_at, paper_id, "
                "current_parse_method, structure_status "
                "FROM pdf_chat_sessions WHERE id = ?", (session_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_pdf_chat_session_by_paper(self, paper_id: str) -> Optional[dict]:
        """按 paper_id 找已导入的会话

        「导入到 PDF Reader」要能反复点（分析页的每个证据锚点都会走这条路），
        每次都新建会话的话，同一篇论文会攒出一堆重复条目，而用户之前在旧会话里
        做的高亮、笔记、问答全成了孤儿。取最近一条复用。
        """
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM pdf_chat_sessions WHERE paper_id = ? ORDER BY created_at DESC LIMIT 1",
                (paper_id,),
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_pdf_chat_sessions(self, limit: int = 20, offset: int = 0) -> list[dict]:
        """获取PDF问答会话列表（显式列投影，排除 full_text/markdown_text 两份全文）"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.id, s.title, s.filename, s.pdf_path, s.page_count,
                       s.text_length, s.indexed_chunks, s.structure_status, s.paper_id,
                       s.folder_id, s.tags_json, s.pinned, s.archived,
                       s.created_at, s.updated_at, s.last_message_at,
                       COUNT(m.id) as message_count
                FROM pdf_chat_sessions s
                LEFT JOIN pdf_chat_messages m ON s.id = m.session_id
                GROUP BY s.id
                ORDER BY s.created_at DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))
            return [dict(row) for row in cursor.fetchall()]

    def update_pdf_chat_session(self, session_id: str, update_data: dict) -> bool:
        """更新PDF问答会话"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []
                for key, value in update_data.items():
                    sets.append(f"{key} = ?")
                    params.append(value)
                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(session_id)
                cursor.execute(f"UPDATE pdf_chat_sessions SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating PDF chat session: {e}")
            return False

    def delete_pdf_chat_session(self, session_id: str) -> bool:
        """删除PDF问答会话（级联删除线程和消息）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                # 先删除结构元素
                cursor.execute("DELETE FROM pdf_structure_elements WHERE session_id = ?", (session_id,))
                # 删除消息
                cursor.execute("DELETE FROM pdf_chat_messages WHERE session_id = ?", (session_id,))
                # 删除线程
                cursor.execute("DELETE FROM pdf_chat_threads WHERE session_id = ?", (session_id,))
                # 再删除会话
                cursor.execute("DELETE FROM pdf_chat_sessions WHERE id = ?", (session_id,))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error deleting PDF chat session: {e}")
            return False

    # ==================== PDF Structure Elements CRUD ====================

    @staticmethod
    def _normalize_parse_method(method: str) -> str:
        """归一化 parse_method（alias -> canonical）"""
        if method == "pymupdf4llm" or method is None:
            return "pymupdf"
        return method

    def save_structure_elements(self, session_id: str, elements: list[dict], parse_method: str = "pymupdf") -> bool:
        """保存 PDF 结构化元素（按 parse_method 分组缓存，只删对应方法的旧数据）"""
        parse_method = self._normalize_parse_method(parse_method)
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                # 只删除同一方法的旧数据，保留其他方法的缓存
                cursor.execute(
                    "DELETE FROM pdf_structure_elements WHERE session_id = ? AND parse_method = ?",
                    (session_id, parse_method),
                )
                cursor.executemany("""
                    INSERT OR REPLACE INTO pdf_structure_elements
                        (id, session_id, type, page, bbox_json, content, html, latex, confidence, metadata_json, parse_method)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [
                    (
                        elem["id"],
                        session_id,
                        elem["type"],
                        elem["page"],
                        elem.get("bbox_json") or json.dumps(elem.get("bbox", {})),
                        elem.get("content", ""),
                        elem.get("html"),
                        elem.get("latex"),
                        elem.get("confidence", 1.0),
                        elem.get("metadata_json") or json.dumps(elem.get("metadata", {})),
                        parse_method,
                    )
                    for elem in elements
                ])
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error saving structure elements: {e}")
            return False

    def save_structure_elements_page(
        self, session_id: str, page: int, elements: list[dict], parse_method: str = "pymupdf"
    ) -> bool:
        """页级写入：仅删除并重写该页+该方法的数据"""
        parse_method = self._normalize_parse_method(parse_method)
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM pdf_structure_elements WHERE session_id = ? AND parse_method = ? AND page = ?",
                    (session_id, parse_method, page),
                )
                cursor.executemany("""
                    INSERT OR REPLACE INTO pdf_structure_elements
                        (id, session_id, type, page, bbox_json, content, html, latex, confidence, metadata_json, parse_method)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [
                    (
                        elem["id"],
                        session_id,
                        elem["type"],
                        elem.get("page", page),
                        elem.get("bbox_json") or json.dumps(elem.get("bbox", {})),
                        elem.get("content", ""),
                        elem.get("html"),
                        elem.get("latex"),
                        elem.get("confidence", 1.0),
                        elem.get("metadata_json") or json.dumps(elem.get("metadata", {})),
                        parse_method,
                    )
                    for elem in elements
                ])
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error saving structure elements (page {page}): {e}")
            return False

    def get_parsed_pages(self, session_id: str, parse_method: str) -> list[int]:
        """查询已解析的页码列表"""
        parse_method = self._normalize_parse_method(parse_method)
        with self._connect() as conn:
            cursor = conn.cursor()
            # 同时匹配 canonical 和 alias
            methods = [parse_method]
            if parse_method == "pymupdf":
                methods.append("pymupdf4llm")
            placeholders = ",".join("?" * len(methods))
            cursor.execute(
                f"SELECT DISTINCT page FROM pdf_structure_elements "
                f"WHERE session_id = ? AND parse_method IN ({placeholders}) ORDER BY page",
                [session_id] + methods,
            )
            return [row[0] for row in cursor.fetchall()]

    def get_structure_elements(
        self, session_id: str, page: int | None = None, parse_method: str | None = None
    ) -> list[dict]:
        """获取 PDF 结构化元素（可按 parse_method 过滤）"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            conditions = ["session_id = ?"]
            params: list = [session_id]

            if page is not None:
                conditions.append("page = ?")
                params.append(page)
            if parse_method is not None:
                canonical = self._normalize_parse_method(parse_method)
                # 同时匹配 canonical 和 alias
                methods = [canonical]
                if canonical == "pymupdf":
                    methods.append("pymupdf4llm")
                placeholders = ",".join("?" * len(methods))
                conditions.append(f"parse_method IN ({placeholders})")
                params.extend(methods)

            where = " AND ".join(conditions)
            cursor.execute(
                f"SELECT * FROM pdf_structure_elements WHERE {where} ORDER BY page",
                params,
            )
            rows = [dict(row) for row in cursor.fetchall()]
            # 反序列化 JSON 字段
            for row in rows:
                try:
                    row["bbox"] = json.loads(row.pop("bbox_json", "{}"))
                except (json.JSONDecodeError, TypeError):
                    row["bbox"] = {}
                try:
                    row["metadata"] = json.loads(row.pop("metadata_json", "{}"))
                except (json.JSONDecodeError, TypeError):
                    row["metadata"] = {}
            return rows

    def add_pdf_chat_message(self, message_data: dict) -> bool:
        try:
            return self.save_pdf_chat_messages(
                message_data["session_id"], message_data.get("thread_id"), [message_data],
            )
        except sqlite3.Error:
            logger.exception("PDF 消息保存失败")
            return False

    def save_pdf_chat_messages(
        self, session_id: str, thread_id: str | None, messages: list[dict],
        new_title: str | None = None,
    ) -> bool:
        """将消息、可选的新对话和计数一起提交。写入失败时整体回滚。"""
        now = datetime.now().isoformat()
        rows = []
        for msg in messages:
            timestamp = msg.get("timestamp") or now
            rows.append((
                msg["id"], session_id, thread_id, msg["role"], msg["content"],
                json.dumps(msg.get("references", []), ensure_ascii=False),
                json.dumps(msg.get("blocks") or [], ensure_ascii=False),
                json.dumps(msg["selections"], ensure_ascii=False) if msg.get("selections") else None,
                msg.get("attachment_context"),
                timestamp.isoformat() if isinstance(timestamp, datetime) else timestamp,
            ))

        with self._connect() as conn:
            if new_title is not None:
                created = conn.execute("""
                    INSERT INTO pdf_chat_threads (id, session_id, title, message_count, created_at)
                    SELECT ?, id, ?, 0, ? FROM pdf_chat_sessions WHERE id = ?
                """, (thread_id, new_title, now, session_id))
                if not created.rowcount:
                    return False
            if thread_id:
                changed = conn.execute("""
                    UPDATE pdf_chat_threads SET message_count = message_count + ?, updated_at = ?
                    WHERE id = ? AND session_id = ?
                """, (len(rows), now, thread_id, session_id))
                if not changed.rowcount:
                    return False

            conn.executemany("""
                INSERT INTO pdf_chat_messages (
                    id, session_id, thread_id, role, content, ref_chunks, blocks_json,
                    selections_json, attachment_context, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, rows)
            conn.execute("""
                UPDATE pdf_chat_sessions SET last_message_at = ?, updated_at = ? WHERE id = ?
            """, (now, now, session_id))
            return True

    def get_pdf_chat_history(
        self, session_id: str, thread_id: str | None, limit: int, before: str | None = None,
    ) -> list[dict]:
        """按写入顺序取最近几条，重试只看目标之前的消息。跳过工具块和版本快照。"""
        if limit <= 0:
            return []
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT role, content, selections_json, attachment_context
                FROM pdf_chat_messages
                WHERE session_id = ? AND thread_id IS ?
                  AND (? IS NULL OR rowid < (SELECT rowid FROM pdf_chat_messages WHERE id = ?))
                ORDER BY rowid DESC LIMIT ?
            """, (session_id, thread_id, before, before, limit)).fetchall()
            return [dict(row) for row in reversed(rows)]

    def get_pdf_chat_messages(self, session_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取PDF问答消息列表"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM pdf_chat_messages
                WHERE session_id = ?
                ORDER BY replace(timestamp, ' ', 'T'), rowid
                LIMIT ? OFFSET ?
            """, (session_id, limit, offset))
            messages = []
            for row in cursor.fetchall():
                d = dict(row)
                if d.get('ref_chunks'):
                    d['references'] = json.loads(d['ref_chunks'])
                    del d['ref_chunks']
                else:
                    d['references'] = []
                # Load blocks
                if d.get('blocks_json'):
                    d['blocks'] = json.loads(d['blocks_json'])
                    del d['blocks_json']
                else:
                    d['blocks'] = []
                # Load selections
                if d.get('selections_json'):
                    d['selections'] = json.loads(d['selections_json'])
                    del d['selections_json']
                else:
                    d['selections'] = None
                    d.pop('selections_json', None)
                # 多版本回答（重新生成会追加版本）
                d['versions'] = json.loads(d.pop('versions_json', None) or '[]')
                d['activeVersion'] = int(d.get('active_version') or 0)
                d.pop('active_version', None)
                # 知识库引用（刷新后重建"参考来源"面板）
                d['kbCitations'] = json.loads(d.pop('kb_citations_json', None) or 'null') or []
                messages.append(d)
            return messages

    def get_pdf_chat_message_count(self, session_id: str) -> int:
        """获取会话消息数量"""
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM pdf_chat_messages WHERE session_id = ?",
                (session_id,)
            )
            return cursor.fetchone()[0]

    def clear_pdf_chat_messages(self, session_id: str) -> bool:
        """清空会话消息"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM pdf_chat_messages WHERE session_id = ?", (session_id,))
                cursor.execute("""
                    UPDATE pdf_chat_sessions
                    SET last_message_at = NULL, updated_at = ?
                    WHERE id = ?
                """, (datetime.now().isoformat(), session_id))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error clearing PDF chat messages: {e}")
            return False

    def rename_pdf_chat_session(self, session_id: str, new_title: str) -> bool:
        """重命名PDF问答会话"""
        return self.update_pdf_chat_session(session_id, {"title": new_title})

    # ==================== PDF Chat Thread 线程相关方法 ====================

    def add_pdf_chat_thread(self, thread_data: dict) -> bool:
        """添加对话线程"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO pdf_chat_threads (
                        id, session_id, title, message_count, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    thread_data['id'],
                    thread_data['session_id'],
                    thread_data.get('title', '新对话'),
                    thread_data.get('message_count', 0),
                    thread_data.get('created_at', datetime.now().isoformat()),
                    thread_data.get('updated_at')
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding PDF chat thread: {e}")
            return False

    def get_pdf_chat_threads(self, session_id: str) -> list[dict]:
        """获取会话的所有对话线程"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM pdf_chat_threads
                WHERE session_id = ?
                ORDER BY updated_at DESC NULLS LAST, created_at DESC
            """, (session_id,))
            return [dict(row) for row in cursor.fetchall()]

    def get_pdf_chat_thread(self, thread_id: str) -> dict | None:
        """获取单个对话线程"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM pdf_chat_threads WHERE id = ?", (thread_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_pdf_chat_thread(self, thread_id: str, update_data: dict) -> bool:
        """更新对话线程"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []
                for key, value in update_data.items():
                    sets.append(f"{key} = ?")
                    params.append(value)
                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(thread_id)
                cursor.execute(f"UPDATE pdf_chat_threads SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating PDF chat thread: {e}")
            return False

    def delete_pdf_chat_thread(self, thread_id: str) -> bool:
        """删除对话线程（级联删除消息）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                # 先删除该线程的消息
                cursor.execute("DELETE FROM pdf_chat_messages WHERE thread_id = ?", (thread_id,))
                # 再删除线程
                cursor.execute("DELETE FROM pdf_chat_threads WHERE id = ?", (thread_id,))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error deleting PDF chat thread: {e}")
            return False

    def get_pdf_chat_thread_messages(self, thread_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取线程的消息列表"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM pdf_chat_messages
                WHERE thread_id = ?
                ORDER BY replace(timestamp, ' ', 'T'), rowid
                LIMIT ? OFFSET ?
            """, (thread_id, limit, offset))
            messages = []
            for row in cursor.fetchall():
                d = dict(row)
                if d.get('ref_chunks'):
                    d['references'] = json.loads(d['ref_chunks'])
                    del d['ref_chunks']
                else:
                    d['references'] = []
                # Load blocks
                if d.get('blocks_json'):
                    d['blocks'] = json.loads(d['blocks_json'])
                    del d['blocks_json']
                else:
                    d['blocks'] = []
                # Load selections
                if d.get('selections_json'):
                    d['selections'] = json.loads(d['selections_json'])
                    del d['selections_json']
                else:
                    d['selections'] = None
                    d.pop('selections_json', None)
                # 多版本回答（重新生成会追加版本）
                d['versions'] = json.loads(d.pop('versions_json', None) or '[]')
                d['activeVersion'] = int(d.get('active_version') or 0)
                d.pop('active_version', None)
                # 知识库引用（刷新后重建"参考来源"面板）
                d['kbCitations'] = json.loads(d.pop('kb_citations_json', None) or 'null') or []
                messages.append(d)
            return messages

    def clear_pdf_chat_thread_messages(self, thread_id: str) -> bool:
        """清空线程消息"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM pdf_chat_messages WHERE thread_id = ?", (thread_id,))
                cursor.execute("""
                    UPDATE pdf_chat_threads
                    SET message_count = 0, updated_at = ?
                    WHERE id = ?
                """, (datetime.now().isoformat(), thread_id))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error clearing PDF chat thread messages: {e}")
            return False

    def delete_pdf_chat_message(self, message_id: str) -> bool:
        """删除单条消息"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                # 获取消息的 thread_id 以便更新计数
                cursor.execute("SELECT thread_id FROM pdf_chat_messages WHERE id = ?", (message_id,))
                row = cursor.fetchone()
                if not row:
                    return False

                thread_id = row[0]

                # 删除消息
                cursor.execute("DELETE FROM pdf_chat_messages WHERE id = ?", (message_id,))

                # 如果有 thread_id，更新线程消息计数
                if thread_id:
                    cursor.execute("""
                        UPDATE pdf_chat_threads
                        SET message_count = message_count - 1, updated_at = ?
                        WHERE id = ?
                    """, (datetime.now().isoformat(), thread_id))

                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting PDF chat message: {e}")
            return False

    # ==================== PDF 回答多版本（重新生成） ====================

    def get_pdf_chat_message(self, message_id: str) -> Optional[dict]:
        """按 id 取单条 PDF 问答消息（含 blocks/versions）"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM pdf_chat_messages WHERE id = ?", (message_id,))
            row = cursor.fetchone()
            if not row:
                return None
            d = dict(row)
            d['blocks'] = json.loads(d.pop('blocks_json', None) or '[]')
            d['versions'] = json.loads(d.pop('versions_json', None) or '[]')
            d['activeVersion'] = int(d.pop('active_version', 0) or 0)
            return d

    def add_pdf_message_version(self, message_id: str, content: str, blocks: list) -> Optional[dict]:
        """把一次新生成追加为该消息的新版本并设为当前版本"""
        msg = self.get_pdf_chat_message(message_id)
        if not msg:
            return None
        # 首次重试成功后才把旧回答和新版本一次写入，失败不改动原记录。
        versions = list(msg['versions']) or [{
            'content': msg.get('content') or '',
            'blocks': msg.get('blocks') or [],
            'timestamp': msg.get('timestamp'),
        }]
        versions.append({
            'content': content,
            'blocks': blocks,
            'timestamp': datetime.now().isoformat(),
        })
        active = len(versions) - 1
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE pdf_chat_messages
                    SET content = ?, blocks_json = ?, versions_json = ?, active_version = ?
                    WHERE id = ?
                """, (
                    content,
                    json.dumps(blocks, ensure_ascii=False),
                    json.dumps(versions, ensure_ascii=False),
                    active,
                    message_id,
                ))
                conn.commit()
        except Exception as e:
            print(f"Error adding PDF message version: {e}")
            return None
        return self.get_pdf_chat_message(message_id)

    def set_active_pdf_message_version(self, message_id: str, index: int) -> Optional[dict]:
        """切换 PDF 消息当前展示的版本（content/blocks 镜像到该版本）"""
        msg = self.get_pdf_chat_message(message_id)
        if not msg:
            return None
        versions = msg['versions']
        if not versions or index < 0 or index >= len(versions):
            return None
        target = versions[index]
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE pdf_chat_messages
                    SET content = ?, blocks_json = ?, active_version = ?
                    WHERE id = ?
                """, (
                    target.get('content') or '',
                    json.dumps(target.get('blocks') or [], ensure_ascii=False),
                    index,
                    message_id,
                ))
                conn.commit()
        except Exception as e:
            print(f"Error switching PDF message version: {e}")
            return None
        return self.get_pdf_chat_message(message_id)

    def update_pdf_chat_message_blocks(self, message_id: str, blocks: list) -> bool:
        """更新消息的 blocks"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE pdf_chat_messages
                    SET blocks_json = ?
                    WHERE id = ?
                """, (json.dumps(blocks, ensure_ascii=False), message_id))
                # 有多版本时同步写入当前版本，避免切换版本后块丢失
                cursor.execute(
                    "SELECT versions_json, active_version FROM pdf_chat_messages WHERE id = ?",
                    (message_id,),
                )
                row = cursor.fetchone()
                if row and row[0]:
                    versions = json.loads(row[0]) or []
                    idx = int(row[1] or 0)
                    if 0 <= idx < len(versions):
                        versions[idx]['blocks'] = blocks
                        cursor.execute(
                            "UPDATE pdf_chat_messages SET versions_json = ? WHERE id = ?",
                            (json.dumps(versions, ensure_ascii=False), message_id),
                        )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating PDF chat message blocks: {e}")
            return False

    def update_pdf_chat_message_kb_citations(self, message_id: str, citations: list[dict]) -> bool:
        """保存消息的知识库引用（刷新后"参考来源"面板据此重建）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE pdf_chat_messages SET kb_citations_json = ? WHERE id = ?",
                    (json.dumps(citations, ensure_ascii=False) if citations else None, message_id),
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating PDF chat message kb citations: {e}")
            return False

    def update_pdf_chat_message_content(self, message_id: str, content: str) -> bool:
        """更新消息内容（用于流式响应期间增量保存）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE pdf_chat_messages
                    SET content = ?
                    WHERE id = ?
                """, (content, message_id))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating PDF chat message content: {e}")
            return False

    def delete_pdf_chat_messages_from(self, thread_id: str, message_id: str) -> int:
        """删除从指定消息开始的所有后续消息（包括指定消息）

        Args:
            thread_id: 线程ID
            message_id: 起始消息ID（包含）

        Returns:
            删除的消息数量
        """
        try:
            with self._connect() as conn:
                cursor = conn.cursor()

                # 历史消息混用 ISO 的 T 和空格分隔符，时间相同时按写入顺序判断。
                cursor.execute(
                    "SELECT replace(timestamp, ' ', 'T'), rowid FROM pdf_chat_messages "
                    "WHERE id = ? AND thread_id = ?",
                    (message_id, thread_id)
                )
                row = cursor.fetchone()
                if not row:
                    return 0

                cursor.execute("""
                    DELETE FROM pdf_chat_messages
                    WHERE thread_id = ? AND (replace(timestamp, ' ', 'T'), rowid) >= (?, ?)
                """, (thread_id, *row))
                deleted_count = cursor.rowcount

                # 更新线程消息计数
                if deleted_count > 0:
                    cursor.execute("""
                        UPDATE pdf_chat_threads
                        SET message_count = message_count - ?, updated_at = ?
                        WHERE id = ?
                    """, (deleted_count, datetime.now().isoformat(), thread_id))

                conn.commit()
                return deleted_count
        except Exception as e:
            print(f"Error deleting PDF chat messages from: {e}")
            return 0

    # ==================== Module A: 文档契约相关方法 ====================

    def get_active_document_for_paper(self, paper_id: str) -> Optional[dict]:
        """获取论文的活跃文档版本"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT d.* FROM documents d
                JOIN paper_documents pd ON d.document_id = pd.document_id
                WHERE pd.paper_id = ? AND pd.is_active = 1
            """, (paper_id,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                if d.get('metadata_json'):
                    d['metadata'] = json.loads(d['metadata_json'])
                return d
            return None

    # ---------- paper_pages：逐页正文（分析锚点地基） ----------

    def save_paper_pages(self, paper_id: str, pages: list[str], pdf_sha256: str = "") -> int:
        """整篇覆盖写入逐页正文，返回写入页数"""
        now = datetime.now().isoformat()
        rows = [
            (paper_id, i, text or "", len(text or ""), pdf_sha256, now)
            for i, text in enumerate(pages)
        ]
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM paper_pages WHERE paper_id = ?", (paper_id,))
            cursor.executemany(
                "INSERT INTO paper_pages (paper_id, page_index, text, char_count, pdf_sha256, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()
        return len(rows)

    def get_paper_pages(
        self,
        paper_id: str,
        start: Optional[int] = None,
        end: Optional[int] = None,
    ) -> list[dict]:
        """按页读取正文（页号 0-based，闭区间；None 表示不限）"""
        sql = "SELECT page_index, text, char_count FROM paper_pages WHERE paper_id = ?"
        params: list = [paper_id]
        if start is not None:
            sql += " AND page_index >= ?"
            params.append(start)
        if end is not None:
            sql += " AND page_index <= ?"
            params.append(end)
        sql += " ORDER BY page_index"
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [dict(r) for r in cursor.fetchall()]

    def get_paper_pages_meta(self, paper_id: str) -> dict:
        """页数与总字符数（判断是否需要重建、是否为无文本层扫描件）"""
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*), COALESCE(SUM(char_count), 0), MAX(pdf_sha256)"
                " FROM paper_pages WHERE paper_id = ?",
                (paper_id,),
            )
            count, chars, sha = cursor.fetchone()
            return {"page_count": count or 0, "char_count": chars or 0, "pdf_sha256": sha or ""}

    def get_document_elements(self, document_id: str, page_index: Optional[int] = None,
                              element_type: Optional[str] = None) -> list[dict]:
        """获取文档元素列表"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            query = "SELECT * FROM document_elements WHERE document_id = ?"
            params = [document_id]

            if page_index is not None:
                query += " AND page_index = ?"
                params.append(page_index)

            if element_type:
                query += " AND type = ?"
                params.append(element_type)

            query += " ORDER BY page_index, element_id"
            cursor.execute(query, params)

            elements = []
            for row in cursor.fetchall():
                d = dict(row)
                if d.get('bbox_json'):
                    d['bbox'] = json.loads(d['bbox_json'])
                if d.get('metadata_json'):
                    d['metadata'] = json.loads(d['metadata_json'])
                elements.append(d)
            return elements

    def save_paper_feedback(
        self, paper_id: str, user_rating: float | None, notes: str | None,
    ) -> bool:
        """Commit the visible state and its learning events together. False means no paper."""
        with self._connect() as conn:
            # Reserve the writer before comparing values, including across processes.
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute(
                """SELECT s.user_rating, s.notes
                   FROM papers p LEFT JOIN paper_user_state s ON s.paper_id = p.id
                   WHERE p.id = ?""",
                (paper_id,),
            ).fetchone()
            if previous is None:
                return False

            old_rating, old_notes = previous
            rating = old_rating if user_rating is None else user_rating
            text = old_notes if notes is None else notes
            if (rating, text) == previous:
                return True

            now = datetime.now().isoformat()
            conn.execute(
                """INSERT INTO paper_user_state (paper_id, user_rating, notes, updated_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(paper_id) DO UPDATE SET
                       user_rating=excluded.user_rating, notes=excluded.notes,
                       updated_at=excluded.updated_at""",
                (paper_id, rating, text, now),
            )
            # Clearing a field or replaying a save must not add a positive signal.
            events = []
            if rating and rating != old_rating:
                events.append((str(uuid.uuid4()), paper_id, "rate", str(rating), now))
            if text and text != old_notes:
                events.append((str(uuid.uuid4()), paper_id, "note", text, now))
            if events:
                conn.executemany(
                    """INSERT INTO paper_interactions
                       (id, paper_id, interaction_type, value, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    events,
                )
        return True

    def update_paper_user_state(self, paper_id: str, update_data: dict) -> bool:
        """更新论文用户状态"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                # 检查是否存在
                cursor.execute("SELECT 1 FROM paper_user_state WHERE paper_id = ?", (paper_id,))
                exists = cursor.fetchone() is not None

                if exists:
                    sets = []
                    params = []
                    for key, value in update_data.items():
                        if key == 'tags':
                            key = 'tags_json'
                            value = json.dumps(value, ensure_ascii=False)
                        sets.append(f"{key} = ?")
                        params.append(value)
                    sets.append("updated_at = ?")
                    params.append(datetime.now().isoformat())
                    params.append(paper_id)
                    cursor.execute(f"UPDATE paper_user_state SET {', '.join(sets)} WHERE paper_id = ?", params)
                else:
                    cursor.execute("""
                        INSERT INTO paper_user_state (paper_id, is_read, user_rating, is_favorited, tags_json, notes, reading_status, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        paper_id,
                        update_data.get('is_read', 0),
                        update_data.get('user_rating'),
                        update_data.get('is_favorited', 0),
                        json.dumps(update_data.get('tags', []), ensure_ascii=False),
                        update_data.get('notes'),
                        update_data.get('reading_status', 'unread'),
                        datetime.now().isoformat()
                    ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error updating paper user state: {e}")
            return False

    def get_paper_user_state(self, paper_id: str) -> Optional[dict]:
        """获取论文用户状态"""
        with self._read() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM paper_user_state WHERE paper_id = ?", (paper_id,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                if d.get('tags_json'):
                    d['tags'] = json.loads(d['tags_json'])
                d['is_read'] = bool(d.get('is_read'))
                d['is_favorited'] = bool(d.get('is_favorited'))
                return d
            return None

    # ==================== LLM Provider 相关方法 ====================

    def get_llm_providers(self) -> list[dict]:
        """获取所有 LLM Provider"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM llm_providers
                ORDER BY sort_order ASC, created_at DESC
            """)
            providers = []
            for row in cursor.fetchall():
                providers.append(self._row_to_provider(dict(row)))
            return providers

    def get_llm_provider(self, provider_id: str) -> Optional[dict]:
        """获取单个 LLM Provider"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM llm_providers WHERE id = ?", (provider_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_provider(dict(row))
            return None

    @staticmethod
    def _write_provider(conn, data: dict, *, upsert=False):
        now = datetime.now().isoformat()
        row = {
            "id": data["id"], "type": data["type"], "name": data["name"],
            "api_host": data.get("apiHost", ""), "anthropic_api_host": data.get("anthropicApiHost"),
            "api_key": data.get("apiKey", ""), "api_version": data.get("apiVersion"),
            "models_json": json.dumps(data.get("models") or [], ensure_ascii=False),
            "enabled": int(bool(data.get("enabled"))), "is_built_in": int(bool(data.get("isBuiltIn"))),
            "timeout": data.get("timeout"), "sort_order": data.get("sortOrder"),
            "logo": data.get("logo"), "service_tier": data.get("serviceTier"),
            "auth_type": data.get("authType") or "apiKey", "rate_limit": data.get("rateLimit"),
            "notes": data.get("notes"), "created_at": data.get("createdAt") or now, "updated_at": now,
        }
        for key, column in (("capabilities", "capabilities_json"), ("customHeaders", "custom_headers_json"),
                            ("apiOptions", "api_options_json")):
            row[column] = json.dumps(data[key], ensure_ascii=False) if data.get(key) is not None else None
        sql = f"INSERT INTO llm_providers ({','.join(row)}) VALUES ({','.join('?' for _ in row)})"
        if upsert:
            sql += " ON CONFLICT(id) DO UPDATE SET " + ",".join(
                f"{k}=excluded.{k}" for k in row if k not in {"id", "created_at"}
            )
        conn.execute(sql, tuple(row.values()))

    def add_llm_provider(self, provider_data: dict) -> bool:
        try:
            with self._connect() as conn:
                self._write_provider(conn, provider_data)
            return True
        except (sqlite3.Error, TypeError, KeyError):
            logger.exception("添加模型提供商失败")
            return False

    def sync_llm_providers(self, providers, removed_ids, *, active=None, set_active=False):
        """Apply only explicitly changed rows, together with their active-model pointer."""
        incoming = {p["id"] for p in providers}
        if len(incoming) != len(providers) or incoming.intersection(removed_ids):
            raise ValueError("同一模型提供商不能重复提交或同时删除")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for data in providers:
                self._write_provider(conn, data, upsert=True)
            conn.executemany("DELETE FROM llm_providers WHERE id=?", ((pid,) for pid in removed_ids))
            if not set_active:
                current = conn.execute("SELECT provider_id,model_id FROM llm_active_model WHERE id=1").fetchone()
                if not current or current[0] not in incoming.union(removed_ids):
                    return
                active = {"providerId": current[0], "modelId": current[1]}
            if active:
                row = conn.execute("SELECT enabled,models_json FROM llm_providers WHERE id=?",
                                   (active["providerId"],)).fetchone()
                available = row and row[0] and any(
                    (m.get("id") or m.get("name")) == active["modelId"] and m.get("enabled") is not False
                    for m in json.loads(row[1])
                )
                if not available:
                    if set_active:
                        raise ValueError("请选择已启用的提供商及其可用模型")
                    active = None
            if active:
                conn.execute("""INSERT OR REPLACE INTO llm_active_model(id, provider_id, model_id, updated_at)
                                VALUES(1,?,?,?)""",
                             (active["providerId"], active["modelId"], datetime.now().isoformat()))
            else:
                conn.execute("DELETE FROM llm_active_model WHERE id=1")

    def update_llm_provider(self, provider_id: str, update_data: dict) -> bool:
        """更新 LLM Provider"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []

                # 字段映射: camelCase -> snake_case
                field_mapping = {
                    'apiHost': 'api_host',
                    'anthropicApiHost': 'anthropic_api_host',
                    'apiKey': 'api_key',
                    'apiVersion': 'api_version',
                    'isBuiltIn': 'is_built_in',
                    'customHeaders': 'custom_headers_json',
                    'sortOrder': 'sort_order',
                    'serviceTier': 'service_tier',
                    'authType': 'auth_type',
                    'apiOptions': 'api_options_json',
                    'rateLimit': 'rate_limit',
                    'updatedAt': 'updated_at',
                    'createdAt': 'created_at',
                }

                for key, value in update_data.items():
                    # 跳过不应该更新的字段（updatedAt 在最后统一设置）
                    if key in ('id', 'createdAt', 'updatedAt'):
                        continue

                    # 字段名映射
                    db_key = field_mapping.get(key, key)

                    # JSON 字段序列化
                    if key in ('models',):
                        db_key = 'models_json'
                        value = json.dumps(value, ensure_ascii=False)
                    elif key in ('capabilities',):
                        db_key = 'capabilities_json'
                        value = json.dumps(value, ensure_ascii=False) if value else None
                    elif key in ('customHeaders', 'apiOptions'):
                        value = json.dumps(value, ensure_ascii=False) if value else None

                    # 布尔字段转换
                    if key in ('enabled', 'isBuiltIn'):
                        value = 1 if value else 0

                    sets.append(f"{db_key} = ?")
                    params.append(value)

                # 添加 updated_at
                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())

                params.append(provider_id)
                cursor.execute(f"UPDATE llm_providers SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating LLM provider: {e}")
            import traceback
            traceback.print_exc()
            return False

    def get_active_model(self) -> Optional[dict]:
        """获取当前激活的模型"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM llm_active_model WHERE id = 1")
            row = cursor.fetchone()
            if row:
                return {
                    'providerId': row['provider_id'],
                    'modelId': row['model_id'],
                }
            return None

    def set_active_model(self, provider_id: str, model_id: str) -> bool:
        """设置当前激活的模型"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO llm_active_model (id, provider_id, model_id, updated_at)
                    VALUES (1, ?, ?, ?)
                """, (provider_id, model_id, datetime.now().isoformat()))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error setting active model: {e}")
            return False

    def clear_active_model(self) -> bool:
        """清除当前激活的模型"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM llm_active_model WHERE id = 1")
                conn.commit()
                return True
        except Exception as e:
            print(f"Error clearing active model: {e}")
            return False

    def _row_to_provider(self, row: dict) -> dict:
        """将数据库行转换为 Provider 字典"""
        provider = {
            'id': row['id'],
            'type': row['type'],
            'name': row['name'],
            'apiHost': row.get('api_host', ''),
            'anthropicApiHost': row.get('anthropic_api_host'),
            'apiKey': row.get('api_key', ''),
            'apiVersion': row.get('api_version'),
            'models': [],
            'enabled': bool(row.get('enabled')),
            'isBuiltIn': bool(row.get('is_built_in')),
            'capabilities': None,
            'customHeaders': None,
            'timeout': row.get('timeout'),
            'sortOrder': row.get('sort_order'),
            'logo': row.get('logo'),
            'serviceTier': row.get('service_tier'),
            'authType': row.get('auth_type', 'apiKey'),
            'apiOptions': None,
            'rateLimit': row.get('rate_limit'),
            'notes': row.get('notes'),
            'createdAt': row.get('created_at'),
            'updatedAt': row.get('updated_at'),
        }

        # 解析 JSON 字段
        if row.get('models_json'):
            try:
                provider['models'] = json.loads(row['models_json'])
            except json.JSONDecodeError:
                pass
        if row.get('capabilities_json'):
            try:
                provider['capabilities'] = json.loads(row['capabilities_json'])
            except json.JSONDecodeError:
                pass
        if row.get('custom_headers_json'):
            try:
                provider['customHeaders'] = json.loads(row['custom_headers_json'])
            except json.JSONDecodeError:
                pass
        if row.get('api_options_json'):
            try:
                provider['apiOptions'] = json.loads(row['api_options_json'])
            except json.JSONDecodeError:
                pass

        return provider

    # ==================== Assistant CRUD ====================

    def get_assistants(self) -> list[dict]:
        """获取所有助手"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM assistants
                ORDER BY sort_order ASC, created_at DESC
            """)
            return [self._row_to_assistant(dict(row)) for row in cursor.fetchall()]

    def get_assistant(self, assistant_id: str) -> Optional[dict]:
        """获取单个助手"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM assistants WHERE id = ?", (assistant_id,))
            row = cursor.fetchone()
            return self._row_to_assistant(dict(row)) if row else None

    def add_assistant(self, data: dict) -> bool:
        """添加助手"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO assistants (
                        id, name, emoji, description, system_prompt,
                        model_provider_id, model_id, settings_json,
                        mcp_mode, mcp_servers_json, tags_json,
                        is_built_in, is_default, sort_order, memory_enabled,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    data['id'],
                    data['name'],
                    data.get('emoji', '🤖'),
                    data.get('description', ''),
                    data.get('systemPrompt', ''),
                    data.get('modelProviderId'),
                    data.get('modelId'),
                    json.dumps(data.get('settings', {}), ensure_ascii=False),
                    data.get('mcpMode', 'off'),
                    json.dumps(data.get('mcpServers', []), ensure_ascii=False),
                    json.dumps(data.get('tags', []), ensure_ascii=False),
                    1 if data.get('isBuiltIn') else 0,
                    1 if data.get('isDefault') else 0,
                    data.get('sortOrder', 0),
                    1 if data.get('memoryEnabled') else 0,
                    data.get('createdAt', datetime.now().isoformat()),
                    data.get('updatedAt'),
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding assistant: {e}")
            return False

    def update_assistant(self, assistant_id: str, update_data: dict) -> bool:
        """更新助手"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []

                field_mapping = {
                    'systemPrompt': 'system_prompt',
                    'modelProviderId': 'model_provider_id',
                    'modelId': 'model_id',
                    'mcpMode': 'mcp_mode',
                    'isBuiltIn': 'is_built_in',
                    'isDefault': 'is_default',
                    'sortOrder': 'sort_order',
                    'memoryEnabled': 'memory_enabled',
                }

                for key, value in update_data.items():
                    if key in ('id', 'createdAt', 'updatedAt'):
                        continue

                    db_key = field_mapping.get(key, key)

                    if key == 'settings':
                        db_key = 'settings_json'
                        value = json.dumps(value, ensure_ascii=False)
                    elif key == 'mcpServers':
                        db_key = 'mcp_servers_json'
                        value = json.dumps(value, ensure_ascii=False)
                    elif key == 'tags':
                        db_key = 'tags_json'
                        value = json.dumps(value, ensure_ascii=False)

                    if key in ('isBuiltIn', 'isDefault', 'memoryEnabled'):
                        value = 1 if value else 0

                    sets.append(f"{db_key} = ?")
                    params.append(value)

                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(assistant_id)

                cursor.execute(f"UPDATE assistants SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating assistant: {e}")
            return False

    def delete_assistant(self, assistant_id: str) -> bool:
        """删除助手（级联删除话题和消息）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                # 手动级联：先删消息，再删话题，最后删助手
                cursor.execute("""
                    DELETE FROM topic_messages WHERE topic_id IN
                    (SELECT id FROM topics WHERE assistant_id = ?)
                """, (assistant_id,))
                cursor.execute("DELETE FROM topics WHERE assistant_id = ?", (assistant_id,))
                cursor.execute("DELETE FROM memory_facts WHERE assistant_id = ?", (assistant_id,))
                cursor.execute("DELETE FROM assistants WHERE id = ?", (assistant_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting assistant: {e}")
            return False

    def set_default_assistant(self, assistant_id: str) -> bool:
        """设置默认助手（取消其他默认）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE assistants SET is_default = 0 WHERE is_default = 1")
                cursor.execute("UPDATE assistants SET is_default = 1 WHERE id = ?", (assistant_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error setting default assistant: {e}")
            return False

    def _row_to_assistant(self, row: dict) -> dict:
        """将数据库行转换为 Assistant 字典"""
        assistant = {
            'id': row['id'],
            'name': row['name'],
            'emoji': row.get('emoji', '🤖'),
            'description': row.get('description', ''),
            'systemPrompt': row.get('system_prompt', ''),
            'modelProviderId': row.get('model_provider_id'),
            'modelId': row.get('model_id'),
            'settings': {},
            'mcpMode': row.get('mcp_mode', 'off'),
            'mcpServers': [],
            'tags': [],
            'isBuiltIn': bool(row.get('is_built_in')),
            'isDefault': bool(row.get('is_default')),
            'sortOrder': row.get('sort_order', 0),
            'memoryEnabled': bool(row.get('memory_enabled')),
            'createdAt': row.get('created_at'),
            'updatedAt': row.get('updated_at'),
        }

        if row.get('settings_json'):
            try:
                assistant['settings'] = json.loads(row['settings_json'])
            except json.JSONDecodeError:
                pass
        if row.get('mcp_servers_json'):
            try:
                assistant['mcpServers'] = json.loads(row['mcp_servers_json'])
            except json.JSONDecodeError:
                pass
        if row.get('tags_json'):
            try:
                assistant['tags'] = json.loads(row['tags_json'])
            except json.JSONDecodeError:
                pass

        return assistant

    # ==================== Topic CRUD ====================

    def get_topics(self, assistant_id: str) -> list[dict]:
        """获取助手的所有话题"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM topics
                WHERE assistant_id = ?
                ORDER BY pinned DESC, COALESCE(last_message_at, created_at) DESC
            """, (assistant_id,))
            return [self._row_to_topic(dict(row)) for row in cursor.fetchall()]

    def get_topic(self, topic_id: str) -> Optional[dict]:
        """获取单个话题"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM topics WHERE id = ?", (topic_id,))
            row = cursor.fetchone()
            return self._row_to_topic(dict(row)) if row else None

    def add_topic(self, data: dict) -> bool:
        """添加话题"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO topics (
                        id, assistant_id, name, prompt_override, pinned,
                        message_count, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    data['id'],
                    data['assistantId'],
                    data.get('name', 'New Conversation'),
                    data.get('promptOverride'),
                    1 if data.get('pinned') else 0,
                    data.get('messageCount', 0),
                    data.get('createdAt', datetime.now().isoformat()),
                    data.get('updatedAt'),
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding topic: {e}")
            return False

    def update_topic(self, topic_id: str, update_data: dict) -> bool:
        """更新话题"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []

                field_mapping = {
                    'promptOverride': 'prompt_override',
                    'messageCount': 'message_count',
                }

                for key, value in update_data.items():
                    if key in ('id', 'assistantId', 'createdAt', 'updatedAt'):
                        continue

                    db_key = field_mapping.get(key, key)

                    if key == 'pinned':
                        value = 1 if value else 0

                    sets.append(f"{db_key} = ?")
                    params.append(value)

                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(topic_id)

                cursor.execute(f"UPDATE topics SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating topic: {e}")
            return False

    def delete_topic(self, topic_id: str) -> bool:
        """删除话题（级联删除消息）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM topic_messages WHERE topic_id = ?", (topic_id,))
                cursor.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting topic: {e}")
            return False

    def _row_to_topic(self, row: dict) -> dict:
        """将数据库行转换为 Topic 字典"""
        return {
            'id': row['id'],
            'assistantId': row['assistant_id'],
            'name': row.get('name', 'New Conversation'),
            'promptOverride': row.get('prompt_override'),
            'pinned': bool(row.get('pinned')),
            'messageCount': row.get('message_count', 0),
            'createdAt': row.get('created_at'),
            'updatedAt': row.get('updated_at'),
            'lastMessageAt': row.get('last_message_at'),
        }

    # ==================== Topic Message CRUD ====================

    def get_topic_messages(self, topic_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取话题消息（最新 limit 条，按时间升序返回；offset 从最新往前翻页）"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM (
                    SELECT * FROM topic_messages
                    WHERE topic_id = ?
                    ORDER BY timestamp DESC, id DESC
                    LIMIT ? OFFSET ?
                )
                ORDER BY timestamp ASC, id ASC
            """, (topic_id, limit, offset))
            return [self._row_to_topic_message(dict(row)) for row in cursor.fetchall()]

    @staticmethod
    def _is_context_boundary(msg: dict) -> bool:
        """上下文边界：清除标记或压缩摘要标记（__COMPACT__\\n<摘要>）"""
        return msg['role'] == 'system' and (
            msg['content'] == '__CONTEXT_CLEAR__'
            or (msg['content'] or '').startswith('__COMPACT__')
        )

    def get_topic_context_messages(self, topic_id: str, context_count: int) -> list[dict]:
        """获取话题的上下文消息（最近 N 轮，支持 CONTEXT_CLEAR / COMPACT 边界标记）"""
        if context_count <= 0:
            return []
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM topic_messages
                WHERE topic_id = ?
                ORDER BY timestamp ASC
            """, (topic_id,))
            all_messages = [self._row_to_topic_message(dict(row)) for row in cursor.fetchall()]

        # 找到最后一个上下文边界（清除标记或压缩标记）
        clear_idx = -1
        for i, msg in enumerate(all_messages):
            if self._is_context_boundary(msg):
                clear_idx = i

        # 只保留边界之后的消息
        if clear_idx >= 0:
            all_messages = all_messages[clear_idx + 1:]

        # 过滤掉系统消息，只保留 user/assistant
        chat_messages = [m for m in all_messages if m['role'] in ('user', 'assistant')]

        # 取最后 context_count * 2 条消息（每轮包含 user + assistant）
        max_messages = context_count * 2
        if len(chat_messages) > max_messages:
            chat_messages = chat_messages[-max_messages:]

        return chat_messages

    def get_topic_compact_summary(self, topic_id: str) -> Optional[str]:
        """获取当前生效的压缩摘要。

        当话题最近一个上下文边界是 __COMPACT__ 标记时返回其摘要文本；
        若其后出现过 __CONTEXT_CLEAR__（清除标记），摘要即失效返回 None。
        """
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT role, content FROM topic_messages
                WHERE topic_id = ?
                ORDER BY timestamp ASC
            """, (topic_id,))
            rows = cursor.fetchall()

        effective: Optional[str] = None
        for row in rows:
            if row['role'] != 'system':
                continue
            content = row['content'] or ''
            if content == '__CONTEXT_CLEAR__':
                effective = None
            elif content.startswith('__COMPACT__'):
                effective = content
        if effective:
            summary = effective[len('__COMPACT__'):].strip()
            return summary or None
        return None

    def add_topic_message(self, data: dict) -> bool:
        """添加话题消息"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO topic_messages (
                        id, topic_id, role, content, blocks_json, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    data['id'],
                    data['topicId'],
                    data['role'],
                    data['content'],
                    json.dumps(data.get('blocks', []), ensure_ascii=False),
                    data.get('timestamp', datetime.now().isoformat()),
                ))
                # 更新话题消息计数与最近消息时间
                now_iso = datetime.now().isoformat()
                cursor.execute("""
                    UPDATE topics SET message_count = message_count + 1,
                    updated_at = ?, last_message_at = ? WHERE id = ?
                """, (now_iso, now_iso, data['topicId']))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding topic message: {e}")
            return False

    def update_topic_message(self, message_id: str, content: Optional[str] = None,
                             blocks: Optional[list] = None) -> bool:
        """更新话题消息内容/块（流式落库与定稿用）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params: list = []
                if content is not None:
                    sets.append("content = ?")
                    params.append(content)
                if blocks is not None:
                    sets.append("blocks_json = ?")
                    params.append(json.dumps(blocks, ensure_ascii=False))
                if not sets:
                    return False
                params.append(message_id)
                cursor.execute(f"UPDATE topic_messages SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating topic message: {e}")
            return False

    def clear_topic_messages(self, topic_id: str) -> bool:
        """清除话题所有消息"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM topic_messages WHERE topic_id = ?", (topic_id,))
                cursor.execute("""
                    UPDATE topics SET message_count = 0, updated_at = ? WHERE id = ?
                """, (datetime.now().isoformat(), topic_id))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error clearing topic messages: {e}")
            return False

    def delete_topic_messages_from(self, topic_id: str, message_id: str) -> int:
        """删除话题中某条消息及之后的所有消息，返回删除数量"""
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                # 获取目标消息的时间戳
                cursor.execute(
                    "SELECT timestamp FROM topic_messages WHERE id = ? AND topic_id = ?",
                    (message_id, topic_id)
                )
                row = cursor.fetchone()
                if not row:
                    return 0
                ts = row['timestamp']
                cursor.execute("""
                    DELETE FROM topic_messages
                    WHERE topic_id = ? AND timestamp >= ?
                """, (topic_id, ts))
                deleted = cursor.rowcount
                # 更新消息计数
                cursor.execute(
                    "SELECT COUNT(*) as cnt FROM topic_messages WHERE topic_id = ?",
                    (topic_id,)
                )
                count = cursor.fetchone()['cnt']
                cursor.execute(
                    "UPDATE topics SET message_count = ?, updated_at = ? WHERE id = ?",
                    (count, datetime.now().isoformat(), topic_id)
                )
                conn.commit()
                return deleted
        except Exception as e:
            print(f"Error deleting topic messages from: {e}")
            return 0

    def _row_to_topic_message(self, row: dict) -> dict:
        """将数据库行转换为 TopicMessage 字典"""
        msg = {
            'id': row['id'],
            'topicId': row['topic_id'],
            'role': row['role'],
            'content': row['content'],
            'blocks': [],
            'timestamp': row['timestamp'],
        }
        if row.get('blocks_json'):
            try:
                msg['blocks'] = json.loads(row['blocks_json'])
            except json.JSONDecodeError:
                pass
        # 多版本回答（重新生成会追加版本；旧数据没有该列时为空）
        versions = []
        if row.get('versions_json'):
            try:
                versions = json.loads(row['versions_json']) or []
            except json.JSONDecodeError:
                versions = []
        msg['versions'] = versions
        msg['activeVersion'] = int(row.get('active_version') or 0)
        return msg

    # ==================== 回答多版本（重新生成） ====================

    def _get_topic_message(self, message_id: str) -> Optional[dict]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM topic_messages WHERE id = ?", (message_id,))
            row = cursor.fetchone()
            return self._row_to_topic_message(dict(row)) if row else None

    def ensure_message_version_snapshot(self, message_id: str) -> bool:
        """把消息当前内容固化为版本 0（已有版本则不动）。

        重新生成前调用，避免流式落库直接冲掉旧回答。
        """
        msg = self._get_topic_message(message_id)
        if not msg or msg['versions']:
            return False
        versions = [{
            'content': msg['content'],
            'blocks': msg['blocks'],
            'timestamp': msg['timestamp'],
        }]
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE topic_messages SET versions_json = ?, active_version = 0 WHERE id = ?",
                    (json.dumps(versions, ensure_ascii=False), message_id),
                )
                conn.commit()
                return True
        except Exception as e:
            print(f"Error snapshotting message version: {e}")
            return False

    def add_message_version(self, message_id: str, content: str, blocks: list) -> Optional[dict]:
        """把一次新生成追加为该消息的新版本，并设为当前版本。

        首次追加时会把消息原有内容作为版本 0 保留，这样重新生成不会丢掉旧回答。
        """
        msg = self._get_topic_message(message_id)
        if not msg:
            return None
        versions = list(msg['versions'])
        if not versions:
            versions.append({
                'content': msg['content'],
                'blocks': msg['blocks'],
                'timestamp': msg['timestamp'],
            })
        versions.append({
            'content': content,
            'blocks': blocks,
            'timestamp': datetime.now().isoformat(),
        })
        active = len(versions) - 1
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE topic_messages
                    SET content = ?, blocks_json = ?, versions_json = ?, active_version = ?
                    WHERE id = ?
                """, (
                    content,
                    json.dumps(blocks, ensure_ascii=False),
                    json.dumps(versions, ensure_ascii=False),
                    active,
                    message_id,
                ))
                conn.commit()
        except Exception as e:
            print(f"Error adding message version: {e}")
            return None
        return self._get_topic_message(message_id)

    def set_active_message_version(self, message_id: str, index: int) -> Optional[dict]:
        """切换消息当前展示的版本（content/blocks 镜像到该版本）"""
        msg = self._get_topic_message(message_id)
        if not msg:
            return None
        versions = msg['versions']
        if not versions or index < 0 or index >= len(versions):
            return None
        target = versions[index]
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE topic_messages
                    SET content = ?, blocks_json = ?, active_version = ?
                    WHERE id = ?
                """, (
                    target.get('content') or '',
                    json.dumps(target.get('blocks') or [], ensure_ascii=False),
                    index,
                    message_id,
                ))
                conn.commit()
        except Exception as e:
            print(f"Error switching message version: {e}")
            return None
        return self._get_topic_message(message_id)

    # ==================== Prompt Template CRUD ====================

    def get_prompt_templates(self, category: Optional[str] = None) -> list[dict]:
        """获取提示词模板"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if category:
                cursor.execute("""
                    SELECT * FROM prompt_templates
                    WHERE category = ?
                    ORDER BY sort_order ASC, created_at DESC
                """, (category,))
            else:
                cursor.execute("""
                    SELECT * FROM prompt_templates
                    ORDER BY sort_order ASC, created_at DESC
                """)
            return [self._row_to_prompt_template(dict(row)) for row in cursor.fetchall()]

    def get_prompt_template(self, template_id: str) -> Optional[dict]:
        """获取单个提示词模板"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM prompt_templates WHERE id = ?", (template_id,))
            row = cursor.fetchone()
            return self._row_to_prompt_template(dict(row)) if row else None

    def add_prompt_template(self, data: dict) -> bool:
        """添加提示词模板"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO prompt_templates (
                        id, title, content, category, icon,
                        is_built_in, sort_order, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    data['id'],
                    data['title'],
                    data['content'],
                    data.get('category', 'Custom'),
                    data.get('icon', 'edit_note'),
                    1 if data.get('isBuiltIn') else 0,
                    data.get('sortOrder', 0),
                    data.get('createdAt', datetime.now().isoformat()),
                    data.get('updatedAt'),
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding prompt template: {e}")
            return False

    def update_prompt_template(self, template_id: str, update_data: dict) -> bool:
        """更新提示词模板"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []

                field_mapping = {
                    'isBuiltIn': 'is_built_in',
                    'sortOrder': 'sort_order',
                }

                for key, value in update_data.items():
                    if key in ('id', 'createdAt', 'updatedAt'):
                        continue

                    db_key = field_mapping.get(key, key)

                    if key == 'isBuiltIn':
                        value = 1 if value else 0

                    sets.append(f"{db_key} = ?")
                    params.append(value)

                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(template_id)

                cursor.execute(f"UPDATE prompt_templates SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating prompt template: {e}")
            return False

    def delete_prompt_template(self, template_id: str) -> bool:
        """删除提示词模板"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM prompt_templates WHERE id = ?", (template_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting prompt template: {e}")
            return False

    def _row_to_prompt_template(self, row: dict) -> dict:
        """将数据库行转换为 PromptTemplate 字典"""
        return {
            'id': row['id'],
            'title': row['title'],
            'content': row['content'],
            'category': row.get('category', 'Custom'),
            'icon': row.get('icon', 'edit_note'),
            'isBuiltIn': bool(row.get('is_built_in')),
            'sortOrder': row.get('sort_order', 0),
            'createdAt': row.get('created_at'),
            'updatedAt': row.get('updated_at'),
        }

    # ==================== Memory Fact CRUD ====================

    def get_memory_facts(self, assistant_id: Optional[str] = None) -> list[dict]:
        """None selects global facts only. Never expose another assistant's notes."""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM memory_facts WHERE assistant_id IS ? ORDER BY created_at DESC",
                (assistant_id,),
            )
            return [self._row_to_memory_fact(dict(row)) for row in cursor.fetchall()]

    def get_memory_fact(self, fact_id: str) -> Optional[dict]:
        """获取单个记忆事实"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM memory_facts WHERE id = ?", (fact_id,))
            row = cursor.fetchone()
            return self._row_to_memory_fact(dict(row)) if row else None

    def add_memory_fact(self, data: dict) -> bool:
        """添加记忆事实"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO memory_facts (
                        id, assistant_id, category, content,
                        source_topic_id, source_message_id, confidence,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    data['id'],
                    data.get('assistantId'),
                    data.get('category', 'preference'),
                    data['content'],
                    data.get('sourceTopicId'),
                    data.get('sourceMessageId'),
                    data.get('confidence', 1.0),
                    data.get('createdAt', datetime.now().isoformat()),
                    data.get('updatedAt'),
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding memory fact: {e}")
            return False

    def update_memory_fact(self, fact_id: str, update_data: dict) -> bool:
        """更新记忆事实"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                sets = []
                params = []

                field_mapping = {
                    'assistantId': 'assistant_id',
                    'sourceTopicId': 'source_topic_id',
                    'sourceMessageId': 'source_message_id',
                }

                for key, value in update_data.items():
                    if key in ('id', 'createdAt', 'updatedAt'):
                        continue
                    db_key = field_mapping.get(key, key)
                    sets.append(f"{db_key} = ?")
                    params.append(value)

                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(fact_id)

                cursor.execute(f"UPDATE memory_facts SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating memory fact: {e}")
            return False

    def delete_memory_fact(self, fact_id: str) -> bool:
        """删除记忆事实"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM memory_facts WHERE id = ?", (fact_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting memory fact: {e}")
            return False

    def clear_memory_facts(self, assistant_id: Optional[str] = None) -> int:
        """Delete exactly the scope the user can see, including the NULL global scope."""
        with self._connect() as conn:
            return conn.execute(
                "DELETE FROM memory_facts WHERE assistant_id IS ?", (assistant_id,)
            ).rowcount

    def _row_to_memory_fact(self, row: dict) -> dict:
        """将数据库行转换为 MemoryFact 字典"""
        return {
            'id': row['id'],
            'assistantId': row.get('assistant_id'),
            'category': row.get('category', 'preference'),
            'content': row['content'],
            'sourceTopicId': row.get('source_topic_id'),
            'sourceMessageId': row.get('source_message_id'),
            'confidence': row.get('confidence', 1.0),
            'createdAt': row.get('created_at'),
            'updatedAt': row.get('updated_at'),
        }

    # ==================== 知识库 CRUD ====================

    def add_knowledge_base(self, data: dict) -> dict:
        """添加知识库"""
        from src.models.knowledge_base import CreateKnowledgeBaseRequest

        now = datetime.now().isoformat()
        # 列名只取自模型声明。返回实际存储行，避免模型新增字段只在创建响应中生效。
        row = CreateKnowledgeBaseRequest.model_validate(data).model_dump()
        row.update(id=data["id"], created_at=data.get("created_at", now), updated_at=now)
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            conn.execute(
                f"INSERT INTO knowledge_bases ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                tuple(row.values()),
            )
            saved = conn.execute("SELECT * FROM knowledge_bases WHERE id = ?", (row["id"],)).fetchone()
            conn.commit()
        return dict(saved)

    def get_knowledge_base(self, base_id: str) -> Optional[dict]:
        """获取知识库"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM knowledge_bases WHERE id = ?", (base_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_knowledge_base_by_name(self, name: str) -> Optional[dict]:
        """按名称查找知识库"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM knowledge_bases WHERE name = ?", (name,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def list_knowledge_bases(self, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取知识库列表（含条目统计）"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                """SELECT kb.*,
                       COALESCE(s.processing_count, 0) as processing_count,
                       COALESCE(s.failed_count, 0) as failed_count,
                       COALESCE(s.completed_count, 0) as completed_count
                   FROM knowledge_bases kb
                   LEFT JOIN (
                       SELECT base_id,
                              SUM(CASE WHEN status IN ('processing','pending') THEN 1 ELSE 0 END) as processing_count,
                              SUM(CASE WHEN status IN ('failed','error') THEN 1 ELSE 0 END) as failed_count,
                              SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as completed_count
                       FROM knowledge_items GROUP BY base_id
                   ) s ON s.base_id = kb.id
                   ORDER BY kb.created_at DESC LIMIT ? OFFSET ?""",
                (limit, offset),
            )
            return [dict(row) for row in cursor.fetchall()]

    def update_knowledge_base(self, base_id: str, updates: dict) -> bool:
        """更新知识库"""
        from src.models.knowledge_base import UpdateKnowledgeBaseRequest

        allowed = set(UpdateKnowledgeBaseRequest.model_fields) | {"document_count", "total_chunks"}
        if updates.keys() - allowed:
            raise ValueError("未知知识库配置字段")
        values = {**updates, "updated_at": datetime.now().isoformat()}
        sets = [f"{key} = ?" for key in values]
        params = list(values.values())
        # 地址变更时不把旧服务的凭据带到新地址。
        for endpoint, key in (("qdrant_url", "qdrant_api_key"), ("embedding_base_url", "embedding_api_key"),
                              ("reranker_base_url", "reranker_api_key")):
            if endpoint in values and key not in values:
                sets.append(f"{key} = CASE WHEN {endpoint} = ? THEN {key} ELSE '' END")
                params.append(values[endpoint])
        with self._connect() as conn:
            cursor = conn.execute(
                f"UPDATE knowledge_bases SET {', '.join(sets)} WHERE id = ?", (*params, base_id)
            )
            conn.commit()
            return cursor.rowcount > 0

    def delete_knowledge_base(self, base_id: str) -> bool:
        """删除知识库（级联删除 items + chunks）"""
        try:
            with self._connect() as conn:
                conn.execute("PRAGMA foreign_keys = ON")
                cursor = conn.cursor()
                cursor.execute("DELETE FROM knowledge_chunks WHERE base_id = ?", (base_id,))
                cursor.execute("DELETE FROM knowledge_items WHERE base_id = ?", (base_id,))
                cursor.execute("DELETE FROM knowledge_bases WHERE id = ?", (base_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting knowledge base: {e}")
            return False

    def add_knowledge_item(self, data: dict) -> dict:
        """添加知识库文档条目"""
        now = datetime.now().isoformat()
        data.setdefault('created_at', now)
        data.setdefault('updated_at', now)
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO knowledge_items (
                    id, base_id, type, content, filename, file_path,
                    file_size, mime_type, status, progress, error,
                    chunk_count, hash, metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data['id'], data['base_id'], data.get('type', 'file'),
                data.get('content', ''), data.get('filename'),
                data.get('file_path'), data.get('file_size', 0),
                data.get('mime_type'), data.get('status', 'pending'),
                data.get('progress', 0), data.get('error'),
                data.get('chunk_count', 0), data.get('hash'),
                data.get('metadata_json', '{}'), data['created_at'], data['updated_at'],
            ))
            conn.commit()
        return data

    def get_unfinished_knowledge_items(self) -> list[tuple[str, str]]:
        """启动时只读取队列所需的标识，不加载正文和向量。"""
        with self._connect() as conn:
            return conn.execute("""
                SELECT base_id, id FROM knowledge_items
                WHERE status IN ('pending', 'processing') ORDER BY created_at, id
            """).fetchall()

    def get_knowledge_items(self, base_id: str) -> list[dict]:
        """获取知识库下所有文档条目"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_items WHERE base_id = ? ORDER BY created_at DESC",
                (base_id,),
            )
            return [dict(row) for row in cursor.fetchall()]

    def get_knowledge_item(self, item_id: str) -> Optional[dict]:
        """获取单个文档条目"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM knowledge_items WHERE id = ?", (item_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_knowledge_item(self, item_id: str, updates: dict) -> bool:
        """更新文档条目"""
        updates['updated_at'] = datetime.now().isoformat()
        sets = []
        params = []
        for key, value in updates.items():
            sets.append(f"{key} = ?")
            params.append(value)
        params.append(item_id)
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    f"UPDATE knowledge_items SET {', '.join(sets)} WHERE id = ?", params
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating knowledge item: {e}")
            return False

    def delete_knowledge_item(self, item_id: str) -> bool:
        """删除文档条目（级联删除 chunks）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM knowledge_chunks WHERE item_id = ?", (item_id,))
                cursor.execute("DELETE FROM knowledge_items WHERE id = ?", (item_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting knowledge item: {e}")
            return False

    def delete_knowledge_chunks_by_item(self, item_id: str) -> bool:
        """删除某个 item 的所有 chunks（不删除 item 本身）"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM knowledge_chunks WHERE item_id = ?", (item_id,))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error deleting chunks for item {item_id}: {e}")
            return False

    def add_knowledge_chunks(self, chunks: list[dict]) -> None:
        """批量插入知识库文本块"""
        if not chunks:
            return
        with self._connect() as conn:
            self._insert_knowledge_chunks(conn, chunks)

    @staticmethod
    def _insert_knowledge_chunks(conn: sqlite3.Connection, chunks: list[dict]) -> None:
        conn.executemany("""
            INSERT INTO knowledge_chunks (
                id, item_id, base_id, chunk_index, content,
                embedding, page, metadata_json, created_at, content_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            (
                c['id'], c['item_id'], c['base_id'], c['chunk_index'],
                c['content'], c.get('embedding'), c.get('page'),
                c.get('metadata_json', '{}'),
                c.get('created_at', datetime.now().isoformat()),
                c.get('content_hash'),
            )
            for c in chunks
        ])

    def complete_knowledge_item(
        self, base_id: str, item_id: str, chunks: list[dict], metadata_json: str,
    ) -> bool:
        """以一次事务替换索引和统计。删除或中断时不留下半份分块。"""
        now = datetime.now().isoformat()
        with self._connect() as conn:
            updated = conn.execute("""
                UPDATE knowledge_items
                SET status='completed', progress=1, error=NULL, chunk_count=?,
                    metadata_json=?, updated_at=?
                WHERE id=? AND base_id=?
            """, (len(chunks), metadata_json, now, item_id, base_id))
            if not updated.rowcount:
                return False
            conn.execute("DELETE FROM knowledge_chunks WHERE item_id=?", (item_id,))
            self._insert_knowledge_chunks(conn, chunks)
            conn.execute("""
                UPDATE knowledge_bases SET
                    document_count=(SELECT COUNT(*) FROM knowledge_items WHERE base_id=?),
                    total_chunks=(SELECT COUNT(*) FROM knowledge_chunks WHERE base_id=?),
                    updated_at=?
                WHERE id=?
            """, (base_id, base_id, now, base_id))
        return True

    def get_knowledge_chunks(self, base_id: str) -> list[dict]:
        """获取知识库的所有文本块"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_chunks WHERE base_id = ? ORDER BY item_id, chunk_index",
                (base_id,),
            )
            return [dict(row) for row in cursor.fetchall()]

    def count_knowledge_chunks(self, base_id: str) -> int:
        """统计知识库中的文本块总数"""
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM knowledge_chunks WHERE base_id = ?", (base_id,)
            )
            return cursor.fetchone()[0]

    def get_knowledge_chunks_by_item(self, item_id: str) -> list[dict]:
        """获取指定文档条目的所有文本块"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_chunks WHERE item_id = ? ORDER BY chunk_index",
                (item_id,),
            )
            return [dict(row) for row in cursor.fetchall()]

    def delete_knowledge_chunks_by_ids(self, chunk_ids: list[str]) -> None:
        """按 ID 列表批量删除文本块"""
        if not chunk_ids:
            return
        with self._connect() as conn:
            cursor = conn.cursor()
            placeholders = ','.join('?' for _ in chunk_ids)
            cursor.execute(
                f"DELETE FROM knowledge_chunks WHERE id IN ({placeholders})",
                chunk_ids,
            )
            conn.commit()

    def get_knowledge_chunk_by_id(self, chunk_id: str) -> Optional[dict]:
        """根据 ID 获取单个文本块"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM knowledge_chunks WHERE id = ?", (chunk_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    # ==================== Graph RAG: 实体与关系 CRUD ====================

    def upsert_knowledge_entity(self, base_id: str, name: str, entity_type: str, chunk_id: str) -> str:
        """插入或更新实体（同名同类型去重合并 chunk_ids）

        Returns:
            实体 ID
        """
        import uuid as _uuid
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_entities WHERE base_id = ? AND name = ? AND type = ?",
                (base_id, name, entity_type),
            )
            row = cursor.fetchone()
            if row:
                entity = dict(row)
                chunk_ids = json.loads(entity.get("chunk_ids", "[]"))
                if chunk_id not in chunk_ids:
                    chunk_ids.append(chunk_id)
                cursor.execute(
                    "UPDATE knowledge_entities SET chunk_ids = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(chunk_ids), now, entity["id"]),
                )
                conn.commit()
                return entity["id"]
            else:
                entity_id = f"ent_{_uuid.uuid4().hex[:12]}"
                cursor.execute(
                    """INSERT INTO knowledge_entities (id, base_id, name, type, chunk_ids, properties, created_at)
                       VALUES (?, ?, ?, ?, ?, '{}', ?)""",
                    (entity_id, base_id, name, entity_type, json.dumps([chunk_id]), now),
                )
                conn.commit()
                return entity_id

    def find_knowledge_entity(self, base_id: str, name: str) -> Optional[dict]:
        """按名称查找实体（忽略类型）"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_entities WHERE base_id = ? AND name = ? LIMIT 1",
                (base_id, name),
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_knowledge_entity_by_id(self, entity_id: str) -> Optional[dict]:
        """根据 ID 获取实体"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM knowledge_entities WHERE id = ?", (entity_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def add_knowledge_relation(
        self, base_id: str, source_entity_id: str, target_entity_id: str,
        relation_type: str, chunk_id: str
    ) -> str:
        """添加实体关系（去重：同源同目标同类型合并 chunk_ids）"""
        import uuid as _uuid
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                """SELECT * FROM knowledge_relations
                   WHERE base_id = ? AND source_entity_id = ? AND target_entity_id = ? AND relation_type = ?""",
                (base_id, source_entity_id, target_entity_id, relation_type),
            )
            row = cursor.fetchone()
            if row:
                rel = dict(row)
                chunk_ids = json.loads(rel.get("chunk_ids", "[]"))
                if chunk_id not in chunk_ids:
                    chunk_ids.append(chunk_id)
                cursor.execute(
                    "UPDATE knowledge_relations SET chunk_ids = ? WHERE id = ?",
                    (json.dumps(chunk_ids), rel["id"]),
                )
                conn.commit()
                return rel["id"]
            else:
                rel_id = f"rel_{_uuid.uuid4().hex[:12]}"
                cursor.execute(
                    """INSERT INTO knowledge_relations
                       (id, base_id, source_entity_id, target_entity_id, relation_type, chunk_ids, properties, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, '{}', ?)""",
                    (rel_id, base_id, source_entity_id, target_entity_id, relation_type, json.dumps([chunk_id]), now),
                )
                conn.commit()
                return rel_id

    def get_entities_by_chunk(self, base_id: str, chunk_id: str) -> list[dict]:
        """获取与指定 chunk 关联的所有实体"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_entities WHERE base_id = ?",
                (base_id,),
            )
            results = []
            for row in cursor.fetchall():
                entity = dict(row)
                chunk_ids = json.loads(entity.get("chunk_ids", "[]"))
                if chunk_id in chunk_ids:
                    results.append(entity)
            return results

    def get_related_entities(self, base_id: str, entity_id: str) -> list[dict]:
        """获取与指定实体有关系的所有相关实体（双向）"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            # 查找作为源或目标的关系
            cursor.execute(
                """SELECT DISTINCT e.* FROM knowledge_entities e
                   JOIN knowledge_relations r ON (
                       (r.source_entity_id = ? AND r.target_entity_id = e.id) OR
                       (r.target_entity_id = ? AND r.source_entity_id = e.id)
                   )
                   WHERE r.base_id = ?""",
                (entity_id, entity_id, base_id),
            )
            return [dict(row) for row in cursor.fetchall()]

    def list_knowledge_entities(self, base_id: str, limit: int = 500) -> list[dict]:
        """列出知识库的所有实体"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_entities WHERE base_id = ? ORDER BY created_at DESC LIMIT ?",
                (base_id, limit),
            )
            return [dict(row) for row in cursor.fetchall()]

    def list_knowledge_relations(self, base_id: str, limit: int = 1000) -> list[dict]:
        """列出知识库的所有关系"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_relations WHERE base_id = ? ORDER BY created_at DESC LIMIT ?",
                (base_id, limit),
            )
            return [dict(row) for row in cursor.fetchall()]

    # ==================== Subscription CRUD ====================

    def add_subscription(self, data: dict) -> bool:
        """添加订阅"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO subscriptions (
                        id, name, description, keywords, sources,
                        arxiv_categories, crawl_frequency, max_results_per_source,
                        enabled, total_papers_found, created_at, exclude, pdf_only
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """, (
                    data['id'],
                    data['name'],
                    data.get('description', ''),
                    json.dumps(data.get('keywords', []), ensure_ascii=False),
                    json.dumps(data.get('sources', []), ensure_ascii=False),
                    json.dumps(data.get('arxiv_categories', []), ensure_ascii=False),
                    data.get('crawl_frequency', 'daily'),
                    data.get('max_results_per_source', 20),
                    1 if data.get('enabled', True) else 0,
                    data.get('created_at', datetime.now().isoformat()),
                    json.dumps(data.get("exclude", []), ensure_ascii=False),
                    int(bool(data.get("pdf_only"))),
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding subscription: {e}")
            return False

    def get_subscription(self, sub_id: str) -> Optional[dict]:
        """获取单个订阅"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM subscriptions WHERE id = ?", (sub_id,))
            row = cursor.fetchone()
            return self._row_to_subscription(dict(row)) if row else None

    def get_subscriptions(self, enabled_only: bool = False) -> list[dict]:
        """获取订阅列表"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            sql = """
                SELECT s.*, (SELECT COUNT(*) FROM subscription_papers p
                             WHERE p.subscription_id = s.id) AS paper_count
                FROM subscriptions s
            """
            if enabled_only:
                sql += " WHERE s.enabled = 1"
            cursor.execute(sql + " ORDER BY s.created_at DESC")
            return [self._row_to_subscription(dict(row)) for row in cursor.fetchall()]

    def update_subscription(self, sub_id: str, updates: dict) -> bool:
        """更新订阅"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                set_clauses = []
                params = []

                field_map = {
                    'name': 'name',
                    'description': 'description',
                    'crawl_frequency': 'crawl_frequency',
                    'max_results_per_source': 'max_results_per_source',
                    'pdf_only': 'pdf_only',
                    'last_crawl_at': 'last_crawl_at',
                    'total_papers_found': 'total_papers_found',
                }

                for key, col in field_map.items():
                    if key in updates:
                        set_clauses.append(f"{col} = ?")
                        params.append(updates[key])

                # JSON fields
                for key in ('keywords', 'sources', 'arxiv_categories', 'exclude'):
                    if key in updates:
                        set_clauses.append(f"{key} = ?")
                        params.append(json.dumps(updates[key], ensure_ascii=False))

                if 'enabled' in updates:
                    set_clauses.append("enabled = ?")
                    params.append(1 if updates['enabled'] else 0)

                if not set_clauses:
                    return False

                set_clauses.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(sub_id)

                cursor.execute(
                    f"UPDATE subscriptions SET {', '.join(set_clauses)} WHERE id = ?",
                    params,
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating subscription: {e}")
            return False

    def delete_subscription(self, sub_id: str) -> bool:
        """删除订阅"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting subscription: {e}")
            return False

    def get_subscription_paper_count(self, sub_id: str) -> int:
        """获取订阅关联的论文数量"""
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) FROM subscription_papers WHERE subscription_id = ?",
                    (sub_id,),
                ).fetchone()
                return row[0] if row else 0
        except Exception:
            return 0

    def find_paper_by_normalized_title(self, title: str, threshold: float = 0.85) -> Optional[dict]:
        """通过归一化标题查找论文（快速精确匹配 + Jaccard 模糊匹配）

        模糊候选走 title_normalized 前缀索引；首冠词（a/an/the）变体
        通过多前缀查询双向覆盖（查询带库内不带、查询不带库内带）。
        """
        normalized = _normalize_title(title)
        if not normalized or len(normalized) < 10:
            return None

        # 构造前缀集合：原始前缀 + 去首冠词前缀 + 加冠词前缀（双向覆盖标题冠词差异）
        articles = ('a ', 'an ', 'the ')
        prefixes = {normalized[:30]}
        for art in articles:
            if normalized.startswith(art):
                stripped = normalized[len(art):]
                if len(stripped) >= 10:
                    prefixes.add(stripped[:30])
            else:
                prefixes.add((art + normalized)[:30])

        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row

                # 精确匹配（使用索引，极快）
                row = conn.execute(
                    "SELECT * FROM papers WHERE title_normalized = ? LIMIT 1",
                    (normalized,),
                ).fetchone()
                if row:
                    return self._row_to_dict(row)

                # 前缀 + Jaccard 模糊匹配（每个前缀 LIKE 均走索引，限50候选）
                # 候选只取轻量列，命中后再按 id 取完整记录，避免拖 50 份 full_text
                like_clause = " OR ".join(
                    "title_normalized LIKE ?" for _ in prefixes
                )
                candidates = conn.execute(
                    f"SELECT id, title_normalized, created_at FROM papers WHERE {like_clause} "
                    "ORDER BY created_at DESC LIMIT 50",
                    tuple(f"{p}%" for p in prefixes),
                ).fetchall()

                norm_words = set(normalized.split())
                for cand in candidates:
                    cand_norm = cand['title_normalized'] or ''
                    cand_words = set(cand_norm.split())
                    if not cand_words:
                        continue
                    # 冠词不参与相似度比较，避免冠词差异稀释 Jaccard
                    core_query = norm_words - {'a', 'an', 'the'}
                    core_cand = cand_words - {'a', 'an', 'the'}
                    if not core_query or not core_cand:
                        continue
                    intersection = core_query & core_cand
                    union = core_query | core_cand
                    jaccard = len(intersection) / len(union)
                    if jaccard >= threshold:
                        return self.get_paper(cand['id'])

        except Exception as e:
            # 去重失败开放（当作新论文）前必须留下线索，避免静默重复入库
            logger.warning(f"find_paper_by_normalized_title failed for '{title[:60]}': {e}")
        return None

    def _row_to_subscription(self, row: dict) -> dict:
        """将数据库行转换为订阅字典（snake_case，与前端接口一致）"""
        sub = {
            'id': row['id'],
            'name': row['name'],
            'description': row.get('description', ''),
            'crawl_frequency': row.get('crawl_frequency', 'daily'),
            'max_results_per_source': row.get('max_results_per_source', 20),
            'pdf_only': bool(row.get('pdf_only')),
            'enabled': bool(row.get('enabled', 1)),
            'last_crawl_at': row.get('last_crawl_at'),
            'total_papers_found': row.get('total_papers_found', 0),
            'created_at': row.get('created_at', ''),
            'updated_at': row.get('updated_at'),
        }
        if "paper_count" in row:
            sub["paper_count"] = row["paper_count"]
        # Parse JSON fields
        for json_col in [
            'keywords',
            'sources',
            'arxiv_categories',
            'exclude',
        ]:
            val = row.get(json_col, '[]')
            try:
                sub[json_col] = json.loads(val) if isinstance(val, str) else (val or [])
            except (json.JSONDecodeError, TypeError):
                sub[json_col] = []
        return sub

    # ==================== Scheduler Tasks CRUD ====================

    @staticmethod
    def _create_scheduled_screenings(cursor):
        """Only explicitly opted-in, scheduled discoveries may cross task boundaries."""
        cursor.execute("""CREATE TABLE IF NOT EXISTS scheduled_screenings (
            task_id TEXT NOT NULL, subscription_id TEXT NOT NULL, paper_id TEXT NOT NULL,
            PRIMARY KEY (task_id, paper_id)
        )""")
        columns = {row[1] for row in cursor.execute("PRAGMA table_info(scheduler_tasks)")}
        if columns:
            if "profile_id" not in columns:
                cursor.execute("ALTER TABLE scheduler_tasks ADD COLUMN profile_id TEXT")
            # The general settings page and the scheduler both write these rows.
            cursor.execute("""CREATE TRIGGER IF NOT EXISTS discard_changed_screenings
                AFTER UPDATE OF enabled, subscription_id, task_type ON scheduler_tasks
                WHEN NEW.enabled = 0 OR NEW.subscription_id IS NOT OLD.subscription_id
                     OR NEW.task_type <> OLD.task_type
                BEGIN DELETE FROM scheduled_screenings WHERE task_id=OLD.id; END""")
            cursor.execute("""CREATE TRIGGER IF NOT EXISTS discard_deleted_screenings
                AFTER DELETE ON scheduler_tasks
                BEGIN DELETE FROM scheduled_screenings WHERE task_id=OLD.id; END""")
        if cursor.execute("PRAGMA table_info(subscriptions)").fetchone():
            cursor.execute("""CREATE TRIGGER IF NOT EXISTS discard_inactive_subscription
                AFTER UPDATE OF enabled, crawl_frequency ON subscriptions
                WHEN NEW.enabled = 0 OR NEW.crawl_frequency = 'manual'
                BEGIN DELETE FROM scheduled_screenings WHERE subscription_id=OLD.id; END""")
            cursor.execute("""CREATE TRIGGER IF NOT EXISTS discard_deleted_subscription
                AFTER DELETE ON subscriptions
                BEGIN DELETE FROM scheduled_screenings WHERE subscription_id=OLD.id; END""")

    def queue_scheduled_screenings(self, results) -> None:
        rows = [(result.subscription_id, pid) for result in results for pid in result.paper_ids]
        if not rows:
            return
        with self._connect() as conn:
            conn.executemany("""
                INSERT OR IGNORE INTO scheduled_screenings(task_id, subscription_id, paper_id)
                SELECT t.id, s.id, ?
                FROM scheduler_tasks t JOIN subscriptions s ON s.id=?
                WHERE t.enabled=1 AND t.task_type='crawl_and_analyze'
                  AND (t.subscription_id IS NULL OR t.subscription_id=s.id)
                  AND s.enabled=1 AND s.crawl_frequency <> 'manual'
            """, ((pid, sid) for sid, pid in rows))

    def pending_screenings(self, task_id: str, limit: int) -> tuple[list[str], int]:
        with self._read() as conn:
            rows = conn.execute("""
                SELECT q.paper_id, count(*) OVER ()
                FROM scheduled_screenings q JOIN papers p ON p.id=q.paper_id
                WHERE q.task_id=? AND COALESCE(p.is_analyzed, 0)=0
                  AND NOT EXISTS (SELECT 1 FROM paper_triage v WHERE v.paper_id=q.paper_id)
                ORDER BY q.rowid LIMIT ?
            """, (task_id, limit)).fetchall()
            return [row[0] for row in rows], rows[0][1] if rows else 0

    def finish_screenings(self, task_id: str, ids: list[str]) -> None:
        # Never automatically retry a failed paid call. Successful results also
        # satisfy any other overlapping task. Remove stale, manually handled rows.
        with self._connect() as conn:
            conn.execute("""DELETE FROM scheduled_screenings
                WHERE (task_id=? AND paper_id IN (SELECT value FROM json_each(?)))
                OR EXISTS (SELECT 1 FROM paper_triage v WHERE v.paper_id=scheduled_screenings.paper_id)
                OR NOT EXISTS (SELECT 1 FROM papers p WHERE p.id=scheduled_screenings.paper_id
                               AND COALESCE(p.is_analyzed,0)=0)
            """, (task_id, json.dumps(ids)))

    def add_scheduler_task(self, data: dict) -> bool:
        """添加调度器任务"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR IGNORE INTO scheduler_tasks (
                        id, name, description, task_type, enabled,
                        cron, interval_hours, params_json, subscription_id, profile_id,
                        run_count, error_count, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
                """, (
                    data['id'],
                    data['name'],
                    data.get('description', ''),
                    data['task_type'],
                    1 if data.get('enabled', True) else 0,
                    data.get('cron'),
                    data.get('interval_hours'),
                    json.dumps(data.get('params', {}), ensure_ascii=False),
                    data.get('subscription_id'),
                    data.get('profile_id'),
                    data.get('created_at', datetime.now().isoformat()),
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding scheduler task: {e}")
            return False

    def get_scheduler_task(self, task_id: str) -> Optional[dict]:
        """获取单个调度器任务"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM scheduler_tasks WHERE id = ?", (task_id,))
            row = cursor.fetchone()
            return self._row_to_scheduler_task(dict(row)) if row else None

    def get_scheduler_tasks(self) -> list[dict]:
        """获取所有调度器任务"""
        with self._read() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM scheduler_tasks ORDER BY created_at")
            return [self._row_to_scheduler_task(dict(row)) for row in cursor.fetchall()]

    def update_scheduler_task(self, task_id: str, updates: dict) -> bool:
        """更新调度器任务"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                set_clauses = []
                params = []

                simple_fields = [
                    'name', 'description', 'task_type', 'cron', 'interval_hours',
                    'subscription_id', 'profile_id', 'last_run_at', 'next_run_at',
                    'last_status', 'last_error', 'last_duration_ms',
                    'run_count', 'error_count',
                ]
                for field in simple_fields:
                    if field in updates:
                        set_clauses.append(f"{field} = ?")
                        params.append(updates[field])

                if 'enabled' in updates:
                    set_clauses.append("enabled = ?")
                    params.append(1 if updates['enabled'] else 0)

                if 'params' in updates:
                    set_clauses.append("params_json = ?")
                    params.append(json.dumps(updates['params'], ensure_ascii=False))

                if not set_clauses:
                    return False

                set_clauses.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(task_id)

                cursor.execute(
                    f"UPDATE scheduler_tasks SET {', '.join(set_clauses)} WHERE id = ?",
                    params,
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating scheduler task: {e}")
            return False

    def delete_scheduler_task(self, task_id: str) -> bool:
        """删除调度器任务"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM scheduler_tasks WHERE id = ?", (task_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting scheduler task: {e}")
            return False

    def _row_to_scheduler_task(self, row: dict) -> dict:
        """将数据库行转换为调度器任务字典"""
        task = {
            'id': row['id'],
            'name': row['name'],
            'description': row.get('description', ''),
            'taskType': row.get('task_type', ''),
            'enabled': bool(row.get('enabled', 1)),
            'cron': row.get('cron'),
            'intervalHours': row.get('interval_hours'),
            'subscriptionId': row.get('subscription_id'),
            'profileId': row.get('profile_id'),
            'lastRunAt': row.get('last_run_at'),
            'nextRunAt': row.get('next_run_at'),
            'lastStatus': row.get('last_status'),
            'lastError': row.get('last_error'),
            'lastDurationMs': row.get('last_duration_ms'),
            'runCount': row.get('run_count', 0),
            'errorCount': row.get('error_count', 0),
            'createdAt': row.get('created_at', ''),
            'updatedAt': row.get('updated_at'),
        }
        # Parse params JSON
        params_raw = row.get('params_json', '{}')
        try:
            task['params'] = json.loads(params_raw) if isinstance(params_raw, str) else (params_raw or {})
        except (json.JSONDecodeError, TypeError):
            task['params'] = {}
        return task

    # ==================== Scheduler Logs CRUD ====================

    def recover_interrupted_scheduler_runs(self) -> None:
        """A new desktop scheduler cannot resume jobs from the previous event loop."""
        now = datetime.now().isoformat()
        error = "上次调度进程已结束，任务中断，请核对执行记录后重试"
        with self._connect() as conn:
            conn.execute("""
                UPDATE scheduler_logs SET status='failed', finished_at=?, error=?
                WHERE status='running'
            """, (now, error))
            conn.execute("""
                UPDATE scheduler_tasks SET last_status='failed', last_error=?, updated_at=?,
                    last_duration_ms=NULL, error_count=COALESCE(error_count, 0)+1
                WHERE last_status='running'
            """, (error, now))

    def add_scheduler_log(self, data: dict) -> bool:
        """添加调度器执行日志"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO scheduler_logs (
                        id, task_id, task_name, started_at, finished_at,
                        status, duration_ms, result_json, error, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    data['id'],
                    data['task_id'],
                    data.get('task_name', ''),
                    data['started_at'],
                    data.get('finished_at'),
                    data['status'],
                    data.get('duration_ms'),
                    json.dumps(data.get('result'), ensure_ascii=False) if data.get('result') else None,
                    data.get('error'),
                    data.get('created_at', datetime.now().isoformat()),
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding scheduler log: {e}")
            return False

    def update_scheduler_log(self, log_id: str, updates: dict) -> bool:
        """更新调度器日志"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                set_clauses = []
                params = []

                for field in ['finished_at', 'status', 'duration_ms', 'error']:
                    if field in updates:
                        set_clauses.append(f"{field} = ?")
                        params.append(updates[field])

                if 'result' in updates:
                    set_clauses.append("result_json = ?")
                    params.append(json.dumps(updates['result'], ensure_ascii=False) if updates['result'] else None)

                if not set_clauses:
                    return False

                params.append(log_id)
                cursor.execute(
                    f"UPDATE scheduler_logs SET {', '.join(set_clauses)} WHERE id = ?",
                    params,
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating scheduler log: {e}")
            return False

    def get_scheduler_logs(self, task_id: str = None, status: str = None,
                           limit: int = 50, offset: int = 0) -> list[dict]:
        """获取调度器日志"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            where_clauses = []
            params = []
            if task_id:
                where_clauses.append("task_id = ?")
                params.append(task_id)
            if status:
                where_clauses.append("status = ?")
                params.append(status)

            where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""
            params.extend([limit, offset])

            cursor.execute(
                f"SELECT * FROM scheduler_logs {where_sql} ORDER BY started_at DESC LIMIT ? OFFSET ?",
                params,
            )
            rows = cursor.fetchall()
            result = []
            for row in rows:
                d = dict(row)
                log = {
                    'id': d['id'],
                    'taskId': d['task_id'],
                    'taskName': d.get('task_name', ''),
                    'startedAt': d['started_at'],
                    'finishedAt': d.get('finished_at'),
                    'status': d['status'],
                    'durationMs': d.get('duration_ms'),
                    'error': d.get('error'),
                }
                result_raw = d.get('result_json')
                if result_raw:
                    try:
                        log['result'] = json.loads(result_raw)
                    except (json.JSONDecodeError, TypeError):
                        log['result'] = None
                return_val = log
                result.append(return_val)
            return result

    def get_scheduler_log_count(self, task_id: str = None, status: str = None) -> int:
        """获取调度器日志总数"""
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM scheduler_logs WHERE (? IS NULL OR task_id=?) "
                "AND (? IS NULL OR status=?)", (task_id,task_id,status,status),
            )
            return cursor.fetchone()[0]

    def cleanup_old_scheduler_logs(self, days: int = 30) -> int:
        """清理旧的调度器日志"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM scheduler_logs WHERE created_at < datetime('now', ?)",
                    (f'-{days} days',),
                )
                conn.commit()
                return cursor.rowcount
        except Exception as e:
            logger.error(f"Error cleaning scheduler logs: {e}")
            return 0

    def get_analysis_stage_logs(self, paper_id: str) -> list[dict]:
        """只读旧版阶段日志。新库及早期不兼容的归档没有可查询的记录。"""
        with self._connect() as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(analysis_stage_logs)")}
            if not {"paper_id", "created_at"} <= columns:
                return []
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM analysis_stage_logs WHERE paper_id = ? ORDER BY created_at",
                (paper_id,),
            )
            return [dict(row) for row in cursor.fetchall()]

    # ==================== Agent Profiles ====================

    # 旧管线时代的 pipeline_params 键。新 harness 没有「阶段」这一层，
    # agent_profile._PASSTHROUGH_KEYS 也不认它们 —— 留在库里只会让配置页
    # 显示一堆点了没反应的开关。
    _DEAD_PROFILE_PARAM_KEYS = (
        "enable_triage",
        "enable_critic",
        "enable_reflexion",
        "reflexion_max_rounds",
        "enable_recommendation",
        "enable_quality_gates",
        "enable_collaboration",
        "collaboration_score_threshold",
        "triage_threshold",
        "specter_similarity_weight",
        "critic_threshold",
        "scoring_weights",
    )

    # 系统 profile 的新旧对照：description 只在还是旧文案时才改写，
    # 用户自己改过的一律不动。params 是「缺了才补」，不覆盖用户设置。
    _SYSTEM_PROFILE_SEEDS = {
        "profile_quick": {
            "name": "快速扫描",
            "old_description": "快速分类 + 基础阅读，不启用 Critic / Reflexion，适合大批量初筛",
            "description": "12 轮预算，只读原文取证：不联网、不跑代码，先看个大概",
            "icon": "bolt",
            "complexity_level": "quick",
            "params": {
                "self_refute": False,
                "web_search": False,
                "skills": False,
                "code_exec": False,
                "history_search": True,
                "history_top_k": 3,
            },
        },
        "profile_standard": {
            "name": "标准分析",
            "old_description": "完整分析流程，平衡速度与深度，适合日常论文评估",
            "description": "30 轮预算 + 联网核对 + 技能包 + 自我反驳，日常深读",
            "icon": "science",
            "complexity_level": "standard",
            "params": {
                "self_refute": True,
                "web_search": True,
                "skills": True,
                "code_exec": False,
                "history_search": True,
                "history_top_k": 5,
            },
        },
        "profile_deep": {
            "name": "深度研究",
            "old_description": "启用 Reflexion + Critic，深度分析方法论与实验设计",
            "description": "60 轮预算，全工具开放（含代码复算），逐条结论都要页码锚点",
            "icon": "psychology",
            "complexity_level": "deep",
            "params": {
                "self_refute": True,
                "web_search": True,
                "skills": True,
                "code_exec": True,
                "history_search": True,
                "history_top_k": 8,
            },
        },
        "profile_research": {
            "name": "科研级别",
            "old_description": "全流程 + 所有工具 + 多轮 Reflexion，适合重要论文深度审阅",
            "description": "100 轮预算 + 全工具 + 更深的历史对照，重要论文的完整审阅",
            "icon": "school",
            "complexity_level": "research",
            "params": {
                "self_refute": True,
                "web_search": True,
                "skills": True,
                "code_exec": True,
                "history_search": True,
                "history_top_k": 12,
            },
        },
    }

    def _migrate_agent_profile_params(self, cursor):
        """把系统 profile 的旧管线开关换成新 harness 的旋钮

        只动 is_system=1 的四条种子；用户自建的 profile 里就算有旧键也不碰
        （白名单会忽略它们，留着无害，删了反而可能删掉用户看得懂的备注）。

        三条不越界的规则：
        - 旧键一律删（它们已经没有对应实现，留着就是假开关）
        - 新键缺了才补，用户改过的值保持原样
        - description 只在还是当初那句种子文案时才改写
        """
        try:
            cursor.execute(
                "SELECT id, description, pipeline_params_json FROM agent_profiles WHERE is_system = 1"
            )
            rows = cursor.fetchall()
        except Exception as e:
            logger.warning(f"读取系统 agent_profiles 失败，跳过参数迁移: {e}")
            return

        # 这条连接没设 row_factory，只能按位置取
        for profile_id, description, params_json in rows:
            seed = self._SYSTEM_PROFILE_SEEDS.get(profile_id)
            if not seed:
                continue
            try:
                params = json.loads(params_json or "{}")
            except Exception:
                params = {}
            if not isinstance(params, dict):
                params = {}

            changed = any(k in params for k in self._DEAD_PROFILE_PARAM_KEYS)
            for key in self._DEAD_PROFILE_PARAM_KEYS:
                params.pop(key, None)
            for key, val in seed["params"].items():
                if key not in params:
                    params[key] = val
                    changed = True

            desc = description
            if desc == seed["old_description"]:
                desc = seed["description"]
                changed = True

            if changed:
                cursor.execute(
                    "UPDATE agent_profiles SET description = ?, pipeline_params_json = ? WHERE id = ?",
                    (desc, json.dumps(params, ensure_ascii=False), profile_id),
                )
                logger.info(f"[migrate] agent_profile 参数已换成新 harness 旋钮：{profile_id}")

    def _seed_default_agent_profiles(self):
        """种子默认 Agent Profile 数据"""
        defaults = [
            {
                "id": pid,
                "name": seed["name"],
                "description": seed["description"],
                "icon": seed["icon"],
                "complexity_level": seed["complexity_level"],
                "is_default": 1,
                "is_system": 1,
                "model_config_json": "{}",
                "mcp_server_ids_json": "[]",
                "knowledge_base_ids_json": "[]",
                "pipeline_params_json": json.dumps(seed["params"], ensure_ascii=False),
            }
            for pid, seed in self._SYSTEM_PROFILE_SEEDS.items()
        ]

        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                now = datetime.now().isoformat()
                for p in defaults:
                    cursor.execute("SELECT id FROM agent_profiles WHERE id = ?", (p["id"],))
                    if cursor.fetchone() is None:
                        cursor.execute("""
                            INSERT INTO agent_profiles
                            (id, name, description, icon, complexity_level, is_default, is_system,
                             model_config_json, mcp_server_ids_json,
                             knowledge_base_ids_json, pipeline_params_json, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            p["id"], p["name"], p["description"], p["icon"],
                            p["complexity_level"], p["is_default"], p["is_system"],
                            p["model_config_json"], p["mcp_server_ids_json"],
                            p["knowledge_base_ids_json"],
                            p["pipeline_params_json"], now,
                        ))
                conn.commit()
        except Exception as e:
            logger.error(f"Error seeding agent profiles: {e}")

    def _profile_row_to_dict(self, row: sqlite3.Row) -> dict:
        """将 agent_profiles 行转换为字典，解析 JSON 字段"""
        d = dict(row)
        d["model_config"] = json.loads(d.pop("model_config_json", "{}"))
        d["mcp_server_ids"] = json.loads(d.pop("mcp_server_ids_json", "[]"))
        d["knowledge_base_ids"] = json.loads(d.pop("knowledge_base_ids_json", "[]"))
        d["pipeline_params"] = json.loads(d.pop("pipeline_params_json", "{}"))
        d["is_default"] = bool(d.get("is_default"))
        d["is_system"] = bool(d.get("is_system"))
        return d

    def get_agent_profiles(self) -> list[dict]:
        """选项列表只返回展示所需的字段。"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """SELECT id, name, description, icon, complexity_level
                   FROM agent_profiles ORDER BY is_system DESC, created_at ASC"""
            )
            return [dict(row) for row in rows]

    def get_agent_profile(self, profile_id: str) -> Optional[dict]:
        """获取单个 Agent Profile"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM agent_profiles WHERE id = ?", (profile_id,))
            row = cursor.fetchone()
            if row:
                return self._profile_row_to_dict(row)
            return None

    # ==================== 深度分析运行（analysis_*） ====================

    def create_analysis_run(
        self,
        run_id: str,
        paper_id: str,
        budget: int = 30,
        profile_id: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> bool:
        """登记一次深度分析运行"""
        try:
            now = datetime.now().isoformat()
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO analysis_runs
                        (id, paper_id, profile_id, status, stage, budget, rounds_used,
                         config_json, created_at, updated_at)
                    VALUES (?, ?, ?, 'running', 'plan', ?, 0, ?, ?, ?)
                    """,
                    (run_id, paper_id, profile_id, int(budget),
                     json.dumps(config or {}, ensure_ascii=False), now, now),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error creating analysis run: {e}")
            return False

    def update_analysis_run(self, run_id: str, **fields) -> bool:
        """更新运行状态；report 传 dict 会自动序列化"""
        allowed = {"status", "stage", "budget", "rounds_used", "report", "error", "finished_at"}
        sets, params = [], []
        for key, value in fields.items():
            if key not in allowed:
                continue
            if key == "report":
                sets.append("report_json = ?")
                params.append(json.dumps(value, ensure_ascii=False) if value is not None else None)
            else:
                sets.append(f"{key} = ?")
                params.append(value)
        if not sets:
            return False
        sets.append("updated_at = ?")
        params.append(datetime.now().isoformat())
        params.append(run_id)
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    f"UPDATE analysis_runs SET {', '.join(sets)} WHERE id = ?", params
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating analysis run: {e}")
            return False

    def get_analysis_run(self, run_id: str) -> Optional[dict]:
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute("SELECT * FROM analysis_runs WHERE id = ?", (run_id,)).fetchone()
                return self._analysis_run_row(row) if row else None
        except Exception as e:
            logger.error(f"Error getting analysis run: {e}")
            return None

    def list_analysis_runs(self, paper_id: Optional[str] = None, limit: int = 20) -> list[dict]:
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                if paper_id:
                    rows = conn.execute(
                        "SELECT * FROM analysis_runs WHERE paper_id = ? ORDER BY created_at DESC LIMIT ?",
                        (paper_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM analysis_runs ORDER BY created_at DESC LIMIT ?", (limit,)
                    ).fetchall()
                return [self._analysis_run_row(r) for r in rows]
        except Exception as e:
            logger.error(f"Error listing analysis runs: {e}")
            return []

    @staticmethod
    def _analysis_run_row(row) -> dict:
        data = dict(row)
        for src, dst in (("config_json", "config"), ("report_json", "report")):
            raw = data.pop(src, None)
            try:
                data[dst] = json.loads(raw) if raw else None
            except (json.JSONDecodeError, TypeError):
                data[dst] = None
        return data

    def append_analysis_event(self, run_id: str, index: int, event_type: str, payload: dict) -> bool:
        """落一条结构性事件（chunk/thinking_delta 由调用方过滤，不进这里）"""
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO analysis_events (run_id, idx, type, payload_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (run_id, index, event_type,
                     json.dumps(payload, ensure_ascii=False), datetime.now().isoformat()),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error appending analysis event: {e}")
            return False

    def get_analysis_events(self, run_id: str, from_index: int = 0) -> list[dict]:
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT idx, type, payload_json FROM analysis_events "
                    "WHERE run_id = ? AND idx >= ? ORDER BY idx",
                    (run_id, from_index),
                ).fetchall()
            events = []
            for r in rows:
                try:
                    payload = json.loads(r["payload_json"]) or {}
                except (json.JSONDecodeError, TypeError):
                    payload = {}
                events.append({"index": r["idx"], "type": r["type"], **payload})
            return events
        except Exception as e:
            logger.error(f"Error getting analysis events: {e}")
            return []

    def save_analysis_todos(self, run_id: str, todos: list[dict]) -> bool:
        """整表写入该运行的待办

        这里整表覆盖是安全的：入参是内存状态 AnalysisRunState.todos 的完整快照，
        合并逻辑已经在 state.apply_todos 里做过了。
        """
        try:
            with self._connect() as conn:
                conn.execute("DELETE FROM analysis_todos WHERE run_id = ?", (run_id,))
                conn.executemany(
                    "INSERT INTO analysis_todos (run_id, id, text, status, note, expect, position) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [
                        (run_id, t.get("id"), t.get("text", ""), t.get("status", "pending"),
                         t.get("note", ""), t.get("expect", ""), i)
                        for i, t in enumerate(todos)
                    ],
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error saving analysis todos: {e}")
            return False

    def get_analysis_todos(self, run_id: str) -> list[dict]:
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT id, text, status, note, expect FROM analysis_todos WHERE run_id = ? ORDER BY position",
                    (run_id,),
                ).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error getting analysis todos: {e}")
            return []

    def upsert_analysis_finding(self, run_id: str, finding: dict) -> bool:
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO analysis_findings
                        (run_id, id, claim, anchors_json, confidence, todo_id, detail,
                         kind, near_duplicate_of, edited_by_user, revoked, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    ON CONFLICT(run_id, id) DO UPDATE SET
                        claim = excluded.claim,
                        anchors_json = excluded.anchors_json,
                        confidence = excluded.confidence,
                        todo_id = excluded.todo_id,
                        detail = excluded.detail,
                        kind = excluded.kind,
                        near_duplicate_of = excluded.near_duplicate_of,
                        edited_by_user = excluded.edited_by_user,
                        -- 重新写入即复活：回退重跑把旧行标了 revoked=1，
                        -- 不清掉的话重做出来的结论会写进墓碑行，查询一律看不见
                        revoked = 0
                    """,
                    (run_id, finding.get("id"), finding.get("claim", ""),
                     json.dumps(finding.get("anchors") or [], ensure_ascii=False),
                     finding.get("confidence", "medium"), finding.get("todo_id", ""),
                     finding.get("detail", ""), finding.get("kind") or "context",
                     finding.get("near_duplicate_of", ""),
                     1 if finding.get("edited_by_user") else 0,
                     datetime.now().isoformat()),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error upserting analysis finding: {e}")
            return False

    def get_analysis_findings(self, run_id: str, include_revoked: bool = False) -> list[dict]:
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                sql = "SELECT * FROM analysis_findings WHERE run_id = ?"
                if not include_revoked:
                    sql += " AND revoked = 0"
                rows = conn.execute(sql + " ORDER BY created_at", (run_id,)).fetchall()
            out = []
            for r in rows:
                data = dict(r)
                raw = data.pop("anchors_json", "[]")
                try:
                    data["anchors"] = json.loads(raw) or []
                except (json.JSONDecodeError, TypeError):
                    data["anchors"] = []
                data["edited_by_user"] = bool(data.get("edited_by_user"))
                data["revoked"] = bool(data.get("revoked"))
                # 与 Finding.to_dict() 保持同一份形状，前端不必自己判类型
                data["kind"] = data.get("kind") or "context"
                data["is_substantive"] = data["kind"] in SUBSTANTIVE_KINDS
                out.append(data)
            return out
        except Exception as e:
            logger.error(f"Error getting analysis findings: {e}")
            return []

    def revoke_analysis_findings_by_todo(self, run_id: str, todo_id: str) -> int:
        """作废某条待办名下的全部结论（回退重跑用），返回受影响条数"""
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    "UPDATE analysis_findings SET revoked = 1 WHERE run_id = ? AND todo_id = ?",
                    (run_id, todo_id),
                )
                conn.commit()
                return cursor.rowcount
        except Exception as e:
            logger.error(f"Error revoking analysis findings: {e}")
            return 0

    def get_latest_analysis_report(self, paper_id: str) -> Optional[dict]:
        """取该论文最近一次产出了报告的运行"""
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT * FROM analysis_runs WHERE paper_id = ? AND report_json IS NOT NULL "
                    "ORDER BY created_at DESC LIMIT 1",
                    (paper_id,),
                ).fetchone()
                return self._analysis_run_row(row) if row else None
        except Exception as e:
            logger.error(f"Error getting latest analysis report: {e}")
            return None

    # ==================== 快筛结论（paper_triage） ====================

    def upsert_paper_triage(self, paper_id: str, verdict: dict) -> bool:
        """写入/覆盖一篇论文的快筛结论"""
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO paper_triage
                        (paper_id, worth_reading, confidence, reason, focus, model, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(paper_id) DO UPDATE SET
                        worth_reading = excluded.worth_reading,
                        confidence = excluded.confidence,
                        reason = excluded.reason,
                        focus = excluded.focus,
                        model = excluded.model,
                        created_at = excluded.created_at
                    """,
                    (
                        paper_id,
                        1 if verdict.get("worth_reading") else 0,
                        float(verdict.get("confidence") or 0.0),
                        verdict.get("reason") or "",
                        verdict.get("focus") or "",
                        verdict.get("model") or "",
                        verdict.get("triaged_at") or datetime.now().isoformat(),
                    ),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error upserting paper triage: {e}")
            return False

    def get_paper_triage(self, paper_id: str) -> Optional[dict]:
        rows = self.get_paper_triage_batch([paper_id])
        return rows.get(paper_id)

    def get_paper_triage_batch(self, paper_ids: list[str]) -> dict[str, dict]:
        """批量取快筛结论 —— 论文列表一次查完，不做 N+1"""
        if not paper_ids:
            return {}
        try:
            with self._read() as conn:
                conn.row_factory = sqlite3.Row
                out: dict[str, dict] = {}
                # SQLite 变量上限 999，分批查
                for i in range(0, len(paper_ids), 500):
                    chunk = paper_ids[i:i + 500]
                    placeholders = ",".join("?" * len(chunk))
                    rows = conn.execute(
                        f"SELECT * FROM paper_triage WHERE paper_id IN ({placeholders})", chunk
                    ).fetchall()
                    for row in rows:
                        data = dict(row)
                        data["worth_reading"] = bool(data.get("worth_reading"))
                        out[data["paper_id"]] = data
                return out
        except Exception as e:
            logger.error(f"Error getting paper triage batch: {e}")
            return {}

    def list_untriaged_paper_ids(self, limit: int = 50) -> list[str]:
        """还没筛过的论文，新的在前"""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT p.id FROM papers p
                    LEFT JOIN paper_triage t ON t.paper_id = p.id
                    WHERE t.paper_id IS NULL AND p.is_analyzed = 0
                    ORDER BY p.created_at DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                ).fetchall()
                return [r[0] for r in rows]
        except Exception as e:
            logger.error(f"Error listing untriaged papers: {e}")
            return []


# 全局数据库实例
_database: Optional[DatabaseService] = None
_database_lock = threading.Lock()


def get_database() -> DatabaseService:
    """获取全局数据库服务"""
    global _database
    if _database is None:
        with _database_lock:
            if _database is None:
                _database = DatabaseService()
    return _database


def close_database_readers() -> None:
    """Release the existing library on shutdown without creating a new database."""
    if _database is not None:
        _database.close_readers()
