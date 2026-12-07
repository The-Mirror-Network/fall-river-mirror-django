"""Unit tests for Gemini explicit-cache capability helpers."""

from app.agent_kit.utility_classes.llm_text_query import (
    gemini_supports_explicit_cache,
    is_gemini_cache_too_small_error,
    is_gemini_explicit_cache_unsupported_error,
    should_inline_gemini_transcript,
)


def test_gemini_4_models_skip_explicit_cache() -> None:
    assert gemini_supports_explicit_cache("gemini-4-neon") is False
    assert gemini_supports_explicit_cache("gemini-4-carbon") is False
    assert gemini_supports_explicit_cache("gemini-4-hydrogen") is False


def test_gemini_3_and_2_5_still_support_explicit_cache() -> None:
    assert gemini_supports_explicit_cache("gemini-3.5-flash-lite") is True
    assert gemini_supports_explicit_cache("gemini-3-flash-preview") is True
    assert gemini_supports_explicit_cache("gemini-2.5-pro") is True
    assert gemini_supports_explicit_cache(None) is True


def test_cache_too_small_detection() -> None:
    assert is_gemini_cache_too_small_error("Cached content is too small") is True
    assert is_gemini_cache_too_small_error("other failure") is False
    assert is_gemini_cache_too_small_error(None) is False


def test_explicit_cache_unsupported_detection() -> None:
    assert (
        is_gemini_explicit_cache_unsupported_error(
            "Explicit caching is not supported for this model"
        )
        is True
    )
    assert (
        is_gemini_explicit_cache_unsupported_error(
            "CachedContent is not supported on gemini-4-neon"
        )
        is True
    )
    assert is_gemini_explicit_cache_unsupported_error("Cached content is too small") is False


def test_should_inline_covers_both_fallback_reasons() -> None:
    assert should_inline_gemini_transcript("Cached content is too small") is True
    assert (
        should_inline_gemini_transcript("does not support caching for this model") is True
    )
    assert should_inline_gemini_transcript("rate limit exceeded") is False
