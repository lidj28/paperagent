"""Agent工具系统 v2.0 - 工具调用治理增强

支持的工具类型：
- 论文搜索：搜索相关论文
- 知识库查询：查询已有分析结果
- 引用获取：获取论文引用信息
- 代码执行：验证代码片段
- 网络搜索：搜索最新信息

治理功能 (模块G)：
- allowlist: 按 agent_role 分配工具集合
- 防循环: max_tool_rounds / max_total_tool_time / 重复调用检测
- 联网治理: 域名白名单 (官方白名单)
- 审计: tool call 落盘并按 3 天清理
"""
import asyncio
import hashlib
import json
import logging
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


# ============ 治理配置 (模块G) ============

@dataclass
class ToolGovernanceConfig:
    """工具治理配置"""
    # 防循环配置
    max_tool_rounds: int = 5  # 单次问答最大工具调用轮数
    max_total_tool_time: float = 30.0  # 单次问答最大工具调用总时间(秒)
    duplicate_threshold: int = 3  # 重复调用阈值
    duplicate_window: float = 60.0  # 重复检测时间窗口(秒)

    # 联网治理
    web_tools_enabled: bool = True

    # 审计配置
    audit_enabled: bool = True
    audit_retention_days: int = 3

    # 代码执行配置
    code_timeout: float = 3.0  # 代码执行超时(秒)
    code_output_limit: int = 2000  # 输出字符限制


# 官方域名白名单
OFFICIAL_DOMAIN_WHITELIST: set[str] = {
    # 论文采集源
    "arxiv.org",
    "api.arxiv.org",
    "export.arxiv.org",
    "openreview.net",
    "api.openreview.net",
    "aclanthology.org",
    "semanticscholar.org",
    "api.semanticscholar.org",
    "paperswithcode.com",
    # LLM Provider API
    "api.anthropic.com",
    "api.openai.com",
    "generativelanguage.googleapis.com",
    # 搜索引擎 (受限)
    "html.duckduckgo.com",
    "duckduckgo.com",
    "api.tavily.com",
    "api.search.brave.com",
    "api.bing.microsoft.com",
    # 常用技术资料站（fetch_url 默认可读）
    "github.com",
    "raw.githubusercontent.com",
    "huggingface.co",
    "en.wikipedia.org",
    "zh.wikipedia.org",
}

# 合并白名单缓存（内置 + 用户自定义追加，见设置页「联网搜索」）
_whitelist_cache: tuple[float, frozenset] = (0.0, frozenset())
_WHITELIST_CACHE_TTL = 30.0
# 域名策略 + 黑名单缓存（同一 TTL；保存配置时统一失效）
_policy_cache: tuple[float, str, frozenset] = (0.0, "", frozenset())


def get_domain_whitelist() -> frozenset:
    """内置白名单 + 用户自定义白名单（web_search_config.custom_whitelist），30s 缓存"""
    global _whitelist_cache
    now = time.time()
    cached_at, cached = _whitelist_cache
    if now - cached_at < _WHITELIST_CACHE_TTL and cached:
        return cached
    merged = set(OFFICIAL_DOMAIN_WHITELIST)
    try:
        from src.services.web_search import get_web_search_service
        merged.update(get_web_search_service().get_custom_whitelist())
    except Exception as e:
        logger.warning(f"读取自定义域名白名单失败: {e}")
    result = frozenset(merged)
    _whitelist_cache = (now, result)
    return result


def get_domain_policy() -> tuple[str, frozenset]:
    """(策略, 黑名单)。策略 open = 公网默认放行；whitelist = 仅放行白名单。30s 缓存"""
    global _policy_cache
    now = time.time()
    cached_at, policy, blacklist = _policy_cache
    if now - cached_at < _WHITELIST_CACHE_TTL and policy:
        return policy, blacklist
    resolved, denied = "open", frozenset()
    try:
        from src.services.web_search import get_web_search_service
        service = get_web_search_service()
        resolved = service.get_domain_policy()
        denied = frozenset(service.get_domain_blacklist())
    except Exception as e:
        logger.warning(f"读取域名策略失败，按 open 处理: {e}")
    _policy_cache = (now, resolved, denied)
    return resolved, denied


def invalidate_whitelist_cache() -> None:
    """白名单配置保存后立即失效缓存（保存即生效）"""
    global _whitelist_cache, _policy_cache
    _whitelist_cache = (0.0, frozenset())
    _policy_cache = (0.0, "", frozenset())


class ToolSecurityLevel(str, Enum):
    """工具安全级别"""
    SAFE = "safe"  # 本地只读
    LOCAL_WRITE = "local_write"  # 本地写入
    NETWORK = "network"  # 联网
    CODE_EXEC = "code_exec"  # 代码执行
    SENSITIVE = "sensitive"  # 敏感操作


# 角色工具权限映射
ROLE_TOOL_PERMISSIONS: dict[str, dict] = {
    "reader": {
        "categories": ["search", "knowledge"],
        "security_levels": [ToolSecurityLevel.SAFE, ToolSecurityLevel.NETWORK],
    },
    "analyst": {
        "categories": ["search", "knowledge", "data", "code", "web"],
        "security_levels": [ToolSecurityLevel.SAFE, ToolSecurityLevel.CODE_EXEC, ToolSecurityLevel.NETWORK],
    },
    "critic": {
        "categories": ["knowledge", "search"],
        "security_levels": [ToolSecurityLevel.SAFE, ToolSecurityLevel.NETWORK],
    },
    "evaluator": {
        "categories": ["knowledge", "data"],
        "security_levels": [ToolSecurityLevel.SAFE],
    },
    "coordinator": {
        "categories": ["search", "knowledge", "code", "web", "data"],
        "security_levels": list(ToolSecurityLevel),
    },
    # 管道阶段角色
    "triage": {
        "categories": [],
        "security_levels": [ToolSecurityLevel.SAFE],
    },
    "recommend": {
        "categories": ["knowledge", "search"],
        "security_levels": [ToolSecurityLevel.SAFE, ToolSecurityLevel.NETWORK],
    },
}


@dataclass
class ToolCallRecord:
    """工具调用记录 (审计用)"""
    call_id: str
    tool_name: str
    agent_role: str
    input_hash: str  # 参数哈希 (用于重复检测)
    input_summary: str  # 参数摘要 (脱敏)
    output_summary: Optional[str] = None
    success: bool = False
    error: Optional[str] = None
    execution_time: float = 0.0
    is_network_call: bool = False
    accessed_domains: list[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "call_id": self.call_id,
            "tool_name": self.tool_name,
            "agent_role": self.agent_role,
            "input_summary": self.input_summary,
            "output_summary": self.output_summary,
            "success": self.success,
            "error": self.error,
            "execution_time": self.execution_time,
            "is_network_call": self.is_network_call,
            "accessed_domains": self.accessed_domains,
            "timestamp": self.timestamp.isoformat(),
        }


class ToolAuditLog:
    """工具审计日志管理"""

    def __init__(self, retention_days: int = 3):
        self.retention_days = retention_days
        self._records: list[ToolCallRecord] = []
        self._lock = asyncio.Lock()

    async def log(self, record: ToolCallRecord) -> None:
        """记录工具调用"""
        async with self._lock:
            self._records.append(record)
            # 自动清理过期记录
            await self._cleanup_expired()

    async def _cleanup_expired(self) -> None:
        """清理过期记录"""
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        self._records = [r for r in self._records if r.timestamp > cutoff]

    def get_records(
        self,
        tool_name: Optional[str] = None,
        agent_role: Optional[str] = None,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> list[ToolCallRecord]:
        """查询审计记录"""
        records = self._records

        if tool_name:
            records = [r for r in records if r.tool_name == tool_name]
        if agent_role:
            records = [r for r in records if r.agent_role == agent_role]
        if since:
            records = [r for r in records if r.timestamp >= since]

        return records[-limit:]

    def get_stats(self) -> dict:
        """获取审计统计"""
        if not self._records:
            return {"total_calls": 0}

        tool_counts = defaultdict(int)
        role_counts = defaultdict(int)
        network_calls = 0
        failures = 0
        total_time = 0.0

        for r in self._records:
            tool_counts[r.tool_name] += 1
            role_counts[r.agent_role] += 1
            if r.is_network_call:
                network_calls += 1
            if not r.success:
                failures += 1
            total_time += r.execution_time

        return {
            "total_calls": len(self._records),
            "by_tool": dict(tool_counts),
            "by_role": dict(role_counts),
            "network_calls": network_calls,
            "failures": failures,
            "total_execution_time": total_time,
            "avg_execution_time": total_time / len(self._records),
            "retention_days": self.retention_days,
        }

class DuplicateCallDetector:
    """重复调用检测器"""

    def __init__(self, threshold: int = 3, window_seconds: float = 60.0):
        self.threshold = threshold
        self.window_seconds = window_seconds
        self._call_history: dict[str, list[float]] = defaultdict(list)

    def _make_key(self, tool_name: str, input_hash: str) -> str:
        return f"{tool_name}:{input_hash}"

    def check_and_record(self, tool_name: str, input_hash: str) -> tuple[bool, int]:
        """检查是否重复调用，返回 (是否允许, 当前计数)"""
        key = self._make_key(tool_name, input_hash)
        now = time.time()

        # 清理过期记录
        cutoff = now - self.window_seconds
        self._call_history[key] = [t for t in self._call_history[key] if t > cutoff]

        # 记录本次调用
        self._call_history[key].append(now)
        count = len(self._call_history[key])

        # 检查是否超过阈值
        allowed = count < self.threshold
        return allowed, count

    def reset(self) -> None:
        """重置检测器 (新会话时调用)"""
        self._call_history.clear()


class ToolCategory(str, Enum):
    """工具类别"""
    SEARCH = "search"           # 搜索类
    KNOWLEDGE = "knowledge"     # 知识库类
    CODE = "code"               # 代码执行类
    WEB = "web"                 # 网络类
    DATA = "data"               # 数据处理类


@dataclass
class ToolParameter:
    """工具参数定义"""
    name: str
    type: str  # string, number, boolean, array, object
    description: str
    required: bool = True
    enum: Optional[list[str]] = None
    default: Any = None


@dataclass
class ToolResult:
    """工具执行结果"""
    success: bool
    data: Any
    error: Optional[str] = None
    execution_time: float = 0.0
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "execution_time": self.execution_time,
            "metadata": self.metadata,
        }


class Tool(ABC):
    """工具基类 v2.0 - 支持安全级别"""

    def __init__(
        self,
        name: str,
        description: str,
        category: ToolCategory,
        parameters: list[ToolParameter],
        security_level: ToolSecurityLevel = ToolSecurityLevel.SAFE,
    ):
        self.name = name
        self.description = description
        self.category = category
        self.parameters = parameters
        self.security_level = security_level
        self._call_count = 0
        self._total_time = 0.0

    @abstractmethod
    async def execute(self, **kwargs) -> ToolResult:
        """执行工具"""
        raise NotImplementedError

    def is_network_tool(self) -> bool:
        """是否为联网工具"""
        return self.security_level == ToolSecurityLevel.NETWORK or self.category == ToolCategory.WEB

    def to_claude_tool_schema(self) -> dict:
        """转换为Claude API的工具格式"""
        properties = {}
        required = []

        for param in self.parameters:
            prop = {
                "type": param.type,
                "description": param.description,
            }
            if param.enum:
                prop["enum"] = param.enum
            # OpenAI API 要求 array 类型必须有 items 定义
            if param.type == "array" and "items" not in prop:
                prop["items"] = {"type": "string"}
            properties[param.name] = prop

            if param.required:
                required.append(param.name)

        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": properties,
                "required": required,
            }
        }

    def get_stats(self) -> dict:
        """获取工具统计"""
        return {
            "name": self.name,
            "call_count": self._call_count,
            "total_time": self._total_time,
            "avg_time": self._total_time / self._call_count if self._call_count > 0 else 0,
        }


# ============ 具体工具实现 ============

class FunctionTool(Tool):
    """将 async 函数包装为 Tool 实例"""

    def __init__(
        self,
        name: str,
        description: str,
        handler: Callable,
        parameters: list[ToolParameter],
        category: ToolCategory = ToolCategory.SEARCH,
        security_level: ToolSecurityLevel = ToolSecurityLevel.NETWORK,
    ):
        super().__init__(name, description, category, parameters, security_level)
        self._handler = handler

    async def execute(self, **kwargs) -> ToolResult:
        import time as _time
        start = _time.time()
        self._call_count += 1
        try:
            data = await self._handler(**kwargs)
            elapsed = _time.time() - start
            self._total_time += elapsed
            return ToolResult(success=True, data=data, execution_time=elapsed)
        except Exception as e:
            elapsed = _time.time() - start
            self._total_time += elapsed
            logger.error(f"FunctionTool[{self.name}] error: {e}")
            return ToolResult(success=False, data=None, error=str(e), execution_time=elapsed)


class SearchPapersTool(Tool):
    """论文搜索工具"""

    def __init__(self):
        super().__init__(
            name="search_papers",
            description="搜索学术论文。可以按关键词、作者、年份等条件搜索arXiv、Semantic Scholar等数据源的论文。",
            category=ToolCategory.SEARCH,
            parameters=[
                ToolParameter(
                    name="query",
                    type="string",
                    description="搜索关键词，如 'transformer attention mechanism' 或 'LLM reasoning'",
                ),
                ToolParameter(
                    name="source",
                    type="string",
                    description="数据源",
                    required=False,
                    enum=["arxiv", "semantic_scholar", "all"],
                    default="all",
                ),
                ToolParameter(
                    name="max_results",
                    type="number",
                    description="最大返回数量",
                    required=False,
                    default=5,
                ),
                ToolParameter(
                    name="year_from",
                    type="number",
                    description="起始年份（可选）",
                    required=False,
                ),
            ],
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        query = kwargs.get("query", "")
        source = kwargs.get("source", "all")
        max_results = kwargs.get("max_results", 5)

        try:
            from src.agents.crawlers import ArxivAdapter, SemanticScholarAdapter

            sources = {"arxiv": ArxivAdapter, "semantic_scholar": SemanticScholarAdapter}
            if source != "all" and source not in sources:
                raise ValueError(f"不支持的论文来源: {source}")
            adapters = sources.values() if source == "all" else [sources[source]]
            limit = max(1, min(100, int(max_results)))
            year_from = int(kwargs.get("year_from") or 0)
            batches = await asyncio.gather(
                *(adapter().search(query=query, max_results=limit) for adapter in adapters),
                return_exceptions=True,
            )
            valid = [batch for batch in batches if isinstance(batch, list)]
            if not valid:
                raise RuntimeError(f"论文检索失败: {batches[0]}")

            # 交错合并两路排名，避免第一个源占满名额。
            from itertools import zip_longest
            papers = (paper for row in zip_longest(*valid) for paper in row if paper)
            results = []
            seen = set()
            for paper in papers:
                if year_from and (not paper.published_date or paper.published_date.year < year_from):
                    continue
                key = " ".join(paper.title.casefold().split()) or paper.id
                if key in seen:
                    continue
                seen.add(key)
                results.append({
                    "id": paper.id,
                    "title": paper.title,
                    "authors": paper.authors[:3] if paper.authors else [],
                    "abstract": paper.abstract[:500] if paper.abstract else "",
                    "year": str(paper.published_date.year) if paper.published_date else None,
                    "url": paper.url,
                })
                if len(results) == limit:
                    break

            elapsed = time.time() - start
            self._total_time += elapsed

            return ToolResult(
                success=True,
                data={"papers": results, "total": len(results)},
                execution_time=elapsed,
            )

        except Exception as e:
            elapsed = time.time() - start
            self._total_time += elapsed
            logger.error(f"SearchPapersTool error: {e}")
            return ToolResult(
                success=False,
                data=None,
                error=str(e),
                execution_time=elapsed,
            )


class QueryKnowledgeTool(Tool):
    """知识库查询工具"""

    def __init__(self):
        super().__init__(
            name="query_knowledge",
            description="在名为 Paper Insights 的知识库中混合检索论文。检索当前项目的分析报告请使用 search_analyzed_papers。",
            category=ToolCategory.KNOWLEDGE,
            parameters=[
                ToolParameter(
                    name="query",
                    type="string",
                    description="查询内容，如 '使用LoRA的论文' 或 'attention优化方法'",
                ),
                ToolParameter(
                    name="limit",
                    type="number",
                    description="返回结果数量",
                    required=False,
                    default=5,
                ),
            ],
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        query = kwargs.get("query", "")
        limit = kwargs.get("limit", 5)

        try:
            from src.services.knowledge_base import get_knowledge_base_service

            kb_service = get_knowledge_base_service()

            # 查找 "Paper Insights" 知识库
            all_kbs = kb_service.list_knowledge_bases()
            insights_kb = None
            for kb in all_kbs:
                if kb.get("name") == "Paper Insights":
                    insights_kb = kb
                    break

            if not insights_kb:
                elapsed = time.time() - start
                self._total_time += elapsed
                return ToolResult(
                    success=True,
                    data={"results": [], "query": query, "note": "No knowledge base named Paper Insights was found."},
                    execution_time=elapsed,
                )

            # 使用 KnowledgeBaseService 的混合搜索
            results = await kb_service.search(
                base_id=insights_kb["id"],
                query=query,
                top_k=limit,
                threshold=0.4,
            )

            elapsed = time.time() - start
            self._total_time += elapsed

            return ToolResult(
                success=True,
                data={"results": results[:limit], "query": query, "total": len(results)},
                execution_time=elapsed,
            )

        except Exception as e:
            elapsed = time.time() - start
            self._total_time += elapsed
            logger.error(f"QueryKnowledgeTool error: {e}")
            return ToolResult(
                success=False,
                data=None,
                error=str(e),
                execution_time=elapsed,
            )


class SearchAnalyzedPapersTool(Tool):
    """搜索已分析论文工具 — Agent 自提升的核心

    根据当前论文的 title/abstract 语义检索已分析论文库，
    返回相关论文的标题、评分、核心结论和方法对比要点。
    """

    def __init__(self):
        super().__init__(
            name="search_analyzed_papers",
            description=(
                "Search saved deep reports by matching terms and use the legacy semantic index as a fallback. "
                "Returns titles, scores, key findings, and methodology summaries "
                "of related papers from the analysis history. Use this to find "
                "related work, compare methodologies, and provide cross-references."
            ),
            category=ToolCategory.KNOWLEDGE,
            parameters=[
                ToolParameter(
                    name="query",
                    type="string",
                    description="Search query — paper title, topic, or methodology description",
                ),
                ToolParameter(
                    name="top_k",
                    type="number",
                    description="Maximum number of results to return",
                    required=False,
                    default=5,
                ),
                ToolParameter(
                    name="threshold",
                    type="number",
                    description="Minimum similarity threshold (0.0-1.0)",
                    required=False,
                    default=0.6,
                ),
            ],
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        query = kwargs.get("query", "")
        try:
            from src.services.analysis.history import search_reports
            from src.services.analysis.state import current_state
            from src.services.database import get_database
            from src.services.knowledge_base import get_knowledge_base_service

            state = current_state()
            cap = min(state.history_top_k, 20) if state else 20
            if cap <= 0:
                return ToolResult(success=False, data=None, error="本次未启用历史检索")
            top_k = min(max(1, int(kwargs.get("top_k", 5))), cap)
            threshold = float(kwargs.get("threshold", 0.6))
            exclude_id = state.paper_id if state else kwargs.get("exclude_id")
            if not 0 <= threshold <= 1:
                return ToolResult(success=False, data=None, error="相似度阈值必须在 0 和 1 之间")
            local = await asyncio.to_thread(
                search_reports, get_database(), query, top_k, exclude_id, threshold=threshold,
            )
            if local:
                elapsed = time.time() - start
                self._total_time += elapsed
                return ToolResult(success=True, execution_time=elapsed, data={
                    "results": local, "query": query, "returned": len(local), "source": "local_reports",
                })

            kb_service = get_knowledge_base_service()

            # 查找 Paper Insights 知识库
            all_kbs = kb_service.list_knowledge_bases()
            insights_kb = None
            for kb in all_kbs:
                if kb.get("name") == "Paper Insights":
                    insights_kb = kb
                    break

            if not insights_kb:
                elapsed = time.time() - start
                self._total_time += elapsed
                return ToolResult(
                    success=True,
                    data={
                        "results": [],
                        "query": query,
                        "note": "No matching saved reports or legacy index.",
                    },
                    execution_time=elapsed,
                )

            # 语义检索
            raw_results = await kb_service.search(
                base_id=insights_kb["id"],
                query=query,
                top_k=top_k,
                threshold=threshold,
            )

            # 格式化结果，截断内容控制 token 预算
            MAX_CONTENT_PER_RESULT = 400  # 每篇最多 400 字符
            formatted = []
            total_chars = 0
            MAX_TOTAL_CHARS = 2000  # 总 token 预算约 2000 字符

            for r in raw_results[:top_k]:
                if exclude_id and (r.get("metadata") or {}).get("paper_id") == exclude_id:
                    continue
                if total_chars >= MAX_TOTAL_CHARS:
                    break
                content = r.get("content", "")[:MAX_CONTENT_PER_RESULT]
                total_chars += len(content)
                formatted.append({
                    "paper_id": r.get("metadata", {}).get("paper_id"),
                    "title": r.get("metadata", {}).get("title", r.get("title", "")),
                    "similarity": round(r.get("score", 0.0), 3),
                    "content_preview": content,
                })

            elapsed = time.time() - start
            self._total_time += elapsed

            return ToolResult(
                success=True,
                data={
                    "results": formatted,
                    "query": query,
                    "total_found": len(raw_results),
                    "returned": len(formatted),
                },
                execution_time=elapsed,
            )

        except Exception as e:
            elapsed = time.time() - start
            self._total_time += elapsed
            logger.error(f"SearchAnalyzedPapersTool error: {e}")
            return ToolResult(
                success=False,
                data=None,
                error=str(e),
                execution_time=elapsed,
            )


class GetCitationsTool(Tool):
    """获取论文引用信息"""

    def __init__(self):
        super().__init__(
            name="get_citations",
            description="获取论文的引用信息，包括引用数量、被引论文等。",
            category=ToolCategory.SEARCH,
            parameters=[
                ToolParameter(
                    name="paper_id",
                    type="string",
                    description="论文ID，如 'arxiv:2401.00001' 或 Semantic Scholar ID",
                ),
                ToolParameter(
                    name="include_citing",
                    type="boolean",
                    description="是否包含引用该论文的文章",
                    required=False,
                    default=False,
                ),
            ],
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        paper_id = kwargs.get("paper_id", "")
        include_citing = kwargs.get("include_citing", False)

        try:
            # 解析paper_id
            if paper_id.startswith("arxiv:"):
                import re
                arxiv_id = paper_id.replace("arxiv:", "")
                arxiv_id = re.sub(r'v\d+$', '', arxiv_id)
                search_id = f"ARXIV:{arxiv_id}"
            else:
                search_id = paper_id

            # 获取论文详情
            import aiohttp
            async with aiohttp.ClientSession() as session:
                url = f"https://api.semanticscholar.org/graph/v1/paper/{search_id}"
                params = {"fields": "citationCount,citations.title,citations.year"}

                async with session.get(url, params=params) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        result = {
                            "citation_count": data.get("citationCount", 0),
                        }

                        if include_citing and "citations" in data:
                            result["citing_papers"] = [
                                {"title": c.get("title"), "year": c.get("year")}
                                for c in data["citations"][:10]
                            ]

                        elapsed = time.time() - start
                        self._total_time += elapsed
                        return ToolResult(
                            success=True,
                            data=result,
                            execution_time=elapsed,
                        )

            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=False,
                data=None,
                error="Paper not found",
                execution_time=elapsed,
            )

        except Exception as e:
            elapsed = time.time() - start
            self._total_time += elapsed
            logger.error(f"GetCitationsTool error: {e}")
            return ToolResult(
                success=False,
                data=None,
                error=str(e),
                execution_time=elapsed,
            )


class ExecuteCodeTool(Tool):
    """在内嵌 Python 沙箱里执行代码。

    执行本身全部交给 src/services/sandbox（独立解释器进程 + 环境变量白名单 +
    Job Object 资源上限 + 超时 + 默认禁网）。这里只负责参数校验与结果整形。

    这个类以前是「关键字黑名单 + sys.path=[] + subprocess.run(['python', ...])」：
    黑名单加个空格就绕过；清空 sys.path 让 numpy 之类全都不可用；裸 "python"
    在打包后的用户机器上根本不存在 —— 也就是说它既不安全也不能用。隔离现在
    靠进程与操作系统，不靠字符串匹配。

    security_level=CODE_EXEC 是审批闸门的判据：ToolExecutionPipeline 会据此
    向用户申请授权（伪 server 名 "builtin"），默认必须先问。
    """

    def __init__(self):
        super().__init__(
            name="execute_code",
            description=(
                "在隔离的 Python 沙箱中执行代码，用于数值计算、数据分析与画图。"
                "可用 numpy / scipy / pandas / matplotlib / seaborn。"
                "工作目录是一次性的临时目录，写出的文件会被收集并返回。"
                "默认禁止网络访问；确实需要联网时把 allow_network 设为 true"
                "（会单独向用户申请授权）。每次执行都需要用户批准。"
            ),
            category=ToolCategory.CODE,
            parameters=[
                ToolParameter(
                    name="code",
                    type="string",
                    description="要执行的 Python 代码。用 print() 输出结果。",
                ),
                ToolParameter(
                    name="timeout",
                    type="number",
                    description="超时时间（秒），最大 60",
                    required=False,
                    default=30,
                ),
                ToolParameter(
                    name="allow_network",
                    type="boolean",
                    description="是否允许访问网络，默认 false。开启会触发一次单独的用户授权。",
                    required=False,
                    default=False,
                ),
            ],
            security_level=ToolSecurityLevel.CODE_EXEC,
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        code = kwargs.get("code", "")
        if not code or not code.strip():
            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(success=False, data=None, error="code 不能为空", execution_time=elapsed)

        from src.services.sandbox import get_sandbox_executor

        result = await get_sandbox_executor().run_code(
            code,
            timeout=int(kwargs.get("timeout") or 30),
            allow_network=bool(kwargs.get("allow_network")),
        )
        elapsed = time.time() - start
        self._total_time += elapsed
        return _sandbox_result_to_tool_result(result, elapsed)


class RunSkillScriptTool(Tool):
    """执行技能包里的 scripts/*.py。

    路径校验复用 SkillsRegistry.read_resource 的同一套规则（resolve 后必须落在
    技能目录内），不另造一套 —— 目录穿越只在一个地方防，才不会漏。
    """

    def __init__(self):
        super().__init__(
            name="run_skill_script",
            description=(
                "执行某个技能包 scripts/ 目录下的 Python 脚本。"
                "先用 load_skill 查看技能包里有哪些脚本、以及它们的命令行用法，"
                "再用本工具运行。脚本在与 execute_code 相同的隔离沙箱中执行，"
                "每次执行都需要用户批准。"
            ),
            category=ToolCategory.CODE,
            parameters=[
                ToolParameter(name="skill", type="string", description="技能包名称"),
                ToolParameter(
                    name="script",
                    type="string",
                    description="脚本相对技能包目录的路径，如 scripts/calculate_scores.py",
                ),
                ToolParameter(
                    name="args",
                    type="array",
                    description="传给脚本的命令行参数列表",
                    required=False,
                    default=None,
                ),
                ToolParameter(
                    name="timeout",
                    type="number",
                    description="超时时间（秒），最大 60",
                    required=False,
                    default=30,
                ),
            ],
            security_level=ToolSecurityLevel.CODE_EXEC,
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        skill_name = (kwargs.get("skill") or "").strip()
        rel_path = (kwargs.get("script") or "").strip()

        def _fail(msg: str) -> ToolResult:
            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(success=False, data=None, error=msg, execution_time=elapsed)

        if not skill_name or not rel_path:
            return _fail("skill 与 script 均为必填")

        from src.services.skills_registry import get_skills_registry

        registry = get_skills_registry()
        skill = registry.get_skill(skill_name)
        if skill is None or not skill.path:
            return _fail(f"技能包不存在：{skill_name}")

        skill_root = Path(skill.path).resolve()
        try:
            target = (skill_root / rel_path).resolve()
        except (OSError, ValueError) as e:
            return _fail(f"脚本路径无效：{e}")

        # 目录穿越防护 —— 与 SkillsRegistry.read_resource 同一套判断
        if not target.is_relative_to(skill_root):
            return _fail(f"脚本路径越界（必须在技能包目录内）：{rel_path}")
        if target.suffix.lower() != ".py":
            return _fail(f"只能执行 .py 脚本，收到：{rel_path}")
        if not target.is_file():
            return _fail(f"脚本不存在：{rel_path}")

        raw_args = kwargs.get("args") or []
        if isinstance(raw_args, str):
            raw_args = [raw_args]
        argv = [str(a) for a in raw_args]

        from src.services.sandbox import get_sandbox_executor

        result = await get_sandbox_executor().run_script(
            target,
            argv=argv,
            timeout=int(kwargs.get("timeout") or 30),
            allow_network=False,
        )
        elapsed = time.time() - start
        self._total_time += elapsed
        return _sandbox_result_to_tool_result(result, elapsed)


def _sandbox_result_to_tool_result(result, elapsed: float) -> ToolResult:
    """把 SandboxResult 转成 ToolResult。

    失败时把 stdout/stderr 一并放进 data —— 模型需要看到 traceback 才能改代码，
    只给一句 error 等于让它盲改。
    """
    data = {
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "files_produced": [
            {"name": f["name"], "size": f["size"]} for f in result.files_produced
        ],
    }
    if result.stdout_truncated or result.stderr_truncated:
        data["truncated"] = True

    if result.status == "success":
        return ToolResult(success=True, data=data, execution_time=elapsed)

    return ToolResult(
        success=False,
        data=data,
        error=result.error_message or f"执行失败（status={result.status}）",
        execution_time=elapsed,
    )


class WebSearchTool(Tool):
    """网络搜索工具"""

    def __init__(self):
        super().__init__(
            name="web_search",
            description="搜索网络获取最新信息，如最新研究进展、开源项目、技术博客等。",
            category=ToolCategory.WEB,
            parameters=[
                ToolParameter(
                    name="query",
                    type="string",
                    description="搜索关键词",
                ),
                ToolParameter(
                    name="search_type",
                    type="string",
                    description="搜索类型",
                    required=False,
                    enum=["general", "github", "papers", "news"],
                    default="general",
                ),
                ToolParameter(
                    name="max_results",
                    type="number",
                    description="可选，最多返回的结果数，不超过用户设置的上限",
                    required=False,
                ),
            ],
            security_level=ToolSecurityLevel.NETWORK,
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        query = kwargs.get("query", "")
        search_type = kwargs.get("search_type", "general")
        max_results = kwargs.get("max_results")

        # 搜索类型 → 查询修饰（提供商无关）
        if search_type == "github":
            query = f"{query} site:github.com"
        elif search_type == "papers":
            query = f"{query} site:arxiv.org OR site:openreview.net"
        elif search_type == "news":
            query = f"{query} news"

        try:
            # 统一走联网搜索服务：读取用户配置的提供商，失败自动降级 DDG
            from src.services.web_search import get_web_search_service

            data = await get_web_search_service().search(query=query, max_results=max_results)

            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=True,
                data=data,
                execution_time=elapsed,
            )

        except Exception as e:
            elapsed = time.time() - start
            self._total_time += elapsed
            logger.error(f"WebSearchTool error: {e}")
            return ToolResult(
                success=False,
                data=None,
                error=str(e),
                execution_time=elapsed,
            )


class FetchUrlTool(Tool):
    """网页正文抓取工具 — 读取白名单域名的网页并提取正文文本

    白名单 = 内置默认 + 用户在设置页「联网搜索」追加的域名，
    由 GovernedToolExecutor 在执行前校验 url 参数；
    本工具自身再做协议/私网 IP/重定向落点复查。
    """

    MAX_BYTES = 2 * 1024 * 1024  # 响应体上限 2MB
    HARD_MAX_LENGTH = 20000      # 提取文本硬上限

    def __init__(self):
        super().__init__(
            name="fetch_url",
            description=(
                "抓取网页并提取正文文本。用于阅读搜索结果指向的页面、"
                "项目主页、博客文章等。可访问公网 http/https 域名"
                "（私网地址与用户黑名单域名会被拒绝）。"
            ),
            category=ToolCategory.WEB,
            parameters=[
                ToolParameter(
                    name="url",
                    type="string",
                    description="要抓取的网页 URL（http/https）",
                ),
                ToolParameter(
                    name="max_length",
                    type="number",
                    description="返回正文的最大字符数",
                    required=False,
                    default=5000,
                ),
            ],
            security_level=ToolSecurityLevel.NETWORK,
        )

    @staticmethod
    def _is_private_host(host: str) -> bool:
        """拒绝私网/环回地址，防 SSRF"""
        import ipaddress
        try:
            ip = ipaddress.ip_address(host)
            return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
        except ValueError:
            return host.lower() in ("localhost",)

    async def execute(self, **kwargs) -> ToolResult:
        import time as _time
        from urllib.parse import urlparse as _urlparse

        start = _time.time()
        self._call_count += 1

        url = str(kwargs.get("url", "")).strip()
        try:
            max_length = min(int(kwargs.get("max_length", 5000)), self.HARD_MAX_LENGTH)
        except (TypeError, ValueError):
            max_length = 5000

        def _fail(error: str) -> ToolResult:
            elapsed = _time.time() - start
            self._total_time += elapsed
            return ToolResult(success=False, data=None, error=error, execution_time=elapsed)

        try:
            from src.services.web_search import get_web_search_service, _BROWSER_HEADERS

            if not get_web_search_service().is_fetch_url_enabled():
                return _fail("网页抓取已在设置中禁用（设置 → 联网搜索）")

            parsed = _urlparse(url)
            if parsed.scheme not in ("http", "https"):
                return _fail(f"仅支持 http/https URL: {url or '(空)'}")
            host = (parsed.hostname or "").lower()
            if not host or self._is_private_host(host):
                return _fail(f"禁止访问私网/环回地址: {host}")

            import aiohttp

            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url,
                    headers={**_BROWSER_HEADERS, "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9"},
                    timeout=aiohttp.ClientTimeout(total=20),
                    max_redirects=5,
                ) as resp:
                    # 重定向落点复查：私网防护 + 黑名单/严格模式再判一次
                    final_host = (resp.url.host or "").lower()
                    if self._is_private_host(final_host):
                        return _fail(f"重定向目标为私网地址: {final_host}")
                    policy, blacklist = get_domain_policy()
                    if any(final_host == d or final_host.endswith(f".{d}") for d in blacklist):
                        return _fail(f"重定向目标 '{final_host}' 在用户黑名单中（设置 → 联网搜索）")
                    if policy == "whitelist" and not any(
                        final_host == allowed or final_host.endswith(f".{allowed}")
                        for allowed in get_domain_whitelist()
                    ):
                        return _fail(
                            f"重定向目标 '{final_host}' 不在白名单内（当前为严格模式）"
                        )

                    if resp.status != 200:
                        return _fail(f"HTTP {resp.status}: {url}")

                    content_type = (resp.headers.get("Content-Type") or "").lower()
                    if not any(t in content_type for t in ("text/html", "text/plain", "application/xhtml", "application/xml")):
                        return _fail(f"不支持的内容类型: {content_type or '未知'}（仅支持网页/文本）")

                    raw = await resp.content.read(self.MAX_BYTES)
                    charset = resp.charset or "utf-8"

            html = raw.decode(charset, errors="replace")
            title, text = self._extract_text(html, content_type)
            truncated = len(text) > max_length
            text = text[:max_length]

            elapsed = _time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=True,
                data={
                    "url": str(url),
                    "title": title,
                    "content": text,
                    "truncated": truncated,
                },
                execution_time=elapsed,
            )

        except Exception as e:
            logger.error(f"FetchUrlTool error: {e}")
            # asyncio.TimeoutError 的 str() 是空串 —— 直接透传等于告诉调用方
            # 「失败了，但不告诉你为什么」。实跑里模型因此反复重抓同一个 URL、
            # 还一次次加大 max_length，一轮预算就这么烧没了。
            import asyncio as _asyncio

            if isinstance(e, (_asyncio.TimeoutError, TimeoutError)):
                return _fail(f"抓取超时（超过 20 秒）: {url}。该站点可能不可达，换一个来源，不要重试同一个 URL。")
            detail = str(e).strip() or e.__class__.__name__
            return _fail(f"抓取失败（{e.__class__.__name__}）: {detail}")

    @staticmethod
    def _extract_text(html: str, content_type: str) -> tuple[str, str]:
        """提取标题与正文（bs4 + 主内容区启发式，失败退回正则去标签）"""
        import re

        if "text/plain" in content_type:
            return "", html.strip()

        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "lxml")
            title = (soup.title.get_text(strip=True) if soup.title else "")[:200]

            for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "iframe", "svg"]):
                tag.decompose()

            # 主内容区优先：article/main → 常见容器 id/class → body
            main = soup.find("article") or soup.find("main")
            if main is None:
                main = soup.find(id=re.compile(r"content|main|article", re.I)) or soup.body or soup

            text = main.get_text(separator="\n", strip=True)
            # 折叠连续空行
            text = re.sub(r"\n{3,}", "\n\n", text)
            return title, text
        except Exception:
            # bs4 失败兜底：粗暴去标签
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s{2,}", " ", text)
            return "", text.strip()


class ComparePapersTool(Tool):
    """论文对比工具"""

    def __init__(self):
        super().__init__(
            name="compare_papers",
            description="对比两篇或多篇论文的方法、结果、优缺点等。",
            category=ToolCategory.KNOWLEDGE,
            parameters=[
                ToolParameter(
                    name="paper_ids",
                    type="array",
                    description="要对比的论文ID列表",
                ),
                ToolParameter(
                    name="aspects",
                    type="array",
                    description="对比维度",
                    required=False,
                    default=["methods", "results", "limitations"],
                ),
            ],
        )

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        paper_ids = kwargs.get("paper_ids", [])
        aspects = kwargs.get("aspects", ["methods", "results", "limitations"])

        try:
            from src.services.analysis.history import read_reports
            from src.services.analysis.state import current_state
            from src.services.database import get_database

            state = current_state()
            if state and state.history_top_k <= 0:
                return ToolResult(success=False, data=None, error="本次未启用历史检索")
            if not isinstance(paper_ids, list) or not 1 <= len(paper_ids) <= 20:
                return ToolResult(success=False, data=None, error="请指定 1 至 20 篇论文 ID")
            if not all(isinstance(pid, str) and pid.strip() for pid in paper_ids):
                return ToolResult(success=False, data=None, error="请提供有效的论文 ID")
            cap = min(state.history_top_k, 20) if state else 20
            ids = list(dict.fromkeys(pid for pid in paper_ids if not state or pid != state.paper_id))
            data = await asyncio.to_thread(read_reports, get_database(), ids[:cap], aspects)
            data["truncated"] = len(ids) > cap
            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(success=True, data=data, execution_time=elapsed)

        except Exception as e:
            elapsed = time.time() - start
            self._total_time += elapsed
            logger.error(f"ComparePapersTool error: {e}")
            return ToolResult(
                success=False,
                data=None,
                error=str(e),
                execution_time=elapsed,
            )


# ============ 工具执行器 v2.0 (治理增强) ============

class GovernedToolExecutor:
    """工具执行器 v2.0 - 带治理功能

    治理功能:
    - allowlist: 按 agent_role 分配工具集合
    - 防循环: max_tool_rounds / max_total_tool_time / 重复调用检测
    - 联网治理: 域名白名单 (官方白名单)
    - 审计: tool call 落盘并按 3 天清理
    """

    def __init__(self, config: Optional[ToolGovernanceConfig] = None):
        self._tools: dict[str, Tool] = {}
        self.config = config or ToolGovernanceConfig()

        # 治理组件
        self._audit_log = ToolAuditLog(retention_days=self.config.audit_retention_days)
        self._duplicate_detector = DuplicateCallDetector(
            threshold=self.config.duplicate_threshold,
            window_seconds=self.config.duplicate_window,
        )

        # 会话级计数器
        self._session_tool_rounds = 0
        self._session_total_time = 0.0
        self._current_agent_role = "coordinator"

        self._register_default_tools()

    def _register_default_tools(self) -> None:
        """注册默认工具"""
        default_tools = [
            SearchPapersTool(),
            QueryKnowledgeTool(),
            SearchAnalyzedPapersTool(),
            GetCitationsTool(),
            ExecuteCodeTool(),
            RunSkillScriptTool(),
            WebSearchTool(),
            FetchUrlTool(),
            ComparePapersTool(),
        ]
        for tool in default_tools:
            self.register(tool)

        # 注册学术 DB 工具
        self._register_academic_db_tools()

        # 注册 .claude/skills/ 技能加载工具
        self._register_skill_tools()

        # 注册论文域锚点工具（paper_outline / read_pages / search_paper）
        self._register_paper_tools()

    def _register_paper_tools(self) -> None:
        """注册分析 harness 的原文读取工具

        延迟导入：analysis.tools_paper 反过来依赖本模块的 FunctionTool。
        """
        try:
            from src.services.analysis.tools_paper import register_paper_tools

            register_paper_tools(self)
        except Exception as e:
            logger.warning(f"Could not register paper tools: {e}")

    def _register_skill_tools(self) -> None:
        """注册技能包渐进式加载工具（skill_tool.py）

        延迟导入：skill_tool 反过来依赖本模块的 Tool/ToolParameter。
        """
        try:
            from src.services.skill_tool import LoadSkillTool, ReadSkillFileTool

            self.register(LoadSkillTool())
            self.register(ReadSkillFileTool())
        except Exception as e:
            logger.warning(f"Could not register skill tools: {e}")

    def _register_academic_db_tools(self) -> None:
        """注册 academic_db.py 中定义的学术工具"""
        try:
            from src.tools.academic_db import ACADEMIC_DB_TOOL_DEFINITIONS

            for name, defn in ACADEMIC_DB_TOOL_DEFINITIONS.items():
                # 跳过已注册的同名工具
                if name in self._tools:
                    continue

                params = []
                for pname, pdef in defn.get("parameters", {}).items():
                    params.append(ToolParameter(
                        name=pname,
                        type=pdef.get("type", "string"),
                        description=pdef.get("description", ""),
                        required=pdef.get("required", False),
                    ))

                security = ToolSecurityLevel.NETWORK if defn.get("security_level") == "network" else ToolSecurityLevel.SAFE
                category = ToolCategory.SEARCH if defn.get("category") == "search" else ToolCategory.KNOWLEDGE

                tool = FunctionTool(
                    name=name,
                    description=defn.get("description", ""),
                    handler=defn["handler"],
                    parameters=params,
                    category=category,
                    security_level=security,
                )
                self.register(tool)

            logger.info(f"Registered {len(ACADEMIC_DB_TOOL_DEFINITIONS)} academic DB tools")
        except ImportError as e:
            logger.warning(f"Could not import academic_db tools: {e}")

    def register(self, tool: Tool) -> None:
        """注册工具"""
        self._tools[tool.name] = tool
        logger.info(f"Registered tool: {tool.name}")

    def unregister(self, tool_name: str) -> bool:
        """注销工具

        Args:
            tool_name: 工具名称

        Returns:
            是否成功注销
        """
        if tool_name in self._tools:
            del self._tools[tool_name]
            logger.info(f"Unregistered tool: {tool_name}")
            return True
        return False

    def get(self, name: str) -> Optional[Tool]:
        """获取工具"""
        return self._tools.get(name)

    def list_tools(self) -> list[str]:
        """列出所有工具"""
        return list(self._tools.keys())

    def start_session(self, agent_role: str = "coordinator") -> None:
        """开始新会话 (重置计数器)"""
        self._session_tool_rounds = 0
        self._session_total_time = 0.0
        self._current_agent_role = agent_role
        self._duplicate_detector.reset()
        logger.info(f"Tool session started for role: {agent_role}")

    def get_tools_for_agent(
        self,
        agent_role: str,
        categories: Optional[list[ToolCategory]] = None,
    ) -> list[Tool]:
        """获取特定Agent可用的工具 (基于allowlist)"""
        # 获取角色权限
        permissions = ROLE_TOOL_PERMISSIONS.get(agent_role, ROLE_TOOL_PERMISSIONS["reader"])
        allowed_categories = categories or [
            ToolCategory(c) for c in permissions["categories"]
        ]
        allowed_security_levels = permissions["security_levels"]

        # 检查联网工具是否启用
        if not self.config.web_tools_enabled:
            allowed_categories = [c for c in allowed_categories if c != ToolCategory.WEB]

        tools = []
        for tool in self._tools.values():
            # 检查类别
            if tool.category not in allowed_categories:
                continue
            # 检查安全级别
            if tool.security_level not in allowed_security_levels:
                # coordinator 可以访问所有安全级别
                if agent_role != "coordinator":
                    continue
            tools.append(tool)

        return tools

    def get_claude_tools_schema(
        self,
        agent_role: Optional[str] = None,
    ) -> list[dict]:
        """获取Claude API格式的工具定义"""
        if agent_role:
            tools = self.get_tools_for_agent(agent_role)
        else:
            tools = list(self._tools.values())

        return [tool.to_claude_tool_schema() for tool in tools]

    def _check_domain_access(self, url: str) -> tuple[bool, str, str]:
        """域名准入检查 → (是否放行, 域名, 拒绝原因)

        open（默认）：公网域名放行，仅拦黑名单；私网/环回由 fetch_url 的 SSRF 守卫拦截。
        whitelist（严格模式）：仅放行内置 + 自定义白名单。
        """
        try:
            parsed = urlparse(url)
            domain = parsed.netloc.lower()

            # 移除端口号
            if ":" in domain:
                domain = domain.split(":")[0]

            if not domain:
                return False, url, "URL 缺少主机名"

            policy, blacklist = get_domain_policy()

            for denied in blacklist:
                if domain == denied or domain.endswith(f".{denied}"):
                    return False, domain, f"域名 '{domain}' 在用户黑名单中（设置 → 联网搜索）"

            if policy == "whitelist":
                for allowed in get_domain_whitelist():
                    if domain == allowed or domain.endswith(f".{allowed}"):
                        return True, domain, ""
                return False, domain, (
                    f"域名 '{domain}' 不在白名单中（当前为严格模式，"
                    f"可在设置 → 联网搜索 改为开放模式或加入白名单）"
                )

            return True, domain, ""
        except Exception as e:
            return False, str(e), f"URL 解析失败: {e}"

    def _compute_input_hash(self, tool_name: str, kwargs: dict) -> str:
        """计算输入参数哈希 (用于重复检测)"""
        content = f"{tool_name}:{json.dumps(kwargs, sort_keys=True)}"
        return hashlib.md5(content.encode()).hexdigest()[:16]

    def _summarize_input(self, kwargs: dict, max_len: int = 200) -> str:
        """生成输入摘要 (脱敏)"""
        summary = json.dumps(kwargs, ensure_ascii=False)
        if len(summary) > max_len:
            summary = summary[:max_len] + "..."
        return summary

    def _summarize_output(self, result: ToolResult, max_len: int = 500) -> str:
        """生成输出摘要"""
        if result.data is None:
            return "null"
        summary = json.dumps(result.data, ensure_ascii=False)
        if len(summary) > max_len:
            summary = summary[:max_len] + "..."
        return summary

    async def execute(
        self,
        tool_name: str,
        agent_role: Optional[str] = None,
        session_tracking: bool = True,
        **kwargs
    ) -> ToolResult:
        """执行工具 (带治理检查)

        session_tracking=False 时跳过会话级预算（轮次/总时长）的检查与累加，
        供 PDF chat 等无 start_session 生命周期的调用方使用——
        单例的会话计数器属于分析管道阶段（start_session 重置），
        chat 若参与累计会永久耗尽预算并污染管道计数；
        chat 自身的循环防护由 LLM 工具循环的 max_tool_rounds 与
        重复调用检测（本方法第 5 步，仍然生效）承担。
        """
        agent_role = agent_role or self._current_agent_role
        start_time = time.time()

        # 1. 检查工具是否存在
        tool = self._tools.get(tool_name)
        if not tool:
            return ToolResult(
                success=False,
                data=None,
                error=f"Tool not found: {tool_name}",
            )

        # 2. 检查角色权限 (allowlist)
        allowed_tools = self.get_tools_for_agent(agent_role)
        if tool not in allowed_tools:
            logger.warning(f"Tool {tool_name} not allowed for role {agent_role}")
            return ToolResult(
                success=False,
                data=None,
                error=f"Tool '{tool_name}' not allowed for role '{agent_role}'",
            )

        if session_tracking:
            # 3. 检查防循环: max_tool_rounds
            if self._session_tool_rounds >= self.config.max_tool_rounds:
                logger.warning(f"Max tool rounds ({self.config.max_tool_rounds}) exceeded")
                return ToolResult(
                    success=False,
                    data=None,
                    error=f"Max tool rounds ({self.config.max_tool_rounds}) exceeded. Please clarify your request.",
                )

            # 4. 检查防循环: max_total_tool_time
            if self._session_total_time >= self.config.max_total_tool_time:
                logger.warning(f"Max total tool time ({self.config.max_total_tool_time}s) exceeded")
                return ToolResult(
                    success=False,
                    data=None,
                    error=f"Max total tool time ({self.config.max_total_tool_time}s) exceeded.",
                )

        # 5. 检查重复调用
        input_hash = self._compute_input_hash(tool_name, kwargs)
        allowed, count = self._duplicate_detector.check_and_record(tool_name, input_hash)
        if not allowed:
            logger.warning(f"Duplicate call detected for {tool_name} (count={count})")
            return ToolResult(
                success=False,
                data=None,
                error=f"Duplicate call detected ({count} times). Please clarify your request.",
            )

        # 6. 联网工具域名准入检查（默认开放，拦黑名单/严格模式外域名）
        accessed_domains: list[str] = []
        if tool.is_network_tool():
            # 检查参数中的URL
            for key, value in kwargs.items():
                if isinstance(value, str) and (value.startswith("http://") or value.startswith("https://")):
                    is_allowed, domain, reason = self._check_domain_access(value)
                    if not is_allowed:
                        logger.warning(f"Domain blocked: {domain} — {reason}")
                        return ToolResult(
                            success=False,
                            data={"blocked_domain": domain, "url": value, "reason": reason},
                            error=f"访问被拦截：{reason}",
                        )
                    accessed_domains.append(domain)

        # 7. 执行工具
        try:
            result = await tool.execute(**kwargs)
        except Exception as e:
            logger.error(f"Tool execution error ({tool_name}): {e}")
            result = ToolResult(
                success=False,
                data=None,
                error=str(e),
            )

        # 8. 更新计数器（会话预算仅对 start_session 生命周期的调用方累计）
        execution_time = time.time() - start_time
        if session_tracking:
            self._session_tool_rounds += 1
            self._session_total_time += execution_time

        # 9. 审计记录
        if self.config.audit_enabled:
            record = ToolCallRecord(
                call_id=f"{tool_name}_{int(time.time()*1000)}",
                tool_name=tool_name,
                agent_role=agent_role,
                input_hash=input_hash,
                input_summary=self._summarize_input(kwargs),
                output_summary=self._summarize_output(result),
                success=result.success,
                error=result.error,
                execution_time=execution_time,
                is_network_call=tool.is_network_tool(),
                accessed_domains=accessed_domains,
            )
            await self._audit_log.log(record)

        return result

    async def execute_tool_calls(
        self,
        tool_calls: list[dict],
        agent_role: Optional[str] = None,
    ) -> list[dict]:
        """批量执行工具调用（来自LLM响应）

        Args:
            tool_calls: Claude API返回的tool_use blocks
                [{"id": "...", "name": "...", "input": {...}}, ...]
            agent_role: 执行角色

        Returns:
            tool_results: 工具结果列表
                [{"type": "tool_result", "tool_use_id": "...", "content": "..."}, ...]
        """
        results = []

        for call in tool_calls:
            tool_id = call.get("id", "")
            tool_name = call.get("name", "")
            tool_input = call.get("input", {})

            result = await self.execute(tool_name, agent_role=agent_role, **tool_input)

            results.append({
                "type": "tool_result",
                "tool_use_id": tool_id,
                "content": json.dumps(result.to_dict(), ensure_ascii=False),
            })

        return results

    def get_all_stats(self) -> dict[str, dict]:
        """获取所有工具统计"""
        return {name: tool.get_stats() for name, tool in self._tools.items()}

    def get_audit_stats(self) -> dict:
        """获取审计统计"""
        return self._audit_log.get_stats()

    def get_audit_records(
        self,
        tool_name: Optional[str] = None,
        agent_role: Optional[str] = None,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> list[ToolCallRecord]:
        """获取审计记录"""
        return self._audit_log.get_records(tool_name, agent_role, since, limit)

    def get_session_stats(self) -> dict:
        """获取当前会话统计"""
        return {
            "tool_rounds": self._session_tool_rounds,
            "total_time": self._session_total_time,
            "max_tool_rounds": self.config.max_tool_rounds,
            "max_total_tool_time": self.config.max_total_tool_time,
            "current_role": self._current_agent_role,
        }


# 保留旧的 ToolExecutor 作为别名 (向后兼容)
class ToolExecutor(GovernedToolExecutor):
    """工具执行器 (向后兼容别名)"""
    pass


# ============ 全局工具执行器 ============

_tool_executor: Optional[ToolExecutor] = None


def get_tool_executor() -> ToolExecutor:
    """获取全局工具执行器"""
    global _tool_executor
    if _tool_executor is None:
        _tool_executor = ToolExecutor()
    return _tool_executor
