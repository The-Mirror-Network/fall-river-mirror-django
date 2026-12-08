"""MCP comics tools via the official SDK client over live HTTP."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from unittest.mock import patch

import httpx2
import uvicorn
from asgiref.sync import sync_to_async
from django.conf import settings
from django.test import TransactionTestCase, override_settings

from api.models import ApiClientToken, Article, ComicRun, ComicSeries
from api.models.api_client_token import (
    DEFAULT_TOKEN_SCOPES,
    SCOPE_COMICS_PUBLISH,
    generate_token_plaintext,
)
from api.models.category import get_uncategorized
from app.agent_kit.agents.comic_creators.schemas import (
    ComicDraft,
    ComicPanel,
    ComicStrip,
    StorylinePlan,
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _draft() -> ComicDraft:
    return ComicDraft(
        strip=ComicStrip(
            title="Fence Line",
            panels=(
                ComicPanel("A", "One", "Scene one"),
                ComicPanel("B", "Two", "Scene two"),
                ComicPanel("C", "Three", "Scene three"),
                ComicPanel("D", "Four", "Scene four", bubble="thought"),
            ),
            series_name="Rats and Chickens",
        ),
        meta={
            "source": "anchors",
            "anchor_line_count": 2,
            "storyline": StorylinePlan(
                chosen="Fence", narrative="A fence dispute.", tone="goofy"
            ).to_dict(),
        },
    )


def _mint(name: str, scopes: list[str]) -> tuple[ApiClientToken, str]:
    plaintext = generate_token_plaintext()
    row = ApiClientToken(name=name, scopes=scopes)
    row.assign_plaintext(plaintext)
    row.save()
    return row, plaintext


def _tool_payload(result):
    """Normalize official Client.call_tool result to a Python object."""
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        # SDK wraps non-object returns as {"result": ...}
        if isinstance(structured, dict) and set(structured.keys()) == {"result"}:
            return structured["result"]
        return structured
    content = getattr(result, "content", None) or []
    if content:
        # Prefer concatenating all text parts when the SDK streams list items.
        texts = [
            getattr(part, "text", None)
            for part in content
            if getattr(part, "text", None)
        ]
        if texts:
            import json

            if len(texts) == 1:
                try:
                    return json.loads(texts[0])
                except json.JSONDecodeError:
                    return texts[0]
            parsed = []
            for text in texts:
                try:
                    parsed.append(json.loads(text))
                except json.JSONDecodeError:
                    parsed.append(text)
            return parsed
    return result


@override_settings(COMICS_SERVICE_KEY="", MCP_ALLOWED_HOSTS="localhost,127.0.0.1")
class McpComicsHTTPTests(TransactionTestCase):
    """One uvicorn process for the class (session_manager.run is once-only)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.port = _free_port()
        settings.DJANGO_PUBLIC_URL = f"http://127.0.0.1:{cls.port}"
        settings.MCP_ALLOWED_HOSTS = "localhost,127.0.0.1"

        # Build ASGI app after MCP_ALLOWED_HOSTS is set so transport_security matches.
        import importlib

        import api.mcp_server as mcp_server_mod
        import config.asgi as asgi_mod

        importlib.reload(mcp_server_mod)
        importlib.reload(asgi_mod)
        application = asgi_mod.application

        config = uvicorn.Config(
            application,
            host="127.0.0.1",
            port=cls.port,
            log_level="error",
            lifespan="on",
        )
        cls.server = uvicorn.Server(config)
        cls._thread = threading.Thread(target=cls.server.run, daemon=True)
        cls._thread.start()
        cls._wait_ready()

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls._thread.join(timeout=10)
        super().tearDownClass()

    @classmethod
    def _wait_ready(cls, timeout: float = 20.0) -> None:
        deadline = time.time() + timeout
        url = f"http://127.0.0.1:{cls.port}/api/health"
        last_err = None
        while time.time() < deadline:
            try:
                with httpx2.Client(timeout=1.0) as client:
                    resp = client.get(url, headers={"Host": "127.0.0.1"})
                    if resp.status_code < 500:
                        return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if getattr(cls.server, "started", False):
                    return
                time.sleep(0.05)
        raise RuntimeError(f"uvicorn did not start in time: {last_err}")

    def setUp(self):
        get_uncategorized()
        ComicSeries.objects.get_or_create(
            slug="rats-and-chickens",
            defaults={
                "name": "Rats and Chickens",
                "creator_name": "Walt Medeiros",
                "artist_name": "Walt Medeiros",
                "panel_count": 4,
                "is_active": True,
            },
        )
        self.token, self.token_key = _mint("Alfred", list(DEFAULT_TOKEN_SCOPES))
        self.publish_token, self.publish_key = _mint(
            "Publisher",
            list(DEFAULT_TOKEN_SCOPES) + [SCOPE_COMICS_PUBLISH],
        )

    def _mcp_url(self, path: str = "/mcp") -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def test_unauthorized_mcp_is_401(self):
        with httpx2.Client(timeout=5.0, follow_redirects=True) as client:
            response = client.post(
                self._mcp_url(),
                headers={"Host": "127.0.0.1", "Content-Type": "application/json"},
                json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            )
        self.assertEqual(response.status_code, 401)
        self.assertIn("Bearer", response.headers.get("www-authenticate", ""))

    def test_trailing_slash_also_reachable(self):
        with httpx2.Client(timeout=5.0) as client:
            bare = client.post(
                self._mcp_url("/mcp"),
                headers={"Host": "127.0.0.1"},
                json={},
            )
            slash = client.post(
                self._mcp_url("/mcp/"),
                headers={"Host": "127.0.0.1"},
                json={},
            )
        # Bare /mcp 307s to /mcp/ (Starlette Mount does not match without slash).
        self.assertIn(bare.status_code, (307, 308))
        self.assertEqual(bare.headers.get("location"), "/mcp/")
        self.assertEqual(slash.status_code, 401)
        with httpx2.Client(timeout=5.0, follow_redirects=True) as client:
            followed = client.post(
                self._mcp_url("/mcp"),
                headers={"Host": "127.0.0.1"},
                json={},
            )
        self.assertEqual(followed.status_code, 401)

    def test_host_not_on_allowlist_rejected(self):
        with httpx2.Client(timeout=5.0) as client:
            response = client.post(
                self._mcp_url("/mcp/"),
                headers={
                    "Host": "evil.example",
                    "Authorization": f"Bearer {self.token_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "0"},
                    },
                },
            )
        self.assertEqual(
            response.status_code,
            421,
            msg=f"body={response.text!r} headers={dict(response.headers)!r}",
        )

    def test_mcp_tools_flow(self):
        asyncio.run(self._mcp_tools_flow_async())

    async def _mcp_tools_flow_async(self) -> None:
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client

        # Prefer /mcp/ because Starlette Mount matches the trailing-slash form;
        # bare /mcp 307-redirects and the official client follows same-origin redirects.
        url = self._mcp_url("/mcp/")
        async with httpx2.AsyncClient(
            headers={
                "Authorization": f"Bearer {self.token_key}",
                "Host": "127.0.0.1",
            },
            timeout=httpx2.Timeout(30.0, read=300.0),
        ) as http_client:
            transport = streamable_http_client(url, http_client=http_client)
            async with Client(transport) as client:
                listed = await client.list_tools()
                names = {tool.name for tool in listed.tools}
                self.assertIn("list_review_queue", names)
                self.assertIn("get_comic_run", names)
                self.assertIn("create_comic", names)
                self.assertIn("approve_run", names)
                self.assertIn("reject_run", names)
                self.assertIn("list_series", names)
                self.assertNotIn("publish_run", names)

                series = _tool_payload(await client.call_tool("list_series", {}))
                self.assertTrue(
                    any(row.get("slug") == "rats-and-chickens" for row in series)
                )

                with patch(
                    "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
                    return_value=_draft(),
                ), patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
                    created = _tool_payload(
                        await client.call_tool(
                            "create_comic",
                            {"series": "rats-and-chickens", "no_image": True},
                        )
                    )
                self.assertEqual(created["status"], "draft")
                run_id = created["run_id"]
                self.assertIsNone(created.get("id"))

                @sync_to_async
                def _assert_unpublished(pk: int) -> None:
                    self.assertFalse(
                        ComicRun.objects.filter(
                            pk=pk, status=ComicRun.Status.PUBLISHED
                        ).exists()
                    )
                    self.assertEqual(Article.objects.count(), 0)
                    ComicRun.objects.filter(pk=pk).update(
                        status=ComicRun.Status.IN_REVIEW
                    )

                await _assert_unpublished(run_id)

                queue1 = _tool_payload(
                    await client.call_tool(
                        "list_review_queue", {"status": "in_review", "limit": 10}
                    )
                )
                queue2 = _tool_payload(
                    await client.call_tool(
                        "list_review_queue", {"status": "in_review", "limit": 10}
                    )
                )
                self.assertTrue(queue1)
                preview1 = queue1[0]["panels"][0]["preview_url"]
                preview2 = queue2[0]["panels"][0]["preview_url"]
                self.assertEqual(preview1, preview2)
                self.assertTrue(
                    preview1.startswith(
                        f"http://127.0.0.1:{self.port}/api/comics/preview/"
                    )
                )

                got = _tool_payload(
                    await client.call_tool("get_comic_run", {"run_id": run_id})
                )
                self.assertEqual(got["run_id"], run_id)

                approved = _tool_payload(
                    await client.call_tool("approve_run", {"run_id": run_id})
                )
                self.assertEqual(approved["status"], "approved")

                @sync_to_async
                def _assert_approved_by_token(pk: int) -> None:
                    run = ComicRun.objects.get(pk=pk)
                    self.assertTrue(
                        any(
                            entry.get("by") == "token:Alfred"
                            for entry in (run.feedback_log or [])
                            if isinstance(entry, dict)
                        )
                    )

                await _assert_approved_by_token(run_id)

                with patch(
                    "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
                    return_value=_draft(),
                ), patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
                    created2 = _tool_payload(
                        await client.call_tool("create_comic", {"no_image": True})
                    )
                run_id2 = created2["run_id"]

                @sync_to_async
                def _mark_in_review(pk: int) -> None:
                    ComicRun.objects.filter(pk=pk).update(
                        status=ComicRun.Status.IN_REVIEW
                    )

                await _mark_in_review(run_id2)
                try:
                    await client.call_tool(
                        "reject_run", {"run_id": run_id2, "reason": "   "}
                    )
                    self.fail("expected reject without reason to fail")
                except Exception:  # noqa: BLE001
                    pass

                rejected = _tool_payload(
                    await client.call_tool(
                        "reject_run",
                        {
                            "run_id": run_id2,
                            "reason": "Needs a punchier last panel",
                        },
                    )
                )
                self.assertEqual(rejected["status"], "rejected")

                try:
                    await client.call_tool("publish_run", {"run_id": run_id})
                    self.fail("expected publish_run to fail without scope")
                except Exception:  # noqa: BLE001
                    pass

        async with httpx2.AsyncClient(
            headers={
                "Authorization": f"Bearer {self.publish_key}",
                "Host": "127.0.0.1",
            },
            timeout=httpx2.Timeout(30.0, read=300.0),
        ) as http_client:
            transport = streamable_http_client(url, http_client=http_client)
            async with Client(transport) as client:
                listed = await client.list_tools()
                self.assertIn("publish_run", {t.name for t in listed.tools})
                published = _tool_payload(
                    await client.call_tool("publish_run", {"run_id": run_id})
                )
                self.assertEqual(published.get("status"), "published")

                @sync_to_async
                def _assert_article(article_id: int) -> None:
                    self.assertTrue(Article.objects.filter(pk=article_id).exists())

                await _assert_article(published["id"])
