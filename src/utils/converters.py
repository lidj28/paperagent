"""共享转换器 — DB 行 → 领域模型"""

import json

from src.models.paper import Paper, PaperSource


def paper_from_db(row: dict) -> Paper:
    """将 DB paper dict 转为 Paper 模型

    从 routes/pipeline.py 提取，供 scheduler / routes 等复用，
    消除 service → web 的循环依赖。
    """
    authors = row.get("authors", "[]")
    if isinstance(authors, str):
        try:
            authors = json.loads(authors)
        except (json.JSONDecodeError, TypeError):
            authors = []

    source_str = row.get("source", "other")
    try:
        source = PaperSource(source_str)
    except ValueError:
        source = PaperSource.OTHER

    paper_id = row.get("id", "")
    source_id = paper_id.split(":", 1)[1] if ":" in paper_id else paper_id

    return Paper(
        id=paper_id,
        title=row.get("title", ""),
        authors=authors,
        abstract=row.get("abstract", ""),
        source=source,
        source_id=source_id,
        url=row.get("url", ""),
        pdf_url=row.get("pdf_url"),
        citation_count=row.get("citation_count", 0),
        code_url=row.get("code_url"),
        published_date=row.get("published_date"),
    )
