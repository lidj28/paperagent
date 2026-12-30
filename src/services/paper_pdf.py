"""Shared, on-demand PDF materialization for analysis and the PDF reader."""

import asyncio
import hashlib
import ipaddress
import os
import socket
import tempfile
from pathlib import Path
from weakref import WeakValueDictionary

import httpx

from src.services.analysis.grounding import GroundingError, resolve_pdf_path

_MAX_PDF = 100 * 1024 * 1024
_locks = WeakValueDictionary()
# Some desktop resolvers synthesize addresses for publisher domains. Never
# accept a literal synthetic address or extend that exception to arbitrary URLs.
_SYNTHETIC = ipaddress.ip_network("198.18.0.0/15")
_PUBLISHERS = {
    "arxiv.org",
    "www.arxiv.org",
    "export.arxiv.org",
    "openreview.net",
    "aclanthology.org",
    "huggingface.co",
    "proceedings.mlr.press",
    "proceedings.neurips.cc",
    "papers.nips.cc",
    "openaccess.thecvf.com",
    "ieeexplore.ieee.org",
    "dl.acm.org",
    "link.springer.com",
    "www.nature.com",
    "www.sciencedirect.com",
    "www.biorxiv.org",
    "www.medrxiv.org",
}


def paper_lock(db, paper_id, action):
    key = (asyncio.get_running_loop(), db.db_path, paper_id, action)
    return _locks.setdefault(key, asyncio.Lock())


def _verify(path: Path):
    import fitz

    try:
        with path.open("rb") as stream:
            if b"%PDF-" not in stream.read(1024):
                raise ValueError("missing header")
        with fitz.open(path, filetype="pdf") as doc:
            if not doc.is_pdf or not doc.page_count:
                raise ValueError("no pages")
    except Exception as exc:
        raise GroundingError("返回的文件不是可阅读的 PDF，请检查原文链接") from exc


async def _check_url(request):
    url = request.url
    host = url.host.lower().strip(".")
    if (
        url.scheme not in {"http", "https"}
        or not host
        or url.userinfo
        or host == "localhost"
        or host.endswith(".localhost")
    ):
        raise GroundingError("论文 PDF 链接不可用")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        try:
            resolved = await asyncio.wait_for(
                asyncio.get_running_loop().getaddrinfo(
                    host,
                    url.port or (443 if url.scheme == "https" else 80),
                    type=socket.SOCK_STREAM,
                ),
                timeout=8,
            )
        except (TimeoutError, OSError, UnicodeError) as exc:
            raise GroundingError("无法解析 PDF 来源，请检查网络") from exc
        if not resolved:
            raise GroundingError("无法解析 PDF 来源")
        for entry in resolved:
            target = ipaddress.ip_address(entry[4][0])
            if host in _PUBLISHERS and target in _SYNTHETIC:
                continue
            if not target.is_global or target.is_multicast:
                raise GroundingError("论文 PDF 链接指向非公开地址")
        return
    if not address.is_global or address.is_multicast:
        raise GroundingError("论文 PDF 链接不可用")


async def _download(url: str, path: Path):
    # Stream to a sibling file so a failed download cannot poison the cache.
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        async with httpx.AsyncClient(
            timeout=60,
            follow_redirects=True,
            max_redirects=5,
            event_hooks={"request": [_check_url]},
        ) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".pdf", delete=False) as f:
                    temp = Path(f.name)
                    size = 0
                    async for chunk in response.aiter_bytes(128 * 1024):
                        size += len(chunk)
                        if size > _MAX_PDF:
                            raise GroundingError("PDF 超过 100 MB，请先手动导入")
                        f.write(chunk)
        await asyncio.to_thread(_verify, temp)
        os.replace(temp, path)
    except httpx.HTTPStatusError as exc:
        raise GroundingError(
            f"PDF 来源返回 HTTP {exc.response.status_code}，请检查原文链接"
        ) from exc
    except (httpx.HTTPError, httpx.InvalidURL, OSError) as exc:
        raise GroundingError("PDF 获取失败，请检查网络或原文链接后重试") from exc
    finally:
        if temp:
            temp.unlink(missing_ok=True)


async def ensure_pdf(db, paper_id: str) -> Path:
    async with paper_lock(db, paper_id, "pdf"):
        try:
            path = resolve_pdf_path(paper_id, db=db)
            await asyncio.to_thread(_verify, path)
            return path
        except GroundingError as exc:
            local_error = exc
        paper = db.get_paper(paper_id)
        if not paper:
            raise GroundingError("论文不存在")
        existing = db.get_pdf_chat_session_by_paper(paper_id)
        if existing and existing.get("pdf_path") and Path(existing["pdf_path"]).is_file():
            path = Path(existing["pdf_path"])
            await asyncio.to_thread(_verify, path)
        else:
            url = paper.get("pdf_url")
            if not url:
                raise GroundingError(
                    "未找到本地 PDF 或全文链接，请从论文原文获取 PDF"
                ) from local_error
            digest = hashlib.sha256(paper_id.encode()).hexdigest()
            path = db.db_path.parent / "pdfs" / "discovery" / f"{digest}.pdf"
            await _download(url, path)
        if not db.update_paper_pdf(paper_id, str(path), paper.get("full_text") or ""):
            raise GroundingError("PDF 已取得，但未能保存关联")
        return path
