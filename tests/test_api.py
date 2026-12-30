"""Web API Tests

Phase 4 质量保障：Web API 端点测试。

使用 FastAPI TestClient 测试所有 API 端点。
"""

import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def db(tmp_path, monkeypatch):
    """使用真实空库，隔离用户数据和服务单例。"""
    from src.services import agent_profile, database, paper_service

    isolated = database.DatabaseService(tmp_path / "api.db")
    monkeypatch.setattr(database, "_database", isolated)
    monkeypatch.setattr(paper_service, "_paper_service", None)
    monkeypatch.setattr(agent_profile, "_service", None)
    return isolated


@pytest.fixture
def client(db):
    from src.web.app import app

    return TestClient(app)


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

    def test_get_stats(self, client, db):
        assert db.add_paper({"id": "first", "title": "One"})
        data = client.get("/api/stats").json()
        assert data["total_papers"] == 1
        assert data["today_papers"] == 1

    def test_empty_stats(self, client):
        assert client.get("/api/stats").json()["total_papers"] == 0


class TestPapersAPI:
    def test_get_papers_list(self, client):
        data = client.get("/api/papers").json()
        assert data["papers"] == [] and data["total"] == data["offset"] == 0

    def test_get_papers_with_pagination(self, client, db):
        for i, (source, score) in enumerate(
            [
                ("arxiv", 8),
                ("arxiv", 9),
                ("arxiv", 2),
                ("dblp", 10),
            ]
        ):
            assert db.add_paper(
                {
                    "id": str(i),
                    "title": f"Test {i}",
                    "score": score,
                    "source": source,
                    "is_analyzed": True,
                    "created_at": f"2026-01-0{i + 1}",
                }
            )
        query = {"limit": 1, "filter": "score_gte:7,analyzed:true", "source": "arxiv"}
        for offset, expected in enumerate(["1", "0"]):
            data = client.get("/api/papers", params={**query, "offset": offset}).json()
            assert data["total"] == 2
            assert data["offset"] == offset
            assert [p["id"] for p in data["papers"]] == [expected]

    def test_status_and_topic_persist(self, client, db):
        for key, topic in [("alpha", "AI"), ("beta", "AI"), ("gamma", "AI Safety")]:
            assert db.add_paper({"id": key, "title": key, "topics": [topic]})
        assert db.update_paper_user_state("alpha", {"reading_status": "read"})
        for status, expected in [("unread", "beta"), ("read", "alpha")]:
            data = client.get(
                "/api/papers", params={"topic": "AI", "reading_status": status}
            ).json()
            assert data["total"] == 1
            assert data["papers"][0]["id"] == expected
            assert data["papers"][0]["reading_status"] == status

    def test_get_paper_not_found(self, client):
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
        with patch(
            "src.agents.crawlers.ArxivAdapter.discover", new_callable=AsyncMock, return_value=[]
        ) as fetch:
            response = client.post(
                "/api/crawl/manual", json={"sources": ["arxiv"], "maxResults": 10}
            )
            fetch.assert_awaited_once_with(
                keywords=[], categories=[], start=None, end=None, limit=10
            )
        assert response.status_code == 200
        events = [json.loads(s[6:]) for s in response.iter_lines() if s.startswith("data: ")]
        assert [e["type"] for e in events] == ["progress", "source_done", "done"]
        assert not events[-1]["errors"]

    def test_start_crawl_invalid_source(self, client):
        response = client.post("/api/crawl/manual", json={"sources": ["invalid_source"]})
        assert response.status_code in (400, 422)

    def test_get_crawler_status(self, client):
        assert client.get("/api/sources/health").json()["sources"]

    def test_empty_subscription(self, client):
        assert client.get("/api/subscriptions/no-such-subscription").status_code == 404


class TestSearchAPI:
    def test_search_papers_valid(self, client, db):
        assert db.add_paper({"id": "paper", "title": "Attention", "authors": ["Lee"]})
        assert db.add_paper({"id": "other", "title": "Control"})
        for query in ["Attention", "Lee"]:
            data = client.get("/api/papers", params={"search": query}).json()
            assert data["total"] == 1 and data["papers"][0]["id"] == "paper"

    def test_search_papers_empty_query(self, client, db):
        assert db.add_paper({"id": "first", "title": "One"})
        assert client.get("/api/papers?search=").json()["total"] == 1


class TestReportsAPI:
    def test_get_reports_list(self, client, db):
        assert db.add_paper({"id": "p", "title": "Example"})
        assert db.create_analysis_run("run", "p")
        data = client.get("/api/analysis/papers/p/runs").json()
        assert [run["id"] for run in data["runs"]] == ["run"]

    def test_completed_report(self, client, db):
        assert db.add_paper({"id": "p", "title": "Example"})
        assert db.create_analysis_run("run", "p")
        assert db.update_analysis_run("run", report={"text": "summary"}, status="done")
        data = client.get("/api/analysis/papers/p/report").json()
        assert data["report"] == {"text": "summary"}
        assert data["run_id"] == "run"

    def test_get_report_not_found(self, client):
        assert client.get("/api/analysis/papers/unknown/report").status_code == 404


class TestAgentsAPI:
    def test_get_agents_list(self, client):
        profiles = client.get("/api/agent-profiles").json()["profiles"]
        assert profiles
        assert all(set(p) == {"id", "name", "icon", "description", "complexity_level"} for p in profiles)

    def test_profile_defaults_remain_readable(self, client):
        profile = client.get("/api/agent-profiles").json()["profiles"][0]
        response = client.get(f"/api/agent-profiles/{profile['id']}/analysis-defaults")
        assert response.status_code == 200
        assert response.json()["defaults"]["budget"] > 0


class TestTaskAPI:
    def test_get_task_not_found(self, client):
        assert client.get("/api/analysis/runs/nonexistent").status_code == 404


# =============================================================================
# Settings API
# =============================================================================


class TestRetiredSettings:
    def test_no_management_routes_or_library_export(self, client, db):
        routes = {
            (route.path, method)
            for route in client.app.routes
            for method in getattr(route, "methods", ())
            if route.path in ("/api/settings", "/api/export") or route.path.startswith("/api/agent-profiles")
        }
        assert routes == {
            ("/api/agent-profiles", "GET"),
            ("/api/agent-profiles/{profile_id}/analysis-defaults", "GET"),
        }
        profiles = db.get_agent_profiles()
        prefs = db.general_settings()
        path = "/api/agent-profiles/" + profiles[0]["id"]
        for method, url in [
            ("GET", "/api/settings"), ("POST", "/api/settings"), ("GET", "/api/export"),
            ("POST", "/api/agent-profiles"), ("GET", path), ("PUT", path),
            ("DELETE", path), ("POST", path + "/duplicate"),
        ]:
            response = client.request(method, url, json={"name": "unwanted", "analysis_depth": "deep"})
            assert response.status_code in (404, 405), (method, url)
        assert db.get_agent_profiles() == profiles
        assert db.general_settings() == prefs


# =============================================================================
# Input Validation Tests (Phase 1)
# =============================================================================


class TestInputValidation:
    """输入验证测试（Phase 1 安全性）"""

    @pytest.mark.parametrize("limit", [-1, 0, 101])
    def test_crawl_request_validation(self, client, limit):
        with patch(
            "src.agents.crawlers.ArxivAdapter.discover", new_callable=AsyncMock, return_value=[]
        ) as fetch:
            response = client.post("/api/crawl/manual", json={"maxResults": limit})
            assert response.status_code == 422
            fetch.assert_not_awaited()

    @pytest.mark.parametrize("query", ["limit=-1", "offset=-1"])
    def test_search_request_validation(self, client, query):
        assert client.get(f"/api/papers?{query}").status_code == 422

    def test_report_request_validation(self, client):
        assert client.post("/api/analysis/runs", json={}).status_code == 422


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
            "/api/crawl/manual",
            content="invalid json",
            headers={"Content-Type": "application/json"},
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
            headers={"Origin": "http://localhost:5000", "Access-Control-Request-Method": "GET"},
        )
        assert response.headers["access-control-allow-origin"] == "http://localhost:5000"
        assert response.status_code == 200


# =============================================================================
# Run tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
