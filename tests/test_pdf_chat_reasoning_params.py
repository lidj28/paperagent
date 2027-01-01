import pytest

from src.services.chat_generation import (
    ChatGenerationMixin,
    _build_chat_completions_reasoning_params,
    _should_use_responses_api,
)


def test_openai_response_fallback_uses_chat_completions_wire_format():
    params = _build_chat_completions_reasoning_params(
        provider_type="openai-response",
        model_id="gpt-5.2",
        reasoning_effort="high",
    )

    assert params == {"reasoning_effort": "high"}


@pytest.mark.parametrize(
    ("provider", "model", "effort", "expected"),
    [
        ("newapi", "gpt-6-luna", "high", "high"),
        ("openai", "gpt-6.3-astra", "low", "low"),
        ("openai-compatible", "gpt-5.5", "auto", "medium"),
        ("openai-chat", "o4-mini", "high", "high"),
        ("newapi", "GPT-6", "very_high", "high"),
    ],
)
def test_reasoning_effort_agrees_between_plain_pdf_and_tool_calls(provider, model, effort, expected):
    params = {"reasoning_effort": expected}
    assert _build_chat_completions_reasoning_params(provider, model, effort) == params
    assert ChatGenerationMixin()._build_reasoning_params(effort, provider, model) == params


@pytest.mark.parametrize("model", ["gpt-4o", "gpt-60-example", "ordinary"])
def test_non_reasoning_models_do_not_get_speculative_parameters(model):
    assert _build_chat_completions_reasoning_params("newapi", model, "high") == {}
    assert ChatGenerationMixin()._build_reasoning_params("high", "newapi", model) == {}


def test_build_chat_completions_reasoning_params_openrouter_uses_reasoning_object():
    params = _build_chat_completions_reasoning_params(
        provider_type="openrouter",
        model_id="gpt-5.2",
        reasoning_effort="medium",
    )

    assert params == {"reasoning": {"effort": "medium"}}


def test_build_chat_completions_reasoning_params_off_returns_empty():
    params = _build_chat_completions_reasoning_params(
        provider_type="openai",
        model_id="gpt-5.2",
        reasoning_effort="off",
    )

    assert params == {}


def test_should_use_responses_api_only_for_official_openai_hosts():
    assert _should_use_responses_api("openai-response", "https://api.openai.com/v1") is True
    assert _should_use_responses_api("openai-response", "https://ai.hybgzs.com/") is False
    assert _should_use_responses_api("openai", "https://api.openai.com/v1") is False
    assert _should_use_responses_api("openai-response", "notopenai.com") is False


def test_adapters_route_by_hostname_not_path_or_substring():
    from src.services.chat_generation import ChatGenerationMixin
    from src.services.llm import LLMService

    resolve = ChatGenerationMixin()._resolve_effective_provider_type
    assert resolve("openai", "https://proxy.test/api.openai.com", "o3") == "openai"
    assert (
        LLMService._effective_provider_type("openai", "openai-response", "https://notopenai.com")
        == "openai"
    )
    assert (
        LLMService._effective_provider_type("openai", "openai-response", "api.openai.com/v1")
        == "openai-response"
    )


def test_resolve_regenerate_reasoning_effort_prefers_request_and_updates_cache():
    from src.services.pdf_chat import _resolve_regenerate_reasoning_effort

    cache: dict[str, str] = {}
    effort = _resolve_regenerate_reasoning_effort(
        requested_effort="high",
        regenerate=False,
        cache_key="thread_1",
        last_efforts=cache,
    )

    assert effort == "high"
    assert cache["thread_1"] == "high"


def test_resolve_regenerate_reasoning_effort_uses_cache_on_regenerate():
    from src.services.pdf_chat import _resolve_regenerate_reasoning_effort

    cache = {"thread_1": "medium"}
    effort = _resolve_regenerate_reasoning_effort(
        requested_effort=None,
        regenerate=True,
        cache_key="thread_1",
        last_efforts=cache,
    )

    assert effort == "medium"


def test_explicit_off_clears_cached_effort_on_regenerate():
    from src.services.pdf_chat import _resolve_regenerate_reasoning_effort

    cache = {"thread": "high"}
    assert _resolve_regenerate_reasoning_effort("off", True, "thread", cache) is None
    assert not cache


def test_resolve_regenerate_reasoning_effort_ignores_off_and_no_regenerate():
    from src.services.pdf_chat import _resolve_regenerate_reasoning_effort

    cache: dict[str, str] = {}
    effort = _resolve_regenerate_reasoning_effort(
        requested_effort="off",
        regenerate=False,
        cache_key="thread_1",
        last_efforts=cache,
    )

    assert effort is None
    assert cache == {}
