"""学术数据库工具 - Agent 可调用的学术 API 包装器

将 Semantic Scholar / OpenAlex / Papers With Code / CrossRef API
包装为 Agent 在分析论文时可调用的工具函数。

核心能力：
1. 引用验证 (verify_citation)
2. 新颖性评估 (assess_novelty)
3. 影响力量化 (get_impact_metrics)
4. SOTA 对比 (get_benchmarks)
5. 论文搜索 (search_papers_s2, search_papers_openalex)
6. 引用图谱 (get_citations_s2)
7. 推荐 (get_recommendations_s2)

速率限制：
- Semantic Scholar: 5000 req/5min (带 API key 更高)
- OpenAlex: 10/s (polite pool, 需 mailto 参数)
- Papers With Code: ~1/s
- CrossRef: 50/s (polite pool)
"""

import asyncio
import logging
import time
from typing import Optional

import aiohttp

from src.config import get_settings

logger = logging.getLogger(__name__)

# =============================================================================
# 速率限制器
# =============================================================================

class RateLimiter:
    """简单的令牌桶速率限制器"""

    def __init__(self, requests_per_window: int, window_seconds: float):
        self.max_requests = requests_per_window
        self.window = window_seconds
        self._timestamps: list[float] = []

    async def acquire(self):
        """等待直到可以发请求"""
        now = time.time()
        # 清理过期记录
        self._timestamps = [t for t in self._timestamps if now - t < self.window]

        if len(self._timestamps) >= self.max_requests:
            # 需要等待
            oldest = self._timestamps[0]
            wait_time = self.window - (now - oldest) + 0.1
            if wait_time > 0:
                logger.debug(f"Rate limited, waiting {wait_time:.1f}s")
                await asyncio.sleep(wait_time)

        self._timestamps.append(time.time())


# 全局速率限制器
_rate_limiters = {
    "semantic_scholar": RateLimiter(100, 60),  # 100/min (保守)
    "openalex": RateLimiter(10, 1),            # 10/s
    "papers_with_code": RateLimiter(1, 1),     # 1/s
    "crossref": RateLimiter(50, 1),            # 50/s
}


async def _get(url: str, params: dict = None, headers: dict = None,
               source: str = "semantic_scholar", timeout: int = 30) -> Optional[dict]:
    """通用 GET 请求"""
    limiter = _rate_limiters.get(source)
    if limiter:
        await limiter.acquire()

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                params=params,
                headers=headers or {},
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                elif resp.status == 429:
                    retry_after = int(resp.headers.get("Retry-After", 60))
                    logger.warning(f"{source} rate limited, Retry-After={retry_after}s")
                    await asyncio.sleep(min(retry_after, 120))
                    return None
                else:
                    logger.warning(f"{source} API returned {resp.status} for {url}")
                    return None
    except Exception as e:
        logger.error(f"{source} API error: {e}")
        return None


async def _post(url: str, json_data: dict = None, headers: dict = None,
                source: str = "semantic_scholar", timeout: int = 30) -> Optional[dict]:
    """通用 POST 请求"""
    limiter = _rate_limiters.get(source)
    if limiter:
        await limiter.acquire()

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url,
                json=json_data,
                headers=headers or {},
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    logger.warning(f"{source} POST returned {resp.status}")
                    return None
    except Exception as e:
        logger.error(f"{source} POST error: {e}")
        return None


def _s2_headers() -> dict:
    """Semantic Scholar API headers"""
    settings = get_settings()
    headers = {}
    api_key = getattr(settings.crawler, 'semantic_scholar_api_key', None)
    if api_key:
        headers["x-api-key"] = api_key
    return headers


S2_BASE = "https://api.semanticscholar.org/graph/v1"
S2_REC_BASE = "https://api.semanticscholar.org/recommendations/v1"
OPENALEX_BASE = "https://api.openalex.org"
PWC_BASE = "https://paperswithcode.com/api/v1"
CROSSREF_BASE = "https://api.crossref.org"


def _normalize_s2_paper_id(paper_id: str) -> str:
    """Normalize a paper ID for the Semantic Scholar API.

    Strips arxiv version suffixes (v1, v2, ...) since S2 doesn't accept them,
    and ensures the correct ARXIV: prefix format.
    """
    import re
    # Handle "arxiv:XXXX.XXXXXvN" format → "ARXIV:XXXX.XXXXX"
    if paper_id.lower().startswith("arxiv:"):
        arxiv_id = paper_id.split(":", 1)[1]
        arxiv_id = re.sub(r'v\d+$', '', arxiv_id)
        return f"ARXIV:{arxiv_id}"
    return paper_id


# =============================================================================
# Semantic Scholar 工具
# =============================================================================

async def search_papers_s2(
    query: str,
    year_range: Optional[str] = None,
    fields_of_study: Optional[list[str]] = None,
    limit: int = 10,
) -> list[dict]:
    """搜索 Semantic Scholar 论文库（214M+ 论文）

    Args:
        query: 搜索关键词
        year_range: 年份范围 (如 "2023-2024")
        fields_of_study: 学科领域过滤
        limit: 返回数量上限

    Returns:
        论文列表 [{paperId, title, abstract, year, citationCount, url, tldr}]
    """
    params = {
        "query": query,
        "limit": min(limit, 100),
        "fields": "paperId,title,abstract,year,citationCount,url,tldr,fieldsOfStudy,authors",
    }
    if year_range:
        params["year"] = year_range
    if fields_of_study:
        params["fieldsOfStudy"] = ",".join(fields_of_study)

    data = await _get(f"{S2_BASE}/paper/search", params=params, headers=_s2_headers())
    if not data:
        return []

    results = []
    for paper in data.get("data", []):
        results.append({
            "paperId": paper.get("paperId"),
            "title": paper.get("title"),
            "abstract": paper.get("abstract", ""),
            "year": paper.get("year"),
            "citationCount": paper.get("citationCount", 0),
            "url": paper.get("url", ""),
            "tldr": paper.get("tldr", {}).get("text", "") if paper.get("tldr") else "",
            "authors": [a.get("name", "") for a in paper.get("authors", [])[:5]],
        })

    return results


async def get_paper_details_s2(paper_id: str) -> Optional[dict]:
    """获取论文详情

    Args:
        paper_id: S2 paper ID, DOI, arXiv ID 等

    Returns:
        论文详情 {paperId, title, abstract, tldr, citationCount, influentialCitationCount, ...}
    """
    fields = "paperId,title,abstract,year,citationCount,influentialCitationCount,url,tldr,fieldsOfStudy,authors,references,citations,embedding"
    normalized_id = _normalize_s2_paper_id(paper_id)
    data = await _get(
        f"{S2_BASE}/paper/{normalized_id}",
        params={"fields": fields},
        headers=_s2_headers(),
    )
    if not data:
        return None

    return {
        "paperId": data.get("paperId"),
        "title": data.get("title"),
        "abstract": data.get("abstract", ""),
        "year": data.get("year"),
        "citationCount": data.get("citationCount", 0),
        "influentialCitationCount": data.get("influentialCitationCount", 0),
        "url": data.get("url", ""),
        "tldr": data.get("tldr", {}).get("text", "") if data.get("tldr") else "",
        "authors": [a.get("name", "") for a in data.get("authors", [])[:10]],
        "fieldsOfStudy": data.get("fieldsOfStudy", []),
        "embedding": data.get("embedding", {}).get("vector") if data.get("embedding") else None,
        "referenceCount": len(data.get("references", [])),
    }


async def get_citations_s2(
    paper_id: str,
    direction: str = "citations",
    limit: int = 50,
) -> list[dict]:
    """获取引用/被引论文列表

    Args:
        paper_id: S2 paper ID
        direction: "citations" (被引) 或 "references" (引用)
        limit: 返回数量

    Returns:
        论文列表，含 isInfluential 标记
    """
    fields = "paperId,title,year,citationCount,isInfluential,authors"
    endpoint = "citations" if direction == "citations" else "references"
    normalized_id = _normalize_s2_paper_id(paper_id)
    data = await _get(
        f"{S2_BASE}/paper/{normalized_id}/{endpoint}",
        params={"fields": fields, "limit": min(limit, 1000)},
        headers=_s2_headers(),
    )
    if not data:
        return []

    results = []
    for item in data.get("data", []):
        # citations API: {citingPaper: {...}, isInfluential: bool}
        # references API: {citedPaper: {...}, isInfluential: bool}
        paper = item.get("citingPaper" if direction == "citations" else "citedPaper", {})
        if not paper:
            continue
        results.append({
            "paperId": paper.get("paperId"),
            "title": paper.get("title"),
            "year": paper.get("year"),
            "citationCount": paper.get("citationCount", 0),
            "isInfluential": item.get("isInfluential", False),
            "authors": [a.get("name", "") for a in paper.get("authors", [])[:3]],
        })

    return results


async def get_recommendations_s2(
    positive_ids: list[str],
    negative_ids: Optional[list[str]] = None,
    limit: int = 20,
) -> list[dict]:
    """基于正/负论文列表获取推荐（S2 Recommendations API）

    Args:
        positive_ids: 用户感兴趣的论文 ID
        negative_ids: 用户不感兴趣的论文 ID
        limit: 推荐数量

    Returns:
        推荐论文列表
    """
    if not positive_ids:
        return []

    body = {
        "positivePaperIds": [_normalize_s2_paper_id(pid) for pid in positive_ids[:50]],
        "negativePaperIds": [_normalize_s2_paper_id(pid) for pid in (negative_ids or [])[:50]],
    }
    params = {
        "fields": "paperId,title,abstract,year,citationCount,url,tldr,authors",
        "limit": min(limit, 100),
    }

    data = await _post(
        f"{S2_REC_BASE}/papers/",
        json_data=body,
        headers=_s2_headers(),
    )
    if not data:
        return []

    results = []
    for paper in data.get("recommendedPapers", []):
        results.append({
            "paperId": paper.get("paperId"),
            "title": paper.get("title"),
            "abstract": paper.get("abstract", ""),
            "year": paper.get("year"),
            "citationCount": paper.get("citationCount", 0),
            "url": paper.get("url", ""),
            "tldr": paper.get("tldr", {}).get("text", "") if paper.get("tldr") else "",
            "authors": [a.get("name", "") for a in paper.get("authors", [])[:5]],
        })

    return results


# =============================================================================
# OpenAlex 工具
# =============================================================================

async def search_papers_openalex(
    query: str,
    concept: Optional[str] = None,
    institution: Optional[str] = None,
    limit: int = 10,
) -> list[dict]:
    """搜索 OpenAlex（240M+ works）

    Args:
        query: 搜索关键词
        concept: 概念过滤 (如 "machine learning")
        institution: 机构过滤

    Returns:
        论文列表
    """
    params = {
        "search": query,
        "per_page": min(limit, 50),
        "mailto": "paperagent@example.com",  # polite pool
    }

    filters = []
    if concept:
        filters.append(f"concepts.display_name.search:{concept}")
    if institution:
        filters.append(f"authorships.institutions.display_name.search:{institution}")
    if filters:
        params["filter"] = ",".join(filters)

    data = await _get(f"{OPENALEX_BASE}/works", params=params, source="openalex")
    if not data:
        return []

    results = []
    for work in data.get("results", []):
        results.append({
            "id": work.get("id", ""),
            "title": work.get("title", ""),
            "year": work.get("publication_year"),
            "citationCount": work.get("cited_by_count", 0),
            "doi": work.get("doi", ""),
            "concepts": [c.get("display_name", "") for c in work.get("concepts", [])[:5]],
            "fwci": work.get("fwci"),  # Field-Weighted Citation Impact
        })

    return results


async def get_fwci_score(paper_id: str) -> Optional[float]:
    """获取 Field-Weighted Citation Impact

    FWCI > 1 表示影响力高于该领域平均水平

    Args:
        paper_id: OpenAlex work ID 或 DOI

    Returns:
        FWCI 分数
    """
    # 尝试用 DOI 查询
    lookup_id = paper_id
    if not paper_id.startswith("https://openalex.org/"):
        if paper_id.startswith("10."):
            lookup_id = f"https://doi.org/{paper_id}"

    data = await _get(
        f"{OPENALEX_BASE}/works/{lookup_id}",
        params={"mailto": "paperagent@example.com"},
        source="openalex",
    )
    if not data:
        return None

    return data.get("fwci")


# =============================================================================
# Papers With Code 工具
# =============================================================================

async def search_papers_pwc(query: str, limit: int = 10) -> list[dict]:
    """搜索 Papers With Code

    Args:
        query: 搜索关键词

    Returns:
        论文列表，含代码仓库链接
    """
    data = await _get(
        f"{PWC_BASE}/papers/",
        params={"q": query, "page": 1, "items_per_page": min(limit, 50)},
        source="papers_with_code",
    )
    if not data:
        return []

    results = []
    for paper in data.get("results", []):
        results.append({
            "id": paper.get("id"),
            "title": paper.get("title"),
            "abstract": paper.get("abstract", ""),
            "url_abs": paper.get("url_abs", ""),
            "url_pdf": paper.get("url_pdf", ""),
            "proceeding": paper.get("proceeding", ""),
            "repositories": [
                {"url": r.get("url"), "stars": r.get("stars", 0)}
                for r in paper.get("repositories", [])[:3]
            ],
        })

    return results


async def get_benchmarks(
    task: Optional[str] = None,
    dataset: Optional[str] = None,
    limit: int = 10,
) -> list[dict]:
    """获取 benchmark 排行榜（SOTA 对比）

    Args:
        task: 任务名 (如 "Image Classification")
        dataset: 数据集名 (如 "ImageNet")

    Returns:
        SOTA 排行榜条目
    """
    if task:
        data = await _get(
            f"{PWC_BASE}/tasks/",
            params={"q": task, "page": 1, "items_per_page": 5},
            source="papers_with_code",
        )
        if data and data.get("results"):
            task_id = data["results"][0].get("id")
            if task_id:
                benchmarks = await _get(
                    f"{PWC_BASE}/tasks/{task_id}/",
                    source="papers_with_code",
                )
                if benchmarks:
                    return benchmarks.get("datasets", [])[:limit]

    if dataset:
        data = await _get(
            f"{PWC_BASE}/datasets/",
            params={"q": dataset, "page": 1, "items_per_page": 5},
            source="papers_with_code",
        )
        if data and data.get("results"):
            return data["results"][:limit]

    return []


# =============================================================================
# CrossRef 工具
# =============================================================================

async def verify_doi(doi: str) -> Optional[dict]:
    """DOI 验证 + 获取权威元数据

    Args:
        doi: DOI 字符串 (如 "10.1234/example")

    Returns:
        元数据
    """
    data = await _get(
        f"{CROSSREF_BASE}/works/{doi}",
        headers={"User-Agent": "PaperAgent/1.0 (mailto:paperagent@example.com)"},
        source="crossref",
    )
    if not data:
        return None

    message = data.get("message", {})
    return {
        "doi": message.get("DOI"),
        "title": message.get("title", [""])[0] if message.get("title") else "",
        "publisher": message.get("publisher", ""),
        "type": message.get("type", ""),
        "citationCount": message.get("is-referenced-by-count", 0),
        "published": message.get("published-print", {}).get("date-parts", [[]])[0],
        "license": [l.get("URL") for l in message.get("license", [])],
        "funder": [
            {"name": f.get("name"), "award": f.get("award", [])}
            for f in message.get("funder", [])
        ],
    }


# =============================================================================
# 复合工具（组合多个 API）
# =============================================================================

async def verify_citation(claim: str, cited_paper_id: str) -> dict:
    """验证引用是否支持声明

    获取被引论文的摘要和 TLDR，判断是否支持声明内容。

    Args:
        claim: 声明内容 (如 "Transformers outperform RNNs on MT tasks")
        cited_paper_id: 被引论文 ID

    Returns:
        {paper_title, abstract, tldr, support_assessment}
    """
    paper = await get_paper_details_s2(cited_paper_id)
    if not paper:
        return {
            "verified": False,
            "error": f"Could not find paper: {cited_paper_id}",
            "claim": claim,
        }

    return {
        "verified": True,
        "claim": claim,
        "cited_paper": {
            "title": paper.get("title"),
            "abstract": (paper.get("abstract") or "")[:500],
            "tldr": paper.get("tldr", ""),
            "year": paper.get("year"),
            "citationCount": paper.get("citationCount", 0),
        },
        "note": "Compare the claim against the cited paper's abstract and TLDR to determine if the citation supports the claim.",
    }


async def assess_novelty(
    paper_abstract: str,
    method_keywords: list[str],
    limit: int = 5,
) -> dict:
    """新颖性评估：搜索相似工作，比对方法差异

    Args:
        paper_abstract: 论文摘要
        method_keywords: 方法关键词

    Returns:
        {similar_papers, novelty_indicators}
    """
    # 用方法关键词搜索
    query = " ".join(method_keywords[:5])
    similar = await search_papers_s2(query, limit=limit)

    # 如果有关键词，也搜 OpenAlex
    openalex_results = await search_papers_openalex(query, limit=3)

    return {
        "query": query,
        "similar_papers_s2": similar,
        "similar_papers_openalex": openalex_results,
        "total_similar_found": len(similar) + len(openalex_results),
        "note": "Compare the target paper's methods against these similar works to assess novelty. Fewer similar papers suggests higher novelty.",
    }


async def get_impact_metrics(paper_id: str) -> dict:
    """综合影响力指标

    聚合 S2 + OpenAlex 的影响力数据。

    Args:
        paper_id: 论文 ID (S2 ID, DOI, arXiv ID)

    Returns:
        {citationCount, influentialCitations, fwci, ...}
    """
    # S2 数据
    s2_data = await get_paper_details_s2(paper_id)

    result = {
        "paperId": paper_id,
        "citationCount": 0,
        "influentialCitationCount": 0,
        "fwci": None,
    }

    if s2_data:
        result["citationCount"] = s2_data.get("citationCount", 0)
        result["influentialCitationCount"] = s2_data.get("influentialCitationCount", 0)
        result["title"] = s2_data.get("title")
        result["year"] = s2_data.get("year")

    # 尝试获取 FWCI (需要 DOI)
    # 如果 paper_id 是 DOI 格式
    if paper_id.startswith("10."):
        fwci = await get_fwci_score(paper_id)
        if fwci is not None:
            result["fwci"] = fwci

    return result


# =============================================================================
# 工具定义（用于注册到 ToolGovernance）
# =============================================================================

ACADEMIC_DB_TOOL_DEFINITIONS = {
    "search_papers_s2": {
        "name": "search_papers_s2",
        "description": "Search Semantic Scholar (214M+ papers). Returns papers with title, abstract, citation count, TLDR.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "query": {"type": "string", "description": "Search query", "required": True},
            "year_range": {"type": "string", "description": "Year range (e.g. '2023-2024')", "required": False},
            "limit": {"type": "integer", "description": "Max results (default 10)", "required": False},
        },
        "handler": search_papers_s2,
    },
    "get_paper_details_s2": {
        "name": "get_paper_details_s2",
        "description": "Get detailed paper info from S2: TLDR, citation counts, influential citations, embedding.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "paper_id": {"type": "string", "description": "S2 paper ID, DOI, or arXiv ID", "required": True},
        },
        "handler": get_paper_details_s2,
    },
    "get_citations_s2": {
        "name": "get_citations_s2",
        "description": "Get citation/reference list for a paper, with isInfluential markers.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "paper_id": {"type": "string", "description": "S2 paper ID", "required": True},
            "direction": {"type": "string", "description": "'citations' or 'references'", "required": False},
            "limit": {"type": "integer", "description": "Max results", "required": False},
        },
        "handler": get_citations_s2,
    },
    "get_recommendations_s2": {
        "name": "get_recommendations_s2",
        "description": "Get paper recommendations based on positive/negative paper lists (S2 Recommendations API).",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "positive_ids": {"type": "array", "description": "Paper IDs the user likes", "required": True},
            "negative_ids": {"type": "array", "description": "Paper IDs the user dislikes", "required": False},
            "limit": {"type": "integer", "description": "Number of recommendations", "required": False},
        },
        "handler": get_recommendations_s2,
    },
    "verify_citation": {
        "name": "verify_citation",
        "description": "Verify if a citation supports a claim by fetching the cited paper's abstract and TLDR.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "claim": {"type": "string", "description": "The claim to verify", "required": True},
            "cited_paper_id": {"type": "string", "description": "ID of the cited paper", "required": True},
        },
        "handler": verify_citation,
    },
    "assess_novelty": {
        "name": "assess_novelty",
        "description": "Assess novelty by searching for similar work in academic databases.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "paper_abstract": {"type": "string", "description": "Paper abstract", "required": True},
            "method_keywords": {"type": "array", "description": "Method keywords", "required": True},
        },
        "handler": assess_novelty,
    },
    "get_impact_metrics": {
        "name": "get_impact_metrics",
        "description": "Get comprehensive impact metrics: citations, influential citations, FWCI.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "paper_id": {"type": "string", "description": "Paper ID (S2 ID, DOI, arXiv ID)", "required": True},
        },
        "handler": get_impact_metrics,
    },
    "get_benchmarks": {
        "name": "get_benchmarks",
        "description": "Get SOTA benchmarks from Papers With Code for a task or dataset.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "task": {"type": "string", "description": "Task name", "required": False},
            "dataset": {"type": "string", "description": "Dataset name", "required": False},
        },
        "handler": get_benchmarks,
    },
    "get_fwci_score": {
        "name": "get_fwci_score",
        "description": "Get Field-Weighted Citation Impact from OpenAlex. FWCI > 1 means above average for the field.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "paper_id": {"type": "string", "description": "DOI or OpenAlex work ID", "required": True},
        },
        "handler": get_fwci_score,
    },
    "search_papers_openalex": {
        "name": "search_papers_openalex",
        "description": "Search OpenAlex (240M+ works) with concept/institution filters.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "query": {"type": "string", "description": "Search query", "required": True},
            "concept": {"type": "string", "description": "Concept filter", "required": False},
            "institution": {"type": "string", "description": "Institution filter", "required": False},
        },
        "handler": search_papers_openalex,
    },
    "search_papers_pwc": {
        "name": "search_papers_pwc",
        "description": "Search Papers With Code. Returns papers with code repository links and star counts.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "query": {"type": "string", "description": "Search query", "required": True},
        },
        "handler": search_papers_pwc,
    },
    "verify_doi": {
        "name": "verify_doi",
        "description": "Verify a DOI and get authoritative metadata from CrossRef.",
        "category": "search",
        "security_level": "network",
        "parameters": {
            "doi": {"type": "string", "description": "DOI string", "required": True},
        },
        "handler": verify_doi,
    },
}
