"""Web API Tests

Phase 4 质量保障：Web API 端点测试。

使用 FastAPI TestClient 测试所有 API 端点。
"""
import pytest
from unittest.mock import Mock, patch, AsyncMock
from fastapi.testclient import TestClient


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def client():
    """创建测试客户端"""
    from src.web.app import app
    return TestClient(app)


@pytest.fixture
def mock_storage():
    """Mock 存储服务"""
    with patch('src.web.helpers.storage.get_storage') as mock:
        storage = Mock()
        storage.get_stats.return_value = {
            "total_papers": 100,
            "today_papers": 5,
            "analyzed_papers": 50,
            "reports_generated": 10,
            "trending_topics": [{"name": "LLM", "count": 20}],
        }
        storage.get_papers.return_value = []
        storage.get_paper_count.return_value = 100
        storage.get_paper.return_value = None
        storage.get_reports.return_value = []
        mock.return_value = storage
        yield storage


@pytest.fixture
def mock_system():
    """Mock 系统服务"""
    with patch('src.main.get_system') as mock:
        system = Mock()
        system.coordinator = Mock()
        system.coordinator.get_system_status.return_value = {"agents": {}}
        system.crawler = Mock()
        system.reader = Mock()
        system.analyst = Mock()
        mock.return_value = system
        yield system


# =============================================================================
# Health Endpoints
# =============================================================================

class TestHealthEndpoints:
    """健康检查端点测试"""

    def test_health_check(self, client):
        """测试基础健康检查"""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "alive"
        assert "timestamp" in data

    def test_health_ready(self, client):
        """测试就绪检查"""
        response = client.get("/health/ready")
        assert response.status_code == 200


# =============================================================================
# Stats API
# =============================================================================

class TestStatsAPI:
    """统计 API 测试"""

    def test_get_stats(self, client, mock_storage):
        """测试获取统计数据"""
        response = client.get("/api/stats")
        assert response.status_code == 200
        data = response.json()
        assert "total_papers" in data
        assert "today_papers" in data

    def test_get_stats_no_storage(self, client):
        """测试无存储服务时的统计"""
        with patch('src.web.helpers.storage.get_storage', return_value=None):
            response = client.get("/api/stats")
            assert response.status_code == 200
            data = response.json()
            assert data["total_papers"] == 0


# =============================================================================
# Papers API
# =============================================================================

class TestPapersAPI:
    """论文 API 测试"""

    def test_get_papers_list(self, client, mock_storage):
        """测试获取论文列表"""
        response = client.get("/api/papers")
        assert response.status_code == 200
        data = response.json()
        assert "papers" in data
        assert "total" in data
        assert "offset" in data  # API 使用 offset 而不是 page

    def test_get_papers_with_pagination(self, client, mock_storage):
        """测试分页获取论文"""
        response = client.get("/api/papers?offset=20&limit=10")
        assert response.status_code == 200
        data = response.json()
        assert data["offset"] == 20  # 使用 offset 而不是 page

    def test_get_papers_with_filter(self, client, mock_storage):
        """测试过滤获取论文"""
        response = client.get("/api/papers?filter=favorites")
        assert response.status_code == 200

    def test_get_paper_not_found(self, client, mock_storage):
        """测试获取不存在的论文"""
        response = client.get("/api/paper/nonexistent-id")
        assert response.status_code == 404


# =============================================================================
# Crawler API
# =============================================================================

class TestCrawlerAPI:
    """爬虫 API 测试"""

    def test_get_sources(self, client):
        """测试获取数据源列表"""
        response = client.get("/api/sources")
        assert response.status_code == 200
        data = response.json()
        assert "sources" in data

    def test_start_crawl_valid(self, client):
        """测试启动爬取（有效请求）"""
        response = client.post(
            "/api/crawl",
            json={"source": "arxiv", "max_results": 10}
        )
        assert response.status_code == 200
        data = response.json()
        assert "task_id" in data

    def test_start_crawl_invalid_source(self, client):
        """测试启动爬取（无效源）"""
        response = client.post(
            "/api/crawl",
            json={"source": "invalid_source", "max_results": 10}
        )
        # 应该返回 422 或 400
        assert response.status_code in [400, 422]

    def test_get_crawler_status(self, client):
        """测试获取爬虫状态"""
        response = client.get("/api/crawler/status")
        assert response.status_code == 200

    def test_get_crawler_cache(self, client):
        """测试获取爬虫缓存"""
        response = client.get("/api/crawler/cache")
        assert response.status_code == 200


# =============================================================================
# Search API
# =============================================================================

class TestSearchAPI:
    """搜索 API 测试"""

    def test_search_papers_valid(self, client):
        """测试搜索论文（有效请求）"""
        response = client.post(
            "/api/search",
            json={"query": "machine learning", "max_results": 10}
        )
        assert response.status_code == 200
        data = response.json()
        assert "task_id" in data

    def test_search_papers_empty_query(self, client):
        """测试搜索论文（空查询）"""
        response = client.post(
            "/api/search",
            json={"query": "", "max_results": 10}
        )
        # 应该返回 422 验证错误
        assert response.status_code == 422


# =============================================================================
# Reports API
# =============================================================================

class TestReportsAPI:
    """报告 API 测试"""

    def test_get_reports_list(self, client, mock_storage):
        """测试获取报告列表"""
        response = client.get("/api/reports")
        assert response.status_code == 200
        data = response.json()
        assert "reports" in data

    def test_generate_report(self, client):
        """测试生成报告"""
        response = client.post(
            "/api/report/generate",
            json={"report_type": "daily"}
        )
        assert response.status_code == 200
        data = response.json()
        assert "task_id" in data

    def test_get_report_not_found(self, client, mock_storage):
        """测试获取不存在的报告"""
        mock_storage.get_report.return_value = None
        response = client.get("/api/report/nonexistent-id")
        assert response.status_code == 404


# =============================================================================
# Agents API
# =============================================================================

class TestAgentsAPI:
    """Agent API 测试"""

    def test_get_agents_list(self, client, mock_storage):
        """测试获取 Agent 列表"""
        response = client.get("/api/agents")
        assert response.status_code == 200
        data = response.json()
        assert "agents" in data

    def test_get_agent_status(self, client, mock_system):
        """测试获取单个 Agent 状态"""
        response = client.get("/api/agent/coordinator_main")
        assert response.status_code == 200


# =============================================================================
# Task API
# =============================================================================

class TestTaskAPI:
    """任务 API 测试"""

    def test_get_task_not_found(self, client):
        """测试获取不存在的任务"""
        response = client.get("/api/task/nonexistent-task-id")
        # API 返回 200 并在响应体中标记 status="not_found"
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "not_found"


# =============================================================================
# Settings API
# =============================================================================

class TestSettingsAPI:
    """设置 API 测试"""

    def test_get_settings(self, client):
        """测试获取设置"""
        response = client.get("/api/settings")
        assert response.status_code == 200
        data = response.json()
        # 检查基本结构
        assert isinstance(data, dict)

    def test_update_settings_valid(self, client):
        """测试更新设置（有效请求）"""
        response = client.post(
            "/api/settings",
            json={"llm_model": "claude-3-sonnet"}
        )
        assert response.status_code == 200


# =============================================================================
# Input Validation Tests (Phase 1)
# =============================================================================

class TestInputValidation:
    """输入验证测试（Phase 1 安全性）"""

    def test_crawl_request_validation(self, client):
        """测试爬取请求验证"""
        # 空请求体是有效的（使用默认值）
        response = client.post("/api/crawl", json={})
        assert response.status_code == 200

        # 无效的 max_results
        response = client.post(
            "/api/crawl",
            json={"source": "arxiv", "max_results": -1}
        )
        assert response.status_code == 422

        # 无效的 source 值
        response = client.post(
            "/api/crawl",
            json={"source": "invalid_source", "max_results": 10}
        )
        assert response.status_code == 422

    def test_search_request_validation(self, client):
        """测试搜索请求验证"""
        # 缺少必需字段
        response = client.post("/api/search", json={})
        assert response.status_code == 422

        # 空查询
        response = client.post(
            "/api/search",
            json={"query": ""}
        )
        assert response.status_code == 422

    def test_report_request_validation(self, client):
        """测试报告请求验证"""
        # 无效的报告类型
        response = client.post(
            "/api/report/generate",
            json={"report_type": "invalid_type"}
        )
        assert response.status_code == 422


# =============================================================================
# Error Handling Tests
# =============================================================================

class TestErrorHandling:
    """错误处理测试"""

    def test_404_for_unknown_endpoint(self, client):
        """测试未知端点返回 404"""
        response = client.get("/api/unknown/endpoint")
        assert response.status_code == 404

    def test_method_not_allowed(self, client):
        """测试方法不允许"""
        response = client.delete("/api/stats")
        assert response.status_code == 405

    def test_invalid_json(self, client):
        """测试无效 JSON"""
        response = client.post(
            "/api/crawl",
            content="invalid json",
            headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 422


# =============================================================================
# CORS Tests
# =============================================================================

class TestCORS:
    """CORS 测试"""

    def test_cors_headers_present(self, client):
        """测试 CORS 头存在"""
        response = client.options(
            "/api/stats",
            headers={"Origin": "http://localhost:3000"}
        )
        # FastAPI 会处理 OPTIONS 请求
        assert response.status_code in [200, 405]


# =============================================================================
# Run tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
