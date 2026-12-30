"""No real endpoint or token is needed to check the local streaming client."""

import ssl

import httpx
import pytest

from src.services.llm_adapters import OpenAIChatAdapter


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("http://127.0.0.1:8788/v1", True),
        ("http://localhost:8788/v1", True),
        ("http://[::1]:8788/v1", True),
        ("https://localhost/v1", False),
        ("https://api.example.org/v1", False),
        ("http://localhost.example.org/v1", False),
        ("http://127.0.0.1@example.org/v1", False),
        ("http://example.org/v1/localhost", False),
    ],
)
def test_plain_loopback_avoids_proxy_and_ca_loading(monkeypatch, url, local):
    calls = []

    def client(**options):
        calls.append(options)
        return object()

    monkeypatch.setattr(httpx, "AsyncClient", client)
    gateway = OpenAIChatAdapter(api_key="example", base_url=url)
    assert gateway._get_http_client() is gateway._get_http_client()
    assert len(calls) == 1
    config = calls[0]
    assert config["headers"]["Authorization"] == "Bearer example"
    if local:
        assert config.get("trust_env") is False
        assert isinstance(config["verify"], ssl.SSLContext)
        assert config["verify"].verify_mode == ssl.CERT_REQUIRED
        assert config["verify"].check_hostname
    else:
        assert config.get("trust_env", True) is True
        assert config.get("verify", True) is True
