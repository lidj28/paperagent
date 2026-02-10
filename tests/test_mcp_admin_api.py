import pytest
from fastapi.testclient import TestClient

from src.services.mcp.config import MCPConfig, MCPServerConfig
from src.services.mcp.manager import MCPServerManager


@pytest.fixture
def client():
    from src.web.app import app
    return TestClient(app)


class TestMcpManagerSerialization:
    def test_list_servers_includes_http_fields(self):
        manager = MCPServerManager()
        manager._config = MCPConfig()
        manager._config.add_server(
            MCPServerConfig(
                name="remote-server",
                transport="sse",
                url="https://example.com/mcp",
                headers={"Authorization": "Bearer token"},
                timeout=30000,
                enabled=True,
            )
        )

        servers = manager.list_servers()
        assert servers[0]["url"] == "https://example.com/mcp"
        assert servers[0]["headers"] == {"Authorization": "Bearer token"}


class TestMcpAdminApi:
    def test_list_servers_converts_timeout_and_includes_tools(self, client, monkeypatch):
        class DummyManager:
            is_initialized = True

            def list_servers(self):
                return [
                    {
                        "name": "alpha",
                        "description": "Alpha server",
                        "command": "python",
                        "args": ["-m", "alpha"],
                        "env": {},
                        "transport": "stdio",
                        "enabled": True,
                        "auto_start": False,
                        "timeout": 30000,
                        "running": True,
                        "tools_count": 1,
                    },
                    {
                        "name": "beta",
                        "description": "Beta server",
                        "env": {},
                        "transport": "sse",
                        "url": "https://example.com/mcp",
                        "headers": {"Authorization": "Bearer token"},
                        "enabled": True,
                        "auto_start": False,
                        "timeout": 45000,
                        "running": True,
                        "tools_count": 2,
                    },
                ]

            def get_tools_for_server(self, name: str):
                if name == "alpha":
                    return [{"name": "mcp__alpha__toolOne", "description": "Tool One"}]
                return [{"name": "mcp__beta__toolTwo", "description": "Tool Two"}]

        manager = DummyManager()
        monkeypatch.setattr("src.web.mcp_routes.get_mcp_manager", lambda: manager)

        response = client.get("/api/mcp/servers")
        assert response.status_code == 200
        payload = response.json()

        servers = payload["servers"]
        assert servers[0]["timeout"] == 30
        assert servers[0]["tools"] == [{"name": "mcp__alpha__toolOne", "description": "Tool One"}]
        assert servers[1]["timeout"] == 45
        assert servers[1]["url"] == "https://example.com/mcp"
        assert servers[1]["headers"] == {"Authorization": "Bearer token"}

    def test_get_server_converts_timeout(self, client, monkeypatch):
        class DummyManager:
            is_initialized = True

            def get_server_status(self, name: str):
                if name != "beta":
                    return None
                return {
                    "name": "beta",
                    "description": "Beta server",
                    "env": {},
                    "transport": "sse",
                    "url": "https://example.com/mcp",
                    "headers": {"Authorization": "Bearer token"},
                    "enabled": True,
                    "auto_start": False,
                    "timeout": 45000,
                    "running": True,
                    "tools_count": 2,
                }

        monkeypatch.setattr("src.web.mcp_routes.get_mcp_manager", lambda: DummyManager())

        response = client.get("/api/mcp/servers/beta")
        assert response.status_code == 200
        payload = response.json()
        assert payload["timeout"] == 45
        assert payload["url"] == "https://example.com/mcp"
        assert payload["headers"] == {"Authorization": "Bearer token"}

    def test_permissions_endpoint_shape(self, client, monkeypatch):
        class DummyPermissionManager:
            def get_permissions_config(self):
                return {
                    "default": "auto",
                    "servers": {"alpha": {"toolOne": "ask"}},
                }

        monkeypatch.setattr(
            "src.web.mcp_routes.get_permission_manager",
            lambda: DummyPermissionManager(),
        )

        response = client.get("/api/mcp/permissions")
        assert response.status_code == 200
        payload = response.json()
        assert payload["default_permission"] == "auto"
        assert payload["server_permissions"] == {"alpha": {"toolOne": "ask"}}

    def test_call_tool_resolves_server_name_for_permissions(self, client, monkeypatch):
        captured = {}

        class DummyManager:
            is_initialized = True

            def list_servers(self):
                return [{"name": "my-server"}]

            async def call_tool(self, tool_name: str, arguments: dict):
                return {"ok": True}

        class DummyPermissionManager:
            def is_denied(self, server_name: str, tool_name: str):
                captured["server"] = server_name
                captured["tool"] = tool_name
                return False

            def requires_approval(self, server_name: str, tool_name: str):
                captured["server_requires"] = server_name
                captured["tool_requires"] = tool_name
                return False

        monkeypatch.setattr("src.web.mcp_routes.get_mcp_manager", lambda: DummyManager())
        monkeypatch.setattr(
            "src.web.mcp_routes.get_permission_manager",
            lambda: DummyPermissionManager(),
        )

        response = client.post(
            "/api/mcp/tools/mcp__myServer__doThing/call",
            json={"arguments": {"x": 1}},
        )
        assert response.status_code == 200
        assert response.json() == {"ok": True}
        assert captured["server"] == "my-server"
        assert captured["server_requires"] == "my-server"
