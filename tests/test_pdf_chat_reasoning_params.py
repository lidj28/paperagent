from src.services.chat_generation import (
    _build_chat_completions_reasoning_params,
    _should_use_responses_api,
)


def test_build_chat_completions_reasoning_params_openai_response_uses_camel_case():
    params = _build_chat_completions_reasoning_params(
        provider_type="openai-response",
        model_id="gpt-5.2",
        reasoning_effort="high",
    )

    assert params == {"reasoningEffort": "high"}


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
