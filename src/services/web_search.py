"""联网搜索服务 — 多提供商抽象 + 配置化 + 自动降级

提供商：Tavily / Brave / Bing（需 API key）+ DuckDuckGo HTML 抓取（免费兜底）。
配置存 user_preference_profile 表（key='web_search_config'），保存即生效：
每次搜索都重新读配置，无需重启。

WebSearchTool（src/services/tools.py）与设置页测试按钮都经由本服务，
保证聊天 / 分析管道 / 设置页走同一条搜索链路。
"""
import asyncio
import json
import logging
import sqlite3
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Optional

import aiohttp

logger = logging.getLogger(__name__)

CONFIG_KEY = "web_search_config"

DEFAULT_CONFIG: dict = {
    # auto = 按 tavily > brave > bing 顺序取第一个配了 key 的，否则 DDG
    "provider": "auto",
    "api_keys": {"tavily": "", "brave": "", "bing": ""},
    "max_results": 5,
    "fetch_url_enabled": True,
    # 域名准入策略：open = 公网域名默认放行（仅拦黑名单/私网），
    # whitelist = 严格模式，只放行白名单（内置 + custom_whitelist）
    "domain_policy": "open",
    # fetch_url 域名白名单的用户追加部分（内置部分见 tools.OFFICIAL_DOMAIN_WHITELIST）
    "custom_whitelist": [],
    # 黑名单：两种策略下都拦截（open 模式下的唯一域名限制手段）
    "domain_blacklist": [],
}

def _clean_domains(raw: list) -> list[str]:
    """规范化用户输入的域名列表（去 scheme/path/端口、去重、小写）"""
    cleaned: list[str] = []
    for domain in raw:
        domain = str(domain).strip().lower()
        domain = domain.removeprefix("https://").removeprefix("http://").split("/")[0]
        domain = domain.split(":")[0]
        if domain and domain not in cleaned:
            cleaned.append(domain)
    return cleaned


_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
}


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchProviderError(Exception):
    """搜索提供商调用失败"""


class BaseSearchProvider(ABC):
    id: str = ""
    name: str = ""
    requires_key: bool = True

    @abstractmethod
    async def search(self, query: str, max_results: int, api_key: str = "") -> list[SearchResult]:
        raise NotImplementedError


class TavilySearchProvider(BaseSearchProvider):
    id = "tavily"
    name = "Tavily"
    requires_key = True

    async def search(self, query: str, max_results: int, api_key: str = "") -> list[SearchResult]:
        payload = {
            "api_key": api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://api.tavily.com/search", json=payload, timeout=aiohttp.ClientTimeout(total=20)
            ) as resp:
                if resp.status != 200:
                    text = (await resp.text())[:200]
                    raise SearchProviderError(f"Tavily HTTP {resp.status}: {text}")
                data = await resp.json()
        return [
            SearchResult(
                title=r.get("title", ""),
                url=r.get("url", ""),
                snippet=(r.get("content") or "")[:500],
            )
            for r in data.get("results", [])[:max_results]
        ]


class BraveSearchProvider(BaseSearchProvider):
    id = "brave"
    name = "Brave Search"
    requires_key = True

    async def search(self, query: str, max_results: int, api_key: str = "") -> list[SearchResult]:
        headers = {"X-Subscription-Token": api_key, "Accept": "application/json"}
        params = {"q": query, "count": max_results}
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.search.brave.com/res/v1/web/search",
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    text = (await resp.text())[:200]
                    raise SearchProviderError(f"Brave HTTP {resp.status}: {text}")
                data = await resp.json()
        results = (data.get("web") or {}).get("results") or []
        return [
            SearchResult(
                title=r.get("title", ""),
                url=r.get("url", ""),
                snippet=(r.get("description") or "")[:500],
            )
            for r in results[:max_results]
        ]


class BingSearchProvider(BaseSearchProvider):
    id = "bing"
    name = "Bing"
    requires_key = True

    async def search(self, query: str, max_results: int, api_key: str = "") -> list[SearchResult]:
        headers = {"Ocp-Apim-Subscription-Key": api_key}
        params = {"q": query, "count": max_results, "mkt": "zh-CN"}
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.bing.microsoft.com/v7.0/search",
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    text = (await resp.text())[:200]
                    raise SearchProviderError(f"Bing HTTP {resp.status}: {text}")
                data = await resp.json()
        results = (data.get("webPages") or {}).get("value") or []
        return [
            SearchResult(
                title=r.get("name", ""),
                url=r.get("url", ""),
                snippet=(r.get("snippet") or "")[:500],
            )
            for r in results[:max_results]
        ]


class DuckDuckGoSearchProvider(BaseSearchProvider):
    """免费兜底：DuckDuckGo HTML 抓取（无需 key）

    html.duckduckgo.com 风控较严（常见 202/403 挑战页），
    失败时自动改用 lite.duckduckgo.com（更宽松）。
    """

    id = "duckduckgo"
    name = "DuckDuckGo (免费)"
    requires_key = False

    async def search(self, query: str, max_results: int, api_key: str = "") -> list[SearchResult]:
        errors: list[str] = []
        try:
            results = await self._search_html(query, max_results)
            if results:
                return results
            errors.append("html 端点无结果")
        except Exception as e:
            errors.append(f"html 端点: {e}")

        try:
            results = await self._search_lite(query, max_results)
            if results:
                return results
            errors.append("lite 端点无结果")
        except Exception as e:
            errors.append(f"lite 端点: {e}")

        raise SearchProviderError("DuckDuckGo 搜索失败（可能被风控）: " + "; ".join(errors))

    async def _search_html(self, query: str, max_results: int) -> list[SearchResult]:
        url = "https://html.duckduckgo.com/html/"
        headers = {**_BROWSER_HEADERS, "Accept": "text/html,application/xhtml+xml"}
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url, data={"q": query}, headers=headers, timeout=aiohttp.ClientTimeout(total=15)
            ) as resp:
                if resp.status != 200:
                    raise SearchProviderError(f"HTTP {resp.status}")
                html = await resp.text()
        return self._parse_html(html, max_results)

    async def _search_lite(self, query: str, max_results: int) -> list[SearchResult]:
        url = "https://lite.duckduckgo.com/lite/"
        headers = {
            **_BROWSER_HEADERS,
            "Accept": "text/html,application/xhtml+xml",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url, data={"q": query}, headers=headers, timeout=aiohttp.ClientTimeout(total=15)
            ) as resp:
                if resp.status != 200:
                    raise SearchProviderError(f"HTTP {resp.status}")
                html = await resp.text()
        return self._parse_lite(html, max_results)

    @staticmethod
    def _parse_lite(html: str, max_results: int) -> list[SearchResult]:
        """lite 版结构：<a href="直链" class='result-link'>标题</a> + <td class='result-snippet'>"""
        import re
        from html import unescape

        tag_pat = re.compile(r"<[^>]+>")
        link_pat = re.compile(
            r"<a[^>]*href=\"([^\"]+)\"[^>]*class='result-link'[^>]*>(.*?)</a>", re.S
        )
        snippet_pat = re.compile(r"<td[^>]*class='result-snippet'[^>]*>(.*?)</td>", re.S)

        links = link_pat.findall(html)
        snippets = [unescape(tag_pat.sub("", s)).strip() for s in snippet_pat.findall(html)]

        results: list[SearchResult] = []
        for i, (href, title_html) in enumerate(links[:max_results]):
            results.append(SearchResult(
                title=unescape(tag_pat.sub("", title_html)).strip(),
                url=href,
                snippet=(snippets[i] if i < len(snippets) else "")[:500],
            ))
        return results

    @staticmethod
    def _parse_html(html: str, max_results: int) -> list[SearchResult]:
        import re
        from html import unescape
        from urllib.parse import parse_qs, unquote, urlparse

        def _clean_url(href: str) -> str:
            # DDG html 版返回 //duckduckgo.com/l/?uddg=<真实URL> 重定向链接
            if "uddg=" in href:
                try:
                    qs = parse_qs(urlparse(href).query)
                    real = qs.get("uddg", [""])[0]
                    if real:
                        return unquote(real)
                except Exception:
                    pass
            return href

        results: list[SearchResult] = []
        blocks = re.split(r'<div[^>]+class="[^"]*result[^"]*results_links', html)
        link_pat = re.compile(r'<a rel="nofollow" class="result__a" href="([^"]+)"[^>]*>(.*?)</a>', re.S)
        snippet_pat = re.compile(r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', re.S)
        tag_pat = re.compile(r'<[^>]+>')

        for block in blocks[1:]:
            m = link_pat.search(block)
            if not m:
                continue
            href, title_html = m.groups()
            sm = snippet_pat.search(block)
            snippet = tag_pat.sub('', sm.group(1)).strip() if sm else ""
            results.append(SearchResult(
                title=unescape(tag_pat.sub('', title_html)).strip(),
                url=_clean_url(href),
                snippet=unescape(snippet)[:500],
            ))
            if len(results) >= max_results:
                break

        # 兜底：块切分失败时退回全局正则（只有标题+链接）
        if not results:
            for href, title in link_pat.findall(html)[:max_results]:
                results.append(SearchResult(
                    title=unescape(tag_pat.sub('', title)).strip(),
                    url=_clean_url(href),
                    snippet="",
                ))
        return results


# 顺序即 auto 模式的优先级
PROVIDERS: dict[str, BaseSearchProvider] = {
    p.id: p for p in (
        TavilySearchProvider(),
        BraveSearchProvider(),
        BingSearchProvider(),
        DuckDuckGoSearchProvider(),
    )
}


class WebSearchService:
    """搜索配置读写 + 提供商调度 + 降级"""

    # ==================== 配置 ====================

    def _db_path(self):
        from src.services.database import get_database
        return get_database().db_path

    def get_config(self) -> dict:
        config = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
        try:
            with sqlite3.connect(self._db_path()) as conn:
                conn.execute("PRAGMA busy_timeout=5000")
                row = conn.execute(
                    "SELECT value_json FROM user_preference_profile WHERE key = ?",
                    (CONFIG_KEY,),
                ).fetchone()
            if row and row[0]:
                saved = json.loads(row[0])
                for key, value in saved.items():
                    if key == "api_keys" and isinstance(value, dict):
                        config["api_keys"].update({k: v for k, v in value.items() if k in config["api_keys"]})
                    elif key in config:
                        config[key] = value
        except Exception as e:
            logger.warning(f"读取联网搜索配置失败，使用默认值: {e}")
        return config

    def save_config(self, patch: dict) -> dict:
        config = self.get_config()
        if "provider" in patch:
            provider = str(patch["provider"])
            if provider != "auto" and provider not in PROVIDERS:
                raise ValueError(f"未知搜索提供商: {provider}")
            config["provider"] = provider
        if "api_keys" in patch and isinstance(patch["api_keys"], dict):
            config["api_keys"].update(
                {k: str(v or "") for k, v in patch["api_keys"].items() if k in config["api_keys"]}
            )
        if "max_results" in patch:
            config["max_results"] = max(1, min(10, int(patch["max_results"])))
        if "fetch_url_enabled" in patch:
            config["fetch_url_enabled"] = bool(patch["fetch_url_enabled"])
        if "custom_whitelist" in patch and isinstance(patch["custom_whitelist"], list):
            config["custom_whitelist"] = _clean_domains(patch["custom_whitelist"])
        if "domain_blacklist" in patch and isinstance(patch["domain_blacklist"], list):
            config["domain_blacklist"] = _clean_domains(patch["domain_blacklist"])
        if "domain_policy" in patch:
            policy = str(patch["domain_policy"]).strip().lower()
            if policy not in ("open", "whitelist"):
                raise ValueError(f"未知域名策略: {policy}")
            config["domain_policy"] = policy

        with sqlite3.connect(self._db_path()) as conn:
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute(
                """INSERT OR REPLACE INTO user_preference_profile (key, value_json, version, updated_at)
                   VALUES (?, ?, 1, ?)""",
                (CONFIG_KEY, json.dumps(config, ensure_ascii=False), datetime.now().isoformat()),
            )
            conn.commit()
        return config

    def get_custom_whitelist(self) -> list[str]:
        return self.get_config().get("custom_whitelist", [])

    def get_domain_blacklist(self) -> list[str]:
        return self.get_config().get("domain_blacklist", [])

    def get_domain_policy(self) -> str:
        policy = str(self.get_config().get("domain_policy", "open")).lower()
        return policy if policy in ("open", "whitelist") else "open"

    def is_fetch_url_enabled(self) -> bool:
        return bool(self.get_config().get("fetch_url_enabled", True))

    # ==================== 搜索 ====================

    def _resolve(self, config: dict) -> tuple[BaseSearchProvider, str]:
        choice = config.get("provider", "auto")
        keys = config.get("api_keys", {})
        if choice != "auto":
            provider = PROVIDERS[choice]
            return provider, keys.get(choice, "")
        for pid in ("tavily", "brave", "bing"):
            if keys.get(pid):
                return PROVIDERS[pid], keys[pid]
        return PROVIDERS["duckduckgo"], ""

    def active_provider(self) -> tuple[str, bool]:
        """当前实际会用哪个提供商，以及它是否有可用的 API key

        给调用方（如分析 harness）判断「联网核对这条路走不走得通」用 ——
        免费档 DuckDuckGo 一被风控就整批失败（实测成功率 38%），
        提前知道比排满查不成的待办强。DDG 不需要 key，但也一律报 False：
        这里问的是「靠不靠得住」，不是「配置合不合法」。
        """
        provider, api_key = self._resolve(self.get_config())
        if provider.requires_key and not api_key:
            # search() 里会降级到 DDG
            return "duckduckgo", False
        return provider.id, bool(api_key)

    async def search(self, query: str, max_results: Optional[int] = None) -> dict:
        """执行搜索；配了 key 的提供商失败时自动降级 DDG。

        返回 {"results": [{title,url,snippet}], "query", "provider", "fallback"}
        """
        config = self.get_config()
        limit = max(1, min(10, int(config["max_results"])))
        n = limit if max_results is None else max(1, min(limit, int(max_results)))
        provider, api_key = self._resolve(config)

        missing_key = provider.requires_key and not api_key
        if missing_key:
            # 显式选了付费提供商但没配 key → 直接降级 DDG
            logger.warning(f"搜索提供商 {provider.id} 未配置 API key，降级 DuckDuckGo")
            provider, api_key = PROVIDERS["duckduckgo"], ""

        try:
            results = await provider.search(query, n, api_key)
            return {
                "results": [asdict(r) for r in results[:n]],
                "query": query,
                "provider": provider.id,
                "fallback": missing_key,
            }
        except Exception as e:
            if provider.id == "duckduckgo":
                # DDG 是唯一免 key 的兜底，它挂了就等于联网搜索整体不可用。
                # 只回「搜索失败」的话，调用方（尤其是 agent）会换个措辞一遍遍重试 ——
                # 实跑里连试 5 次全是 HTTP 202。把「不是查询词的问题」说清楚。
                configured = [
                    p.name for pid, p in PROVIDERS.items()
                    if p.requires_key and (config.get("api_keys") or {}).get(pid)
                ]
                hint = (
                    "网页搜索当前不可用：DuckDuckGo 被风控，且未配置任何带 key 的搜索提供商"
                    "（可在 设置 → 联网搜索 里配 Tavily / Brave / Bing）。"
                    "换关键词重试没有用。查学术论文可改用 search_papers（走 arXiv / Semantic Scholar，不需要 key）。"
                    if not configured
                    else f"DuckDuckGo 被风控；已配置的提供商：{', '.join(configured)}。"
                )
                raise SearchProviderError(f"{hint}（原始错误：{e}）") from e
            logger.warning(f"{provider.name} 搜索失败（{e}），降级 DuckDuckGo")
            results = await PROVIDERS["duckduckgo"].search(query, n)
            return {
                "results": [asdict(r) for r in results[:n]],
                "query": query,
                "provider": "duckduckgo",
                "fallback": True,
            }

    async def test(
        self,
        provider_id: Optional[str] = None,
        api_key: Optional[str] = None,
        query: str = "arxiv large language model",
    ) -> dict:
        """设置页「测试搜索」：可指定提供商与临时 key（不落库），默认按已存配置"""
        config = self.get_config()
        if provider_id:
            if provider_id == "auto":
                provider, key = self._resolve({**config, "provider": "auto"})
            elif provider_id in PROVIDERS:
                provider = PROVIDERS[provider_id]
                key = api_key if api_key is not None and api_key != "" else config["api_keys"].get(provider_id, "")
            else:
                return {"success": False, "error": f"未知提供商: {provider_id}"}
        else:
            provider, key = self._resolve(config)

        if provider.requires_key and not key:
            return {"success": False, "provider": provider.id, "error": f"{provider.name} 未配置 API key"}

        start = time.time()
        try:
            limit = max(1, min(10, int(config["max_results"])))
            results = await asyncio.wait_for(provider.search(query, limit, key), timeout=25)
            return {
                "success": True,
                "provider": provider.id,
                "latency_ms": int((time.time() - start) * 1000),
                "results": [asdict(r) for r in results[:limit]],
            }
        except Exception as e:
            return {
                "success": False,
                "provider": provider.id,
                "latency_ms": int((time.time() - start) * 1000),
                "error": str(e),
            }


_service: Optional[WebSearchService] = None


def get_web_search_service() -> WebSearchService:
    global _service
    if _service is None:
        _service = WebSearchService()
    return _service
