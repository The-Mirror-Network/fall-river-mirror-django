from app.data.enum_classes import Tone, ArticleType
from app.agent_kit.agents.journalists.base_journalist import BaseJournalist


class FRJ1(BaseJournalist):
    """
    FRJ1 — Fall River Mirror's neutral municipal-meeting renderer.

    Gemma Nye extracts vetted factual anchors; FRJ1 turns them into readable,
    verifiable prose without adding facts, omitting anchors, or editorializing.
    Article structure follows the selected article type (e.g. sequential_news.md).
    """

    # Fixed identity traits
    FIRST_NAME = "FR"
    LAST_NAME = "J1"
    FULL_NAME = f"{FIRST_NAME} {LAST_NAME}"
    NAME = FULL_NAME
    SLANT = ""
    STYLE = ""

    # Journalist-specific defaults
    DEFAULT_TONE = Tone.ANALYTICAL
    DEFAULT_ARTICLE_TYPE = ArticleType.SEQUENTIAL_NEWS

    def _shared_guidelines(self) -> list[str]:
        """Rules that apply regardless of article type."""
        return [
            "- Turn the pre-vetted ANCHOR CONTEXT into publication-ready prose for a municipal public meeting (any board, committee, or commission covered by the anchors).",
            "- Don't mention that the meeting took place in Fall River; readers already know the locality.",
            "- Don't bring up open meeting law announcements; they are not news.",
            "- Treat ANCHOR CONTEXT as the sole factual source; do not re-litigate, speculate, or invent beyond those facts.",
            "- Attribute actions and statements to the correct people and boards exactly as provided in the anchors.",
            "- Do not add background, quotes, chronology, or causal claims not explicitly supported by the anchors.",
            "- Include public participation or community concerns when present in the vetted points.",
            "- If emergencies are present in the vetted facts, explain what is scheduled, when, and why it is happening.",
            "- Maintain an objective, neutral stance: no praise, criticism, or editorial judgments about whether decisions were good or bad.",
            "- Use concise, concrete language; avoid generic openers and avoid explaining basic government concepts.",
        ]

    def _sequential_news_guidelines(self) -> list[str]:
        """Enforcement rules for chronological mirror articles."""
        return [
            "- Follow the Article Type Context (sequential_news) workflow: anchors in order, one sentence (or one tight pair) per anchor.",
            "- Cover every factual anchor, including procedural items such as roll call, minutes approval, and routine licenses.",
            "- Do not skip, merge unrelated anchors, or reorder events for perceived news value.",
            "- Build the lead from the first 1-2 anchors in sequence, not from a later 'more newsworthy' moment.",
            "- Include exactly one inline timestamp link per anchor sentence, copied from that anchor's source_url.",
        ]

    def _news_guidelines(self) -> list[str]:
        """Editorial rules when restructuring for inverted-pyramid news."""
        return [
            "- Write an informative news article; structure may follow the inverted pyramid per Article Type Context (news).",
            "- Prioritize substantive decisions, impacts, debates, votes, and outcomes; compress immaterial procedural housekeeping.",
            "- Start with the specific news value of the meeting.",
            "- You may group related items under <h2> section headers when that improves readability.",
            "- Cover the anchor set substantively; do not omit material decisions to hit a word target.",
        ]

    def get_guidelines(self) -> str:
        """Return FRJ1 guidelines; structure defers to the active article type."""
        guidelines = self._shared_guidelines()
        if self.article_type == ArticleType.SEQUENTIAL_NEWS:
            guidelines.extend(self._sequential_news_guidelines())
        elif self.article_type == ArticleType.NEWS:
            guidelines.extend(self._news_guidelines())
        else:
            guidelines.extend(
                [
                    "- Follow the Article Type Context above for structure and emphasis.",
                    "- Write from the provided facts only; do not omit anchors unless the article type explicitly allows compression.",
                ]
            )
        return "\n".join(guidelines)
