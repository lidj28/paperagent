"""Only report measurements that the running service can actually provide."""

import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient

from src.web.app import app


def test_system_and_dashboard_use_real_uptime():
    client = TestClient(app)
    system = client.get("/api/observability/system").json()
    assert set(system) == {"uptime_seconds"}
    assert system["uptime_seconds"] >= 0
    dashboard = client.get("/api/observability/dashboard").json()
    assert set(dashboard) == {"system", "timestamp"}
    assert dashboard["system"]["uptime_seconds"] >= system["uptime_seconds"]


def test_no_empty_workflow_or_agent_endpoints():
    paths = {route.path for route in app.routes if hasattr(route, "path")}
    assert "/ws/observability" not in paths
    assert {p for p in paths if p.startswith("/api/observability/")} == {
        "/api/observability/dashboard",
        "/api/observability/system",
    }


def test_metrics_reports_missing_optional_dependency(monkeypatch):
    monkeypatch.setitem(sys.modules, "prometheus_client", None)
    assert TestClient(app).get("/metrics").status_code == 503


def test_metrics_serves_the_registered_collectors(monkeypatch):
    content = b'python_info{implementation="CPython"} 1.0\n'
    mime = "text/plain; version=0.0.4; charset=utf-8"
    collector = SimpleNamespace(generate_latest=lambda: content, CONTENT_TYPE_LATEST=mime)
    monkeypatch.setitem(sys.modules, "prometheus_client", collector)
    response = TestClient(app).get("/metrics")
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == mime
