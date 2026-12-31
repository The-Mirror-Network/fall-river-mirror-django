"""Storyline desk unit tests (mocked LLM / candidate search)."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.utils import timezone

from api.models import (
    Anchor,
    AnchorStorylineState,
    Storyline,
    StorylineAnchor,
    StorylineDeskRun,
    StorylineEvent,
    Transcript,
)
from api.models.category import get_uncategorized
from api.pipeline_publish import publish_pipeline_content
from app.agent_kit.agents.storyline_desk.adjudicator import (
    AdjudicationDecision,
    resolve_desk_llm,
    validate_decision,
)
from app.agent_kit.agents.storyline_desk.candidates import AnchorCandidates
from app.agent_kit.agents.storyline_desk.desk import StorylineDesk
from app.agent_kit.agents.storyline_desk.lifecycle import create_storyline, sweep_dormant
from app.data.enum_classes import GeminiModel, TextLLMProvider


def _anchor(**kwargs) -> Anchor:
    category = get_uncategorized()
    meeting = kwargs.pop("meeting_date", timezone.localdate().strftime("%m-%d-%Y"))
    youtube_id = kwargs.pop("youtube_id", f"yt-{Anchor.objects.count()+1}")
    transcript = Transcript.objects.create(
        category=category,
        youtube_id=youtube_id,
        meeting_date=meeting,
    )
    return Anchor.objects.create(
        transcript=transcript,
        run_id=kwargs.pop("run_id", "run-1"),
        doc_type=kwargs.pop("doc_type", "factual_anchor"),
        anchor_headline=kwargs.pop("headline", "Headline"),
        anchor_text=kwargs.pop("text", "Fact text"),
        text_to_embed=kwargs.pop("text_to_embed", "embed"),
        extractor_name="Gemma Nye",
        created_at=timezone.now(),
        embedding=kwargs.pop("embedding", [0.1] * 8 + [0.0] * 1528),
        **kwargs,
    )


class DeskModelConfigTests(TestCase):
    @override_settings(STORYLINE_DESK_PROVIDER="gemini", STORYLINE_DESK_MODEL="")
    def test_unset_model_follows_gemini_provider_default(self):
        from app.data.enum_classes import DEFAULT_MODEL_FOR_PROVIDER

        provider, model = resolve_desk_llm()
        self.assertEqual(provider, TextLLMProvider.GEMINI)
        self.assertEqual(model, DEFAULT_MODEL_FOR_PROVIDER[TextLLMProvider.GEMINI])

    @override_settings(
        STORYLINE_DESK_PROVIDER="gemini",
        STORYLINE_DESK_MODEL="gemini-2.5-flash",
    )
    def test_explicit_model_setting_wins(self):
        provider, model = resolve_desk_llm()
        self.assertEqual(provider, TextLLMProvider.GEMINI)
        self.assertEqual(model, GeminiModel.GEMINI_2_5_FLASH)


class BornAtTwoTests(TestCase):
    def test_single_anchor_becomes_candidate_second_creates(self):
        a1 = _anchor(headline="Pest 1", text="Pests reported", youtube_id="yt-a")
        a2 = _anchor(headline="Pest 2", text="Follow-up on pests", youtube_id="yt-b")

        decisions_1 = [
            AdjudicationDecision(
                anchor_id=a1.pk, action="candidate", confidence=0.9, reason="alone"
            )
        ]
        decisions_2 = [
            AdjudicationDecision(
                anchor_id=a2.pk,
                action="create",
                pool_anchor_ids=[a1.pk],
                relation="opens",
                confidence=0.9,
                new_storyline={
                    "title": "High-rise pest fight",
                    "question": "Will the high-rise get its pest problem fixed?",
                    "summary": "Residents report pests.",
                    "cast": [],
                    "sensitivity_tags": [],
                },
                reason="Same question",
            )
        ]

        with patch(
            "app.agent_kit.agents.storyline_desk.desk.adjudicate",
            side_effect=[(decisions_1, {"llm_calls": 0}), (decisions_2, {"llm_calls": 1})],
        ), patch(
            "app.agent_kit.agents.storyline_desk.desk.build_candidates_for_anchors",
            side_effect=lambda anchors, extra_pool=None: {
                a.pk: AnchorCandidates(anchor=a, storylines=[], pool=[])
                for a in anchors
            },
        ), patch(
            "app.agent_kit.agents.storyline_desk.desk.find_reextraction_duplicate",
            return_value=None,
        ), patch(
            "app.agent_kit.agents.storyline_desk.lifecycle.embed_summary_text",
            return_value=False,
        ):
            desk = StorylineDesk()
            desk.run(trigger=StorylineDeskRun.Trigger.COMMAND)
            desk.run(trigger=StorylineDeskRun.Trigger.COMMAND)

        self.assertEqual(
            AnchorStorylineState.objects.get(anchor=a1).state,
            AnchorStorylineState.State.ASSIGNED,
        )
        storyline = Storyline.objects.get()
        self.assertEqual(storyline.title, "High-rise pest fight")
        self.assertTrue(
            StorylineEvent.objects.filter(
                storyline=storyline, kind=StorylineEvent.Kind.CREATED
            ).exists()
        )
        self.assertEqual(
            StorylineAnchor.objects.filter(storyline=storyline, is_active=True).count(),
            2,
        )


class ReopenTests(TestCase):
    def test_resolved_storyline_reopens_on_contradicting_anchor(self):
        a1 = _anchor(youtube_id="yt-r1")
        storyline = create_storyline(
            title="Pest fight",
            question="Will pests be fixed?",
            anchors=[(a1, timezone.localdate(), "opens")],
        )
        storyline.status = Storyline.Status.RESOLVED
        storyline.save(update_fields=["status"])
        a2 = _anchor(youtube_id="yt-r2", headline="Contradicts")

        decision = AdjudicationDecision(
            anchor_id=a2.pk,
            action="assign",
            storyline_id=storyline.pk,
            relation="contradicts",
            structural="reopen",
            confidence=0.9,
            reason=f"Reopened: anchor #{a2.pk} contradicts the vote.",
        )
        fake_cand = AnchorCandidates(
            anchor=a2,
            storylines=[
                MagicMock(
                    storyline_id=storyline.pk,
                    score=0.8,
                    status="resolved",
                    question=storyline.question,
                    summary="",
                    current_chapter=1,
                    sensitivity_tags=[],
                    recent_anchors=[],
                )
            ],
            pool=[],
            best_similarity=0.8,
        )
        # Make MagicMock behave for validate if needed; apply path uses storyline_id.
        fake_cand.storylines[0].storyline_id = storyline.pk
        fake_cand.storylines[0].status = "resolved"

        with patch(
            "app.agent_kit.agents.storyline_desk.desk.adjudicate",
            return_value=([decision], {"llm_calls": 1}),
        ), patch(
            "app.agent_kit.agents.storyline_desk.desk.build_candidates_for_anchors",
            return_value={a2.pk: fake_cand},
        ), patch(
            "app.agent_kit.agents.storyline_desk.desk.find_reextraction_duplicate",
            return_value=None,
        ), patch(
            "app.agent_kit.agents.storyline_desk.lifecycle.embed_summary_text",
            return_value=False,
        ):
            StorylineDesk().run(youtube_ids=["yt-r2"])

        storyline.refresh_from_db()
        self.assertEqual(storyline.status, Storyline.Status.OPEN)
        self.assertEqual(storyline.current_chapter, 2)
        self.assertTrue(
            StorylineEvent.objects.filter(
                storyline=storyline, kind=StorylineEvent.Kind.REOPENED
            ).exists()
        )


class DormancyTests(TestCase):
    def test_dormant_after_31_days_not_at_29(self):
        today = timezone.localdate()
        a = _anchor(meeting_date=(today - timedelta(days=31)).strftime("%m-%d-%Y"))
        storyline = create_storyline(
            title="Quiet issue",
            question="Still open?",
            anchors=[(a, today - timedelta(days=31), "opens")],
        )
        changed = sweep_dormant(today=today)
        self.assertIn(storyline.pk, changed)
        storyline.refresh_from_db()
        self.assertEqual(storyline.status, Storyline.Status.DORMANT)

        a2 = _anchor(
            meeting_date=(today - timedelta(days=29)).strftime("%m-%d-%Y"),
            youtube_id="yt-29",
        )
        storyline2 = create_storyline(
            title="Still active",
            question="Still moving?",
            anchors=[(a2, today - timedelta(days=29), "opens")],
        )
        changed2 = sweep_dormant(today=today)
        self.assertNotIn(storyline2.pk, changed2)
        storyline2.refresh_from_db()
        self.assertEqual(storyline2.status, Storyline.Status.OPEN)


class ValidationTests(TestCase):
    def test_low_confidence_is_parked(self):
        a = _anchor()
        cands = AnchorCandidates(
            anchor=a,
            storylines=[
                MagicMock(
                    storyline_id=9,
                    score=0.7,
                    status="open",
                    question="q",
                    summary="",
                    current_chapter=1,
                    sensitivity_tags=[],
                    recent_anchors=[],
                )
            ],
            pool=[],
        )
        cands.storylines[0].storyline_id = 9
        cands.storylines[0].status = "open"
        decision = validate_decision(
            {
                "anchor_id": a.pk,
                "action": "assign",
                "storyline_id": 9,
                "relation": "continues",
                "structural": "none",
                "confidence": 0.2,
                "reason": "unsure",
            },
            candidate_map={a.pk: cands},
            confidence_floor=0.5,
        )
        self.assertTrue(decision.parked)

    def test_invented_storyline_id_parked(self):
        a = _anchor()
        cands = AnchorCandidates(anchor=a, storylines=[], pool=[])
        decision = validate_decision(
            {
                "anchor_id": a.pk,
                "action": "assign",
                "storyline_id": 999,
                "confidence": 0.9,
            },
            candidate_map={a.pk: cands},
            confidence_floor=0.5,
        )
        self.assertTrue(decision.parked)

    def test_executive_summary_not_eligible(self):
        _anchor(doc_type="executive_summary", youtube_id="yt-exec")
        desk = StorylineDesk()
        eligible = desk.eligible_anchors()
        self.assertEqual(eligible, [])


class IdempotencyTests(TestCase):
    def test_second_run_skips_processed_anchors(self):
        a = _anchor()
        AnchorStorylineState.objects.create(
            anchor=a, state=AnchorStorylineState.State.CANDIDATE
        )
        desk = StorylineDesk()
        self.assertEqual(desk.eligible_anchors(), [])


class PipelineDeskFailureTests(TestCase):
    @override_settings(STORYLINE_DESK_ENABLED=True)
    @patch("api.pipeline_publish.reindex_all_articles", return_value={"success": True})
    @patch("api.pipeline_publish.embed_pipeline_rows", return_value={"success": True})
    def test_desk_failure_does_not_fail_publish(self, _embed, _index):
        with patch(
            "api.storyline_desk.run_storyline_desk",
            side_effect=RuntimeError("desk boom"),
        ):
            result = publish_pipeline_content(youtube_ids=["vid"])
        self.assertIn("storyline_desk", result)
        self.assertFalse(result["storyline_desk"].get("success", True))
        self.assertIn("desk boom", result["storyline_desk"].get("error", ""))


class AutomaticTagTests(TestCase):
    def test_added_sensitivity_tags_logged(self):
        a1 = _anchor(youtube_id="yt-t1")
        storyline = create_storyline(
            title="Local dispute",
            question="Will parking change?",
            anchors=[(a1, timezone.localdate(), "opens")],
        )
        a2 = _anchor(youtube_id="yt-t2")
        decision = AdjudicationDecision(
            anchor_id=a2.pk,
            action="assign",
            storyline_id=storyline.pk,
            relation="continues",
            confidence=0.9,
            added_sensitivity_tags=["immigration"],
            reason="Hot-button angle",
        )
        fake_cand = AnchorCandidates(anchor=a2, storylines=[], pool=[], best_similarity=0.7)
        with patch(
            "app.agent_kit.agents.storyline_desk.desk.adjudicate",
            return_value=([decision], {"llm_calls": 1}),
        ), patch(
            "app.agent_kit.agents.storyline_desk.desk.build_candidates_for_anchors",
            return_value={a2.pk: fake_cand},
        ), patch(
            "app.agent_kit.agents.storyline_desk.desk.find_reextraction_duplicate",
            return_value=None,
        ):
            # Need storyline candidate for assign path — inject storyline_id directly.
            StorylineDesk()._apply_decisions(
                [decision],
                candidate_map={a2.pk: fake_cand},
                run=StorylineDeskRun.objects.create(
                    trigger=StorylineDeskRun.Trigger.COMMAND,
                    status=StorylineDeskRun.Status.RUNNING,
                ),
                report={
                    "storylines_created": [],
                    "reopened": [],
                    "resolved": [],
                    "woken": [],
                    "candidates": 0,
                    "parked": 0,
                    "duplicates": 0,
                    "assigned": 0,
                    "dormant": [],
                    "errors": [],
                },
            )
        storyline.refresh_from_db()
        self.assertIn("immigration", storyline.sensitivity_tags)
        self.assertTrue(
            StorylineEvent.objects.filter(
                storyline=storyline, kind=StorylineEvent.Kind.TAG_ADDED
            ).exists()
        )
