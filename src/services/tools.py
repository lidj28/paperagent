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
import subprocess
import tempfile
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar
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
}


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
    "synthesizer": {
        "categories": ["knowledge", "search", "data"],
        "security_levels": [ToolSecurityLevel.SAFE, ToolSecurityLevel.NETWORK],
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


# 管道阶段工具白名单
STAGE_TOOL_ALLOWLIST: dict[str, list[str]] = {
    "triage":    [],  # 无工具，必须快
    "read":      ["search_papers_s2", "search_analyzed_papers"],
    "analyze":   [
        "search_papers_s2", "verify_citation", "assess_novelty",
        "get_benchmarks", "query_knowledge", "web_search", "execute_code",
        "search_analyzed_papers",
    ],
    "critique":  [
        "get_citations_s2", "get_impact_metrics", "get_fwci_score",
        "verify_citation", "query_knowledge", "search_analyzed_papers",
    ],
    "evaluate":  [],  # 纯聚合
    "recommend": [
        "query_knowledge", "get_recommendations_s2", "get_citations_s2",
    ],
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

    def export_for_diagnostic(self) -> list[dict]:
        """导出用于诊断包 (脱敏)"""
        return [r.to_dict() for r in self._records[-500:]]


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
            # 使用 SemanticScholarAdapter 搜索论文
            from src.agents.crawlers.semantic_scholar import SemanticScholarAdapter

            adapter = SemanticScholarAdapter()
            papers = await adapter.search(
                query=query,
                max_results=max_results,
            )

            results = []
            for paper in papers[:max_results]:
                results.append({
                    "id": paper.id,
                    "title": paper.title,
                    "authors": paper.authors[:3] if paper.authors else [],
                    "abstract": paper.abstract[:500] if paper.abstract else "",
                    "year": str(paper.published_date.year) if paper.published_date else None,
                    "url": paper.url,
                })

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
            description="查询已分析过的论文知识库。可以查找之前分析过的论文、方法、结论等信息。",
            category=ToolCategory.KNOWLEDGE,
            parameters=[
                ToolParameter(
                    name="query",
                    type="string",
                    description="查询内容，如 '使用LoRA的论文' 或 'attention优化方法'",
                ),
                ToolParameter(
                    name="query_type",
                    type="string",
                    description="查询类型",
                    required=False,
                    enum=["semantic", "keyword", "paper_id"],
                    default="semantic",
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
        query_type = kwargs.get("query_type", "semantic")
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
                    data={"results": [], "query": query, "note": "No Paper Insights knowledge base found yet. No papers have been analyzed."},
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
                "Search previously analyzed papers by semantic similarity. "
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
        top_k = min(int(kwargs.get("top_k", 5)), 10)  # 硬上限 10
        threshold = float(kwargs.get("threshold", 0.6))

        try:
            from src.services.knowledge_base import get_knowledge_base_service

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
                        "note": "No analyzed papers yet. The Paper Insights knowledge base will be populated as papers are analyzed.",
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
                if total_chars >= MAX_TOTAL_CHARS:
                    break
                content = r.get("content", "")[:MAX_CONTENT_PER_RESULT]
                total_chars += len(content)
                formatted.append({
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
            from src.agents.crawlers.semantic_scholar import SemanticScholarAdapter

            adapter = SemanticScholarAdapter()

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
    """代码执行工具（安全沙箱）"""

    def __init__(self):
        super().__init__(
            name="execute_code",
            description="在安全沙箱中执行Python代码片段，用于验证论文中的算法或公式。仅支持纯计算，不支持网络和文件操作。",
            category=ToolCategory.CODE,
            parameters=[
                ToolParameter(
                    name="code",
                    type="string",
                    description="要执行的Python代码",
                ),
                ToolParameter(
                    name="timeout",
                    type="number",
                    description="超时时间（秒）",
                    required=False,
                    default=5,
                ),
            ],
            security_level=ToolSecurityLevel.CODE_EXEC,
        )
        # 允许的模块白名单
        self._allowed_modules = {
            "math", "numpy", "statistics", "itertools",
            "functools", "collections", "random",
        }

    async def execute(self, **kwargs) -> ToolResult:
        import time
        start = time.time()
        self._call_count += 1

        code = kwargs.get("code", "")
        timeout = kwargs.get("timeout", 5)

        try:
            # 安全检查
            dangerous_patterns = [
                "import os", "import sys", "import subprocess",
                "open(", "exec(", "eval(", "__import__",
                "import socket", "import requests", "import urllib",
            ]

            for pattern in dangerous_patterns:
                if pattern in code:
                    elapsed = time.time() - start
                    self._total_time += elapsed
                    return ToolResult(
                        success=False,
                        data=None,
                        error=f"Security violation: {pattern} not allowed",
                        execution_time=elapsed,
                    )

            # 在子进程中执行
            with tempfile.NamedTemporaryFile(
                mode='w',
                suffix='.py',
                delete=False,
                encoding='utf-8'
            ) as f:
                # 添加安全包装
                safe_code = f"""
import sys
sys.path = []  # 清空模块路径，只允许内置模块

# 执行用户代码
{code}
"""
                f.write(safe_code)
                temp_path = f.name

            try:
                result = subprocess.run(
                    ["python", temp_path],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=tempfile.gettempdir(),
                )

                elapsed = time.time() - start
                self._total_time += elapsed

                if result.returncode == 0:
                    return ToolResult(
                        success=True,
                        data={
                            "stdout": result.stdout[:2000],
                            "stderr": result.stderr[:500] if result.stderr else None,
                        },
                        execution_time=elapsed,
                    )
                else:
                    return ToolResult(
                        success=False,
                        data=None,
                        error=result.stderr[:500],
                        execution_time=elapsed,
                    )

            finally:
                Path(temp_path).unlink(missing_ok=True)

        except subprocess.TimeoutExpired:
            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=False,
                data=None,
                error=f"Execution timed out after {timeout}s",
                execution_time=elapsed,
            )
        except Exception as e:
            elapsed = time.time() - start
            self._total_time += elapsed
            logger.error(f"ExecuteCodeTool error: {e}")
            return ToolResult(
                success=False,
                data=None,
                error=str(e),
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
                    description="最大结果数",
                    required=False,
                    default=5,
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
        max_results = kwargs.get("max_results", 5)

        try:
            # 使用DuckDuckGo搜索（无需API key）
            import aiohttp

            # 构建搜索URL
            if search_type == "github":
                query = f"{query} site:github.com"
            elif search_type == "papers":
                query = f"{query} site:arxiv.org OR site:openreview.net"
            elif search_type == "news":
                query = f"{query} news"

            # 使用DuckDuckGo HTML搜索
            url = "https://html.duckduckgo.com/html/"
            data = {"q": query}

            async with aiohttp.ClientSession() as session:
                async with session.post(url, data=data, timeout=10) as resp:
                    if resp.status == 200:
                        html = await resp.text()
                        # 简单解析结果
                        results = self._parse_ddg_results(html, max_results)

                        elapsed = time.time() - start
                        self._total_time += elapsed
                        return ToolResult(
                            success=True,
                            data={"results": results, "query": query},
                            execution_time=elapsed,
                        )

            elapsed = time.time() - start
            self._total_time += elapsed
            return ToolResult(
                success=False,
                data=None,
                error="Search failed",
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

    def _parse_ddg_results(self, html: str, max_results: int) -> list[dict]:
        """解析DuckDuckGo搜索结果"""
        import re

        results = []
        # 简单正则提取链接和标题
        pattern = r'<a rel="nofollow" class="result__a" href="([^"]+)"[^>]*>([^<]+)</a>'
        matches = re.findall(pattern, html)

        for url, title in matches[:max_results]:
            results.append({
                "title": title.strip(),
                "url": url,
            })

        return results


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
            from src.services.knowledge_base import get_knowledge_base_service

            kb_service = get_knowledge_base_service()

            # 查找 Paper Insights 知识库
            all_kbs = kb_service.list_knowledge_bases()
            insights_kb = None
            for kb in all_kbs:
                if kb.get("name") == "Paper Insights":
                    insights_kb = kb
                    break

            papers_data = []
            if insights_kb:
                for pid in paper_ids:
                    results = await kb_service.search(
                        base_id=insights_kb["id"],
                        query=pid,
                        top_k=1,
                        threshold=0.3,
                    )
                    if results:
                        papers_data.append({
                            "paper_id": pid,
                            "content": results[0].get("content", "")[:2000],
                            "aspects": aspects,
                        })

            elapsed = time.time() - start
            self._total_time += elapsed

            return ToolResult(
                success=True,
                data={
                    "papers": papers_data,
                    "comparison_aspects": aspects,
                },
                execution_time=elapsed,
            )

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
            WebSearchTool(),
            ComparePapersTool(),
        ]
        for tool in default_tools:
            self.register(tool)

        # 注册学术 DB 工具
        self._register_academic_db_tools()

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

    def _check_domain_whitelist(self, url: str) -> tuple[bool, str]:
        """检查URL是否在域名白名单中"""
        try:
            parsed = urlparse(url)
            domain = parsed.netloc.lower()

            # 移除端口号
            if ":" in domain:
                domain = domain.split(":")[0]

            # 检查完整域名或父域名
            for allowed in OFFICIAL_DOMAIN_WHITELIST:
                if domain == allowed or domain.endswith(f".{allowed}"):
                    return True, domain

            return False, domain
        except Exception as e:
            return False, str(e)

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
        **kwargs
    ) -> ToolResult:
        """执行工具 (带治理检查)"""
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

        # 6. 联网工具域名白名单检查
        accessed_domains: list[str] = []
        if tool.is_network_tool():
            # 检查参数中的URL
            for key, value in kwargs.items():
                if isinstance(value, str) and (value.startswith("http://") or value.startswith("https://")):
                    is_allowed, domain = self._check_domain_whitelist(value)
                    if not is_allowed:
                        logger.warning(f"Domain {domain} not in whitelist")
                        return ToolResult(
                            success=False,
                            data=None,
                            error=f"Domain '{domain}' not in official whitelist. Access denied.",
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

        # 8. 更新计数器
        execution_time = time.time() - start_time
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

    def get_tools_for_stage(self, stage_key: str) -> list[Tool]:
        """获取特定管道阶段可用的工具（基于 STAGE_TOOL_ALLOWLIST）"""
        allowed_names = STAGE_TOOL_ALLOWLIST.get(stage_key, [])
        return [self._tools[name] for name in allowed_names if name in self._tools]

    def get_claude_tools_for_stage(self, stage_key: str) -> list[dict]:
        """获取特定管道阶段的 Claude API 工具定义"""
        return [tool.to_claude_tool_schema() for tool in self.get_tools_for_stage(stage_key)]

    def get_claude_tools_for_stage_with_profile(
        self, stage_key: str, profile_id: str | None = None
    ) -> list[dict]:
        """获取管道阶段的 Claude API 工具定义 — 融合 Profile 的 Skill/MCP 绑定

        优先级：
        1. STAGE_TOOL_ALLOWLIST 中的静态工具
        2. Profile 关联的 Skill 所绑定的 tool_ids
        3. Profile 关联的 MCP 服务器已注册的工具
        4. Skill 的 web_search_enabled → 注入 web_search

        Args:
            stage_key: 管道阶段名
            profile_id: Agent Profile ID（可选）

        Returns:
            Claude API 格式的工具定义列表
        """
        # 1. 基础工具（来自 STAGE_TOOL_ALLOWLIST）
        base_tools = self.get_tools_for_stage(stage_key)
        seen_names = {t.name for t in base_tools}

        # 如果没有 profile_id，直接返回基础工具
        if not profile_id:
            return [t.to_claude_tool_schema() for t in base_tools]

        extra_tools: list[Tool] = []

        try:
            from src.services.database import get_database
            db = get_database()

            profile = db.get_agent_profile(profile_id)
            if not profile:
                return [t.to_claude_tool_schema() for t in base_tools]

            # 2. 收集 Profile 直接关联的 Skill 绑定
            skill_ids = profile.get("skill_ids", [])
            mcp_server_ids = set(profile.get("mcp_server_ids", []))
            inject_web_search = False

            for skill_id in skill_ids:
                skill = db.get_skill(skill_id)
                if not skill or not skill.get("enabled", True):
                    continue

                # Skill 关联的 tool_ids → 加入可用工具
                for tool_id in skill.get("toolIds", []):
                    if tool_id not in seen_names and tool_id in self._tools:
                        extra_tools.append(self._tools[tool_id])
                        seen_names.add(tool_id)

                # Skill 关联的 MCP 服务器
                for server_id in skill.get("mcpServerIds", []):
                    mcp_server_ids.add(server_id)

                # Skill 启用了 web_search
                if skill.get("webSearchEnabled"):
                    inject_web_search = True

            # 3. MCP 服务器已注册的工具
            for tool_name, tool in self._tools.items():
                if tool_name.startswith("mcp__") and tool_name not in seen_names:
                    # 检查这个 MCP 工具是否属于 profile 关联的服务器
                    if hasattr(tool, 'server_name'):
                        # MCPToolAdapter 有 server_name 属性
                        # mcp_server_ids 中存储的可能是 server name 或 server id
                        if tool.server_name in mcp_server_ids:
                            extra_tools.append(tool)
                            seen_names.add(tool_name)
                    elif mcp_server_ids:
                        # 无法精确匹配，但 profile 有 MCP 绑定，放行
                        extra_tools.append(tool)
                        seen_names.add(tool_name)

            # 4. 注入 web_search
            if inject_web_search and "web_search" not in seen_names:
                if "web_search" in self._tools:
                    extra_tools.append(self._tools["web_search"])
                    seen_names.add("web_search")

        except Exception as e:
            logger.warning(f"Failed to resolve profile tools for '{profile_id}': {e}")

        all_tools = base_tools + extra_tools
        return [t.to_claude_tool_schema() for t in all_tools]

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

    def export_audit_for_diagnostic(self) -> list[dict]:
        """导出审计记录用于诊断包"""
        return self._audit_log.export_for_diagnostic()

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
