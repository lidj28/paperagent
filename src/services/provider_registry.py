"""LLM Provider Registry - manage external providers and model discovery."""
from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
from pydantic import BaseModel, Field, ConfigDict

from src.config import get_settings

logger = logging.getLogger(__name__)


# =============================================================================
# Error Sanitization
# =============================================================================

# Patterns to sanitize from error messages
_SENSITIVE_PATTERNS = [
    # Gemini API key in URL: key=AIza...
    (re.compile(r'\bkey=[A-Za-z0-9_-]{20,}'), 'key=***'),
    # Bearer token
    (re.compile(r'Bearer\s+[A-Za-z0-9._-]+', re.IGNORECASE), 'Bearer ***'),
    # API keys in various formats
    (re.compile(r'(api[_-]?key|apikey|secret|token|password)[=:]\s*["\']?[A-Za-z0-9_-]{10,}["\']?', re.IGNORECASE), r'\1=***'),
    # sk- prefix keys (OpenAI style)
    (re.compile(r'\bsk-[A-Za-z0-9]{20,}'), 'sk-***'),
    # Anthropic API key format
    (re.compile(r'\bsk-ant-[A-Za-z0-9-]{20,}'), 'sk-ant-***'),
]


def sanitize_error(error_msg: str) -> str:
    """Sanitize sensitive information from error messages.

    Removes API keys, tokens, and other sensitive data from error strings
    to prevent accidental leakage in logs or API responses.
    """
    result = error_msg
    for pattern, replacement in _SENSITIVE_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class ProviderType(str, Enum):
    OPENAI = "openai"
    OPENAI_RESPONSES = "openai-response"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    OPENAI_IMAGE = "openai-image"
    JINA_RERANK = "jina-rerank"


class ModelCapabilities(BaseModel):
    text: bool = True
    stream: bool = True
    vision: bool = False

    model_config = ConfigDict(populate_by_name=True)


class ProviderModel(BaseModel):
    id: str
    name: str
    endpoint_type: Optional[str] = Field(default=None, alias="endpointType")
    context_length: int = Field(default=0, alias="contextLength")
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)

    model_config = ConfigDict(populate_by_name=True)


class ProviderConfig(BaseModel):
    id: str
    name: str
    type: ProviderType
    api_host: str = Field(alias="apiHost")
    api_key: str = Field(alias="apiKey")
    models: list[ProviderModel] = Field(default_factory=list)
    enabled: bool = True
    default_model: Optional[str] = Field(default=None, alias="defaultModel")
    created_at: str = Field(alias="createdAt")
    updated_at: str = Field(alias="updatedAt")

    model_config = ConfigDict(populate_by_name=True)

    def to_public(self) -> dict[str, Any]:
        data = self.model_dump(by_alias=True)
        data.pop("apiKey", None)
        data["hasApiKey"] = bool(self.api_key)
        return data


class ProviderCreateRequest(BaseModel):
    name: str
    type: ProviderType
    api_host: str = Field(alias="apiHost")
    api_key: str = Field(alias="apiKey")
    enabled: bool = True
    default_model: Optional[str] = Field(default=None, alias="defaultModel")

    model_config = ConfigDict(populate_by_name=True)


class ProviderUpdateRequest(BaseModel):
    name: Optional[str] = None
    api_host: Optional[str] = Field(default=None, alias="apiHost")
    api_key: Optional[str] = Field(default=None, alias="apiKey")
    enabled: Optional[bool] = None
    default_model: Optional[str] = Field(default=None, alias="defaultModel")
    models: Optional[list[ProviderModel]] = None

    model_config = ConfigDict(populate_by_name=True)


@dataclass
class ProviderTestResult:
    success: bool
    error: Optional[str] = None
    models: list[ProviderModel] | None = None


class ProviderRegistry:
    """Manage provider configs and model discovery."""

    def __init__(
        self,
        storage_path: Optional[Path] = None,
        http_client_factory: Optional[Callable[[], httpx.AsyncClient]] = None,
    ) -> None:
        settings = get_settings()
        self.storage_path = storage_path or (settings.data_dir / "providers.json")
        self._providers: dict[str, ProviderConfig] = {}
        self._default_provider: Optional[str] = None
        self._http_client_factory = http_client_factory or httpx.AsyncClient
        self._load()

    def list_providers(self) -> list[ProviderConfig]:
        return list(self._providers.values())

    def get_provider(self, provider_id: str) -> Optional[ProviderConfig]:
        return self._providers.get(provider_id)

    def add_provider(self, request: ProviderCreateRequest) -> ProviderConfig:
        provider_id = uuid.uuid4().hex[:8]
        now = datetime.utcnow().isoformat()
        provider = ProviderConfig(
            id=provider_id,
            name=request.name,
            type=request.type,
            apiHost=request.api_host,
            apiKey=request.api_key,
            enabled=request.enabled,
            defaultModel=request.default_model,
            createdAt=now,
            updatedAt=now,
        )
        self._providers[provider_id] = provider
        if self._default_provider is None:
            self._default_provider = provider_id
        self._save()
        return provider

    def update_provider(self, provider_id: str, request: ProviderUpdateRequest) -> ProviderConfig:
        provider = self._providers.get(provider_id)
        if not provider:
            raise KeyError(provider_id)

        updated = provider.model_copy(deep=True)
        if request.name is not None:
            updated.name = request.name
        if request.api_host is not None:
            updated.api_host = request.api_host
        if request.api_key is not None:
            updated.api_key = request.api_key
        if request.enabled is not None:
            updated.enabled = request.enabled
        if request.default_model is not None:
            updated.default_model = request.default_model
        if request.models is not None:
            updated.models = request.models
        updated.updated_at = datetime.utcnow().isoformat()

        self._providers[provider_id] = updated
        self._save()
        return updated

    def delete_provider(self, provider_id: str) -> bool:
        if provider_id in self._providers:
            del self._providers[provider_id]
            if self._default_provider == provider_id:
                self._default_provider = None
            self._save()
            return True
        return False

    def get_default_provider_id(self) -> Optional[str]:
        """Get the current default provider ID."""
        return self._default_provider

    def set_default_provider(self, provider_id: str) -> None:
        """Set the default provider by ID.

        Args:
            provider_id: The provider ID to set as default

        Raises:
            KeyError: If the provider does not exist
        """
        if provider_id not in self._providers:
            raise KeyError(provider_id)
        self._default_provider = provider_id
        self._save()

    async def refresh_models(self, provider_id: str) -> list[ProviderModel]:
        provider = self._providers.get(provider_id)
        if not provider:
            raise KeyError(provider_id)

        models = await self._fetch_models(provider)
        provider.models = models
        provider.updated_at = datetime.utcnow().isoformat()
        self._providers[provider_id] = provider
        self._save()
        return models

    async def test_provider(self, provider_id: str) -> ProviderTestResult:
        # Check if provider exists first
        if provider_id not in self._providers:
            raise KeyError(provider_id)

        try:
            models = await self.refresh_models(provider_id)
            return ProviderTestResult(success=True, models=models)
        except KeyError:
            raise  # Re-raise KeyError for missing provider
        except Exception as exc:
            return ProviderTestResult(success=False, error=sanitize_error(str(exc)))

    def _load(self) -> None:
        if not self.storage_path.exists():
            return

        try:
            data = json.loads(self.storage_path.read_text(encoding="utf-8"))
            self._default_provider = data.get("default_provider")
            providers = data.get("providers", [])
            for item in providers:
                provider = ProviderConfig.model_validate(item)
                self._providers[provider.id] = provider
        except Exception as exc:
            logger.warning(f"Failed to load providers: {exc}")

    def _save(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "default_provider": self._default_provider,
            "providers": [p.model_dump(by_alias=True) for p in self._providers.values()],
        }
        self.storage_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _build_models_url(self, provider: ProviderConfig) -> tuple[str, dict[str, str], dict[str, str]]:
        base = provider.api_host.rstrip("/")
        headers: dict[str, str] = {}
        params: dict[str, str] = {}

        if provider.type in {
            ProviderType.OPENAI,
            ProviderType.OPENAI_RESPONSES,
            ProviderType.OPENAI_IMAGE,
            ProviderType.JINA_RERANK,
        }:
            if not base.endswith("/v1"):
                base = f"{base}/v1"
            headers["Authorization"] = f"Bearer {provider.api_key}"
            return f"{base}/models", headers, params

        if provider.type == ProviderType.ANTHROPIC:
            if not base.endswith("/v1"):
                base = f"{base}/v1"
            headers["x-api-key"] = provider.api_key
            headers["anthropic-version"] = "2023-06-01"
            return f"{base}/models", headers, params

        if provider.type == ProviderType.GEMINI:
            if not (base.endswith("/v1") or base.endswith("/v1beta")):
                base = f"{base}/v1beta"
            params["key"] = provider.api_key
            return f"{base}/models", headers, params

        return f"{base}/models", headers, params

    async def _fetch_models(self, provider: ProviderConfig) -> list[ProviderModel]:
        url, headers, params = self._build_models_url(provider)

        async with self._http_client_factory() as client:
            response = await client.get(url, headers=headers, params=params, timeout=30)
            response.raise_for_status()
            payload = response.json()

        raw_models = payload.get("data") or payload.get("models") or []
        models: list[ProviderModel] = []
        for item in raw_models:
            model_id = item.get("id") or item.get("name") or item.get("model")
            if not model_id:
                continue
            if isinstance(model_id, str) and model_id.startswith("models/"):
                model_id = model_id.split("/", 1)[1]
            display_name = item.get("display_name") or item.get("displayName") or model_id
            models.append(
                ProviderModel(
                    id=model_id,
                    name=display_name,
                    endpointType=provider.type.value,
                    contextLength=0,
                    capabilities=self._default_capabilities(provider.type),
                )
            )
        return models

    def _default_capabilities(self, provider_type: ProviderType) -> ModelCapabilities:
        if provider_type == ProviderType.OPENAI_IMAGE:
            return ModelCapabilities(text=False, stream=False, vision=True)
        if provider_type == ProviderType.JINA_RERANK:
            return ModelCapabilities(text=False, stream=False, vision=False)
        return ModelCapabilities(text=True, stream=True, vision=False)


_provider_registry: Optional[ProviderRegistry] = None


def get_provider_registry() -> ProviderRegistry:
    global _provider_registry
    if _provider_registry is None:
        _provider_registry = ProviderRegistry()
    return _provider_registry
