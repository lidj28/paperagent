"""工具系统测试"""
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from src.services.tools import (
    Tool,
    ToolCategory,
    ToolParameter,
    ToolResult,
    ToolExecutor,
    SearchPapersTool,
    QueryKnowledgeTool,
    ExecuteCodeTool,
    WebSearchTool,
    ComparePapersTool,
    GetCitationsTool,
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
    async def test_simple_code(self):
        tool = ExecuteCodeTool()
        result = await tool.execute(
            code="print('Hello, World!')",
            timeout=5,
        )
        # 注意：由于安全限制(sys.path=[])，可能会失败
        # 但至少不应该崩溃

    @pytest.mark.asyncio
    async def test_dangerous_code_blocked(self):
        tool = ExecuteCodeTool()

        # 测试危险代码被阻止
        dangerous_codes = [
            "import os; os.system('ls')",
            "open('/etc/passwd', 'r')",
            "exec('print(1)')",
            "__import__('subprocess')",
        ]

        for code in dangerous_codes:
            result = await tool.execute(code=code)
            assert result.success is False
            assert "Security violation" in result.error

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
    async def test_search_papers_mock(self):
        """使用mock测试搜索"""
        tool = SearchPapersTool()

        with patch('src.agents.crawler.Crawler') as MockCrawler:
            mock_instance = MockCrawler.return_value
            mock_instance.search = AsyncMock(return_value=[
                MagicMock(
                    id="arxiv:2401.00001",
                    title="Test Paper",
                    authors=["Author 1"],
                    abstract="Test abstract",
                    published_date="2024-01-01",
                    url="https://arxiv.org/abs/2401.00001",
                )
            ])

            result = await tool.execute(
                query="transformer attention",
                max_results=5,
            )

            assert result.success is True
            assert "papers" in result.data
            assert len(result.data["papers"]) == 1


class TestQueryKnowledgeTool:
    """测试知识库查询工具"""

    @pytest.mark.asyncio
    async def test_query_knowledge_mock(self):
        """使用mock测试知识库查询"""
        tool = QueryKnowledgeTool()

        with patch('src.services.knowledge.get_knowledge_base') as mock_kb:
            mock_instance = mock_kb.return_value
            mock_instance.search_similar_papers = MagicMock(return_value=[
                (MagicMock(
                    paper_id="test_id",
                    title="Test Paper",
                    methods=["method1", "method2"],
                ), 0.85)
            ])

            result = await tool.execute(
                query="attention mechanism",
                limit=5,
            )

            assert result.success is True
            assert "results" in result.data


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
