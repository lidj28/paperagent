"""Grounding — 分析 agent 的页码锚点地基

分析报告里的每一条结论都要能追回原文的具体页码，这要求「按页可读」的正文。
现有基础设施里没有这个东西：
- `papers.full_text` 是不带页码的扁平串
- `document_elements` 有 page_index，但只有用户在 pdf-reader 里手动触发过
  结构化解析的文档才有数据

所以这里建 `paper_pages`：分析开始时用 PyMuPDF 逐页抽一次（纯本地、无模型、
秒级），按 pdf_sha256 复用。若该论文恰好已有 document_elements，优先用它 ——
元素带 bbox，锚点能精确到段落而不只是页。

扫描件（无文本层）会得到 0 字符，此时**如实报错**，不退回摘要硬编。
"""

import hashlib
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from src.services.database import get_database

logger = logging.getLogger(__name__)

# src/services/analysis/grounding.py → 项目根
_PROJECT_ROOT = Path(__file__).resolve().parents[3]

# 单页正文注入上限：超长页（密排双栏）截断，避免一次 read_pages 撑爆上下文
MAX_PAGE_CHARS = 6000
# 判定「有文本层」的最低总字符数
MIN_TEXT_LAYER_CHARS = 200


class GroundingError(RuntimeError):
    """锚点地基不可用（无 PDF / 无文本层）—— 工具据此如实回报，不静默降级"""


@dataclass
class PageRef:
    """一处原文锚点"""
    page_index: int          # 0-based
    snippet: str
    element_id: Optional[str] = None

    @property
    def label(self) -> str:
        """给模型看的页码标签，1-based（人读的页码）"""
        return f"[p.{self.page_index + 1}]"


@dataclass
class Section:
    title: str
    start_page: int          # 0-based
    end_page: int            # 0-based，闭区间
    level: int = 1


@dataclass
class Outline:
    page_count: int
    char_count: int
    sections: list[Section] = field(default_factory=list)
    figures: list[str] = field(default_factory=list)
    source: str = "pymupdf"   # pymupdf / elements / toc


# ---------------------------------------------------------------- PDF 定位

def _iter_candidates(raw: str):
    """PDF 路径可能是绝对路径，也可能是相对项目根的 'data\\pdfs\\...'"""
    if not raw:
        return
    p = Path(raw)
    yield p
    if not p.is_absolute():
        yield _PROJECT_ROOT / p


def resolve_pdf_path(paper_id: str, *, db=None) -> Path:
    """定位论文 PDF：先看 papers.pdf_local_path，再退到活跃 document"""
    db = db or get_database()

    paper = db.get_paper(paper_id)
    if not paper:
        raise GroundingError(f"论文不存在：{paper_id}")

    raws = [paper.get("pdf_local_path") or ""]
    doc = db.get_active_document_for_paper(paper_id)
    if doc:
        raws.append(doc.get("pdf_path") or "")

    for raw in raws:
        for c in _iter_candidates(raw):
            if c.is_file():
                return c

    raise GroundingError(
        f"论文 {paper_id} 没有可用的本地 PDF（pdf_local_path 为空或文件不存在）。"
        "请先下载 PDF 再做深度分析。"
    )


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- 逐页抽取

def _extract_pages_from_elements(paper_id: str) -> Optional[list[str]]:
    """已有结构化解析结果时直接复用（按页聚合 document_elements.text）"""
    db = get_database()
    doc = db.get_active_document_for_paper(paper_id)
    if not doc or (doc.get("element_count") or 0) <= 0:
        return None

    elements = db.get_document_elements(doc["document_id"])
    rows = [
        (e["page_index"], e.get("text") or "")
        for e in elements
        if (e.get("text") or "").strip()
    ]
    if not rows:
        return None

    total_pages = max(doc.get("page_count") or 0, max(r[0] for r in rows) + 1)
    pages = ["" for _ in range(total_pages)]
    for page_index, text in rows:
        if 0 <= page_index < total_pages:
            pages[page_index] = (pages[page_index] + "\n" + text).strip()
    return pages

def _extract_pages_with_fitz(pdf_path: Path) -> list[str]:
    import fitz  # PyMuPDF

    pages: list[str] = []
    with fitz.open(str(pdf_path)) as doc:
        for page in doc:
            pages.append(page.get_text("text") or "")
    return pages


def ensure_pages(paper_id: str, force: bool = False) -> dict:
    """确保 paper_pages 已构建，返回 {page_count, char_count, source}

    幂等：同一 pdf_sha256 已有记录直接复用，不重复抽取。
    """
    db = get_database()
    pdf_path = resolve_pdf_path(paper_id)
    sha = _sha256_of(pdf_path)

    meta = db.get_paper_pages_meta(paper_id)
    if not force and meta["page_count"] > 0 and meta["pdf_sha256"] == sha:
        return {**meta, "source": "cache"}

    pages = _extract_pages_from_elements(paper_id)
    source = "elements"
    if not pages or sum(len(p) for p in pages) < MIN_TEXT_LAYER_CHARS:
        pages = _extract_pages_with_fitz(pdf_path)
        source = "pymupdf"

    total = sum(len(p) for p in pages)
    if total < MIN_TEXT_LAYER_CHARS:
        raise GroundingError(
            f"论文 {paper_id} 的 PDF 没有可用文本层（{len(pages)} 页共 {total} 字符），"
            "多半是扫描件。请先在 pdf-reader 里对它做结构化解析（含 OCR），再回来深度分析。"
        )

    db.save_paper_pages(paper_id, pages, pdf_sha256=sha)
    logger.info(f"[grounding] {paper_id}: 构建 {len(pages)} 页正文（{total} 字符, source={source}）")
    return {"page_count": len(pages), "char_count": total, "pdf_sha256": sha, "source": source}


# ---------------------------------------------------------------- 读取 / 检索

def read_pages(paper_id: str, start: int, end: int) -> str:
    """读取 [start, end] 页正文（1-based 人读页码），每页前缀 [p.N] 标记"""
    ensure_pages(paper_id)
    rows = get_database().get_paper_pages(paper_id, start=start - 1, end=end - 1)
    if not rows:
        raise GroundingError(f"第 {start}-{end} 页不存在（论文共 {page_count(paper_id)} 页）")

    chunks = []
    for r in rows:
        text = r["text"].strip()
        if len(text) > MAX_PAGE_CHARS:
            text = text[:MAX_PAGE_CHARS] + f"\n…（本页剩余 {r['char_count'] - MAX_PAGE_CHARS} 字符已截断）"
        chunks.append(f"[p.{r['page_index'] + 1}]\n{text}")
    return "\n\n".join(chunks)


def page_count(paper_id: str) -> int:
    return get_database().get_paper_pages_meta(paper_id)["page_count"]


def search_paper(paper_id: str, query: str, max_hits: int = 8, context: int = 220) -> list[PageRef]:
    """全文检索，返回命中页 + 上下文片段

    大小写不敏感的子串匹配；query 含空格时按词做 AND（全部词都出现的页才算命中），
    命中位置取第一个词。AND 一无所获时，若 query 看起来是 "a OR b" / "a|b" 形式，
    自动按 OR 重试 —— 模型习惯这么写，与其回一句"不支持"让它反复试错，
    不如直接给结果（真实跑测里它连试了三次 OR 查询）。
    不做向量检索 —— 这里要的是"精确定位到页"，语义检索由已有的 knowledge_search 承担。
    """
    ensure_pages(paper_id)
    words = [w for w in re.split(r"\s+", query.strip()) if w]
    if not words:
        return []

    hits = _match_pages(paper_id, words, mode="and", max_hits=max_hits, context=context)
    if hits:
        return hits

    alts = [w for w in re.split(r"\s+OR\s+|\|", query.strip(), flags=re.I) if w.strip()]
    alts = [a.strip().strip('"\'') for a in alts]
    if len(alts) > 1:
        return _match_pages(paper_id, alts, mode="or", max_hits=max_hits, context=context)
    return []


def _match_pages(paper_id: str, terms: list[str], mode: str, max_hits: int, context: int) -> list[PageRef]:
    hits: list[PageRef] = []
    lowered = [t.lower() for t in terms]
    for row in get_database().get_paper_pages(paper_id):
        text = row["text"]
        low = text.lower()
        if mode == "and":
            if not all(t in low for t in lowered):
                continue
            anchor = lowered[0]
        else:
            anchor = next((t for t in lowered if t in low), None)
            if anchor is None:
                continue
        pos = low.find(anchor)
        s = max(0, pos - context // 2)
        snippet = text[s: s + context].replace("\n", " ").strip()
        hits.append(PageRef(page_index=row["page_index"], snippet=f"…{snippet}…"))
        if len(hits) >= max_hits:
            break
    return hits


# ---------------------------------------------------------------- 大纲

# 章节标题启发式：形如 "3", "3.1", "IV." 开头 + 短标题行
_HEADING_RE = re.compile(
    r"^\s*((?:\d+(?:\.\d+)*)|(?:[IVXL]+))[.、)]?\s+([A-Z一-龥][^\n]{2,60})\s*$"
)
_FIGURE_RE = re.compile(r"^\s*((?:Figure|Fig\.?|Table|图|表)\s*\d+[.:：]?\s*[^\n]{0,80})", re.I)


def build_outline(paper_id: str) -> Outline:
    """章节目录 + 页数 + 图表清单：让模型先决定读哪几页，而不是全篇灌进去"""
    meta = ensure_pages(paper_id)
    pdf_path = resolve_pdf_path(paper_id)

    sections: list[Section] = []
    outline_source = "pymupdf"

    # 优先用 PDF 自带 TOC
    try:
        import fitz
        with fitz.open(str(pdf_path)) as doc:
            toc = doc.get_toc() or []
        if toc:
            outline_source = "toc"
            for i, (level, title, page_no) in enumerate(toc):
                start = max(0, page_no - 1)
                end = max(start, (toc[i + 1][2] - 2) if i + 1 < len(toc) else meta["page_count"] - 1)
                sections.append(Section(title=title.strip(), start_page=start, end_page=end, level=level))
    except Exception as e:
        logger.debug(f"[grounding] 读取 TOC 失败，回退启发式：{e}")

    rows = get_database().get_paper_pages(paper_id)

    # 无 TOC → 按编号标题行启发式切
    if not sections:
        marks: list[tuple[int, str, int]] = []  # (page_index, title, level)
        for row in rows:
            for line in row["text"].split("\n"):
                m = _HEADING_RE.match(line)
                if m:
                    num = m.group(1)
                    level = num.count(".") + 1 if num[0].isdigit() else 1
                    marks.append((row["page_index"], f"{num} {m.group(2).strip()}", level))
        for i, (page_index, title, level) in enumerate(marks):
            end = marks[i + 1][0] if i + 1 < len(marks) else meta["page_count"] - 1
            sections.append(Section(title=title, start_page=page_index, end_page=max(page_index, end), level=level))

    # 图表清单
    figures: list[str] = []
    for row in rows:
        for line in row["text"].split("\n"):
            m = _FIGURE_RE.match(line)
            if m:
                figures.append(f"[p.{row['page_index'] + 1}] {m.group(1).strip()}")

    return Outline(
        page_count=meta["page_count"],
        char_count=meta["char_count"],
        sections=sections,
        figures=figures[:40],
        source=outline_source if sections else "none",
    )


__all__ = [
    "GroundingError",
    "Outline",
    "PageRef",
    "Section",
    "build_outline",
    "ensure_pages",
    "page_count",
    "read_pages",
    "resolve_pdf_path",
    "search_paper",
]
