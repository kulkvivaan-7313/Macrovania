import unittest
from unittest.mock import Mock, patch

from main import get_stock_history


class StockHistoryTests(unittest.TestCase):
    def test_get_stock_history_returns_valid_daily_closes_from_iex(self):
        response = Mock()
        response.json.return_value = {
            "bars": [
                {"t": "2026-12-02T00:00:00Z", "c": 11},
                {"t": "2026-12-01T00:00:00Z", "c": 10.5},
                {"t": "2026-12-03T00:00:00Z", "c": "invalid"},
            ]
        }

        with patch("main.API_SECRET", "test-secret"), patch(
            "main.requests.get", return_value=response
        ) as get:
            history = get_stock_history("NVDA", "test-key")

        self.assertEqual(
            history,
            [
                {"timestamp": "2026-12-01T00:00:00Z", "close": 10.5},
                {"timestamp": "2026-12-02T00:00:00Z", "close": 11.0},
            ],
        )
        self.assertEqual(get.call_args.kwargs["params"]["timeframe"], "1Day")
        self.assertEqual(get.call_args.kwargs["params"]["feed"], "iex")


if __name__ == "__main__":
    unittest.main()
