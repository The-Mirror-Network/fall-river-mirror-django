"""Unit tests for RatsAndChickensCreator (no DB)."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.responses import JSONResponse

from app.agent_kit.agents.comic_creators import (
    ComicGenerationError,
    RatsAndChickensCreator,
    get_comic_creator,
)
from app.agent_kit.agents.comic_creators.schemas import ComicPanel, ComicStrip, StorylinePlan
from app.data.enum_classes import ComicCreator


def test_identity_and_profile():
    creator = RatsAndChickensCreator()
    assert creator.FULL_NAME == "Walt Medeiros"
    assert creator.SERIES_SLUG == "rats-and-chickens"
    assert creator.PANEL_COUNT == 4
    assert "rats and chickens" in creator.get_bio().lower()
    assert "anchors" in creator.get_description().lower()
    ctx = creator.load_context()
    assert "backyard" in ctx.lower() or "rats and chickens" in ctx.lower()
    profile = creator.get_full_profile()
    assert profile["series_slug"] == "rats-and-chickens"
    assert profile["panel_count"] == 4
    assert profile["artist"] == "Walt Medeiros"


def test_singleton():
    assert RatsAndChickensCreator() is RatsAndChickensCreator()


def test_registry():
    assert isinstance(get_comic_creator("rats-and-chickens"), RatsAndChickensCreator)
    assert isinstance(
        get_comic_creator(ComicCreator.RATS_AND_CHICKENS), RatsAndChickensCreator
    )
    with pytest.raises(KeyError):
        get_comic_creator("unknown-series")


def test_cast_hook_absent_and_present(tmp_path):
    creator = RatsAndChickensCreator()
    assert creator._load_cast_text() == ""
    bases = creator._context_search_bases()
    assert bases
    cast_dir = os.path.join(bases[0], "characters")
    os.makedirs(cast_dir, exist_ok=True)
    cast_path = os.path.join(cast_dir, "rats_and_chickens_cast.md")
    wrote = False
    try:
        with open(cast_path, "w", encoding="utf-8") as f:
            f.write("Skate Rat: rides a tiny board.\n")
        wrote = True
        assert "Skate Rat" in creator.load_context()
        rendered = creator._render_user_prompt(
            "script",
            chosen="x",
            tone="goofy",
            narrative="n",
            storylines="",
            cast=creator._load_cast_text(),
        )
        assert "Skate Rat" in rendered
    finally:
        if wrote and os.path.exists(cast_path):
            os.remove(cast_path)


def test_prompt_files_exist_and_literal_replace():
    creator = RatsAndChickensCreator()
    for step in ("storyline", "script", "revise", "legacy_script"):
        assert creator.get_system_instruction(step)
        assert creator.get_user_prompt_template(step)
    # Literal replace must not choke on braces in values.
    rendered = creator._render_user_prompt(
        "storyline",
        anchors="Meeting {note} with } braces",
    )
    assert "{note}" not in rendered or "Meeting {note}" in rendered
    assert "Meeting {note} with } braces" in rendered


def test_parsers_caps_and_bubbles():
    creator = RatsAndChickensCreator()
    assert creator._parse_json_dict("nope") is None
    plan = creator._parse_storyline_plan(
        '{"chosen":"A","narrative":"B","tone":"GOOFY","storylines":[{"title":"T","summary":"S"}]}'
    )
    assert plan is not None
    assert plan.tone == "goofy"
    panels = creator._parse_panels(
        [
            {
                "speaker": "Rat",
                "dialog": "x" * 100,
                "scene": "y" * 300,
                "bubble": "thinks",
            }
        ]
    )
    assert len(panels) == 1
    assert len(panels[0].dialog) == 80
    assert len(panels[0].scene) == 220
    assert panels[0].bubble == "thought"
    assert creator._parse_panels([]) == []
    assert creator._parse_panels(None) == []


def test_steps_with_mocked_llm():
    creator = RatsAndChickensCreator()
    extract = (
        '{"storylines":[{"title":"P","summary":"S"}],"chosen":"P",'
        '"narrative":"N","tone":"mixed"}'
    )
    write = (
        '{"title":"Ep","panels":['
        '{"speaker":"A","dialog":"Hi","bubble":"speech","scene":"Yard"},'
        '{"speaker":"B","dialog":"Yo","bubble":"thought","scene":"Porch"},'
        '{"speaker":"A","dialog":"Ok","bubble":"speech","scene":"Fence"},'
        '{"speaker":"B","dialog":"Bye","bubble":"speech","scene":"Grill"}'
        "]}"
    )
    with patch.object(RatsAndChickensCreator, "_llm_raw", side_effect=[extract, write]):
        draft = creator.draft(["anchor one"])
    assert draft.strip.title == "Ep"
    assert len(draft.strip.panels) == 4

    with patch.object(RatsAndChickensCreator, "_llm_raw", return_value=extract):
        plan = creator.plan_storyline(["a"])
    assert plan.chosen == "P"

    with patch.object(RatsAndChickensCreator, "_llm_raw", return_value=write) as mock_llm:
        strip = creator.write_script(StorylinePlan("P", "N", "goofy"))
        revised = creator.revise_script(strip, "make it funnier", panels=[1])
    assert revised.title == "Ep"
    # Feedback present in revise user message
    revise_call = mock_llm.call_args_list[-1]
    assert "make it funnier" in revise_call.args[1]


def test_llm_error_raises():
    creator = RatsAndChickensCreator()
    with patch.object(
        RatsAndChickensCreator,
        "_llm_raw",
        side_effect=ComicGenerationError("down"),
    ):
        with pytest.raises(ComicGenerationError):
            creator.plan_storyline(["a"])


def test_json_response_becomes_error():
    creator = RatsAndChickensCreator()
    with patch(
        "app.agent_kit.agents.comic_creators.base_comic_creator.LLMTextQuery.get_raw_response",
        return_value=JSONResponse({"error": "nope"}),
    ):
        with pytest.raises(ComicGenerationError):
            creator._llm_raw("sys", "user")


def test_draw_panel_delegates_to_walt():
    creator = RatsAndChickensCreator()
    strip = ComicStrip(
        title="Ep",
        panels=(ComicPanel("A", "Hi", "Yard"),),
        series_name="Rats and Chickens",
    )
    with patch(
        "app.agent_kit.agents.artists.walt_medeiros.WaltMedeiros.generate_panel_image",
        return_value={"image_url": "data:...", "error": None},
    ) as mock_draw:
        out = creator.draw_panel(strip, 0, image_model="gpt-image-2.6-flare")
    assert out["image_url"] == "data:..."
    mock_draw.assert_called_once()
    kwargs = mock_draw.call_args.kwargs
    assert kwargs["panel_number"] == 1
    assert kwargs["model"] == "gpt-image-2.6-flare"
