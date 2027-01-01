"""Bounded collection for manual requests, subscriptions and the paper workspace."""

import asyncio
import logging
import time
from datetime import date
from itertools import zip_longest
from typing import Annotated

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from src.agents.crawlers.base_adapter import capture_source_issues
from src.models.subscription import CrawlResult

logger = logging.getLogger(__name__)
Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Category = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, pattern=r"^[A-Za-z][a-zA-Z0-9-]{0,20}(\.[A-Za-z]{2,5})?$"
    ),
]


class CollectionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[Phrase] = Field(default_factory=lambda: ["arxiv"], min_length=1, max_length=10)
    max_results: int = Field(
        20, ge=1, le=100, validation_alias=AliasChoices("max_results", "maxResults")
    )
    keywords: list[Phrase] = Field(default_factory=list, max_length=10)
    exclude: list[Phrase] = Field(default_factory=list, max_length=10)
    arxiv_categories: list[Category] = Field(default_factory=list, max_length=30)
    published_from: date | None = None
    published_to: date | None = None
    pdf_only: bool = False

    @field_validator("sources", "keywords", "exclude", "arxiv_categories")
    @classmethod
    def unique(cls, values):
        seen = {}
        for value in values:
            seen.setdefault(value.casefold(), value)
        return list(seen.values())

    @model_validator(mode="after")
    def date_order(self):
        if self.published_from and self.published_to and self.published_from > self.published_to:
            raise ValueError("起始日期不能晚于结束日期")
        return self

    def accepts(self, paper, source: str) -> bool:
        if not getattr(paper, "id", "") or not (getattr(paper, "title", "") or "").strip():
            return False
        if self.pdf_only and not getattr(paper, "pdf_url", ""):
            return False
        if source == "arxiv" and self.arxiv_categories:
            if not set(self.arxiv_categories).intersection(getattr(paper, "categories", ())):
                return False
        if self.published_from or self.published_to:
            try:
                day = date.fromisoformat(str(getattr(paper, "published_date", ""))[:10])
            except ValueError:
                return False
            if (self.published_from and day < self.published_from) or (
                self.published_to and day > self.published_to
            ):
                return False
        if not self.keywords and not self.exclude:
            return True
        haystack = " ".join(
            f"{paper.title} {getattr(paper, 'abstract', '') or ''}".casefold().split()
        )
        if self.keywords and not any(word.casefold() in haystack for word in self.keywords):
            return False
        return not any(word.casefold() in haystack for word in self.exclude)


async def _fetch(adapter, name: str, plan: CollectionPlan):
    # Use remote filtering where supported. Other sources return a bounded pool;
    # interleave their keyword result lists so one phrase cannot take the whole quota.
    limit = plan.max_results
    if name == "arxiv" and hasattr(adapter, "discover"):
        return await adapter.discover(
            keywords=plan.keywords,
            categories=plan.arxiv_categories,
            start=plan.published_from,
            end=plan.published_to,
            limit=limit,
        )
    if not plan.keywords or name == "huggingface":
        return await adapter.fetch_latest(
            max_results=limit if not plan.keywords else min(100, 3 * limit)
        )
    batches = []
    for phrase in plan.keywords:
        batches.append(await adapter.search(phrase, max_results=limit))
    return [p for group in zip_longest(*batches) for p in group if p is not None]


async def collect_source(service, name: str, plan: CollectionPlan, subscription_id=None) -> dict:
    """Collect metadata only. Downloads happen when someone opens or analyses a paper."""
    result = dict(
        source=name, fetched=0, filtered=0, duplicated=0, stored=0, paper_ids=[], error=None
    )
    adapter = service._adapters.get(name)
    if (
        not adapter
        or not getattr(adapter, "is_available", True)
        or (hasattr(service, "source_enabled")
            and not await service.db.readers.run(service.source_enabled, name))
    ):
        result["error"] = "来源未启用或不可用"
        return result
    try:
        with capture_source_issues() as issues:
            papers = await asyncio.wait_for(_fetch(adapter, name, plan), timeout=90)
        result["fetched"] = len(papers)
        candidates = []
        seen = set()
        for paper in papers:
            if not plan.accepts(paper, name):
                result["filtered"] += 1
            elif paper.id in seen:
                result["duplicated"] += 1
            elif len(candidates) < plan.max_results:
                candidates.append(paper)
                seen.add(paper.id)
            else:
                result["filtered"] += 1
        if candidates:
            stored, duplicates, ids = await asyncio.to_thread(
                service._store_papers, candidates, subscription_id
            )
            result.update(
                stored=stored, duplicated=result["duplicated"] + duplicates, paper_ids=ids
            )
        if issues:
            result["error"] = "，".join(issues[:3])
    except TimeoutError:
        result["error"] = "来源响应超时"
    except Exception as exc:
        logger.exception("Collection failed for %s", name)
        result["error"] = f"采集失败（{type(exc).__name__}）"
    return result


async def collect(service, plan: CollectionPlan, subscription_id=None) -> CrawlResult:
    started = time.monotonic()
    summary = CrawlResult(subscription_id=subscription_id)
    for name in plan.sources:
        result = await collect_source(service, name, plan, subscription_id)
        summary.papers_fetched += result["fetched"]
        summary.papers_filtered += result["filtered"]
        summary.papers_duplicated += result["duplicated"]
        summary.papers_stored += result["stored"]
        summary.paper_ids.extend(result["paper_ids"])
        if result["error"]:
            summary.errors.append(f"{name} · {result['error']}")
        else:
            summary.sources_used.append(name)
    summary.duration_seconds = round(time.monotonic() - started, 2)
    return summary
