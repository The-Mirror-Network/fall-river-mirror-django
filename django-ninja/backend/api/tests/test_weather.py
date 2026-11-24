from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from api.weather import Conditions, condition_label, parse_forecast


def _payload(temp: float, code: int, high: float = 70, low: float = 50) -> dict:
    return {
        "current": {"temperature_2m": temp, "weather_code": code},
        "daily": {
            "temperature_2m_max": [high],
            "temperature_2m_min": [low],
        },
    }


class ParseForecastTests(SimpleTestCase):
    def test_rounds_temp_and_maps_code(self):
        conditions = parse_forecast(_payload(47.6, 61))
        self.assertEqual(conditions.location, "Fall River")
        self.assertEqual(conditions.temp_f, 48)
        self.assertEqual(conditions.high_f, 70)
        self.assertEqual(conditions.low_f, 50)
        self.assertEqual(conditions.condition, "Rain")

    def test_missing_temp_is_none(self):
        self.assertIsNone(parse_forecast({"current": {"weather_code": 0}}))

    def test_clear_label(self):
        self.assertEqual(condition_label(0), "Clear")
        self.assertEqual(condition_label(95), "Storm")


class WeatherApiTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @patch("api.router.cached_conditions")
    def test_returns_conditions(self, mock_conditions):
        mock_conditions.return_value = (
            Conditions(
                location="Fall River",
                temp_f=48,
                high_f=55,
                low_f=41,
                condition="Cloudy",
            ),
            "",
        )
        response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["location"], "Fall River")
        self.assertEqual(body["temp_f"], 48)
        self.assertEqual(body["condition"], "Cloudy")
        self.assertEqual(body["error"], "")

    @patch("api.router.cached_conditions", return_value=(None, "Weather unavailable"))
    def test_upstream_error_is_empty(self, _mock_conditions):
        response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsNone(body["temp_f"])
        self.assertIn("unavailable", body["error"])
