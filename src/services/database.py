"""Database Service - SQLite数据库服务"""
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional
import json

from src.config import get_settings


class DatabaseService:
    """SQLite数据库服务"""

    def __init__(self, db_path: Optional[Path] = None):
        self.settings = get_settings()
        self.db_path = db_path or (self.settings.data_dir / "paperagent.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._init_database()

    def _init_database(self):
        """初始化数据库表结构"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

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

            conn.commit()

    def add_paper(self, paper_data: dict) -> bool:
        """添加论文"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT OR REPLACE INTO papers (
                        id, title, authors, abstract, source, url, pdf_url,
                        published_date, score, recommendation, topics,
                        has_code, code_url, citation_count,
                        is_analyzed, analysis, analyzed_at,
                        full_text, pdf_local_path, pdf_downloaded,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    datetime.now().isoformat()
                ))

                conn.commit()
                return True
        except Exception as e:
            print(f"Error adding paper: {e}")
            return False

    def get_paper(self, paper_id: str) -> Optional[dict]:
        """获取论文"""
        with sqlite3.connect(self.db_path) as conn:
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

    def get_papers(self, limit: int = 50, offset: int = 0,
                   filter_type: str = "all",
                   only_unanalyzed: bool = False) -> list[dict]:
        """获取论文列表"""
        with sqlite3.connect(self.db_path) as conn:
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

            where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

            query = f"""
                SELECT * FROM papers
                {where_sql}
                ORDER BY created_at DESC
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

    def get_paper_count(self, filter_type: str = "all") -> int:
        """获取论文数量"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            if filter_type == "analyzed":
                cursor.execute("SELECT COUNT(*) FROM papers WHERE is_analyzed = 1")
            elif filter_type == "unanalyzed":
                cursor.execute("SELECT COUNT(*) FROM papers WHERE is_analyzed = 0")
            elif filter_type == "must_read":
                cursor.execute("SELECT COUNT(*) FROM papers WHERE recommendation = 'must_read'")
            elif filter_type == "recommended":
                cursor.execute("SELECT COUNT(*) FROM papers WHERE recommendation IN ('must_read', 'recommended')")
            elif filter_type == "has_code":
                cursor.execute("SELECT COUNT(*) FROM papers WHERE has_code = 1")
            else:
                cursor.execute("SELECT COUNT(*) FROM papers")

            return cursor.fetchone()[0]

    def get_stats(self) -> dict:
        """获取统计数据"""
        with sqlite3.connect(self.db_path) as conn:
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

            return {
                "total_papers": total,
                "today_papers": today_count,
                "analyzed_papers": analyzed,
                "unanalyzed_papers": total - analyzed,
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO pdf_chat_sessions (
                        id, title, filename, pdf_path, full_text,
                        page_count, text_length, indexed_chunks, index_path,
                        created_at, updated_at, last_message_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    None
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
        with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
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
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                # 先删除消息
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

    def add_pdf_chat_message(self, message_data: dict) -> bool:
        """添加PDF问答消息"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                thread_id = message_data.get('thread_id')
                blocks = message_data.get('blocks', [])
                cursor.execute("""
                    INSERT INTO pdf_chat_messages (
                        id, session_id, thread_id, role, content, ref_chunks, blocks_json, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    message_data['id'],
                    message_data['session_id'],
                    thread_id,
                    message_data['role'],
                    message_data['content'],
                    json.dumps(message_data.get('references', []), ensure_ascii=False),
                    json.dumps(blocks, ensure_ascii=False),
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
            with sqlite3.connect(self.db_path) as conn:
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
                        INSERT INTO paper_user_state (paper_id, is_read, user_rating, is_favorited, tags_json, notes, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        paper_id,
                        update_data.get('is_read', 0),
                        update_data.get('user_rating'),
                        update_data.get('is_favorited', 0),
                        json.dumps(update_data.get('tags', []), ensure_ascii=False),
                        update_data.get('notes'),
                        datetime.now().isoformat()
                    ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error updating paper user state: {e}")
            return False

    def get_paper_user_state(self, paper_id: str) -> Optional[dict]:
        """获取论文用户状态"""
        with sqlite3.connect(self.db_path) as conn:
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


# 全局数据库实例
_database: Optional[DatabaseService] = None


def get_database() -> DatabaseService:
    """获取全局数据库服务"""
    global _database
    if _database is None:
        _database = DatabaseService()
    return _database
