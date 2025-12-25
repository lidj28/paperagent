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

            # 索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_source ON papers(source)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_is_analyzed ON papers(is_analyzed)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_created_at ON papers(created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_recommendation ON papers(recommendation)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_pdf_downloaded ON papers(pdf_downloaded)")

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
                    json.dumps(analysis, ensure_ascii=False),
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


# 全局数据库实例
_database: Optional[DatabaseService] = None


def get_database() -> DatabaseService:
    """获取全局数据库服务"""
    global _database
    if _database is None:
        _database = DatabaseService()
    return _database
