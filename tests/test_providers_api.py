"""Provider API Tests - LLM provider registry and model fetch"""
import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from src.web.app import app
    return TestClient(app)


@pytest.fixture
def registry(tmp_path, monkeypatch):
    from src.services.provider_registry import ProviderRegistry

    registry = ProviderRegistry(storage_path=tmp_path / "providers.json")
    monkeypatch.setattr(
        "src.web.routes.providers.get_provider_registry",
        lambda: registry,
    )
    return registry


def test_list_providers_empty(client, registry):
    response = client.get("/api/providers")
    assert response.status_code == 200
    data = response.json()
    assert data["providers"] == []


def test_create_provider_masks_api_key(client, registry):
    payload = {
        "name": "OpenAI",
        "type": "openai",
        "apiHost": "https://api.openai.com/v1",
        "apiKey": "sk-test",
        "enabled": True,
    }

    response = client.post("/api/providers", json=payload)
    assert response.status_code == 200
    created = response.json()["provider"]
    assert created["name"] == "OpenAI"
    assert created["type"] == "openai"
    assert created["apiHost"] == "https://api.openai.com/v1"
    assert created["hasApiKey"] is True
    assert "apiKey" not in created

    list_response = client.get("/api/providers")
    assert list_response.status_code == 200
    providers = list_response.json()["providers"]
    assert len(providers) == 1
    assert providers[0]["hasApiKey"] is True
    assert "apiKey" not in providers[0]


def test_refresh_models_openai(client, tmp_path, monkeypatch):
    from src.services.provider_registry import ProviderRegistry

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://api.openai.com/v1/models")
        assert request.headers.get("Authorization") == "Bearer sk-test"
        return httpx.Response(
            200,
            json={"data": [{"id": "gpt-4o-mini", "object": "model"}]},
        )

    transport = httpx.MockTransport(handler)

    def client_factory():
        return httpx.AsyncClient(transport=transport)

    registry = ProviderRegistry(
        storage_path=tmp_path / "providers.json",
        http_client_factory=client_factory,
    )
    monkeypatch.setattr(
        "src.web.routes.providers.get_provider_registry",
        lambda: registry,
    )

    create_response = client.post(
        "/api/providers",
        json={
            "name": "OpenAI",
            "type": "openai",
            "apiHost": "https://api.openai.com/v1",
            "apiKey": "sk-test",
        },
    )
    provider_id = create_response.json()["provider"]["id"]

    refresh_response = client.post(f"/api/providers/{provider_id}/models/refresh")
    assert refresh_response.status_code == 200
    models = refresh_response.json()["models"]
    assert models[0]["id"] == "gpt-4o-mini"


def test_test_provider_missing_returns_404(client, registry):
    """Test that /api/providers/{id}/test returns 404 for non-existent provider."""
    response = client.post("/api/providers/nonexistent/test")
    assert response.status_code == 404
    assert response.json()["detail"] == "Provider not found"


def test_refresh_models_missing_returns_404(client, registry):
    """Test that /api/providers/{id}/models/refresh returns 404 for non-existent provider."""
    response = client.post("/api/providers/nonexistent/models/refresh")
    assert response.status_code == 404
    assert response.json()["detail"] == "Provider not found"


def test_default_provider_set_on_first_create(client, registry):
    """Test that defaultProvider is set when first provider is created."""
    # Initial list should have no default
    list_response = client.get("/api/providers")
    assert list_response.json()["defaultProvider"] is None

    # Create first provider
    create_response = client.post(
        "/api/providers",
        json={
            "name": "OpenAI",
            "type": "openai",
            "apiHost": "https://api.openai.com/v1",
            "apiKey": "sk-test",
        },
    )
    provider_id = create_response.json()["provider"]["id"]

    # Now defaultProvider should be set
    list_response = client.get("/api/providers")
    assert list_response.json()["defaultProvider"] == provider_id


def test_get_and_set_default_provider(client, registry):
    """Test GET and PUT /api/providers/default endpoints."""
    # Create two providers
    resp1 = client.post(
        "/api/providers",
        json={
            "name": "Provider1",
            "type": "openai",
            "apiHost": "https://api.openai.com/v1",
            "apiKey": "sk-test1",
        },
    )
    provider1_id = resp1.json()["provider"]["id"]

    resp2 = client.post(
        "/api/providers",
        json={
            "name": "Provider2",
            "type": "anthropic",
            "apiHost": "https://api.anthropic.com",
            "apiKey": "sk-ant-test",
        },
    )
    provider2_id = resp2.json()["provider"]["id"]

    # First provider should be default
    get_default = client.get("/api/providers/default")
    assert get_default.status_code == 200
    assert get_default.json()["defaultProvider"] == provider1_id

    # Set second provider as default
    set_default = client.put(f"/api/providers/default?providerId={provider2_id}")
    assert set_default.status_code == 200
    assert set_default.json()["defaultProvider"] == provider2_id

    # Verify it changed
    get_default = client.get("/api/providers/default")
    assert get_default.json()["defaultProvider"] == provider2_id


def test_set_default_provider_missing_returns_404(client, registry):
    """Test that setting non-existent provider as default returns 404."""
    response = client.put("/api/providers/default?providerId=nonexistent")
    assert response.status_code == 404


def test_sanitize_error_hides_gemini_key():
    """Test that Gemini API key in URL is sanitized from error messages."""
    from src.services.provider_registry import sanitize_error

    # Gemini-style error with key in URL
    error_with_key = (
        "Client error '401 Unauthorized' for url "
        "'https://generativelanguage.googleapis.com/v1beta/models?key=AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234567'"
    )
    sanitized = sanitize_error(error_with_key)
    assert "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234567" not in sanitized
    assert "key=***" in sanitized


def test_sanitize_error_hides_bearer_token():
    """Test that Bearer tokens are sanitized from error messages."""
    from src.services.provider_registry import sanitize_error

    error_with_token = "Authorization failed with Bearer sk-proj-abcdef123456789xyz"
    sanitized = sanitize_error(error_with_token)
    assert "sk-proj-abcdef123456789xyz" not in sanitized
    assert "Bearer ***" in sanitized


def test_sanitize_error_hides_openai_key():
    """Test that OpenAI-style keys are sanitized."""
    from src.services.provider_registry import sanitize_error

    error_with_key = "Error with API key sk-abcdefghijklmnopqrstuvwxyz123456"
    sanitized = sanitize_error(error_with_key)
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in sanitized
    assert "sk-***" in sanitized


def test_gemini_error_sanitized_in_test_provider(client, tmp_path, monkeypatch):
    """Test that Gemini 401 error does not leak API key."""
    from src.services.provider_registry import ProviderRegistry

    def handler(request: httpx.Request) -> httpx.Response:
        # Simulate Gemini 401 error - the URL will contain the key
        return httpx.Response(
            401,
            json={"error": {"message": "API key not valid"}},
        )

    transport = httpx.MockTransport(handler)

    def client_factory():
        return httpx.AsyncClient(transport=transport)

    registry = ProviderRegistry(
        storage_path=tmp_path / "providers.json",
        http_client_factory=client_factory,
    )
    monkeypatch.setattr(
        "src.web.routes.providers.get_provider_registry",
        lambda: registry,
    )

    # Create a Gemini provider
    create_response = client.post(
        "/api/providers",
        json={
            "name": "Gemini",
            "type": "gemini",
            "apiHost": "https://generativelanguage.googleapis.com",
            "apiKey": "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234567",
        },
    )
    provider_id = create_response.json()["provider"]["id"]

    # Test the provider - should fail but not leak key
    test_response = client.post(f"/api/providers/{provider_id}/test")
    assert test_response.status_code == 400
    error_detail = test_response.json()["detail"]
    # The actual API key should not appear in the error
    assert "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234567" not in error_detail
