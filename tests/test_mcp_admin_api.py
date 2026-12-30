import pytest
from fastapi.testclient import TestClient

from src.services.mcp.config import MCPConfig, MCPServerConfig
from src.services.mcp.manager import MCPServerManager


@pytest.fixture
def client():
    from src.web.app import app
    return TestClient(app)


class TestMcpSettings:
    def test_packaged_settings_use_writable_data_directory(self, tmp_path, monkeypatch):
        from types import SimpleNamespace

        import src.config as app_config
        from src.services.mcp import config, permissions

        install = tmp_path / "install" / "_internal"
        home = tmp_path / "user-data"
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(config, "__file__", str(install / "src/services/mcp/config.py"))
        monkeypatch.setattr(app_config, "_settings", SimpleNamespace(data_dir=home))
        monkeypatch.setattr(config, "_mcp_settings", None)
        servers = MCPConfig.load()
        servers.add_server(MCPServerConfig(name="local", command="example", enabled=False))
        servers.save()
        config.MCPSettings(auto_start_enabled=False).save()
        manager = permissions.MCPPermissionManager()
        manager.set_tool_permission("local", "read", permissions.ToolPermission.DENY)
        assert {p.name for p in home.iterdir()} == {
            "mcp.json", "mcp_settings.json", "mcp_permissions.json",
        }
        assert MCPConfig.load().get_server("local").enabled is False
        assert config.MCPSettings.load().auto_start_enabled is False
        assert permissions.MCPPermissionManager().get_tool_permission(
            "local", "read"
        ) == permissions.ToolPermission.DENY
        assert not (install / "data").exists()
        assert not (tmp_path / "data").exists()

    @pytest.fixture
    def isolated_settings(self, tmp_path, monkeypatch):
        from src.services.mcp import config, permissions

        path = tmp_path / "mcp_settings.json"
        path.write_text(
            '{"trustMode":"never","autoStartEnabled":false,"maxConcurrentCalls":4,"cacheTTL":5}',
            encoding="utf-8",
        )
        settings = config.MCPSettings.load(path)
        monkeypatch.setattr(config, "_mcp_settings", settings)
        manager = permissions.MCPPermissionManager(tmp_path / "permissions.json")
        monkeypatch.setattr(permissions, "_permission_manager", manager)
        return path, manager

    def test_legacy_file_loads_but_retired_keys_cannot_be_saved(self, client, isolated_settings):
        path, _ = isolated_settings
        original = path.read_bytes()
        assert client.get("/api/mcp/settings").json() == {"trustMode": "never", "autoStartEnabled": False}
        for key in ("maxConcurrentCalls", "cacheTTL", "trustedServers", "defaultTimeout"):
            response = client.post("/api/mcp/settings", json={key: 5, "autoStartEnabled": True})
            assert response.status_code == 422
        assert path.read_bytes() == original
        assert client.get("/api/mcp/settings").json()["autoStartEnabled"] is False

    def test_update_and_reset_apply_to_running_manager_and_disk(self, client, isolated_settings):
        from src.services.mcp.config import MCPSettings
        from src.services.mcp.permissions import ToolPermission

        path, manager = isolated_settings
        assert manager.get_tool_permission("demo", "list") == ToolPermission.DENY
        saved = client.post("/api/mcp/settings", json={"trustMode": "always"}).json()["settings"]
        assert saved == {"trustMode": "always", "autoStartEnabled": False}
        assert manager.get_tool_permission("demo", "list") == ToolPermission.AUTO
        assert MCPSettings.load(path).to_dict() == saved
        response = client.post("/api/mcp/settings/reset")
        assert response.json()["settings"] == {"trustMode": "prompt", "autoStartEnabled": True}
        assert manager.get_tool_permission("demo", "list") == ToolPermission.ASK_FIRST
        assert MCPSettings.load(path).to_dict() == response.json()["settings"]

    @pytest.mark.asyncio
    async def test_auto_start_switch_controls_next_initialization(self, client, isolated_settings, tmp_path, monkeypatch):
        from unittest.mock import AsyncMock

        path = tmp_path / "servers.json"
        servers = MCPConfig()
        servers.add_server(MCPServerConfig(name="selected", command="demo", auto_start=True))
        servers.add_server(MCPServerConfig(name="manual", command="demo", auto_start=False))
        servers.save(path)
        for enabled in (False, True, False):
            response = client.post("/api/mcp/settings", json={"autoStartEnabled": enabled})
            assert response.status_code == 200
            manager = MCPServerManager(path)
            start = AsyncMock()
            monkeypatch.setattr(manager, "_auto_start_servers", start)
            await manager.initialize()
            if enabled:
                await manager._auto_start_task
                start.assert_awaited_once_with(["selected"])
            else:
                start.assert_not_called()

    def test_save_failure_keeps_live_permissions_and_settings(self, client, isolated_settings, monkeypatch):
        from src.services.mcp.permissions import ToolPermission

        def fail_write(data, file, **kwargs):
            file.write("{")
            raise OSError("read-only")

        path, manager = isolated_settings
        original = path.read_bytes()
        monkeypatch.setattr("src.services.mcp.config.json.dump", fail_write)
        response = client.post("/api/mcp/settings", json={"trustMode": "always", "autoStartEnabled": True})
        assert response.status_code == 500
        assert path.read_bytes() == original
        assert manager.get_tool_permission("demo", "list") == ToolPermission.DENY
        assert client.get("/api/mcp/settings").json() == {"trustMode": "never", "autoStartEnabled": False}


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
