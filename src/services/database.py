"""Database Service - SQLite数据库服务"""
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional
import json

from src.config import get_settings

logger = logging.getLogger(__name__)


def _normalize_title(title: str) -> str:
    """标题归一化：小写 + 标点替换为空格 + 合并空格

    标点替换为空格（而非删除）使连字符/空格变体归一化结果一致：
    "Self-Attention" 与 "Self Attention" 均 → "self attention"，
    跨源爬取（arXiv/DBLP）与 camera-ready 版本的连字符差异可被去重命中。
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

    def _init_database(self):
        """初始化数据库表结构"""
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            cursor = conn.cursor()

            # 启用 WAL 模式（允许并发读写）
            cursor.execute("PRAGMA journal_mode=WAL")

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

            # 索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_source ON papers(source)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_is_analyzed ON papers(is_analyzed)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_created_at ON papers(created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_recommendation ON papers(recommendation)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_pdf_downloaded ON papers(pdf_downloaded)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lectures_paper_id ON lectures(paper_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lectures_status ON lectures(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_sessions_created ON pdf_chat_sessions(created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_threads_session ON pdf_chat_threads(session_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_chat_messages_session ON pdf_chat_messages(session_id, timestamp)")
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

            # element_summaries 表 - LLM生成的摘要缓存
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS element_summaries (
                    element_id TEXT NOT NULL,
                    summary_type TEXT NOT NULL,  -- table_summary/figure_summary/glossary
                    content TEXT NOT NULL,
                    provider TEXT,
                    model TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (element_id, summary_type),
                    FOREIGN KEY (element_id) REFERENCES document_elements(element_id)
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

            # paper_evaluations 表 - agent评分与评审输出
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS paper_evaluations (
                    paper_id TEXT PRIMARY KEY,
                    value_score REAL NOT NULL,  -- 0-100
                    dimension_scores_json TEXT NOT NULL,  -- JSON: 各维度分数
                    reasons_json TEXT NOT NULL,  -- JSON: 理由列表
                    citations_json TEXT NOT NULL DEFAULT '[]',  -- JSON: 引用列表
                    provider TEXT,
                    model TEXT,
                    evaluated_at TEXT NOT NULL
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

            # Module A 新表索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_paper_id ON documents(paper_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_pdf_sha256 ON documents(pdf_sha256)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_parse_status ON documents(parse_status)")
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_kind_sha256 ON documents(kind, pdf_sha256)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_paper_documents_active ON paper_documents(paper_id, is_active)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_document_elements_doc_page ON document_elements(document_id, page_index)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_document_elements_doc_type ON document_elements(document_id, type)")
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
                    FOREIGN KEY (assistant_id) REFERENCES assistants(id) ON DELETE CASCADE
                )
            """)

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

            # ==================== Skills 表 ====================

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS skills (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    emoji TEXT DEFAULT '🤖',
                    avatar TEXT,
                    color TEXT,
                    system_prompt TEXT DEFAULT '',
                    prompt_variables_json TEXT DEFAULT '[]',
                    hide_context INTEGER DEFAULT 0,
                    default_model_id TEXT,
                    default_provider_id TEXT,
                    temperature REAL,
                    max_tokens INTEGER,
                    top_p REAL,
                    frequency_penalty REAL,
                    presence_penalty REAL,
                    tool_ids_json TEXT DEFAULT '[]',
                    knowledge_base_ids_json TEXT DEFAULT '[]',
                    mcp_server_ids_json TEXT DEFAULT '[]',
                    mcp_mode TEXT DEFAULT 'off',
                    web_search_enabled INTEGER DEFAULT 0,
                    max_context_messages INTEGER,
                    context_strategy TEXT DEFAULT 'none',
                    include_date_time INTEGER DEFAULT 0,
                    include_summary INTEGER DEFAULT 0,
                    context_instructions TEXT,
                    output_format TEXT,
                    output_language TEXT,
                    stream_enabled INTEGER DEFAULT 1,
                    show_thinking INTEGER DEFAULT 0,
                    is_system INTEGER DEFAULT 0,
                    enabled INTEGER DEFAULT 1,
                    category TEXT DEFAULT 'custom',
                    tags_json TEXT DEFAULT '[]',
                    sort_order INTEGER DEFAULT 0,
                    usage_count INTEGER DEFAULT 0,
                    last_used_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_skills_category ON skills(category)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_skills_enabled ON skills(enabled)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_skills_sort_order ON skills(sort_order)")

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

            # ==================== 迁移：assistants skill_id 列 ====================
            cursor.execute("PRAGMA table_info(assistants)")
            asst_columns = [col[1] for col in cursor.fetchall()]
            if 'skill_id' not in asst_columns:
                cursor.execute("ALTER TABLE assistants ADD COLUMN skill_id TEXT")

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

            # ==================== 分析管线配置表 ====================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS analysis_pipeline_config (
                    stage_key TEXT PRIMARY KEY,
                    stage_name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    stage_order INTEGER NOT NULL DEFAULT 0,
                    provider_id TEXT,
                    model_id TEXT,
                    enabled INTEGER DEFAULT 1,
                    max_tokens INTEGER DEFAULT 2000,
                    temperature REAL DEFAULT 0.3,
                    system_prompt TEXT,
                    user_prompt_template TEXT,
                    updated_at TEXT
                )
            """)

            # 迁移: analysis_pipeline_config 增加 assistant_id 列
            cursor.execute("PRAGMA table_info(analysis_pipeline_config)")
            apc_cols = [col[1] for col in cursor.fetchall()]
            if 'assistant_id' not in apc_cols:
                cursor.execute("ALTER TABLE analysis_pipeline_config ADD COLUMN assistant_id TEXT")

            # Seed: 如果 analysis_pipeline_config 为空，插入默认阶段
            row_count = cursor.execute("SELECT COUNT(*) FROM analysis_pipeline_config").fetchone()[0]
            if row_count == 0:
                default_stages = [
                    ("read", "阅读理解", "提取论文核心内容", 1, 3000,
                     "You are a paper reading specialist. Extract key information accurately and provide a structured summary.",
                     "Read and extract key information from this paper:\n\nTitle: {title}\nSource: {source}\nAbstract: {abstract}\n\nProvide:\n1. Research question and motivation\n2. Core methodology\n3. Key findings\n4. Main contributions\n\nRespond with JSON: {{\"summary\": \"...\", \"methodology\": \"...\", \"findings\": \"...\", \"contributions\": \"...\"}}"),
                    ("analyze", "技术分析", "评估技术创新性和方法论", 2, 4000,
                     "You are a senior research analyst. Provide thorough, evidence-based technical analysis with numerical scores.",
                     "Analyze this paper in depth:\n\nTitle: {title}\nSource: {source}\nAbstract: {abstract}\n\nProvide:\n1. Technical innovation assessment\n2. Methodology strengths/weaknesses\n3. Rigor evaluation\n\nRespond with JSON: {{\"innovation\": \"...\", \"methodology_assessment\": \"...\", \"strengths\": [...], \"weaknesses\": [...], \"scores\": {{\"innovation\": <1-10>, \"rigor\": <1-10>, \"clarity\": <1-10>, \"impact\": <1-10>}}}}"),
                    ("evaluate", "综合评分", "生成最终评分和推荐", 3, 1000,
                     "You are an evaluation aggregator. Produce fair, calibrated scores. Respond ONLY with valid JSON.",
                     "Generate final evaluation for this paper:\n\nTitle: {title}\nAbstract: {abstract}\n\nRespond with JSON:\n{{\"scores\": {{\"innovation\": <1-10>, \"rigor\": <1-10>, \"clarity\": <1-10>, \"impact\": <1-10>}}, \"final_score\": <1-10 weighted average>, \"summary\": \"<one sentence>\", \"recommendation\": \"must_read|recommended|optional|skip\"}}"),
                ]
                now = datetime.now().isoformat()
                for stage_key, name, desc, order, max_tok, sys_prompt, user_prompt in default_stages:
                    cursor.execute(
                        """INSERT INTO analysis_pipeline_config
                           (stage_key, stage_name, description, stage_order, enabled,
                            max_tokens, temperature, system_prompt, user_prompt_template, updated_at)
                           VALUES (?, ?, ?, ?, 1, ?, 0.3, ?, ?, ?)""",
                        (stage_key, name, desc, order, max_tok, sys_prompt, user_prompt, now),
                    )
                logger.info("Seeded analysis_pipeline_config with 3 default stages")

            # 分析执行日志表（透明性）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS analysis_stage_logs (
                    id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL,
                    stage_key TEXT NOT NULL,
                    stage_name TEXT NOT NULL,
                    provider_id TEXT,
                    model_id TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    prompt_preview TEXT,
                    response_preview TEXT,
                    tokens_used INTEGER DEFAULT 0,
                    duration_ms INTEGER DEFAULT 0,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (paper_id) REFERENCES papers(id)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_stage_logs_paper ON analysis_stage_logs(paper_id, created_at DESC)")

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

            # ==================== 管道运行追踪表 ====================
            # 迁移: 如果旧表缺少 paper_id 列，删除重建
            try:
                cursor.execute("SELECT paper_id FROM pipeline_runs LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("DROP TABLE IF EXISTS pipeline_stage_traces")
                cursor.execute("DROP TABLE IF EXISTS pipeline_runs")

            # 管道运行记录（一次完整分析）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pipeline_runs (
                    id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL,
                    complexity TEXT NOT NULL DEFAULT 'standard',
                    status TEXT NOT NULL DEFAULT 'pending',
                    stages_completed INTEGER DEFAULT 0,
                    stages_total INTEGER DEFAULT 0,
                    started_at TEXT,
                    completed_at TEXT,
                    total_tokens INTEGER DEFAULT 0,
                    total_duration_ms INTEGER DEFAULT 0,
                    error TEXT,
                    result_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (paper_id) REFERENCES papers(id)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pipeline_runs_paper ON pipeline_runs(paper_id, created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pipeline_runs_status ON pipeline_runs(status)")

            # 阶段执行追踪（每阶段详情，含工具调用）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pipeline_stage_traces (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    paper_id TEXT NOT NULL,
                    stage_key TEXT NOT NULL,
                    stage_name TEXT NOT NULL,
                    agent_role TEXT,
                    provider_id TEXT,
                    model_id TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    input_summary TEXT,
                    output_summary TEXT,
                    tool_calls_json TEXT,
                    tokens_used INTEGER DEFAULT 0,
                    duration_ms INTEGER DEFAULT 0,
                    confidence REAL,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES pipeline_runs(id),
                    FOREIGN KEY (paper_id) REFERENCES papers(id)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pipeline_stage_traces_run ON pipeline_stage_traces(run_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pipeline_stage_traces_paper ON pipeline_stage_traces(paper_id, created_at DESC)")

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
                    skill_ids_json TEXT NOT NULL DEFAULT '[]',
                    mcp_server_ids_json TEXT NOT NULL DEFAULT '[]',
                    knowledge_base_ids_json TEXT NOT NULL DEFAULT '[]',
                    pipeline_params_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_agent_profiles_default ON agent_profiles(is_default)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_agent_profiles_complexity ON agent_profiles(complexity_level)")

            # 迁移: scheduler_tasks 增加 profile_id 列
            try:
                cursor.execute("SELECT profile_id FROM scheduler_tasks LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE scheduler_tasks ADD COLUMN profile_id TEXT")

            # 迁移: pipeline_runs 增加 profile_id 列
            try:
                cursor.execute("SELECT profile_id FROM pipeline_runs LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE pipeline_runs ADD COLUMN profile_id TEXT")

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
                # 回填已有记录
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

            # Support existing analysis evidence without changing the analysis pipeline.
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
            # Reindex pre-research titles once. Hyphens and spaces are equivalent
            # for duplicate titles and imported PDFs from different providers.
            if not cursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_options'"
            ).fetchone():
                conn.create_function("research_title", 1, _normalize_title)
                cursor.execute("UPDATE papers SET title_normalized=research_title(title) "
                               "WHERE title_normalized IS NOT research_title(title)")
            self._create_research_tables(cursor)
            self._create_interest_tables(cursor)
            # Only advance databases already on the versioned migration path.
            # Unversioned installations still need the full migrations on upgrade.
            if cursor.execute("PRAGMA user_version").fetchone()[0] in (15, 16):
                cursor.execute("PRAGMA user_version = 17")
            conn.commit()

            # 种子数据
            self._seed_default_agent_profiles()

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

    def get_paper_triage_batch(self, paper_ids: list[str]) -> dict[str, dict]:
        """批量取快筛结论 —— 论文列表一次查完，不做 N+1"""
        if not paper_ids:
            return {}
        try:
            with self._connect() as conn:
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

    def get_paper_triage(self, paper_id: str) -> Optional[dict]:
        rows = self.get_paper_triage_batch([paper_id])
        return rows.get(paper_id)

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

    def add_paper(self, paper_data: dict) -> bool:
        """添加论文"""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT OR REPLACE INTO papers (
                        id, title, authors, abstract, source, url, pdf_url,
                        published_date, score, recommendation, topics,
                        has_code, code_url, citation_count,
                        is_analyzed, analysis, analyzed_at,
                        full_text, pdf_local_path, pdf_downloaded,
                        created_at, updated_at,
                        venue, source_id, status, title_normalized
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                ))

                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding paper: {e}")
            return False

    def get_paper(self, paper_id: str) -> Optional[dict]:
        """获取论文"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM papers WHERE id = ?", (paper_id,))
            row = cursor.fetchone()

            if row:
                return self._row_to_dict(row)
            return None

    def find_paper_by_title(self, title: str, threshold: float = 0.85) -> Optional[dict]:
        """根据标题查找论文（模糊匹配用于去重）

        Args:
            title: 论文标题
            threshold: 相似度阈值 (0-1)

        Returns:
            匹配的论文数据，如果没有找到则返回None
        """
        if not title or len(title) < 10:
            return None

        # 清理标题用于比较
        def normalize_title(t: str) -> str:
            import re
            t = t.lower().strip()
            t = re.sub(r'[^\w\s]', ' ', t)  # 移除标点
            t = re.sub(r'\s+', ' ', t)  # 合并空格
            return t

        normalized_query = normalize_title(title)

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # 先尝试精确匹配
            cursor.execute(
                "SELECT * FROM papers WHERE LOWER(title) = LOWER(?)",
                (title.strip(),)
            )
            row = cursor.fetchone()
            if row:
                return self._row_to_dict(row)

            # 模糊匹配：获取所有论文进行比较
            cursor.execute("SELECT * FROM papers ORDER BY created_at DESC LIMIT 1000")
            rows = cursor.fetchall()

            for row in rows:
                row_dict = self._row_to_dict(row)
                normalized_db_title = normalize_title(row_dict.get('title', ''))

                # 计算相似度（简单的Jaccard相似度）
                query_words = set(normalized_query.split())
                db_words = set(normalized_db_title.split())

                if not query_words or not db_words:
                    continue

                intersection = len(query_words & db_words)
                union = len(query_words | db_words)
                similarity = intersection / union if union > 0 else 0

                if similarity >= threshold:
                    return row_dict

            return None

    def find_paper_by_arxiv_id(self, arxiv_id: str) -> Optional[dict]:
        """根据arXiv ID查找论文

        Args:
            arxiv_id: arXiv ID (如 2401.12345)

        Returns:
            匹配的论文数据
        """
        if not arxiv_id:
            return None

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # 尝试多种ID格式
            patterns = [
                arxiv_id,
                f"arxiv:{arxiv_id}",
                f"arXiv:{arxiv_id}",
            ]

            for pattern in patterns:
                cursor.execute(
                    "SELECT * FROM papers WHERE id = ? OR id LIKE ?",
                    (pattern, f"%{arxiv_id}%")
                )
                row = cursor.fetchone()
                if row:
                    return self._row_to_dict(row)

            return None

    @staticmethod
    def _reading_state_sql():
        return (
            "CASE WHEN s.is_favorited=1 THEN 'favorite' "
            "ELSE COALESCE(s.reading_status,'unread') END"
        )

    def get_papers(self, limit: int = 50, offset: int = 0,
                   filter_type: str = "all",
                   only_unanalyzed: bool = False,
                   search: str = "",
                   sort: str = "date", reading_status: str = "") -> list[dict]:
        """获取论文列表"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # 构建查询
            where_clauses = []
            params = []

            if only_unanalyzed:
                where_clauses.append("is_analyzed = 0")

            if filter_type == "must_read":
                where_clauses.append("recommendation = 'must_read'")
            elif filter_type == "recommended":
                where_clauses.append("recommendation IN ('must_read', 'recommended')")
            elif filter_type == "has_code":
                where_clauses.append("has_code = 1")
            elif filter_type == "analyzed":
                where_clauses.append("is_analyzed = 1")
            elif filter_type == "unanalyzed":
                where_clauses.append("is_analyzed = 0")

            # Text search across title and authors
            if search and search.strip():
                where_clauses.append("(title LIKE ? OR authors LIKE ?)")
                term = f"%{search.strip()}%"
                params.extend([term, term])

            if reading_status:
                where_clauses.append(self._reading_state_sql() + " = ?")
                params.append(reading_status)

            where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

            # Sort clause
            order_sql = "ORDER BY created_at DESC"
            if sort == "score_desc":
                order_sql = "ORDER BY COALESCE(score, 0) DESC, created_at DESC"
            elif sort == "score_asc":
                order_sql = "ORDER BY COALESCE(score, 0) ASC, created_at DESC"
            elif sort == "citations":
                order_sql = "ORDER BY COALESCE(citation_count, 0) DESC, created_at DESC"

            query = f"""
                SELECT papers.*, {self._reading_state_sql()} AS reading_status
                FROM papers LEFT JOIN paper_user_state s ON s.paper_id=papers.id
                {where_sql}
                {order_sql}
                LIMIT ? OFFSET ?
            """

            params.extend([limit, offset])
            cursor.execute(query, params)

            return [self._row_to_dict(row) for row in cursor.fetchall()]

    def update_paper_analysis(self, paper_id: str, analysis: dict,
                             score: float, recommendation: str) -> bool:
        """更新论文分析结果"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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

    def get_paper_count(self, filter_type: str = "all", search: str = "", reading_status: str = "") -> int:
        """获取论文数量"""
        with self._connect() as conn:
            cursor = conn.cursor()

            where_clauses = []
            params = []

            if filter_type == "analyzed":
                where_clauses.append("is_analyzed = 1")
            elif filter_type == "unanalyzed":
                where_clauses.append("is_analyzed = 0")
            elif filter_type == "must_read":
                where_clauses.append("recommendation = 'must_read'")
            elif filter_type == "recommended":
                where_clauses.append("recommendation IN ('must_read', 'recommended')")
            elif filter_type == "has_code":
                where_clauses.append("has_code = 1")

            if search and search.strip():
                where_clauses.append("(title LIKE ? OR authors LIKE ?)")
                term = f"%{search.strip()}%"
                params.extend([term, term])

            if reading_status:
                where_clauses.append(self._reading_state_sql() + " = ?")
                params.append(reading_status)

            where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""
            cursor.execute(f"SELECT COUNT(*) FROM papers LEFT JOIN paper_user_state s ON s.paper_id=papers.id {where_sql}", params)
            return cursor.fetchone()[0]

    def get_stats(self) -> dict:
        """获取统计数据"""
        with self._connect() as conn:
            cursor = conn.cursor()

            # 总数
            cursor.execute("SELECT COUNT(*) FROM papers")
            total = cursor.fetchone()[0]

            # 今日新增
            today = datetime.now().date().isoformat()
            cursor.execute("SELECT COUNT(*) FROM papers WHERE created_at LIKE ?", (f"{today}%",))
            today_count = cursor.fetchone()[0]

            # 已分析
            cursor.execute("SELECT COUNT(*) FROM papers WHERE is_analyzed = 1")
            analyzed = cursor.fetchone()[0]

            # 平均评分
            cursor.execute("SELECT AVG(score) FROM papers WHERE score > 0")
            avg_score = cursor.fetchone()[0] or 0.0

            # 热门主题
            cursor.execute("""
                SELECT topics FROM papers WHERE topics IS NOT NULL AND topics != '[]'
            """)
            topic_count = {}
            for row in cursor.fetchall():
                topics = json.loads(row[0])
                for topic in topics:
                    topic_count[topic] = topic_count.get(topic, 0) + 1

            trending_topics = sorted(topic_count.items(), key=lambda x: x[1], reverse=True)[:5]

            favorites, later = cursor.execute(f"""
                SELECT COUNT(*) FILTER (WHERE {self._reading_state_sql()} = 'favorite'),
                       COUNT(*) FILTER (WHERE {self._reading_state_sql()} = 'read-later')
                FROM paper_user_state s JOIN papers ON papers.id = s.paper_id
            """).fetchone()

            return {
                "favorite_papers": favorites,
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
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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

    def get_pdf_chat_sessions(self, limit: int = 20, offset: int = 0) -> list[dict]:
        """获取PDF问答会话列表"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.*, COUNT(m.id) as message_count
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                # 只删除同一方法的旧数据，保留其他方法的缓存
                cursor.execute(
                    "DELETE FROM pdf_structure_elements WHERE session_id = ? AND parse_method = ?",
                    (session_id, parse_method),
                )
                for elem in elements:
                    bbox_json = elem.get("bbox_json") or json.dumps(elem.get("bbox", {}))
                    metadata_json = elem.get("metadata_json") or json.dumps(elem.get("metadata", {}))
                    cursor.execute("""
                        INSERT OR REPLACE INTO pdf_structure_elements
                            (id, session_id, type, page, bbox_json, content, html, latex, confidence, metadata_json, parse_method)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        elem["id"],
                        session_id,
                        elem["type"],
                        elem["page"],
                        bbox_json,
                        elem.get("content", ""),
                        elem.get("html"),
                        elem.get("latex"),
                        elem.get("confidence", 1.0),
                        metadata_json,
                        parse_method,
                    ))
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM pdf_structure_elements WHERE session_id = ? AND parse_method = ? AND page = ?",
                    (session_id, parse_method, page),
                )
                for elem in elements:
                    bbox_json = elem.get("bbox_json") or json.dumps(elem.get("bbox", {}))
                    metadata_json = elem.get("metadata_json") or json.dumps(elem.get("metadata", {}))
                    cursor.execute("""
                        INSERT OR REPLACE INTO pdf_structure_elements
                            (id, session_id, type, page, bbox_json, content, html, latex, confidence, metadata_json, parse_method)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        elem["id"],
                        session_id,
                        elem["type"],
                        elem.get("page", page),
                        bbox_json,
                        elem.get("content", ""),
                        elem.get("html"),
                        elem.get("latex"),
                        elem.get("confidence", 1.0),
                        metadata_json,
                        parse_method,
                    ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error saving structure elements (page {page}): {e}")
            return False

    def get_parsed_pages(self, session_id: str, parse_method: str) -> list[int]:
        """查询已解析的页码列表"""
        parse_method = self._normalize_parse_method(parse_method)
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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

    def delete_structure_elements(self, session_id: str) -> bool:
        """删除 PDF 结构化元素"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM pdf_structure_elements WHERE session_id = ?",
                    (session_id,),
                )
                conn.commit()
                return True
        except Exception as e:
            print(f"Error deleting structure elements: {e}")
            return False

    def delete_structure_elements_by_method(self, session_id: str, parse_method: str) -> bool:
        """FIX: 删除指定 session+method 的结构化元素（force 模式下清除旧数据）"""
        parse_method = self._normalize_parse_method(parse_method)
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                methods = [parse_method]
                if parse_method == "pymupdf":
                    methods.append("pymupdf4llm")
                placeholders = ",".join("?" * len(methods))
                cursor.execute(
                    f"DELETE FROM pdf_structure_elements WHERE session_id = ? AND parse_method IN ({placeholders})",
                    [session_id] + methods,
                )
                conn.commit()
                logger.info(f"[DB] 已删除 session={session_id} method={parse_method} 的 {cursor.rowcount} 条元素")
                return True
        except Exception as e:
            logger.error(f"Error deleting structure elements by method: {e}")
            return False

    def add_pdf_chat_message(self, message_data: dict) -> bool:
        """添加PDF问答消息"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                thread_id = message_data.get('thread_id')
                blocks = message_data.get('blocks', [])
                selections = message_data.get('selections')
                selections_json = json.dumps(selections, ensure_ascii=False) if selections else None
                attachment_context = message_data.get('attachment_context')
                cursor.execute("""
                    INSERT INTO pdf_chat_messages (
                        id, session_id, thread_id, role, content, ref_chunks, blocks_json, selections_json, attachment_context, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    message_data['id'],
                    message_data['session_id'],
                    thread_id,
                    message_data['role'],
                    message_data['content'],
                    json.dumps(message_data.get('references', []), ensure_ascii=False),
                    json.dumps(blocks, ensure_ascii=False),
                    selections_json,
                    attachment_context,
                    message_data.get('timestamp', datetime.now().isoformat())
                ))
                # 更新会话的 last_message_at
                cursor.execute("""
                    UPDATE pdf_chat_sessions
                    SET last_message_at = ?, updated_at = ?
                    WHERE id = ?
                """, (
                    datetime.now().isoformat(),
                    datetime.now().isoformat(),
                    message_data['session_id']
                ))
                # 如果有 thread_id，更新线程的 message_count 和 updated_at
                if thread_id:
                    cursor.execute("""
                        UPDATE pdf_chat_threads
                        SET message_count = message_count + 1, updated_at = ?
                        WHERE id = ?
                    """, (datetime.now().isoformat(), thread_id))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding PDF chat message: {e}")
            return False

    def get_pdf_chat_messages(self, session_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取PDF问答消息列表"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM pdf_chat_messages
                WHERE session_id = ?
                ORDER BY timestamp ASC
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
                messages.append(d)
            return messages

    def get_pdf_chat_message_count(self, session_id: str) -> int:
        """获取会话消息数量"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM pdf_chat_messages WHERE session_id = ?",
                (session_id,)
            )
            return cursor.fetchone()[0]

    def clear_pdf_chat_messages(self, session_id: str) -> bool:
        """清空会话消息"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM pdf_chat_threads WHERE id = ?", (thread_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_pdf_chat_thread(self, thread_id: str, update_data: dict) -> bool:
        """更新对话线程"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM pdf_chat_messages
                WHERE thread_id = ?
                ORDER BY timestamp ASC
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
                messages.append(d)
            return messages

    def clear_pdf_chat_thread_messages(self, thread_id: str) -> bool:
        """清空线程消息"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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

    def update_pdf_chat_message_blocks(self, message_id: str, blocks: list) -> bool:
        """更新消息的 blocks"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE pdf_chat_messages
                    SET blocks_json = ?
                    WHERE id = ?
                """, (json.dumps(blocks, ensure_ascii=False), message_id))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating PDF chat message blocks: {e}")
            return False

    def update_pdf_chat_message_content(self, message_id: str, content: str) -> bool:
        """更新消息内容（用于流式响应期间增量保存）"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 获取指定消息的时间戳
                cursor.execute(
                    "SELECT timestamp FROM pdf_chat_messages WHERE id = ? AND thread_id = ?",
                    (message_id, thread_id)
                )
                row = cursor.fetchone()
                if not row:
                    return 0

                timestamp = row[0]

                # 删除该时间戳及之后的所有消息
                cursor.execute("""
                    DELETE FROM pdf_chat_messages
                    WHERE thread_id = ? AND timestamp >= ?
                """, (thread_id, timestamp))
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

    def add_document(self, document_data: dict) -> bool:
        """添加文档记录"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO documents (
                        document_id, kind, paper_id, pdf_path, pdf_sha256,
                        source_url, language, created_at, metadata_json,
                        parse_status, parse_error, element_count, page_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    document_data['document_id'],
                    document_data['kind'],
                    document_data.get('paper_id'),
                    document_data['pdf_path'],
                    document_data['pdf_sha256'],
                    document_data.get('source_url'),
                    document_data.get('language', 'en'),
                    document_data.get('created_at', datetime.now().isoformat()),
                    json.dumps(document_data.get('metadata', {}), ensure_ascii=False),
                    document_data.get('parse_status', 'pending'),
                    document_data.get('parse_error'),
                    document_data.get('element_count', 0),
                    document_data.get('page_count', 0)
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding document: {e}")
            return False

    def get_document(self, document_id: str) -> Optional[dict]:
        """获取文档记录"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM documents WHERE document_id = ?", (document_id,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                if d.get('metadata_json'):
                    d['metadata'] = json.loads(d['metadata_json'])
                return d
            return None

    def get_document_by_sha256(self, pdf_sha256: str) -> Optional[dict]:
        """根据PDF哈希获取文档"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM documents WHERE pdf_sha256 = ?", (pdf_sha256,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                if d.get('metadata_json'):
                    d['metadata'] = json.loads(d['metadata_json'])
                return d
            return None

    def get_active_document_for_paper(self, paper_id: str) -> Optional[dict]:
        """获取论文的活跃文档版本"""
        with sqlite3.connect(self.db_path) as conn:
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

    def update_document(self, document_id: str, update_data: dict) -> bool:
        """更新文档记录"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                sets = []
                params = []
                for key, value in update_data.items():
                    if key == 'metadata':
                        key = 'metadata_json'
                        value = json.dumps(value, ensure_ascii=False)
                    sets.append(f"{key} = ?")
                    params.append(value)
                params.append(document_id)
                cursor.execute(f"UPDATE documents SET {', '.join(sets)} WHERE document_id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error updating document: {e}")
            return False

    def add_paper_document(self, paper_id: str, document_id: str, is_active: bool = True) -> bool:
        """添加论文-文档映射"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                # 如果设置为活跃，先将其他版本设为非活跃
                if is_active:
                    cursor.execute(
                        "UPDATE paper_documents SET is_active = 0 WHERE paper_id = ?",
                        (paper_id,)
                    )
                cursor.execute("""
                    INSERT OR REPLACE INTO paper_documents (paper_id, document_id, is_active, created_at)
                    VALUES (?, ?, ?, ?)
                """, (paper_id, document_id, 1 if is_active else 0, datetime.now().isoformat()))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding paper_document: {e}")
            return False

    def add_document_element(self, element_data: dict) -> bool:
        """添加文档元素"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO document_elements (
                        element_id, document_id, type, page_index, bbox_json,
                        text, html, asset_path, metadata_json, created_at, source, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    element_data['element_id'],
                    element_data['document_id'],
                    element_data['type'],
                    element_data['page_index'],
                    element_data['bbox_json'],
                    element_data.get('text'),
                    element_data.get('html'),
                    element_data.get('asset_path'),
                    json.dumps(element_data.get('metadata', {}), ensure_ascii=False),
                    element_data.get('created_at', datetime.now().isoformat()),
                    element_data.get('source', 'unknown'),
                    element_data.get('confidence', 1.0)
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding document element: {e}")
            return False

    def add_document_elements_batch(self, elements: list[dict]) -> int:
        """批量添加文档元素"""
        if not elements:
            return 0
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.executemany("""
                    INSERT INTO document_elements (
                        element_id, document_id, type, page_index, bbox_json,
                        text, html, asset_path, metadata_json, created_at, source, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [
                    (
                        e['element_id'],
                        e['document_id'],
                        e['type'],
                        e['page_index'],
                        e['bbox_json'],
                        e.get('text'),
                        e.get('html'),
                        e.get('asset_path'),
                        json.dumps(e.get('metadata', {}), ensure_ascii=False),
                        e.get('created_at', datetime.now().isoformat()),
                        e.get('source', 'unknown'),
                        e.get('confidence', 1.0)
                    )
                    for e in elements
                ])
                conn.commit()
                return cursor.rowcount
        except Exception as e:
            print(f"Error batch adding document elements: {e}")
            return 0

    def get_document_elements(self, document_id: str, page_index: Optional[int] = None,
                              element_type: Optional[str] = None) -> list[dict]:
        """获取文档元素列表"""
        with sqlite3.connect(self.db_path) as conn:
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

    def get_element(self, element_id: str) -> Optional[dict]:
        """获取单个元素"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM document_elements WHERE element_id = ?", (element_id,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                if d.get('bbox_json'):
                    d['bbox'] = json.loads(d['bbox_json'])
                if d.get('metadata_json'):
                    d['metadata'] = json.loads(d['metadata_json'])
                return d
            return None

    def delete_document_elements(self, document_id: str) -> int:
        """删除文档的所有元素"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM document_elements WHERE document_id = ?", (document_id,))
                conn.commit()
                return cursor.rowcount
        except Exception as e:
            print(f"Error deleting document elements: {e}")
            return 0

    def add_paper_evaluation(self, evaluation_data: dict) -> bool:
        """添加论文评估结果"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO paper_evaluations (
                        paper_id, value_score, dimension_scores_json, reasons_json,
                        citations_json, provider, model, evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    evaluation_data['paper_id'],
                    evaluation_data['value_score'],
                    json.dumps(evaluation_data.get('dimension_scores', {}), ensure_ascii=False),
                    json.dumps(evaluation_data.get('reasons', []), ensure_ascii=False),
                    json.dumps(evaluation_data.get('citations', []), ensure_ascii=False),
                    evaluation_data.get('provider'),
                    evaluation_data.get('model'),
                    evaluation_data.get('evaluated_at', datetime.now().isoformat())
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding paper evaluation: {e}")
            return False

    def get_paper_evaluation(self, paper_id: str) -> Optional[dict]:
        """获取论文评估结果"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM paper_evaluations WHERE paper_id = ?", (paper_id,))
            row = cursor.fetchone()
            if row:
                d = dict(row)
                if d.get('dimension_scores_json'):
                    d['dimension_scores'] = json.loads(d['dimension_scores_json'])
                if d.get('reasons_json'):
                    d['reasons'] = json.loads(d['reasons_json'])
                if d.get('citations_json'):
                    d['citations'] = json.loads(d['citations_json'])
                return d
            return None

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
        with self._connect() as conn:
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

    def get_paper_user_states_batch(self, paper_ids: list[str]) -> dict[str, dict]:
        """批量获取多篇论文的用户状态，避免 N+1 查询"""
        if not paper_ids:
            return {}
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            placeholders = ','.join('?' for _ in paper_ids)
            cursor.execute(
                f"SELECT * FROM paper_user_state WHERE paper_id IN ({placeholders})",
                paper_ids,
            )
            result = {}
            for row in cursor.fetchall():
                d = dict(row)
                if d.get('tags_json'):
                    d['tags'] = json.loads(d['tags_json'])
                d['is_read'] = bool(d.get('is_read'))
                d['is_favorited'] = bool(d.get('is_favorited'))
                result[d['paper_id']] = d
            return result

    # ==================== LLM Provider 相关方法 ====================

    def get_llm_providers(self) -> list[dict]:
        """获取所有 LLM Provider"""
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM llm_providers WHERE id = ?", (provider_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_provider(dict(row))
            return None

    def add_llm_provider(self, provider_data: dict) -> bool:
        """添加 LLM Provider"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO llm_providers (
                        id, type, name, api_host, anthropic_api_host, api_key, api_version,
                        models_json, enabled, is_built_in, capabilities_json,
                        custom_headers_json, timeout, sort_order, logo, service_tier,
                        auth_type, api_options_json, rate_limit, notes, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    provider_data['id'],
                    provider_data['type'],
                    provider_data['name'],
                    provider_data.get('apiHost', ''),
                    provider_data.get('anthropicApiHost'),
                    provider_data.get('apiKey', ''),
                    provider_data.get('apiVersion'),
                    json.dumps(provider_data.get('models', []), ensure_ascii=False),
                    1 if provider_data.get('enabled') else 0,
                    1 if provider_data.get('isBuiltIn') else 0,
                    json.dumps(provider_data.get('capabilities'), ensure_ascii=False) if provider_data.get('capabilities') else None,
                    json.dumps(provider_data.get('customHeaders'), ensure_ascii=False) if provider_data.get('customHeaders') else None,
                    provider_data.get('timeout'),
                    provider_data.get('sortOrder'),
                    provider_data.get('logo'),
                    provider_data.get('serviceTier'),
                    provider_data.get('authType', 'apiKey'),
                    json.dumps(provider_data.get('apiOptions'), ensure_ascii=False) if provider_data.get('apiOptions') else None,
                    provider_data.get('rateLimit'),
                    provider_data.get('notes'),
                    provider_data.get('createdAt', datetime.now().isoformat()),
                    provider_data.get('updatedAt', datetime.now().isoformat())
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding LLM provider: {e}")
            return False

    def update_llm_provider(self, provider_id: str, update_data: dict) -> bool:
        """更新 LLM Provider"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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

    def delete_llm_provider(self, provider_id: str) -> bool:
        """删除 LLM Provider"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM llm_providers WHERE id = ?", (provider_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting LLM provider: {e}")
            return False

    def upsert_llm_provider(self, provider_data: dict) -> bool:
        """创建或更新 LLM Provider"""
        if self.get_llm_provider(provider_data['id']):
            return self.update_llm_provider(provider_data['id'], provider_data)
        else:
            return self.add_llm_provider(provider_data)

    def get_active_model(self) -> Optional[dict]:
        """获取当前激活的模型"""
        with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM assistants
                ORDER BY sort_order ASC, created_at DESC
            """)
            return [self._row_to_assistant(dict(row)) for row in cursor.fetchall()]

    def get_assistant(self, assistant_id: str) -> Optional[dict]:
        """获取单个助手"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM assistants WHERE id = ?", (assistant_id,))
            row = cursor.fetchone()
            return self._row_to_assistant(dict(row)) if row else None

    def add_assistant(self, data: dict) -> bool:
        """添加助手"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO assistants (
                        id, name, emoji, description, skill_id, system_prompt,
                        model_provider_id, model_id, settings_json,
                        mcp_mode, mcp_servers_json, tags_json,
                        is_built_in, is_default, sort_order, memory_enabled,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    data['id'],
                    data['name'],
                    data.get('emoji', '🤖'),
                    data.get('description', ''),
                    data.get('skillId'),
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                sets = []
                params = []

                field_mapping = {
                    'skillId': 'skill_id',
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            'skillId': row.get('skill_id'),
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
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM topics
                WHERE assistant_id = ?
                ORDER BY pinned DESC, created_at DESC
            """, (assistant_id,))
            return [self._row_to_topic(dict(row)) for row in cursor.fetchall()]

    def get_topic(self, topic_id: str) -> Optional[dict]:
        """获取单个话题"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM topics WHERE id = ?", (topic_id,))
            row = cursor.fetchone()
            return self._row_to_topic(dict(row)) if row else None

    def add_topic(self, data: dict) -> bool:
        """添加话题"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        }

    # ==================== Topic Message CRUD ====================

    def get_topic_messages(self, topic_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取话题消息"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM topic_messages
                WHERE topic_id = ?
                ORDER BY timestamp ASC
                LIMIT ? OFFSET ?
            """, (topic_id, limit, offset))
            return [self._row_to_topic_message(dict(row)) for row in cursor.fetchall()]

    def get_topic_context_messages(self, topic_id: str, context_count: int) -> list[dict]:
        """获取话题的上下文消息（最近 N 轮，支持 CONTEXT_CLEAR 标记）"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM topic_messages
                WHERE topic_id = ?
                ORDER BY timestamp ASC
            """, (topic_id,))
            all_messages = [self._row_to_topic_message(dict(row)) for row in cursor.fetchall()]

        # 找到最后一个上下文清除标记
        clear_idx = -1
        for i, msg in enumerate(all_messages):
            if msg['role'] == 'system' and msg['content'] == '__CONTEXT_CLEAR__':
                clear_idx = i

        # 只保留清除标记之后的消息
        if clear_idx >= 0:
            all_messages = all_messages[clear_idx + 1:]

        # 过滤掉系统消息，只保留 user/assistant
        chat_messages = [m for m in all_messages if m['role'] in ('user', 'assistant')]

        # 取最后 context_count * 2 条消息（每轮包含 user + assistant）
        max_messages = context_count * 2
        if len(chat_messages) > max_messages:
            chat_messages = chat_messages[-max_messages:]

        return chat_messages

    def add_topic_message(self, data: dict) -> bool:
        """添加话题消息"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
                # 更新话题消息计数
                cursor.execute("""
                    UPDATE topics SET message_count = message_count + 1,
                    updated_at = ? WHERE id = ?
                """, (datetime.now().isoformat(), data['topicId']))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding topic message: {e}")
            return False

    def clear_topic_messages(self, topic_id: str) -> bool:
        """清除话题所有消息"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        return msg

    # ==================== Prompt Template CRUD ====================

    def get_prompt_templates(self, category: Optional[str] = None) -> list[dict]:
        """获取提示词模板"""
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM prompt_templates WHERE id = ?", (template_id,))
            row = cursor.fetchone()
            return self._row_to_prompt_template(dict(row)) if row else None

    def add_prompt_template(self, data: dict) -> bool:
        """添加提示词模板"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        """获取记忆事实"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if assistant_id:
                cursor.execute("""
                    SELECT * FROM memory_facts
                    WHERE assistant_id = ?
                    ORDER BY created_at DESC
                """, (assistant_id,))
            else:
                cursor.execute("""
                    SELECT * FROM memory_facts
                    ORDER BY created_at DESC
                """)
            return [self._row_to_memory_fact(dict(row)) for row in cursor.fetchall()]

    def get_memory_fact(self, fact_id: str) -> Optional[dict]:
        """获取单个记忆事实"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM memory_facts WHERE id = ?", (fact_id,))
            row = cursor.fetchone()
            return self._row_to_memory_fact(dict(row)) if row else None

    def add_memory_fact(self, data: dict) -> bool:
        """添加记忆事实"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM memory_facts WHERE id = ?", (fact_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting memory fact: {e}")
            return False

    def clear_memory_facts(self, assistant_id: Optional[str] = None) -> int:
        """清除记忆事实，返回删除数量"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                if assistant_id:
                    cursor.execute("DELETE FROM memory_facts WHERE assistant_id = ?", (assistant_id,))
                else:
                    cursor.execute("DELETE FROM memory_facts")
                deleted = cursor.rowcount
                conn.commit()
                return deleted
        except Exception as e:
            print(f"Error clearing memory facts: {e}")
            return 0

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
        now = datetime.now().isoformat()
        data.setdefault('created_at', now)
        data.setdefault('updated_at', now)
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO knowledge_bases (
                    id, name, description, embedding_model_id, embedding_provider_id,
                    dimensions, chunk_size, chunk_overlap, top_k, threshold,
                    rerank_strategy, document_count, total_chunks, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data['id'], data['name'], data.get('description', ''),
                data.get('embedding_model_id', ''), data.get('embedding_provider_id', ''),
                data.get('dimensions', 384), data.get('chunk_size', 500),
                data.get('chunk_overlap', 50), data.get('top_k', 5),
                data.get('threshold', 0.5), data.get('rerank_strategy', 'none'),
                data.get('document_count', 0), data.get('total_chunks', 0),
                data['created_at'], data['updated_at'],
            ))
            conn.commit()
        return data

    def get_knowledge_base(self, base_id: str) -> Optional[dict]:
        """获取知识库"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM knowledge_bases WHERE id = ?", (base_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_knowledge_base_by_name(self, name: str) -> Optional[dict]:
        """按名称查找知识库"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM knowledge_bases WHERE name = ?", (name,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def list_knowledge_bases(self, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取知识库列表（含条目统计）"""
        with sqlite3.connect(self.db_path) as conn:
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
        updates['updated_at'] = datetime.now().isoformat()
        sets = []
        params = []
        for key, value in updates.items():
            sets.append(f"{key} = ?")
            params.append(value)
        params.append(base_id)
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    f"UPDATE knowledge_bases SET {', '.join(sets)} WHERE id = ?", params
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating knowledge base: {e}")
            return False

    def delete_knowledge_base(self, base_id: str) -> bool:
        """删除知识库（级联删除 items + chunks）"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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

    def get_knowledge_items(self, base_id: str) -> list[dict]:
        """获取知识库下所有文档条目"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_items WHERE base_id = ? ORDER BY created_at DESC",
                (base_id,),
            )
            return [dict(row) for row in cursor.fetchall()]

    def get_knowledge_item(self, item_id: str) -> Optional[dict]:
        """获取单个文档条目"""
        with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM knowledge_chunks WHERE item_id = ?", (item_id,))
                cursor.execute("DELETE FROM knowledge_items WHERE id = ?", (item_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting knowledge item: {e}")
            return False

    def add_knowledge_chunks(self, chunks: list[dict]) -> None:
        """批量插入知识库文本块"""
        if not chunks:
            return

    def delete_knowledge_chunks_by_item(self, item_id: str) -> bool:
        """删除某个 item 的所有 chunks（不删除 item 本身）"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.executemany("""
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
            conn.commit()

    def get_knowledge_chunks(self, base_id: str) -> list[dict]:
        """获取知识库的所有文本块"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_chunks WHERE base_id = ? ORDER BY item_id, chunk_index",
                (base_id,),
            )
            return [dict(row) for row in cursor.fetchall()]

    def delete_knowledge_chunks_by_item(self, item_id: str) -> None:
        """删除指定文档条目的所有文本块"""
        with sqlite3.connect(self.db_path) as conn:
            conn.cursor().execute(
                "DELETE FROM knowledge_chunks WHERE item_id = ?", (item_id,)
            )
            conn.commit()

    def count_knowledge_chunks(self, base_id: str) -> int:
        """统计知识库中的文本块总数"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM knowledge_chunks WHERE base_id = ?", (base_id,)
            )
            return cursor.fetchone()[0]

    def get_knowledge_chunks_by_item(self, item_id: str) -> list[dict]:
        """获取指定文档条目的所有文本块"""
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            placeholders = ','.join('?' for _ in chunk_ids)
            cursor.execute(
                f"DELETE FROM knowledge_chunks WHERE id IN ({placeholders})",
                chunk_ids,
            )
            conn.commit()

    def get_knowledge_chunk_by_id(self, chunk_id: str) -> Optional[dict]:
        """根据 ID 获取单个文本块"""
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_entities WHERE base_id = ? ORDER BY created_at DESC LIMIT ?",
                (base_id, limit),
            )
            return [dict(row) for row in cursor.fetchall()]

    def list_knowledge_relations(self, base_id: str, limit: int = 1000) -> list[dict]:
        """列出知识库的所有关系"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM knowledge_relations WHERE base_id = ? ORDER BY created_at DESC LIMIT ?",
                (base_id, limit),
            )
            return [dict(row) for row in cursor.fetchall()]

    def delete_knowledge_graph(self, base_id: str) -> None:
        """删除知识库的所有图谱数据"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM knowledge_relations WHERE base_id = ?", (base_id,))
            cursor.execute("DELETE FROM knowledge_entities WHERE base_id = ?", (base_id,))
            conn.commit()

    # ==================== Skill CRUD ====================

    def get_skills(self) -> list[dict]:
        """获取所有 Skill"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM skills
                ORDER BY sort_order ASC, created_at DESC
            """)
            return [self._row_to_skill(dict(row)) for row in cursor.fetchall()]

    def get_skill(self, skill_id: str) -> Optional[dict]:
        """获取单个 Skill"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM skills WHERE id = ?", (skill_id,))
            row = cursor.fetchone()
            return self._row_to_skill(dict(row)) if row else None

    def add_skill(self, data: dict) -> bool:
        """添加 Skill"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO skills (
                        id, name, description, emoji, avatar, color,
                        system_prompt, prompt_variables_json, hide_context,
                        default_model_id, default_provider_id,
                        temperature, max_tokens, top_p, frequency_penalty, presence_penalty,
                        tool_ids_json, knowledge_base_ids_json, mcp_server_ids_json,
                        mcp_mode, web_search_enabled,
                        max_context_messages, context_strategy,
                        include_date_time, include_summary, context_instructions,
                        output_format, output_language, stream_enabled, show_thinking,
                        is_system, enabled, category, tags_json, sort_order,
                        usage_count, last_used_at,
                        created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?,
                        ?, ?, ?,
                        ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?,
                        ?, ?,
                        ?, ?,
                        ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?,
                        ?, ?
                    )
                """, (
                    data['id'],
                    data['name'],
                    data.get('description', ''),
                    data.get('emoji', '🤖'),
                    data.get('avatar'),
                    data.get('color'),
                    data.get('systemPrompt', ''),
                    json.dumps(data.get('promptVariables', []), ensure_ascii=False),
                    1 if data.get('hideContext') else 0,
                    data.get('defaultModelId'),
                    data.get('defaultProviderId'),
                    data.get('temperature'),
                    data.get('maxTokens'),
                    data.get('topP'),
                    data.get('frequencyPenalty'),
                    data.get('presencePenalty'),
                    json.dumps(data.get('toolIds', []), ensure_ascii=False),
                    json.dumps(data.get('knowledgeBaseIds', []), ensure_ascii=False),
                    json.dumps(data.get('mcpServerIds', []), ensure_ascii=False),
                    data.get('mcpMode', 'off'),
                    1 if data.get('webSearchEnabled') else 0,
                    data.get('maxContextMessages'),
                    data.get('contextStrategy', 'none'),
                    1 if data.get('includeDateTime') else 0,
                    1 if data.get('includeSummary') else 0,
                    data.get('contextInstructions'),
                    data.get('outputFormat'),
                    data.get('outputLanguage'),
                    1 if data.get('streamEnabled', True) else 0,
                    1 if data.get('showThinking') else 0,
                    1 if data.get('isSystem') else 0,
                    1 if data.get('enabled', True) else 0,
                    data.get('category', 'custom'),
                    json.dumps(data.get('tags', []), ensure_ascii=False),
                    data.get('sortOrder', 0),
                    data.get('usageCount', 0),
                    data.get('lastUsedAt'),
                    data.get('createdAt', datetime.now().isoformat()),
                    data.get('updatedAt'),
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding skill: {e}")
            return False

    def update_skill(self, skill_id: str, update_data: dict) -> bool:
        """更新 Skill"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                sets = []
                params = []

                # camelCase → snake_case 映射
                field_mapping = {
                    'systemPrompt': 'system_prompt',
                    'promptVariables': 'prompt_variables_json',
                    'hideContext': 'hide_context',
                    'defaultModelId': 'default_model_id',
                    'defaultProviderId': 'default_provider_id',
                    'maxTokens': 'max_tokens',
                    'topP': 'top_p',
                    'frequencyPenalty': 'frequency_penalty',
                    'presencePenalty': 'presence_penalty',
                    'toolIds': 'tool_ids_json',
                    'knowledgeBaseIds': 'knowledge_base_ids_json',
                    'mcpServerIds': 'mcp_server_ids_json',
                    'mcpMode': 'mcp_mode',
                    'webSearchEnabled': 'web_search_enabled',
                    'maxContextMessages': 'max_context_messages',
                    'contextStrategy': 'context_strategy',
                    'includeDateTime': 'include_date_time',
                    'includeSummary': 'include_summary',
                    'contextInstructions': 'context_instructions',
                    'outputFormat': 'output_format',
                    'outputLanguage': 'output_language',
                    'streamEnabled': 'stream_enabled',
                    'showThinking': 'show_thinking',
                    'isSystem': 'is_system',
                    'sortOrder': 'sort_order',
                    'usageCount': 'usage_count',
                    'lastUsedAt': 'last_used_at',
                    'tags': 'tags_json',
                }

                # 需要 JSON 序列化的字段
                json_fields = {'promptVariables', 'toolIds', 'knowledgeBaseIds', 'mcpServerIds', 'tags'}
                # 需要 bool→int 的字段
                bool_fields = {
                    'hideContext', 'webSearchEnabled', 'includeDateTime', 'includeSummary',
                    'streamEnabled', 'showThinking', 'isSystem', 'enabled',
                }

                for key, value in update_data.items():
                    if key in ('id', 'createdAt', 'updatedAt'):
                        continue

                    db_key = field_mapping.get(key, key)

                    if key in json_fields:
                        value = json.dumps(value, ensure_ascii=False)
                    elif key in bool_fields:
                        value = 1 if value else 0

                    sets.append(f"{db_key} = ?")
                    params.append(value)

                if not sets:
                    return True

                sets.append("updated_at = ?")
                params.append(datetime.now().isoformat())
                params.append(skill_id)

                cursor.execute(f"UPDATE skills SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating skill: {e}")
            return False

    def delete_skill(self, skill_id: str) -> bool:
        """删除 Skill"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM skills WHERE id = ?", (skill_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting skill: {e}")
            return False

    def record_skill_usage(self, skill_id: str) -> bool:
        """记录 Skill 使用"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE skills
                    SET usage_count = usage_count + 1,
                        last_used_at = ?
                    WHERE id = ?
                """, (datetime.now().isoformat(), skill_id))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error recording skill usage: {e}")
            return False

    def _row_to_skill(self, row: dict) -> dict:
        """将数据库行转换为 Skill 字典 (snake_case → camelCase)"""
        skill = {
            'id': row['id'],
            'name': row['name'],
            'description': row.get('description', ''),
            'emoji': row.get('emoji', '🤖'),
            'avatar': row.get('avatar'),
            'color': row.get('color'),
            'systemPrompt': row.get('system_prompt', ''),
            'promptVariables': [],
            'hideContext': bool(row.get('hide_context')),
            'defaultModelId': row.get('default_model_id'),
            'defaultProviderId': row.get('default_provider_id'),
            'temperature': row.get('temperature'),
            'maxTokens': row.get('max_tokens'),
            'topP': row.get('top_p'),
            'frequencyPenalty': row.get('frequency_penalty'),
            'presencePenalty': row.get('presence_penalty'),
            'toolIds': [],
            'knowledgeBaseIds': [],
            'mcpServerIds': [],
            'mcpMode': row.get('mcp_mode', 'off'),
            'webSearchEnabled': bool(row.get('web_search_enabled')),
            'maxContextMessages': row.get('max_context_messages'),
            'contextStrategy': row.get('context_strategy', 'none'),
            'includeDateTime': bool(row.get('include_date_time')),
            'includeSummary': bool(row.get('include_summary')),
            'contextInstructions': row.get('context_instructions'),
            'outputFormat': row.get('output_format'),
            'outputLanguage': row.get('output_language'),
            'streamEnabled': bool(row.get('stream_enabled', 1)),
            'showThinking': bool(row.get('show_thinking')),
            'isSystem': bool(row.get('is_system')),
            'enabled': bool(row.get('enabled', 1)),
            'category': row.get('category', 'custom'),
            'tags': [],
            'sortOrder': row.get('sort_order', 0),
            'usageCount': row.get('usage_count', 0),
            'lastUsedAt': row.get('last_used_at'),
            'createdAt': row.get('created_at'),
            'updatedAt': row.get('updated_at'),
        }

        # 解析 JSON 字段
        for json_col, camel_key in [
            ('prompt_variables_json', 'promptVariables'),
            ('tool_ids_json', 'toolIds'),
            ('knowledge_base_ids_json', 'knowledgeBaseIds'),
            ('mcp_server_ids_json', 'mcpServerIds'),
            ('tags_json', 'tags'),
        ]:
            if row.get(json_col):
                try:
                    skill[camel_key] = json.loads(row[json_col])
                except json.JSONDecodeError:
                    pass

        return skill

    # ==================== Subscription CRUD ====================

    def add_subscription(self, data: dict) -> bool:
        """添加订阅"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO subscriptions (
                        id, name, description, keywords, sources,
                        arxiv_categories, crawl_frequency, max_results_per_source,
                        enabled, total_papers_found, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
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
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding subscription: {e}")
            return False

    def get_subscription(self, sub_id: str) -> Optional[dict]:
        """获取单个订阅"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM subscriptions WHERE id = ?", (sub_id,))
            row = cursor.fetchone()
            return self._row_to_subscription(dict(row)) if row else None

    def get_subscriptions(self, enabled_only: bool = False) -> list[dict]:
        """获取订阅列表"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if enabled_only:
                cursor.execute("SELECT * FROM subscriptions WHERE enabled = 1 ORDER BY created_at DESC")
            else:
                cursor.execute("SELECT * FROM subscriptions ORDER BY created_at DESC")
            return [self._row_to_subscription(dict(row)) for row in cursor.fetchall()]

    def update_subscription(self, sub_id: str, updates: dict) -> bool:
        """更新订阅"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                set_clauses = []
                params = []

                field_map = {
                    'name': 'name',
                    'description': 'description',
                    'crawl_frequency': 'crawl_frequency',
                    'max_results_per_source': 'max_results_per_source',
                    'last_crawl_at': 'last_crawl_at',
                    'total_papers_found': 'total_papers_found',
                }

                for key, col in field_map.items():
                    if key in updates:
                        set_clauses.append(f"{col} = ?")
                        params.append(updates[key])

                # JSON fields
                for key, col in [('keywords', 'keywords'), ('sources', 'sources'), ('arxiv_categories', 'arxiv_categories')]:
                    if key in updates:
                        set_clauses.append(f"{col} = ?")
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting subscription: {e}")
            return False

    def add_subscription_paper(self, sub_id: str, paper_id: str) -> bool:
        """关联论文到订阅"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO subscription_papers (subscription_id, paper_id, crawled_at) VALUES (?, ?, ?)",
                    (sub_id, paper_id, datetime.now().isoformat()),
                )
                conn.commit()
                return True
        except Exception:
            return False

    def get_subscription_paper_count(self, sub_id: str) -> int:
        """获取订阅关联的论文数量"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT COUNT(*) FROM subscription_papers WHERE subscription_id = ?",
                    (sub_id,),
                ).fetchone()
                return row[0] if row else 0
        except Exception:
            return 0

    def find_paper_by_normalized_title(self, title: str, threshold: float = 0.85) -> Optional[dict]:
        """通过归一化标题查找论文（快速精确匹配 + Jaccard 模糊匹配）"""
        normalized = _normalize_title(title)
        if not normalized or len(normalized) < 10:
            return None

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row

                # 精确匹配（使用索引，极快）
                row = conn.execute(
                    "SELECT * FROM papers WHERE title_normalized = ? LIMIT 1",
                    (normalized,),
                ).fetchone()
                if row:
                    return self._row_to_dict(row)

                # 前缀 + Jaccard 模糊匹配（仅匹配前30字符，限50候选）
                prefix = normalized[:30]
                candidates = conn.execute(
                    "SELECT * FROM papers WHERE title_normalized LIKE ? LIMIT 50",
                    (f"{prefix}%",),
                ).fetchall()

                norm_words = set(normalized.split())
                for cand in candidates:
                    cand_norm = cand['title_normalized'] or ''
                    cand_words = set(cand_norm.split())
                    if not cand_words:
                        continue
                    intersection = norm_words & cand_words
                    union = norm_words | cand_words
                    jaccard = len(intersection) / len(union)
                    if jaccard >= threshold:
                        return self._row_to_dict(cand)

        except Exception:
            pass
        return None

    def _row_to_subscription(self, row: dict) -> dict:
        """将数据库行转换为订阅字典（snake_case，与前端接口一致）"""
        sub = {
            'id': row['id'],
            'name': row['name'],
            'description': row.get('description', ''),
            'crawl_frequency': row.get('crawl_frequency', 'daily'),
            'max_results_per_source': row.get('max_results_per_source', 20),
            'enabled': bool(row.get('enabled', 1)),
            'last_crawl_at': row.get('last_crawl_at'),
            'total_papers_found': row.get('total_papers_found', 0),
            'created_at': row.get('created_at', ''),
            'updated_at': row.get('updated_at'),
        }
        # Parse JSON fields
        for json_col in [
            'keywords',
            'sources',
            'arxiv_categories',
        ]:
            val = row.get(json_col, '[]')
            try:
                sub[json_col] = json.loads(val) if isinstance(val, str) else (val or [])
            except (json.JSONDecodeError, TypeError):
                sub[json_col] = []
        return sub

    # ==================== Scheduler Tasks CRUD ====================

    def add_scheduler_task(self, data: dict) -> bool:
        """添加调度器任务"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR IGNORE INTO scheduler_tasks (
                        id, name, description, task_type, enabled,
                        cron, interval_hours, params_json, subscription_id,
                        run_count, error_count, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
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
                    data.get('created_at', datetime.now().isoformat()),
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding scheduler task: {e}")
            return False

    def get_scheduler_task(self, task_id: str) -> Optional[dict]:
        """获取单个调度器任务"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM scheduler_tasks WHERE id = ?", (task_id,))
            row = cursor.fetchone()
            return self._row_to_scheduler_task(dict(row)) if row else None

    def get_scheduler_tasks(self) -> list[dict]:
        """获取所有调度器任务"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM scheduler_tasks ORDER BY created_at")
            return [self._row_to_scheduler_task(dict(row)) for row in cursor.fetchall()]

    def update_scheduler_task(self, task_id: str, updates: dict) -> bool:
        """更新调度器任务"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                set_clauses = []
                params = []

                simple_fields = [
                    'name', 'description', 'task_type', 'cron', 'interval_hours',
                    'subscription_id', 'last_run_at', 'next_run_at',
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
            with sqlite3.connect(self.db_path) as conn:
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

    def add_scheduler_log(self, data: dict) -> bool:
        """添加调度器执行日志"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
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

    def get_scheduler_log_count(self, task_id: str = None) -> int:
        """获取调度器日志总数"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            if task_id:
                cursor.execute("SELECT COUNT(*) FROM scheduler_logs WHERE task_id = ?", (task_id,))
            else:
                cursor.execute("SELECT COUNT(*) FROM scheduler_logs")
            return cursor.fetchone()[0]

    def cleanup_old_scheduler_logs(self, days: int = 30) -> int:
        """清理旧的调度器日志"""
        try:
            with sqlite3.connect(self.db_path) as conn:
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

    # ==================== 分析管线配置 ====================

    def get_analysis_pipeline_config(self) -> list[dict]:
        """获取所有分析管线阶段配置"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM analysis_pipeline_config ORDER BY stage_order")
            return [dict(row) for row in cursor.fetchall()]

    def get_analysis_stage_config(self, stage_key: str) -> Optional[dict]:
        """获取单个阶段配置"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM analysis_pipeline_config WHERE stage_key = ?", (stage_key,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def upsert_analysis_stage_config(self, stage_key: str, data: dict) -> bool:
        """创建或更新阶段配置"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO analysis_pipeline_config
                        (stage_key, stage_name, description, stage_order, provider_id, model_id,
                         enabled, max_tokens, temperature, system_prompt, user_prompt_template, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(stage_key) DO UPDATE SET
                        stage_name = COALESCE(excluded.stage_name, stage_name),
                        description = COALESCE(excluded.description, description),
                        stage_order = COALESCE(excluded.stage_order, stage_order),
                        provider_id = excluded.provider_id,
                        model_id = excluded.model_id,
                        enabled = COALESCE(excluded.enabled, enabled),
                        max_tokens = COALESCE(excluded.max_tokens, max_tokens),
                        temperature = COALESCE(excluded.temperature, temperature),
                        system_prompt = COALESCE(excluded.system_prompt, system_prompt),
                        user_prompt_template = COALESCE(excluded.user_prompt_template, user_prompt_template),
                        updated_at = excluded.updated_at
                """, (
                    stage_key,
                    data.get('stage_name', stage_key),
                    data.get('description', ''),
                    data.get('stage_order', 0),
                    data.get('provider_id'),
                    data.get('model_id'),
                    1 if data.get('enabled', True) else 0,
                    data.get('max_tokens', 2000),
                    data.get('temperature', 0.3),
                    data.get('system_prompt'),
                    data.get('user_prompt_template'),
                    datetime.now().isoformat(),
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error upserting analysis stage config {stage_key}: {e}")
            return False

    def update_analysis_stage_model(self, stage_key: str, provider_id: Optional[str], model_id: Optional[str]) -> bool:
        """仅更新阶段的 provider/model 配置"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE analysis_pipeline_config
                    SET provider_id = ?, model_id = ?, updated_at = ?
                    WHERE stage_key = ?
                """, (provider_id, model_id, datetime.now().isoformat(), stage_key))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error updating analysis stage model: {e}")
            return False

    # ==================== 分析阶段日志 ====================

    def add_analysis_stage_log(self, log_data: dict) -> bool:
        """添加分析阶段执行日志"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO analysis_stage_logs
                        (id, paper_id, stage_key, stage_name, provider_id, model_id,
                         status, prompt_preview, response_preview, tokens_used,
                         duration_ms, error, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    log_data['id'],
                    log_data['paper_id'],
                    log_data['stage_key'],
                    log_data['stage_name'],
                    log_data.get('provider_id'),
                    log_data.get('model_id'),
                    log_data.get('status', 'pending'),
                    log_data.get('prompt_preview'),
                    log_data.get('response_preview'),
                    log_data.get('tokens_used', 0),
                    log_data.get('duration_ms', 0),
                    log_data.get('error'),
                    log_data.get('created_at', datetime.now().isoformat()),
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding analysis stage log: {e}")
            return False

    def get_analysis_stage_logs(self, paper_id: str) -> list[dict]:
        """获取论文的分析阶段日志"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM analysis_stage_logs WHERE paper_id = ? ORDER BY created_at",
                (paper_id,),
            )
            return [dict(row) for row in cursor.fetchall()]

    # ==================== Agent Profiles ====================

    def _seed_default_agent_profiles(self):
        """种子默认 Agent Profile 数据"""
        import uuid
        defaults = [
            {
                "id": "profile_quick",
                "name": "快速扫描",
                "description": "快速分类 + 基础阅读，不启用 Critic / Reflexion，适合大批量初筛",
                "icon": "bolt",
                "complexity_level": "quick",
                "is_default": 1,
                "is_system": 1,
                "model_config_json": "{}",
                "skill_ids_json": "[]",
                "mcp_server_ids_json": "[]",
                "knowledge_base_ids_json": "[]",
                "pipeline_params_json": json.dumps({
                    "enable_triage": True,
                    "enable_critic": False,
                    "enable_reflexion": False,
                    "enable_recommendation": False,
                    "enable_quality_gates": False,
                }),
            },
            {
                "id": "profile_standard",
                "name": "标准分析",
                "description": "完整分析流程，平衡速度与深度，适合日常论文评估",
                "icon": "science",
                "complexity_level": "standard",
                "is_default": 1,
                "is_system": 1,
                "model_config_json": "{}",
                "skill_ids_json": "[]",
                "mcp_server_ids_json": "[]",
                "knowledge_base_ids_json": "[]",
                "pipeline_params_json": json.dumps({
                    "enable_triage": True,
                    "enable_critic": True,
                    "enable_reflexion": False,
                    "enable_recommendation": True,
                    "enable_quality_gates": True,
                }),
            },
            {
                "id": "profile_deep",
                "name": "深度研究",
                "description": "启用 Reflexion + Critic，深度分析方法论与实验设计",
                "icon": "psychology",
                "complexity_level": "deep",
                "is_default": 1,
                "is_system": 1,
                "model_config_json": "{}",
                "skill_ids_json": "[]",
                "mcp_server_ids_json": "[]",
                "knowledge_base_ids_json": "[]",
                "pipeline_params_json": json.dumps({
                    "enable_triage": True,
                    "enable_critic": True,
                    "enable_reflexion": True,
                    "reflexion_max_rounds": 2,
                    "enable_recommendation": True,
                    "enable_quality_gates": True,
                }),
            },
            {
                "id": "profile_research",
                "name": "科研级别",
                "description": "全流程 + 所有工具 + 多轮 Reflexion，适合重要论文深度审阅",
                "icon": "school",
                "complexity_level": "research",
                "is_default": 1,
                "is_system": 1,
                "model_config_json": "{}",
                "skill_ids_json": "[]",
                "mcp_server_ids_json": "[]",
                "knowledge_base_ids_json": "[]",
                "pipeline_params_json": json.dumps({
                    "enable_triage": True,
                    "enable_critic": True,
                    "enable_reflexion": True,
                    "reflexion_max_rounds": 3,
                    "enable_recommendation": True,
                    "enable_quality_gates": True,
                }),
            },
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
                             model_config_json, skill_ids_json, mcp_server_ids_json,
                             knowledge_base_ids_json, pipeline_params_json, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            p["id"], p["name"], p["description"], p["icon"],
                            p["complexity_level"], p["is_default"], p["is_system"],
                            p["model_config_json"], p["skill_ids_json"],
                            p["mcp_server_ids_json"], p["knowledge_base_ids_json"],
                            p["pipeline_params_json"], now,
                        ))
                conn.commit()
        except Exception as e:
            logger.error(f"Error seeding agent profiles: {e}")

    def _profile_row_to_dict(self, row: sqlite3.Row) -> dict:
        """将 agent_profiles 行转换为字典，解析 JSON 字段"""
        d = dict(row)
        d["model_config"] = json.loads(d.pop("model_config_json", "{}"))
        d["skill_ids"] = json.loads(d.pop("skill_ids_json", "[]"))
        d["mcp_server_ids"] = json.loads(d.pop("mcp_server_ids_json", "[]"))
        d["knowledge_base_ids"] = json.loads(d.pop("knowledge_base_ids_json", "[]"))
        d["pipeline_params"] = json.loads(d.pop("pipeline_params_json", "{}"))
        d["is_default"] = bool(d.get("is_default"))
        d["is_system"] = bool(d.get("is_system"))
        return d

    def get_agent_profiles(self) -> list[dict]:
        """获取所有 Agent Profile"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM agent_profiles ORDER BY is_system DESC, created_at ASC")
            return [self._profile_row_to_dict(row) for row in cursor.fetchall()]

    def get_agent_profile(self, profile_id: str) -> Optional[dict]:
        """获取单个 Agent Profile"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM agent_profiles WHERE id = ?", (profile_id,))
            row = cursor.fetchone()
            if row:
                return self._profile_row_to_dict(row)
            return None

    def add_agent_profile(self, data: dict) -> Optional[dict]:
        """创建新 Agent Profile"""
        import uuid
        try:
            profile_id = data.get("id") or f"profile_{uuid.uuid4().hex[:12]}"
            now = datetime.now().isoformat()
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO agent_profiles
                    (id, name, description, icon, complexity_level, is_default, is_system,
                     model_config_json, skill_ids_json, mcp_server_ids_json,
                     knowledge_base_ids_json, pipeline_params_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    profile_id,
                    data.get("name", "New Profile"),
                    data.get("description", ""),
                    data.get("icon", "science"),
                    data.get("complexity_level", "standard"),
                    0,  # is_default
                    0,  # is_system
                    json.dumps(data.get("model_config", {}), ensure_ascii=False),
                    json.dumps(data.get("skill_ids", []), ensure_ascii=False),
                    json.dumps(data.get("mcp_server_ids", []), ensure_ascii=False),
                    json.dumps(data.get("knowledge_base_ids", []), ensure_ascii=False),
                    json.dumps(data.get("pipeline_params", {}), ensure_ascii=False),
                    now, now,
                ))
                conn.commit()
            return self.get_agent_profile(profile_id)
        except Exception as e:
            logger.error(f"Error adding agent profile: {e}")
            return None

    def update_agent_profile(self, profile_id: str, updates: dict) -> Optional[dict]:
        """更新 Agent Profile（系统 Profile 也允许更新配置，但不允许删除）"""
        try:
            existing = self.get_agent_profile(profile_id)
            if not existing:
                return None

            now = datetime.now().isoformat()
            set_clauses = ["updated_at = ?"]
            params = [now]

            field_map = {
                "name": "name",
                "description": "description",
                "icon": "icon",
                "complexity_level": "complexity_level",
            }
            json_field_map = {
                "model_config": "model_config_json",
                "skill_ids": "skill_ids_json",
                "mcp_server_ids": "mcp_server_ids_json",
                "knowledge_base_ids": "knowledge_base_ids_json",
                "pipeline_params": "pipeline_params_json",
            }

            for key, col in field_map.items():
                if key in updates:
                    set_clauses.append(f"{col} = ?")
                    params.append(updates[key])

            for key, col in json_field_map.items():
                if key in updates:
                    set_clauses.append(f"{col} = ?")
                    params.append(json.dumps(updates[key], ensure_ascii=False))

            params.append(profile_id)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    f"UPDATE agent_profiles SET {', '.join(set_clauses)} WHERE id = ?",
                    params,
                )
                conn.commit()

            return self.get_agent_profile(profile_id)
        except Exception as e:
            logger.error(f"Error updating agent profile: {e}")
            return None

    def delete_agent_profile(self, profile_id: str) -> bool:
        """删除 Agent Profile（系统 Profile 不可删除）"""
        try:
            existing = self.get_agent_profile(profile_id)
            if not existing:
                return False
            if existing.get("is_system"):
                return False

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM agent_profiles WHERE id = ? AND is_system = 0", (profile_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Error deleting agent profile: {e}")
            return False

    def duplicate_agent_profile(self, profile_id: str, new_name: str) -> Optional[dict]:
        """复制 Agent Profile"""
        existing = self.get_agent_profile(profile_id)
        if not existing:
            return None

        new_data = {
            "name": new_name,
            "description": existing.get("description", ""),
            "icon": existing.get("icon", "science"),
            "complexity_level": existing.get("complexity_level", "standard"),
            "model_config": existing.get("model_config", {}),
            "skill_ids": existing.get("skill_ids", []),
            "mcp_server_ids": existing.get("mcp_server_ids", []),
            "knowledge_base_ids": existing.get("knowledge_base_ids", []),
            "pipeline_params": existing.get("pipeline_params", {}),
        }
        return self.add_agent_profile(new_data)


# 全局数据库实例
_database: Optional[DatabaseService] = None


def get_database() -> DatabaseService:
    """获取全局数据库服务"""
    global _database
    if _database is None:
        _database = DatabaseService()
    return _database
