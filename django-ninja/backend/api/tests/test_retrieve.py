from datetime import date
from unittest.mock import patch

from django.test import Client, SimpleTestCase, TestCase

from api.chat_gate import CHAT_GATE_COOKIE, signed_chat_cookie

from api.chat_answer import WrittenAnswer, _pretty_meeting_date
from api.chat_plan import QueryPlan, banter_reply, plan_question, past_week_window, week_window
from api.embeddings import EmbeddingError
from api.meeting_dates import prose_calendar_days
from api.retrieve import (
    RetrieveHit,
    _keyword_match_score,
    _merge_retrieve_hits,
    literal_search_terms,
    record_excerpt_for_question,
    search_needles,
)


class QueryPlanTests(SimpleTestCase):
    def test_this_week_is_monday_through_today(self):
        today = date(2026, 8, 18)
        monday, end = week_window(today)
        self.assertEqual(monday, date(2026, 8, 17))
        self.assertEqual(end, today)
        plan = plan_question("what happened this week?", today=today)
        self.assertEqual(plan.date_from, monday)
        self.assertEqual(plan.date_to, today)
        self.assertEqual(plan.search_text, "")

    def test_this_past_week_is_trailing_seven_days(self):
        today = date(2026, 8, 18)
        start, end = past_week_window(today)
        self.assertEqual(start, date(2026, 8, 12))
        self.assertEqual(end, today)
        plan = plan_question("what happened this past week?", today=today)
        self.assertEqual(plan.date_from, start)
        self.assertEqual(plan.date_to, end)
        self.assertEqual(plan.search_text, "")

    def test_today(self):
        today = date(2026, 8, 18)
        plan = plan_question("what happened today", today=today)
        self.assertEqual(plan.date_from, today)
        self.assertEqual(plan.date_to, today)

    def test_this_year_is_january_first_through_today(self):
        today = date(2026, 8, 18)
        plan = plan_question(
            "what have been the biggest budgetary debates so far this year?",
            today=today,
        )
        self.assertEqual(plan.date_from, date(2026, 1, 1))
        self.assertEqual(plan.date_to, today)
        self.assertIn("budget", plan.search_text.lower())

    def test_until_today_is_not_a_single_day(self):
        today = date(2026, 8, 18)
        plan = plan_question(
            "this year means every day from jan first until today",
            today=today,
            history=[
                {
                    "role": "user",
                    "text": "what have been the biggest budgetary debates so far this year?",
                }
            ],
        )
        self.assertEqual(plan.date_from, date(2026, 1, 1))
        self.assertEqual(plan.date_to, today)
        self.assertIn("budget", plan.search_text.lower())

    def test_count_question_keeps_topic_without_dates(self):
        plan = plan_question(
            "how many times have neighbors complained about someone's chickens?",
            today=date(2026, 8, 18),
        )
        self.assertIsNone(plan.date_from)
        self.assertIsNone(plan.date_to)
        self.assertIn("chicken", plan.search_text.lower())

    def test_links_followup_keeps_history_topic(self):
        plan = plan_question(
            "can you provide me some links to those meetings?",
            today=date(2026, 8, 18),
            history=[
                {"role": "user", "text": "has joe biden been to fall river"},
            ],
        )
        self.assertIsNone(plan.date_from)
        self.assertIn("biden", plan.search_text.lower())

    def test_followup_in_total_keeps_history_topic(self):
        plan = plan_question(
            "how many times in total?",
            today=date(2026, 8, 18),
            history=[
                {
                    "role": "user",
                    "text": "how many times have neighbors complained about someone's chickens?",
                }
            ],
        )
        self.assertIsNone(plan.date_from)
        self.assertIn("chicken", plan.search_text.lower())

    def test_entire_archive_clears_dates_keeps_topic(self):
        plan = plan_question(
            "the entire time window that's available in all of the articles",
            today=date(2026, 8, 18),
            history=[
                {
                    "role": "user",
                    "text": "how many times have neighbors complained about someone's chickens?",
                }
            ],
        )
        self.assertIsNone(plan.date_from)
        self.assertIsNone(plan.date_to)
        self.assertIn("chicken", plan.search_text.lower())

    def test_plain_topic_keeps_full_question(self):
        plan = plan_question(
            "link?",
            today=date(2026, 8, 18),
            history=[{"role": "user", "text": "what has fall river paid out recently per the minutes"}],
        )
        self.assertIn("paid out", plan.search_text)
        self.assertNotIn("link", plan.search_text.lower())

    def test_list_followup_keeps_the_vote_question(self):
        plan = plan_question(
            "yea list them",
            today=date(2026, 8, 18),
            history=[{"role": "user", "text": "what were the most recent 50 things voted on?"}],
        )
        self.assertIn("voted", plan.search_text)

    def test_year_followup_keeps_the_prior_subject(self):
        plan = plan_question(
            "how about in 2024?",
            today=date(2026, 12, 2),
            history=[{"role": "user", "text": "has coogan proposed any legislation?"}],
        )
        self.assertEqual(plan.date_from, date(2024, 1, 1))
        self.assertEqual(plan.date_to, date(2024, 12, 31))
        self.assertIn("coogan", plan.search_text.lower())
        self.assertIn("legislation", plan.search_text.lower())

    def test_month_followup_keeps_subject_and_prior_year(self):
        plan = plan_question(
            "how about november?",
            today=date(2026, 12, 2),
            history=[
                {"role": "user", "text": "has coogan proposed any legislation?"},
                {"role": "assistant", "text": "He sent a waste ordinance."},
                {"role": "user", "text": "how about in december of 2025?"},
            ],
        )
        self.assertEqual(plan.date_from, date(2025, 11, 1))
        self.assertEqual(plan.date_to, date(2025, 11, 30))
        self.assertIn("coogan", plan.search_text.lower())
        self.assertNotIn("november", plan.search_text.lower())

    def test_named_month_followup_uses_that_month(self):
        plan = plan_question(
            "how about in december of 2025?",
            today=date(2026, 12, 2),
            history=[{"role": "user", "text": "has coogan proposed any legislation?"}],
        )
        self.assertEqual(plan.date_from, date(2025, 12, 1))
        self.assertEqual(plan.date_to, date(2025, 12, 31))
        self.assertIn("coogan", plan.search_text.lower())

    def test_school_budget_vote_has_no_date_window(self):
        plan = plan_question("school budget vote", today=date(2026, 8, 18))
        self.assertIsNone(plan.date_from)
        self.assertEqual(plan.search_text, "school budget vote")

    def test_obscure_question_keeps_full_question(self):
        plan = plan_question(
            "What did Jasiel say about Sno Owl?",
            today=date(2026, 8, 18),
        )
        self.assertIsNone(plan.date_from)
        self.assertEqual(plan.search_text, "What did Jasiel say about Sno Owl?")


class ProseDateTests(SimpleTestCase):
    def test_june_24_without_year_uses_default(self):
        days = prose_calendar_days(
            "On June 24 the council read a resolution, noting 2017.",
            2026,
        )
        self.assertEqual(days, [date(2026, 6, 24)])

    def test_june_24th(self):
        self.assertEqual(
            prose_calendar_days("the June 24th meeting", 2026),
            [date(2026, 6, 24)],
        )


class KeywordRetrieveTests(SimpleTestCase):
    def test_literal_search_terms_keep_names(self):
        terms = literal_search_terms("Who spoke about Elmwood cemetery expansion?")
        self.assertIn("elmwood", terms)
        self.assertIn("cemetery", terms)
        self.assertIn("expansion", terms)
        self.assertNotIn("about", terms)

    def test_merge_retrieve_hits_boosts_overlap(self):
        shared = RetrieveHit(
            source="anchors",
            text="Elmwood cemetery",
            citation="cemetery",
            score=0.62,
            meeting_date="03-15-2026",
            committee="City Council",
            row_id=9,
        )
        keyword = RetrieveHit(
            source="anchors",
            text="Elmwood cemetery",
            citation="cemetery",
            score=0.88,
            meeting_date="03-15-2026",
            committee="City Council",
            row_id=9,
        )
        merged = _merge_retrieve_hits([shared], [keyword], k=8)
        self.assertEqual(len(merged), 1)
        self.assertGreaterEqual(merged[0].score, 0.88)

    def test_keyword_match_score_counts_terms(self):
        score = _keyword_match_score(
            "Neighbors asked about the Elmwood cemetery gate.",
            ["elmwood", "cemetery"],
        )
        self.assertEqual(score, 1.0)

    def test_keyword_match_score_handles_camel_case_names(self):
        score = _keyword_match_score(
            "Charges related to his app company SnoOwl and marijuana vendor extortion.",
            ["sno", "owl"],
        )
        self.assertEqual(score, 1.0)

    def test_search_needles_collapses_adjacent_terms(self):
        needles = search_needles("What did Jasiel say about Sno Owl?")
        self.assertIn("snoowl", needles)

    def test_topic_phrase_know_about(self):
        from api.retrieve import _topic_phrase

        self.assertEqual(_topic_phrase("What do you know about sno owl?"), "sno owl")
        self.assertEqual(
            _topic_phrase(
                "what do you know about algae and it's relationship to fall river?"
            ),
            "algae",
        )
        self.assertEqual(
            _topic_phrase("what are the common issues surrounding pickleball?"),
            "pickleball",
        )
        self.assertEqual(
            _topic_phrase("issues with housing in Fall River"),
            "housing",
        )
        self.assertEqual(_topic_phrase("coverage of shooting"), "shooting")
        self.assertEqual(_topic_phrase("tell me about shootings"), "shootings")

    def test_chat_subject_strips_question_filler(self):
        from api.retrieve import chat_search_needles, chat_subject

        self.assertEqual(
            chat_subject("what are the common issues surrounding pickleball?"),
            "pickleball",
        )
        self.assertEqual(chat_subject("coverage of shooting"), "shooting")
        self.assertEqual(chat_subject("shooting"), "shooting")
        self.assertEqual(chat_subject("what happened with the shooting"), "shooting")
        self.assertEqual(chat_subject("What do you know about sno owl?"), "sno owl")
        self.assertNotIn(
            "issues",
            chat_search_needles("what are the common issues surrounding pickleball?"),
        )
        self.assertEqual(chat_search_needles("shooting"), ["shooting"])
        self.assertEqual(
            chat_subject("has gang violence been a problem?"),
            "gang violence",
        )
        self.assertEqual(
            chat_subject("what's the story of jasiel correia?"),
            "jasiel correia",
        )
        self.assertEqual(
            chat_subject("What is the story behind jasiel correia?"),
            "jasiel correia",
        )
        self.assertEqual(chat_subject('search up "joe Biden"'), "joe Biden")
        self.assertEqual(chat_subject("what about chris peckham?"), "chris peckham")
        self.assertEqual(
            chat_subject("has joe biden ever visited the area?"),
            "joe biden",
        )
        self.assertEqual(
            chat_subject("was there a controversy on the school committee this year?"),
            "school committee",
        )
        self.assertEqual(
            chat_subject("what has coogan said about the budget? this year"),
            "coogan budget",
        )

    def test_compound_keyword_score_prefers_snooowl(self):
        score = _keyword_match_score(
            "Embattled Mayor\n\nCharges related to his app company SnoOwl and extortion.",
            search_needles("sno owl"),
        )
        noise = _keyword_match_score(
            "Snow removal fleet replaces aging trucks in Fall River.",
            search_needles("sno owl"),
        )
        self.assertEqual(score, 1.0)
        self.assertLess(noise, 1.0)

    def test_record_excerpt_includes_obscure_term_not_lede(self):
        body = ("A" * 3000) + " Jasiel discussed SnoOwl at the rally. " + ("B" * 3000)
        excerpt = record_excerpt_for_question(
            body,
            "What did Jasiel say about Sno Owl?",
            max_chars=2400,
        )
        self.assertIn("SnoOwl", excerpt)
        self.assertNotEqual(excerpt, body[:2400])

    def test_excerpt_needles_prefer_about_phrase(self):
        from api.retrieve import _excerpt_needles

        body = "Jasiel spoke early. Later he discussed SnoOwl charges."
        needles = _excerpt_needles(body, "What did Jasiel say about Sno Owl?")
        self.assertIn("snoowl", needles)
        self.assertNotIn("jasiel", needles)


class RetrieveApiTests(SimpleTestCase):
    def test_empty_query_returns_no_items(self):
        response = self.client.post(
            "/api/retrieve",
            data={"q": ""},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"], [])

    @patch("api.router.retrieve")
    @patch("api.router.embed_query", return_value=[0.1, 0.2])
    def test_maps_hits(self, _mock_embed, mock_retrieve):
        mock_retrieve.return_value = [
            RetrieveHit(
                source="anchors",
                text="Date: 03-15-2026 | Fact: The motion passed.",
                citation="Motion · 00:12:00",
                score=0.88,
                meeting_date="03-15-2026",
                committee="City Council",
                row_id=9,
                youtube_id="abcDEF12345",
                timestamp="12:00",
                timestamp_seconds=720,
            )
        ]
        response = self.client.post(
            "/api/retrieve",
            data={"q": "motion", "k": 4},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["items"][0]["source"], "anchors")
        self.assertEqual(body["items"][0]["row_id"], 9)
        self.assertEqual(body["items"][0]["youtube_id"], "abcDEF12345")
        self.assertEqual(body["items"][0]["timestamp_seconds"], 720)
        self.assertEqual(body["items"][0]["article_slug"], "")
        mock_retrieve.assert_called_once()

    @patch("api.router.embed_query", side_effect=EmbeddingError("no key"))
    def test_embedder_down_is_503(self, _mock_embed):
        response = self.client.post(
            "/api/retrieve",
            data={"q": "budget"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("no key", response.json()["error"])


class BanterTests(SimpleTestCase):
    def test_hi_is_banter(self):
        text = banter_reply("hi") or ""
        self.assertTrue(text.startswith("Hi."))
        self.assertIsNone(banter_reply("what happened this week?"))
        self.assertIsNone(banter_reply("what did council vote on chickens?"))

    def test_what_alone_is_confused_not_a_search(self):
        text = banter_reply("what?")
        self.assertIsNotNone(text)
        self.assertIn("stories", (text or "").lower())


class ChatApiTests(TestCase):
    def setUp(self):
        super().setUp()
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.user = User.objects.create_user(
            username="tester@example.com",
            email="tester@example.com",
        )
        self.client.force_login(self.user)

    def test_chat_requires_authentication(self):
        response = Client().post(
            "/api/chat",
            data={"q": "hi"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "Sign in to use chat.")

    def test_empty_query_prompts(self):
        response = self.client.post(
            "/api/chat",
            data={"q": "  "},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Ask a question", response.json()["answer"])

    @patch("api.router.retrieve")
    @patch("api.router.embed_query")
    def test_hi_skips_retrieve(self, mock_embed, mock_retrieve):
        response = self.client.post(
            "/api/chat",
            data={"q": "hi"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["answer"].startswith("Hi."))
        self.assertEqual(response.json()["items"], [])
        mock_embed.assert_not_called()
        mock_retrieve.assert_not_called()

    @patch(
        "api.router.write_answer",
        return_value=WrittenAnswer(
            text="No Fall River meeting records in the index for 2026-08-17 through 2026-08-18."
        ),
    )
    @patch("api.router.retrieve", return_value=[])
    @patch("api.router.embed_query")
    def test_this_week_skips_embed(self, mock_embed, mock_retrieve, _mock_write):
        response = self.client.post(
            "/api/chat",
            data={"q": "what happened this week?"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        mock_embed.assert_not_called()
        kwargs = mock_retrieve.call_args.kwargs
        self.assertIsNone(mock_retrieve.call_args.args[0])
        self.assertIsNotNone(kwargs.get("date_from"))
        self.assertIsNotNone(kwargs.get("date_to"))
        self.assertIn("No Fall River meeting records", response.json()["answer"])

    @patch(
        "api.router.write_answer",
        return_value=WrittenAnswer(text="The council discussed the school budget."),
    )
    @patch("api.router.retrieve", return_value=[])
    @patch(
        "api.router.embed_query",
        side_effect=EmbeddingError("You have no credits remaining."),
    )
    def test_embed_failure_still_writes_answer(
        self, _mock_embed, mock_retrieve, _mock_write
    ):
        response = self.client.post(
            "/api/chat",
            data={"q": "what happened with the school budget?"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["error"], "")
        self.assertIn("school budget", body["answer"])
        self.assertIsNone(mock_retrieve.call_args.args[0])


class WriteAnswerTests(SimpleTestCase):
    def test_bare_denial_keeps_a_follow_up(self):
        from api.chat_answer import _bare_denial

        self.assertTrue(
            _bare_denial(
                "Nothing in the Fall River Mirror's records mentions Joe Biden visiting Fall River."
            )
        )
        self.assertFalse(
            _bare_denial(
                "There is no record of Joe Biden visiting Fall River. "
                "The records show he signed Juneteenth into law, and a proclamation in his name was read at a local ceremony."
            )
        )

    def test_pretty_meeting_date(self):
        self.assertEqual(_pretty_meeting_date("06-24-2026"), "June 24, 2026")
        self.assertEqual(_pretty_meeting_date("2026-10-13"), "October 13, 2026")

    @patch("api.chat_answer._invoke_chat_writer")
    def test_list_question_asks_for_a_numbered_list(self, mock_writer):
        from api.chat_answer import write_answer

        mock_writer.return_value = ("1. The council adopted the order.", None)
        write_answer(
            "give me a numbered list of the 50 most recent votes",
            QueryPlan(date_from=None, date_to=None, topic="votes", search_text="votes"),
            [
                RetrieveHit(
                    source="minutes",
                    text="The council voted to adopt the order.",
                    citation="minutes",
                    score=1,
                    meeting_date="2026-10-27",
                    committee="City Council",
                    row_id=12,
                    page_number=4,
                )
            ],
        )
        system, user = mock_writer.call_args.args
        self.assertIn("numbered Markdown list", system)
        self.assertIn("document_url", user)
        self.assertIn("/documents/preview/?kind=minutes&id=12&page=4", user)

    @patch("api.chat_answer._invoke_chat_writer")
    def test_link_followup_asks_for_the_record_link(self, mock_writer):
        from api.chat_answer import write_answer

        mock_writer.return_value = ("The warrant is in the [October 13, 2026](/documents/preview/?kind=minutes&id=3&page=1) minutes.", None)
        write_answer(
            "link?",
            QueryPlan(date_from=None, date_to=None, topic="paid out", search_text="paid out"),
            [
                RetrieveHit(
                    source="minutes",
                    text="June warrant totaling $41,074.72.",
                    citation="minutes",
                    score=1,
                    meeting_date="2026-10-13",
                    committee="Redevelopment Authority",
                    row_id=3,
                    page_number=1,
                )
            ],
        )
        system = mock_writer.call_args.args[0]
        self.assertIn("wants the link", system)

    @patch("app.agent_kit.utility_classes.llm_text_query.LLMTextQuery")
    def test_empty_history_does_not_crash(self, mock_llm):
        from api.chat_answer import write_answer

        mock_llm.return_value.get_raw_response.return_value = "Neighbors complained at two meetings."
        written = write_answer(
            "how many chickens?",
            QueryPlan(date_from=None, date_to=None, topic="chickens", search_text="chickens"),
            [
                RetrieveHit(
                    source="articles",
                    text="Neighbors opposed backyard chickens.",
                    citation="Chicken debate",
                    score=0.9,
                    meeting_date="07-27-2026",
                    committee="Board of Health",
                    row_id=1,
                    article_slug="chicken-debate",
                    article_title="Chicken debate",
                )
            ],
            history=[],
        )
        self.assertIn("Neighbors complained", written.text)

    @patch("api.chat_answer._chat_writer_candidates")
    def test_writer_failure_returns_notice_not_record_dump(self, mock_candidates):
        from api.chat_answer import write_answer, _WRITER_UNAVAILABLE

        failing = mock_candidates.return_value[0]
        failing.provider.value = "gemini"
        failing.model_id = "gemini-2.5-pro"
        failing.get_raw_response.return_value = __import__(
            "fastapi.responses", fromlist=["JSONResponse"]
        ).JSONResponse(status_code=500, content={"error": "429"})
        written = write_answer(
            "What did Jasiel say about Sno Owl?",
            QueryPlan(date_from=None, date_to=None, topic="", search_text="What did Jasiel say about Sno Owl?"),
            [
                RetrieveHit(
                    source="articles",
                    text="Embattled Mayor Rallies Base, Vows Election Comeback\n\nSnoOwl charges",
                    citation="Embattled Mayor",
                    score=0.9,
                    meeting_date="09-18-2019",
                    committee="Special Event",
                    row_id=1,
                    article_slug="embattled-mayor",
                    article_title="Embattled Mayor Rallies Base, Vows Election Comeback",
                )
            ],
        )
        self.assertEqual(written.text, _WRITER_UNAVAILABLE)
        self.assertNotIn("On 09-18-2019", written.text)

    def test_trim_trailing_plain_article_title(self):
        from api.chat_answer import _trim_trailing_article_dump

        title = "Embattled Mayor Rallies Base, Vows Election Comeback"
        hits = [
            RetrieveHit(
                source="articles",
                text="",
                citation="",
                score=0.9,
                meeting_date="09-18-2019",
                committee="Special Event",
                row_id=1,
                article_slug="embattled-mayor",
                article_title=title,
            )
        ]
        body = (
            "Correia addressed allegations tied to SnoOwl during a rally. "
            "The remarks came during a Special Event gathering focused on rallying his base ahead of the election. "
            f"{title} On September 18, 2019, the mayor highlighted expansions in public services."
        )
        trimmed = _trim_trailing_article_dump(body, hits)
        self.assertTrue(trimmed.endswith("ahead of the election."))
        self.assertNotIn("September 18, 2019", trimmed)

    def test_strip_inline_plain_article_titles(self):
        from api.chat_answer import _strip_plain_article_titles

        hits = [
            RetrieveHit(
                source="articles",
                text="",
                citation="",
                score=0.9,
                meeting_date="",
                committee="Park Board",
                row_id=1,
                article_slug="panel-funds-parks",
                article_title="Panel Funds Parks, Preserves History Amid Cut",
            ),
            RetrieveHit(
                source="articles",
                text="",
                citation="",
                score=0.88,
                meeting_date="",
                committee="Park Board",
                row_id=2,
                article_slug="park-board-events",
                article_title="Park Board Approves Events, Leagues Amid Maintenance Talks",
            ),
        ]
        body = (
            "Courts need resurfacing across seven parks. "
            "Panel Funds Parks, Preserves History Amid Cut\n\n"
            "Commissioners discussed unpermitted court use. "
            "Park Board Approves Events, Leagues Amid Maintenance Talks\n\n"
            "Tournament hours were adjusted."
        )
        cleaned = _strip_plain_article_titles(body, hits)
        self.assertNotIn("Panel Funds Parks", cleaned)
        self.assertNotIn("Park Board Approves Events", cleaned)
        self.assertIn("Courts need resurfacing", cleaned)
        self.assertIn("Tournament hours were adjusted", cleaned)

    def test_strip_malformed_clock_before_title(self):
        from api.chat_answer import _strip_plain_article_titles

        title = "Board names new chair, greenlights pickleball, adds safety netting"
        hits = [
            RetrieveHit(
                source="articles",
                text="",
                citation="",
                score=0.9,
                meeting_date="",
                committee="Park Board",
                row_id=1,
                article_slug="park-board-chair",
                article_title=title,
            )
        ]
        body = (
            "Tournament hours were debated. "
            f"At 6:38 {title}, the board approved the city's first pickleball tournament."
        )
        cleaned = _strip_plain_article_titles(body, hits)
        self.assertNotIn("greenlights pickleball", cleaned)
        self.assertNotIn("At 6:38", cleaned)
        self.assertIn("At that meeting", cleaned)

    @patch("api.chat_answer._invoke_chat_writer")
    def test_denial_fallback_when_hits_match_topic(self, mock_writer):
        from api.chat_answer import write_answer

        mock_writer.return_value = (
            "The Fall River Mirror's records contain no references to shooting.",
            None,
        )
        hits = [
            RetrieveHit(
                source="articles",
                text="Board Revokes Pub License Amid Shootings\n\nThree victims injured.",
                citation="Board Revokes Pub License Amid Shootings",
                score=0.95,
                meeting_date="12-23-2025",
                committee="Licensing Board",
                row_id=1,
                article_slug="board-revokes-pub-license-amid-shootings-1",
                article_title="Board Revokes Pub License Amid Shootings",
            )
        ]
        written = write_answer(
            "shooting",
            QueryPlan(date_from=None, date_to=None, topic="shooting", search_text="shooting"),
            hits,
        )
        self.assertIn("Three victims injured", written.text)
        self.assertNotIn("no references", written.text.lower())
