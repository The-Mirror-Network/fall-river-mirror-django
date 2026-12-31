"""MCP storyline tool scope checks (unit-level, no live ASGI)."""

from __future__ import annotations

from django.test import TestCase

from api.mcp_server import TOOL_SCOPES
from api.models.api_client_token import (
    SCOPE_COMICS_CREATE,
    SCOPE_STORYLINES_MANAGE,
    SCOPE_STORYLINES_READ,
)


class McpStorylineScopeCatalogTests(TestCase):
    def test_read_and_manage_tools_registered(self):
        self.assertEqual(TOOL_SCOPES["list_storylines"], SCOPE_STORYLINES_READ)
        self.assertEqual(TOOL_SCOPES["get_storyline"], SCOPE_STORYLINES_READ)
        self.assertEqual(TOOL_SCOPES["get_storyline_timeline"], SCOPE_STORYLINES_READ)
        self.assertEqual(TOOL_SCOPES["set_storyline_status"], SCOPE_STORYLINES_MANAGE)
        self.assertEqual(TOOL_SCOPES["create_storyline"], SCOPE_STORYLINES_MANAGE)

    def test_comics_create_does_not_grant_storyline_manage(self):
        self.assertNotEqual(TOOL_SCOPES["create_comic"], SCOPE_STORYLINES_MANAGE)
        self.assertEqual(TOOL_SCOPES["create_comic"], SCOPE_COMICS_CREATE)
