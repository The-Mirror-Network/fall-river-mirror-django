import pytest

from api.typesense_articles import (
    TypesenseUnavailable,
    category_filter_by,
    map_search_hits,
    meeting_date_sort_value,
    search_articles,
    search_params,
    snippet_html,
    strip_html,
)


class _StubDocuments:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    def search(self, params):
        self.calls.append(params)
        if self.error is not None:
            raise self.error
        return self.result


class _StubClient:
    def __init__(self, result=None, error=None):
        self.documents = _StubDocuments(result=result, error=error)
        self.collections = {"articles": type("Col", (), {"documents": self.documents})()}


def test_meeting_date_sort_value_mdy_and_iso():
    assert meeting_date_sort_value("07-22-2026") == 20260722
    assert meeting_date_sort_value("2026-06-22") == 20260622
    assert meeting_date_sort_value("") == 0
    assert meeting_date_sort_value("unknown") == 0


def test_strip_html_collapses_tags():
    assert strip_html("<p>Hello <b>city</b></p>") == "Hello city"


def test_snippet_html_keeps_mark_tags():
    assert (
        snippet_html("<p>The <mark>budget</mark> passed.</p>")
        == "The <mark>budget</mark> passed."
    )


def test_search_params_query_title_and_content():
    params = search_params("budget", 8)
    assert params["q"] == "budget"
    assert params["query_by"] == "title,content"
    assert params["infix"] == "always,off"
    assert params["sort_by"] == "meeting_date_ts:desc,published_at:desc"
    assert params["per_page"] == 8
    assert params["page"] == 1
    assert params["exclude_fields"] == "content"
    assert "filter_by" not in params


def test_category_filter_by_escapes_and_joins():
    assert category_filter_by([]) == ""
    assert category_filter_by(["City Council"]) == "category:=`City Council`"
    assert (
        category_filter_by(["City Council", "School Committee"])
        == "category:=[`City Council`, `School Committee`]"
    )


def test_search_params_adds_category_filter():
    params = search_params("budget", 8, categories=["City Council"])
    assert params["filter_by"] == "category:=`City Council`"


def test_empty_query_does_not_call_typesense():
    client = _StubClient(result={"found": 0, "hits": []})
    page = search_articles("   ", 10, client=client)
    assert page.items == []
    assert page.found == 0
    assert client.documents.calls == []


def test_map_search_hits_uses_content_snippet():
    raw = {
        "found": 1,
        "hits": [
            {
                "document": {
                    "slug": "school-budget",
                    "title": "School budget",
                    "category": "School Committee",
                    "meeting_date": "06-01-2024",
                    "published_at": 1717200000,
                },
                "highlight": {
                    "content": {"snippet": "The <mark>budget</mark> passed."}
                },
            }
        ],
    }
    page = map_search_hits(raw)
    assert page.found == 1
    assert page.items[0].slug == "school-budget"
    assert page.items[0].summary == "The <mark>budget</mark> passed."
    assert page.items[0].category == "School Committee"
    assert page.items[0].published_at.startswith("2024-")
    assert page.items[0].meeting_date == "06-01-2024"


def test_search_articles_maps_client_response():
    client = _StubClient(
        result={
            "found": 1,
            "hits": [
                {
                    "document": {
                        "slug": "lead",
                        "title": "Lead story",
                        "category": "City Council",
                        "published_at": 0,
                    },
                    "highlight": {"title": {"snippet": "Lead <mark>story</mark>"}},
                }
            ],
        }
    )
    page = search_articles("story", 5, client=client)
    assert page.found == 1
    assert page.items[0].title == "Lead story"
    assert page.items[0].summary == "Lead <mark>story</mark>"
    assert page.items[0].published_at == ""
    assert client.documents.calls[0]["q"] == "story"
    assert client.documents.calls[0]["per_page"] == 5
    assert client.documents.calls[0]["page"] == 1


def test_search_articles_passes_page():
    client = _StubClient(result={"found": 40, "hits": []})
    page = search_articles("budget", 15, page=3, client=client)
    assert page.found == 40
    assert page.page == 3
    assert page.page_size == 15
    assert page.total_pages == 3
    assert client.documents.calls[0]["page"] == 3
    assert client.documents.calls[0]["per_page"] == 15


def test_index_articles_reindexes_all_when_collection_is_wiped(monkeypatch):
    from api.typesense_articles import index_articles

    imported: list[list] = []

    class _Docs:
        def import_(self, docs, _opts):
            imported.append(docs)

    class _Collection:
        documents = _Docs()

        def retrieve(self):
            raise Exception("unused")

        def delete(self):
            return None

    class _Collections(dict):
        def create(self, _schema):
            return None

    client = type("Client", (), {"collections": _Collections({"articles": _Collection()})})()
    monkeypatch.setattr(
        "api.typesense_articles.sync_articles_collection",
        lambda _client=None: (client, True),
    )
    monkeypatch.setattr(
        "api.typesense_articles.titled_articles_queryset",
        lambda: [
            type("A", (), {"pk": 1, "title": "Full corpus", "content": "x", "slug": "full", "published_at": None, "transcript": None})(),
        ],
    )
    monkeypatch.setattr(
        "api.typesense_articles.document_from_article",
        lambda article: {"id": str(article.pk), "title": article.title},
    )

    count = index_articles([type("A", (), {"pk": 99, "title": "Only new"})()])
    assert count == 1
    assert imported[0][0]["title"] == "Full corpus"


def test_search_articles_outage_raises():
    client = _StubClient(error=ConnectionError("refused"))
    with pytest.raises(TypesenseUnavailable, match="refused"):
        search_articles("budget", client=client)
