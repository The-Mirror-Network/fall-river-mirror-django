from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from api.markets import Quote, parse_chart


def _chart(price: float, previous: float, symbol: str = "BTC-USD") -> dict:
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": symbol,
                        "regularMarketPrice": price,
                        "chartPreviousClose": previous,
                    }
                }
            ]
        }
    }


class ParseChartTests(SimpleTestCase):
    def test_change_percent(self):
        quote = parse_chart(_chart(110, 100), "BTC-USD", "BTC")
        self.assertEqual(quote.label, "BTC")
        self.assertEqual(quote.price, 110)
        self.assertAlmostEqual(quote.change_pct, 10.0)

    def test_empty_result_is_none(self):
        self.assertIsNone(parse_chart({"chart": {"result": []}}, "QQQ", "QQQ"))


class MarketsApiTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @patch("api.router.cached_quotes")
    def test_returns_quotes(self, mock_quotes):
        mock_quotes.return_value = (
            [
                Quote(label="BTC", symbol="BTC-USD", price=67432.1, change_pct=1.25),
                Quote(label="GOLD", symbol="GC=F", price=3412.8, change_pct=-0.4),
            ],
            "",
        )
        response = self.client.get("/api/markets")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body["items"]), 2)
        self.assertEqual(body["items"][0]["label"], "BTC")
        self.assertEqual(body["items"][1]["symbol"], "GC=F")
        self.assertEqual(body["error"], "")

    @patch("api.router.cached_quotes", return_value=([], "Quotes unavailable"))
    def test_upstream_error_is_empty_tape(self, _mock_quotes):
        response = self.client.get("/api/markets")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["items"], [])
        self.assertIn("unavailable", body["error"])
