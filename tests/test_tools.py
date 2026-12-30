"""工具系统测试"""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.tools import (
    ExecuteCodeTool,
    QueryKnowledgeTool,
    SearchPapersTool,
    ToolExecutor,
    ToolResult,
    get_tool_executor,
)


class TestToolResult:
    """测试工具执行结果"""

    def test_success_result(self):
        result = ToolResult(
            success=True,
            data={"papers": [{"title": "Test Paper"}]},
            execution_time=0.5,
        )
        assert result.success is True
        assert result.data["papers"][0]["title"] == "Test Paper"
        assert result.error is None

    def test_error_result(self):
        result = ToolResult(
            success=False,
            data=None,
            error="Connection failed",
            execution_time=0.1,
        )
        assert result.success is False
        assert result.error == "Connection failed"

    def test_to_dict(self):
        result = ToolResult(
            success=True,
            data={"count": 5},
            execution_time=0.3,
            metadata={"source": "test"},
        )
        d = result.to_dict()
        assert d["success"] is True
        assert d["data"]["count"] == 5
        assert d["metadata"]["source"] == "test"


class TestToolSchema:
    """测试工具Schema生成"""

    def test_search_papers_schema(self):
        tool = SearchPapersTool()
        schema = tool.to_claude_tool_schema()

        assert schema["name"] == "search_papers"
        assert "description" in schema
        assert "input_schema" in schema

        props = schema["input_schema"]["properties"]
        assert "query" in props
        assert "source" in props
        assert "max_results" in props

        # query是必填的
        assert "query" in schema["input_schema"]["required"]

    def test_execute_code_schema(self):
        tool = ExecuteCodeTool()
        schema = tool.to_claude_tool_schema()

        assert schema["name"] == "execute_code"
        props = schema["input_schema"]["properties"]
        assert "code" in props
        assert "timeout" in props


class TestToolExecutor:
    """测试工具执行器"""

    def test_register_and_get(self):
        executor = ToolExecutor()

        # 默认工具已注册
        assert "search_papers" in executor.list_tools()
        assert "query_knowledge" in executor.list_tools()
        assert "execute_code" in executor.list_tools()

        # 获取工具
        tool = executor.get("search_papers")
        assert tool is not None
        assert tool.name == "search_papers"

    def test_get_tools_for_agent(self):
        executor = ToolExecutor()

        # Analyst应该能用搜索、知识库和代码工具
        analyst_tools = executor.get_tools_for_agent("analyst")
        tool_names = [t.name for t in analyst_tools]
        assert "search_papers" in tool_names
        assert "query_knowledge" in tool_names
        assert "execute_code" in tool_names

        # Reader只能用搜索和知识库
        reader_tools = executor.get_tools_for_agent("reader")
        tool_names = [t.name for t in reader_tools]
        assert "search_papers" in tool_names
        assert "execute_code" not in tool_names

    def test_get_claude_tools_schema(self):
        executor = ToolExecutor()
        schemas = executor.get_claude_tools_schema()

        assert len(schemas) > 0
        for schema in schemas:
            assert "name" in schema
            assert "description" in schema
            assert "input_schema" in schema

    def test_get_nonexistent_tool(self):
        executor = ToolExecutor()
        tool = executor.get("nonexistent_tool")
        assert tool is None

    @pytest.mark.asyncio
    async def test_execute_nonexistent_tool(self):
        executor = ToolExecutor()
        result = await executor.execute("nonexistent_tool")
        assert result.success is False
        assert "not found" in result.error


class TestExecuteCodeTool:
    """测试代码执行工具"""

    @pytest.mark.asyncio
    async def test_plain_scripts_do_not_preload_plotting_library(self, tmp_path):
        from src.services.database import DatabaseService
        from src.services.sandbox import SandboxExecutor, sandbox_runtime_info

        if not sandbox_runtime_info()["available"]:
            pytest.skip("Requires the bundled sandbox runtime")
        db = DatabaseService(tmp_path / "test.db")
        executor = SandboxExecutor(db_path=db.db_path, work_dir=tmp_path / "jobs")
        result = await executor.run_code(
            "import os, sys\nprint('matplotlib' in sys.modules, os.environ['MPLBACKEND'])",
            timeout=5,
        )
        assert result.status == "success", result.error_message
        assert result.stdout.strip() == "False Agg"

    @pytest.mark.asyncio
    async def test_timeout_stops_script_and_releases_audit_db(self, tmp_path):
        from src.services.database import DatabaseService
        from src.services.sandbox import SandboxExecutor, sandbox_runtime_info

        if not sandbox_runtime_info()["available"]:
            pytest.skip("Requires the bundled sandbox runtime")
        db = DatabaseService(tmp_path / "audit.db")
        executor = SandboxExecutor(db_path=db.db_path, work_dir=tmp_path / "jobs")
        result = await executor.run_code("import time; time.sleep(5); print('late')", timeout=1)
        assert result.status == "timeout"
        assert result.exit_code is not None
        assert "late" not in result.stdout
        with db._connect() as conn:
            row = conn.execute("SELECT status FROM code_executions WHERE id = ?", (result.job_id,)).fetchone()
        assert row[0] == "timeout"
        db.db_path.rename(tmp_path / "closed.db")

    @pytest.mark.asyncio
    async def test_simple_code(self):
        from src.services.sandbox import sandbox_runtime_info

        tool = ExecuteCodeTool()
        result = await tool.execute(
            code="print('Hello, World!')",
            timeout=5,
        )
        if sandbox_runtime_info()["available"]:
            assert result.success, result.error
            assert result.data["stdout"].strip() == "Hello, World!"
        else:
            assert not result.success and result.error

    @pytest.mark.asyncio
    @pytest.mark.parametrize("network", [True, False])
    async def test_unapproved_code_is_blocked_before_dispatch(self, tmp_path, network):
        # 当前入口在管线层统一审批，直接调用工具会绕开真实入口。
        from src.services.mcp.permissions import MCPPermissionManager
        from src.services.mcp.pipeline import ToolExecutionPipeline

        permissions = MCPPermissionManager(tmp_path / "permissions.json")
        pipeline = ToolExecutionPipeline(mcp_manager=MagicMock())
        with patch("src.services.mcp.pipeline.get_permission_manager", return_value=permissions), \
             patch.object(pipeline, "_dispatch", new_callable=AsyncMock) as dispatch:
            result = await pipeline.execute_tool(
                "execute_code", {"code": "print(123)", "allow_network": network}
            )
            assert result.pending_approval and result.approval_server == "builtin"
            assert result.approval_tool == ("execute_code:network" if network else "execute_code")
            dispatch.assert_not_awaited()

    async def test_registry_unavailable_prevents_dispatch(self):
        from src.services.mcp.pipeline import ToolExecutionPipeline

        pipeline = ToolExecutionPipeline(mcp_manager=MagicMock())
        with patch("src.services.tools.get_tool_executor", side_effect=RuntimeError("offline")), \
             patch.object(pipeline, "_dispatch", return_value=("unexpected", False)) as dispatch:
            result = await pipeline.execute_tool("execute_code", {"code": "print(123)"})
            assert result.is_error
            dispatch.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_timeout(self):
        tool = ExecuteCodeTool()
        result = await tool.execute(
            code="import time; time.sleep(10)",
            timeout=1,
        )
        # 应该超时
        assert result.success is False


class TestSearchPapersTool:
    """测试论文搜索工具"""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("source", ["arxiv", "semantic_scholar", "all"])
    async def test_search_papers_mock(self, source):
        def paper(title, year):
            return SimpleNamespace(
                id=title, title=title, authors=["Author"], abstract="abstract",
                published_date=datetime(year, 1, 1), url="https://example.org",
            )

        with patch("src.agents.crawlers.ArxivAdapter.search", return_value=[
            paper("Arxiv", 2025), paper("Old", 2020),
        ]) as arxiv, patch("src.agents.crawlers.SemanticScholarAdapter.search", return_value=[
            paper("S2", 2026),
        ]) as scholar:
            result = await SearchPapersTool().execute(
                query="attention", source=source, max_results=5, year_from=2024,
            )
            assert result.success
            expected = {"arxiv": {"Arxiv"}, "semantic_scholar": {"S2"}, "all": {"Arxiv", "S2"}}
            assert {p["title"] for p in result.data["papers"]} == expected[source]
            assert arxiv.await_count == int(source != "semantic_scholar")
            assert scholar.await_count == int(source != "arxiv")


class TestQueryKnowledgeTool:
    """测试知识库查询工具"""

    def test_only_advertises_supported_search_parameters(self):
        tool = QueryKnowledgeTool()
        assert {parameter.name for parameter in tool.parameters} == {"query", "limit"}

    @pytest.mark.asyncio
    async def test_query_knowledge_mock(self):
        """使用mock测试知识库查询"""
        tool = QueryKnowledgeTool()

        with patch("src.services.knowledge_base.get_knowledge_base_service") as factory:
            kb = factory.return_value
            kb.list_knowledge_bases.return_value = [{"id": "insights", "name": "Paper Insights"}]
            kb.search = AsyncMock(return_value=[{"title": "Result"}])
            result = await tool.execute(query="attention mechanism", limit=5)
            assert result.success and result.data["results"] == [{"title": "Result"}]
            kb.search.assert_awaited_once_with(
                base_id="insights", query="attention mechanism", top_k=5, threshold=0.4,
            )


class TestToolStats:
    """测试工具统计"""

    @pytest.mark.asyncio
    async def test_tool_stats_tracking(self):
        tool = ExecuteCodeTool()

        # 执行几次
        await tool.execute(code="print(1)")
        await tool.execute(code="print(2)")

        stats = tool.get_stats()
        assert stats["call_count"] >= 2
        assert stats["total_time"] > 0

    def test_executor_stats(self):
        executor = ToolExecutor()
        all_stats = executor.get_all_stats()

        assert "search_papers" in all_stats
        assert "execute_code" in all_stats


class TestToolExecutorBatch:
    """测试批量工具执行"""

    @pytest.mark.asyncio
    async def test_execute_tool_calls(self):
        """测试批量执行工具调用"""
        executor = ToolExecutor()

        # 模拟Claude API返回的tool_use blocks
        tool_calls = [
            {
                "id": "call_1",
                "name": "execute_code",
                "input": {"code": "print(1+1)"},
            },
        ]

        results = await executor.execute_tool_calls(tool_calls)

        assert len(results) == 1
        assert results[0]["type"] == "tool_result"
        assert results[0]["tool_use_id"] == "call_1"


class TestGlobalToolExecutor:
    """测试全局工具执行器"""

    def test_singleton(self):
        executor1 = get_tool_executor()
        executor2 = get_tool_executor()
        assert executor1 is executor2

    def test_has_default_tools(self):
        executor = get_tool_executor()
        tools = executor.list_tools()

        expected_tools = [
            "search_papers",
            "query_knowledge",
            "get_citations",
            "execute_code",
            "web_search",
            "compare_papers",
        ]

        for tool_name in expected_tools:
            assert tool_name in tools, f"Missing tool: {tool_name}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
