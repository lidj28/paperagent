import pytest


def test_build_chat_completions_reasoning_params_openai_response_uses_camel_case():
    from src.services.pdf_chat import _build_chat_completions_reasoning_params

    params = _build_chat_completions_reasoning_params(
        provider_type="openai-response",
        model_id="gpt-5.2",
        reasoning_effort="high",
    )

    assert params == {"reasoningEffort": "high"}


def test_build_chat_completions_reasoning_params_openrouter_uses_reasoning_object():
    from src.services.pdf_chat import _build_chat_completions_reasoning_params

    params = _build_chat_completions_reasoning_params(
        provider_type="openrouter",
        model_id="gpt-5.2",
        reasoning_effort="medium",
    )

    assert params == {"reasoning": {"effort": "medium"}}


def test_build_chat_completions_reasoning_params_off_returns_empty():
    from src.services.pdf_chat import _build_chat_completions_reasoning_params

    params = _build_chat_completions_reasoning_params(
        provider_type="openai",
        model_id="gpt-5.2",
        reasoning_effort="off",
    )

    assert params == {}


def test_should_use_responses_api_only_for_official_openai_hosts():
    from src.services.pdf_chat import _should_use_responses_api

    assert _should_use_responses_api("openai-response", "https://api.openai.com/v1") is True
    assert _should_use_responses_api("openai-response", "https://ai.hybgzs.com/") is False
    assert _should_use_responses_api("openai", "https://api.openai.com/v1") is False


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
