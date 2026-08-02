"""Tests for FRJ1 renderer guidelines and article-type-aware formatting."""

from app.agent_kit.agents.journalists.fr_j1 import FRJ1
from app.data.enum_classes import ArticleType


def test_frj1_default_article_type_is_sequential_news():
    journalist = FRJ1()
    assert journalist.DEFAULT_ARTICLE_TYPE == ArticleType.SEQUENTIAL_NEWS


def test_frj1_sequential_guidelines_enforce_full_anchor_coverage():
    journalist = FRJ1(article_type=ArticleType.SEQUENTIAL_NEWS)
    guidelines = journalist.get_guidelines()

    assert "Cover every factual anchor" in guidelines
    assert "Do not skip, merge unrelated anchors" in guidelines
    assert "exactly one inline timestamp link per anchor sentence" in guidelines
    assert "City Council" not in guidelines
    assert "minimize routine procedural" not in guidelines
    assert "specific news value" not in guidelines


def test_frj1_news_guidelines_allow_editorial_restructuring():
    journalist = FRJ1(article_type=ArticleType.NEWS)
    guidelines = journalist.get_guidelines()

    assert "inverted pyramid" in guidelines
    assert "Prioritize substantive decisions" in guidelines
    assert "Do not skip, merge unrelated anchors" not in guidelines

