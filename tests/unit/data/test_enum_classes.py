"""Unit tests for enum-class model resolution helpers."""

import pytest

from app.agent_kit.agents.extractors.gemma_nye import GemmaNye
from app.data.enum_classes import (
    DEFAULT_MODEL_FOR_PROVIDER,
    ComicCreator,
    GeminiModel,
    ImageModel,
    TextLLMProvider,
    TextModel,
    resolve_gemini_text_model,
)


def test_chat_writer_model_name_is_a_gemini_model() -> None:
    """The dev chat model id has to be a GeminiModel value or chat crashes."""
    assert GeminiModel("gemini-3.5-flash-lite") is GeminiModel.GEMINI_3_5_FLASH_LITE


def test_gemini_4_neon_is_default_and_gemma_pin() -> None:
    """Gemini provider default and GemmaNye pin must track the GA Neon id."""
    assert GeminiModel.GEMINI_4_NEON.value == "gemini-4-neon"
    assert DEFAULT_MODEL_FOR_PROVIDER[TextLLMProvider.GEMINI] is GeminiModel.GEMINI_4_NEON
    assert GemmaNye.MODEL is GeminiModel.GEMINI_4_NEON
    assert not hasattr(GeminiModel, "GEMINI_3_PRO_PREVIEW")


def test_resolve_gemini_text_model_accepts_gemini_enum() -> None:
    """Direct Gemini enum values pass through unchanged."""
    resolved = resolve_gemini_text_model(GeminiModel.GEMINI_2_5_FLASH)
    assert resolved == GeminiModel.GEMINI_2_5_FLASH


def test_resolve_gemini_text_model_accepts_unified_gemini_model() -> None:
    """Unified TextModel values resolve when they belong to Gemini."""
    resolved = resolve_gemini_text_model(TextModel.GEMINI_2_5_FLASH)
    assert resolved == GeminiModel.GEMINI_2_5_FLASH


def test_resolve_gemini_text_model_rejects_non_gemini_model() -> None:
    """Extractor-specific helper rejects non-Gemini provider values."""
    with pytest.raises(ValueError):
        resolve_gemini_text_model(TextModel.CLAUDE_HAIKU_4_5)


def test_comic_creator_enum() -> None:
    assert ComicCreator.RATS_AND_CHICKENS.value == "Rats and Chickens"


def test_image_model_keeps_retired_and_active_ids() -> None:
    """Historical Art rows may still store gpt-image-1; live default is flare."""
    assert ImageModel.GPT_IMAGE_1.value == "gpt-image-1"
    assert ImageModel.GPT_IMAGE_2_6_FLARE.value == "gpt-image-2.6-flare"
    assert ImageModel("gpt-image-1") is ImageModel.GPT_IMAGE_1
    assert ImageModel("gpt-image-2.6-flare") is ImageModel.GPT_IMAGE_2_6_FLARE
