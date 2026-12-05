"""Walt Medeiros draws Rats and Chickens; script steps delegate to the creator."""

from unittest.mock import patch

from app.agent_kit.agents.artists.walt_medeiros import (
    SETTING,
    STRIP_NAME,
    ComicPanel,
    ComicDraft,
    RatsAndChickensStrip,
    StorylinePlan,
    WaltMedeiros,
)
from app.agent_kit.agents.comic_creators.rats_and_chickens_creator import (
    RatsAndChickensCreator,
)
from app.data.enum_classes import Artist


def _sample_panels() -> tuple[ComicPanel, ...]:
    return (
        ComicPanel(
            speaker="Skate Rat",
            dialog="The puddle's back.",
            scene="Rat staring at flooded gravel.",
        ),
        ComicPanel(
            speaker="Porch Hen",
            dialog="Grant money is five years out.",
            scene="Hen on porch steps.",
        ),
    )


def test_walt_medeiros_identity():
    artist = WaltMedeiros()
    assert artist.FULL_NAME == "Walt Medeiros"
    assert artist.STRIP == "Rats and Chickens"
    assert Artist.WALT_MEDEIROS.value == "Walt Medeiros"
    assert "rats and chickens" in artist.get_bio().lower()
    assert "anchors" in artist.get_description().lower()
    assert "three-family" in artist.get_bio().lower()


def test_strip_headline_prefixes_series():
    strip = RatsAndChickensStrip(title="The Levy That Laid an Egg", panels=_sample_panels())
    assert strip.headline() == "Rats and Chickens: The Levy That Laid an Egg"


def test_extract_storyline_parses_json():
    payload = (
        '{"storylines": [{"title": "Parking", "summary": "Neighbors fight over spaces"}], '
        '"chosen": "Parking", '
        '"narrative": "The rats claimed the gravel pad. The chickens demanded a vote.", '
        '"tone": "goofy"}'
    )
    with patch.object(RatsAndChickensCreator, "_llm_raw", return_value=payload):
        plan = WaltMedeiros().extract_storyline(["[08-19-2026] Parking ban"])
    assert plan.chosen == "Parking"
    assert "gravel pad" in plan.narrative
    assert plan.tone == "goofy"


def test_build_strip_from_anchors_runs_extract_then_write():
    extract_payload = (
        '{"storylines": [], "chosen": "Fence", '
        '"narrative": "A fence dispute escalates.", "tone": "thoughtful"}'
    )
    write_payload = (
        '{"title": "Fence Line", "panels": ['
        '{"speaker": "Fence Rat", "dialog": "Measure twice.", "scene": "Rat with tape measure."},'
        '{"speaker": "Porch Hen", "dialog": "Cut once.", "scene": "Hen watching from steps."}'
        "]}"
    )
    with patch.object(
        RatsAndChickensCreator, "_llm_raw", side_effect=[extract_payload, write_payload]
    ):
        draft = WaltMedeiros().build_strip_from_anchors(["anchor one"])
    assert draft.strip.title == "Fence Line"
    assert len(draft.strip.panels) == 2
    assert draft.strip.panels[0].dialog == "Measure twice."
    assert draft.meta["source"] == "anchors"


def test_write_strip_parses_panel_json():
    payload = (
        '{"title": "Night Hearing", "panels": ['
        '{"speaker": "Old Rooster", "dialog": "The rats tabled the sun.", '
        '"bubble": "thought", "scene": "Dark backyard with tiny gavels."}'
        "]}"
    )
    with patch(
        "app.agent_kit.agents.comic_creators.base_comic_creator.LLMTextQuery"
    ) as mock_llm:
        mock_llm.return_value.get_raw_response.return_value = payload
        strip = WaltMedeiros().write_strip(["Neighbors fought a tax hike."])
    assert strip.title == "Night Hearing"
    assert strip.panels[0].dialog == "The rats tabled the sun."
    assert strip.panels[0].bubble == "thought"
    system = mock_llm.return_value.get_raw_response.call_args.args[0]
    assert STRIP_NAME in system
    assert "4-panel" in system.lower() or "panels" in system.lower()


def test_write_strip_from_plan_uses_storyline():
    payload = (
        '{"title": "Clothesline Charter", "panels": ['
        '{"speaker": "Porch Hen", "dialog": "Filed an amendment.", '
        '"scene": "Hen on back porch steps."},'
        '{"speaker": "Fence Rat", "dialog": "Seconded.", '
        '"scene": "Rat by sagging fence."}'
        "]}"
    )
    plan = StorylinePlan(
        chosen="Line dispute",
        narrative="Who owns the sunny side of the yard?",
        tone="mixed",
    )
    with patch.object(RatsAndChickensCreator, "_llm_raw", return_value=payload):
        strip = WaltMedeiros().write_strip_from_plan(plan)
    assert strip.title == "Clothesline Charter"
    assert len(strip.panels) == 2


@patch("app.agent_kit.agents.artists.walt_medeiros.OpenAIImageQuery")
def test_walt_medeiros_draws_panel_with_lettering_space(mock_query):
    mock_query.return_value.generate_image.return_value = {
        "image_url": "data:image/png;base64,abc",
    }
    result = WaltMedeiros().generate_panel_image(
        title="Rats and Chickens: Night Hearing",
        scene="Chickens with tiny gavels.",
        panel_number=2,
        panel_total=4,
    )
    assert result["artist"] == "Walt Medeiros"
    prompt = result["prompt_used"]
    assert "panel 2 of 4" in prompt.lower()
    assert "sunday comic" in prompt.lower()
    assert "do not draw any text" in prompt.lower()
    assert "upper third" in prompt.lower()
    assert SETTING.split()[0] in prompt
