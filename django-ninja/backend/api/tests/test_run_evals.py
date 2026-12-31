"""Evals harness guards and metrics helpers."""

from __future__ import annotations

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from io import StringIO

from api.management.commands.run_evals import _pairwise_f1, _pairs_from_assignments


class EvalsHelperTests(SimpleTestCase):
    def test_pairwise_f1_perfect(self):
        pairs = {("a", "b"), ("a", "c"), ("b", "c")}
        self.assertEqual(_pairwise_f1(pairs, pairs), 1.0)

    def test_pairs_from_assignments(self):
        pairs = _pairs_from_assignments({"g1": "s1", "g2": "s1", "g3": None})
        self.assertEqual(pairs, {("g1", "g2")})


class EvalsCommandTests(TestCase):
    @override_settings(DJANGO_ENVIRONMENT="prod")
    def test_refuses_prod(self):
        with self.assertRaises(CommandError):
            call_command("run_evals", "--suite", "storylines", stdout=StringIO())

    @override_settings(DJANGO_ENVIRONMENT="test")
    def test_runs_example_golden_and_rolls_back(self):
        out = StringIO()
        call_command(
            "run_evals",
            "--suite",
            "storylines",
            "--golden",
            "example",
            "--label",
            "unit",
            stdout=out,
        )
        self.assertIn("Wrote", out.getvalue())
