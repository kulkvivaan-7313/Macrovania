import os
import tempfile
import unittest
from unittest.mock import patch

import app as flask_app
from paper_trading import (
    TradeError,
    execute_trade,
    get_account,
    resolve_provider_identity,
)


class PaperTradingApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        flask_app.app.config.update(
            TESTING=True,
            DATABASE=os.path.join(self.temp_dir.name, "accounts.sqlite3"),
            PAPER_STARTING_BALANCE="100.00",
        )
        flask_app.stock_cache.update(prices={}, last_updated=0)
        self.client = flask_app.app.test_client()
        with self.client.session_transaction() as session:
            session["google_user"] = {"sub": "google-user-1", "email": "user@example.com"}
        self.market_data = patch("app.get_stock_data", return_value=(10.00, {}))
        self.market_data.start()
        self.addCleanup(self.market_data.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def submit_trade(self, ticker, side, quantity, request_id="request-1", **extra):
        body = {"ticker": ticker, "side": side, "quantity": quantity}
        body.update(extra)
        return self.client.post(
            "/api/trades",
            json=body,
            headers={"Idempotency-Key": request_id},
        )

    def test_buy_uses_server_price_and_updates_cash_and_cost_basis(self):
        response = self.submit_trade("NVDA", "buy", 3, price=0.01, balance=999999)

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["price"], 10.0)
        self.assertEqual(result["total"], 30.0)
        self.assertEqual(result["account"]["balance"], 70.0)
        self.assertEqual(
            result["account"]["holdings"]["NVDA"],
            {"shares": 3, "total_cost": 30.0},
        )

    def test_sell_credits_cash_and_realizes_profit_using_proportional_basis(self):
        self.submit_trade("NVDA", "buy", 3)
        self.market_data.stop()
        with patch("app.get_stock_data", return_value=(12.00, {})):
            response = self.submit_trade("NVDA", "sell", 1, request_id="request-2")

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["total"], 12.0)
        self.assertEqual(result["realized_profit_loss"], 2.0)
        self.assertEqual(result["account"]["balance"], 82.0)
        self.assertEqual(
            result["account"]["holdings"]["NVDA"],
            {"shares": 2, "total_cost": 20.0},
        )

    def test_sell_reports_a_realized_loss(self):
        self.submit_trade("NVDA", "buy", 1)
        with patch("app.get_stock_data", return_value=(8.00, {})):
            response = self.submit_trade("NVDA", "sell", 1, request_id="request-2")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["realized_profit_loss"], -2.0)

    def test_insufficient_funds_do_not_change_account(self):
        response = self.submit_trade("NVDA", "buy", 11)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["code"], "insufficient_funds")
        account = self.client.get("/api/account").get_json()["account"]
        self.assertEqual(account["balance"], 100.0)
        self.assertEqual(account["holdings"], {})

    def test_invalid_quantities_are_rejected(self):
        for quantity in (0, -1, 1.5, True, "2"):
            with self.subTest(quantity=quantity):
                response = self.submit_trade("NVDA", "buy", quantity)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json()["code"], "invalid_quantity")

    def test_cannot_sell_more_shares_than_owned(self):
        response = self.submit_trade("NVDA", "sell", 1)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["code"], "insufficient_holdings")
        account = self.client.get("/api/account").get_json()["account"]
        self.assertEqual(account["balance"], 100.0)
        self.assertEqual(account["holdings"], {})

    def test_portfolio_history_records_real_values_over_time(self):
        self.submit_trade("NVDA", "buy", 1)

        with patch("app.get_stock_data", return_value=(12.00, {})):
            first = self.client.get("/api/portfolio-history")
        with patch("app.get_stock_data", return_value=(14.00, {})):
            second = self.client.get("/api/portfolio-history")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        snapshots = second.get_json()["snapshots"]
        self.assertEqual(len(snapshots), 2)
        self.assertEqual(snapshots[0]["holdings_value"], 12.0)
        self.assertEqual(snapshots[0]["portfolio_value"], 102.0)
        self.assertEqual(snapshots[1]["holdings_value"], 14.0)
        self.assertEqual(snapshots[1]["portfolio_value"], 104.0)
        self.assertEqual(second.headers["Cache-Control"], "no-store")

    def test_portfolio_history_does_not_save_snapshot_without_a_price(self):
        self.submit_trade("NVDA", "buy", 1)
        with patch("app.get_stock_data", return_value=None):
            unavailable = self.client.get("/api/portfolio-history")
        with patch("app.get_stock_data", return_value=(12.00, {})):
            available = self.client.get("/api/portfolio-history")

        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(available.status_code, 200)
        self.assertEqual(len(available.get_json()["snapshots"]), 1)

    def test_portfolio_data_calculates_positions_and_preserves_history_on_refresh(self):
        self.submit_trade("NVDA", "buy", 2)
        quote = {
            "previous_close": 11.0,
            "07. latest trading day": "2026-12-07",
            "latest trading timestamp": "2026-12-07T15:00:00+00:00",
        }

        with patch("app.get_stock_data", return_value=(12.0, quote)):
            first = self.client.get("/api/portfolio")
            refreshed = self.client.get("/api/portfolio")

        self.assertEqual(first.status_code, 200)
        result = first.get_json()
        self.assertEqual(result["summary"]["portfolio_value"], 104.0)
        self.assertEqual(result["summary"]["cash_balance"], 80.0)
        self.assertEqual(result["summary"]["unrealized_profit_loss"], 4.0)
        self.assertEqual(result["summary"]["overall_profit_loss"], 4.0)
        self.assertEqual(result["summary"]["overall_return_percent"], 4.0)
        self.assertEqual(result["summary"]["daily_change"], 2.0)
        self.assertAlmostEqual(result["summary"]["daily_change_percent"], 2 / 22 * 100)
        self.assertEqual(result["positions"][0]["shares"], 2)
        self.assertEqual(result["positions"][0]["latest_trading_day"], "2026-12-07")
        self.assertEqual(result["positions"][0]["average_cost"], 10.0)
        self.assertEqual(result["positions"][0]["market_value"], 24.0)
        self.assertIsNotNone(result["transactions"][0]["timestamp"])
        refreshed_result = refreshed.get_json()
        self.assertEqual(len(refreshed_result["snapshots"]), 2)
        self.assertEqual(len(refreshed_result["transactions"]), 1)
        self.assertEqual(
            self.client.get("/api/account").get_json()["account"]["holdings"]["NVDA"],
            {"shares": 2, "total_cost": 20.0},
        )

    def test_portfolio_daily_change_requires_matching_trading_days(self):
        self.submit_trade("NVDA", "buy", 1)
        self.submit_trade("AAPL", "buy", 1, request_id="request-2")
        quotes = {
            "NVDA": (12.0, {
                "previous_close": 11.0,
                "07. latest trading day": "2026-12-07",
            }),
            "AAPL": (22.0, {
                "previous_close": 21.0,
                "07. latest trading day": "2026-12-04",
            }),
        }

        with patch(
            "app.get_stock_data",
            side_effect=lambda ticker, *_args: quotes[ticker],
        ):
            result = self.client.get("/api/portfolio").get_json()

        self.assertIsNone(result["summary"]["daily_change"])
        self.assertIsNone(result["summary"]["daily_change_percent"])
        self.assertEqual(result["positions"][0]["daily_change"], 1.0)
        self.assertEqual(result["positions"][1]["daily_change"], 1.0)

    def test_portfolio_data_does_not_show_or_record_stale_prices(self):
        self.submit_trade("NVDA", "buy", 1)

        with patch("app.get_stock_data", return_value=None):
            unavailable = self.client.get("/api/portfolio")

        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(unavailable.get_json()["code"], "price_unavailable")
        with patch("app.get_stock_data", return_value=(12.0, {"previous_close": 11.0})):
            available = self.client.get("/api/portfolio")
        self.assertEqual(available.status_code, 200)
        self.assertEqual(len(available.get_json()["snapshots"]), 1)

    def test_stock_history_is_limited_to_a_users_current_holdings(self):
        self.submit_trade("NVDA", "buy", 1)
        history = [{"timestamp": "2026-12-07T00:00:00Z", "close": 12.0}]

        with patch("app.get_stock_history", return_value=history) as get_history:
            response = self.client.get("/api/stocks/nvda/history")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["history"], history)
        get_history.assert_called_once_with("NVDA", flask_app.API_KEY)

        unheld = self.client.get("/api/stocks/TSLA/history")
        self.assertEqual(unheld.status_code, 404)

    def test_submission_key_prevents_duplicate_trades_and_account_isolation(self):
        first = self.submit_trade("NVDA", "buy", 2, request_id="same-key")
        duplicate = self.submit_trade("NVDA", "buy", 2, request_id="same-key")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(
            duplicate.get_json()["account"]["holdings"]["NVDA"]["shares"],
            2,
        )
        with self.client.session_transaction() as session:
            session["google_user"] = {"sub": "google-user-2", "email": "other@example.com"}
        other_account = self.client.get("/api/account").get_json()["account"]
        self.assertEqual(other_account["balance"], 100.0)
        self.assertEqual(other_account["holdings"], {})

    def test_submission_key_cannot_be_reused_for_another_trade(self):
        self.submit_trade("NVDA", "buy", 2, request_id="same-key")

        response = self.submit_trade("NVDA", "buy", 3, request_id="same-key")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["code"], "duplicate_submission")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_trade_endpoints_require_google_authentication(self):
        with self.client.session_transaction() as session:
            session.clear()

        account_response = self.client.get("/api/account")
        trade_response = self.submit_trade("NVDA", "buy", 1)

        self.assertEqual(account_response.status_code, 401)
        self.assertEqual(trade_response.status_code, 401)
        self.assertEqual(account_response.mimetype, "application/json")
        self.assertEqual(trade_response.mimetype, "application/json")
        self.assertEqual(account_response.headers["Cache-Control"], "no-store")
        self.assertEqual(trade_response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/api/portfolio-history").status_code, 401)
        self.assertEqual(self.client.get("/macrovania").status_code, 302)
        for path in ("/overview", "/markets", "/portfolio"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 302)

    def test_dashboard_pages_render_for_authenticated_users(self):
        pages = (
            ("/overview", b"Welcome to Macrovania."),
            ("/markets", b"Market Watch"),
            ("/portfolio", b"My Portfolio"),
        )

        for path, expected_content in pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected_content, response.data)
                self.assertIn(b"Sign Out", response.data)

    def test_signout_clears_the_login_session(self):
        response = self.client.post("/signout")

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            self.assertNotIn("google_user", session)

    def test_github_signin_redirect_requires_valid_mode(self):
        invalid = self.client.get("/auth/github?mode=unknown")
        self.assertEqual(invalid.status_code, 400)

        with patch.object(
            flask_app.oauth.github,
            "authorize_redirect",
            return_value=flask_app.redirect("https://github.com/login/oauth/authorize"),
        ) as authorize_redirect:
            response = self.client.get(
                "/auth/github?mode=login",
                base_url="http://127.0.0.1:5000",
            )

        self.assertEqual(response.status_code, 302)
        authorize_redirect.assert_called_once()
        self.assertTrue(authorize_redirect.call_args.args[0].endswith("/auth/github/callback"))
        with self.client.session_transaction(
            base_url="http://127.0.0.1:5000"
        ) as session:
            self.assertEqual(session["auth_mode"], "login")

    def test_google_signin_canonicalizes_localhost_before_storing_state(self):
        response = self.client.get(
            "/auth/google?mode=login",
            base_url="http://localhost:5000",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.headers["Location"],
            "http://127.0.0.1:5000/auth/google?mode=login",
        )
        with patch.object(
            flask_app.oauth.google,
            "authorize_redirect",
            return_value=flask_app.redirect("https://accounts.google.com/"),
        ) as authorize_redirect:
            provider_response = self.client.get(
                response.headers["Location"],
                base_url="http://127.0.0.1:5000",
            )

        self.assertEqual(provider_response.status_code, 302)
        authorize_redirect.assert_called_once_with(
            "http://127.0.0.1:5000/auth/google/callback"
        )
        self.assertIn("session=", provider_response.headers["Set-Cookie"])
        with self.client.session_transaction(
            base_url="http://127.0.0.1:5000"
        ) as session:
            self.assertEqual(session["auth_mode"], "login")

    def test_github_signin_uses_canonical_localhost_origin_too(self):
        response = self.client.get(
            "/auth/github?mode=signup",
            base_url="http://localhost:5000",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.headers["Location"],
            "http://127.0.0.1:5000/auth/github?mode=signup",
        )
        with patch.object(
            flask_app.oauth.github,
            "authorize_redirect",
            return_value=flask_app.redirect("https://github.com/login/oauth/authorize"),
        ) as authorize_redirect:
            provider_response = self.client.get(
                response.headers["Location"],
                base_url="http://127.0.0.1:5000",
            )

        self.assertEqual(provider_response.status_code, 302)
        authorize_redirect.assert_called_once_with(
            "http://127.0.0.1:5000/auth/github/callback"
        )

    def test_github_callback_creates_provider_scoped_authenticated_session(self):
        class GitHubResponse:
            status_code = 200

            @staticmethod
            def json():
                return {"id": 12345, "login": "macrovania-user", "name": None, "email": None}

        with self.client.session_transaction() as session:
            session["auth_mode"] = "signup"
        with patch.object(flask_app.oauth.github, "authorize_access_token", return_value={}):
            with patch.object(flask_app.oauth.github, "get", return_value=GitHubResponse()):
                response = self.client.get("/auth/github/callback")

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            self.assertTrue(session["authenticated_user"]["id"])
            self.assertEqual(session["authenticated_user"]["provider"], "github")
            self.assertEqual(session["authenticated_user"]["name"], "macrovania-user")
            self.assertNotIn("auth_mode", session)
        account_response = self.client.get("/api/account")
        self.assertEqual(account_response.status_code, 200)
        self.assertEqual(account_response.get_json()["account"]["balance"], 100.0)

    def test_provider_login_reuses_the_account_created_at_signup(self):
        user_id = resolve_provider_identity(
            flask_app.app.config["DATABASE"],
            "github",
            "12345",
            "signup",
            "github:12345",
            "100.00",
        )
        execute_trade(
            flask_app.app.config["DATABASE"],
            user_id,
            "100.00",
            "signup-trade",
            "NVDA",
            "buy",
            1,
            10,
        )

        logged_in_user_id = resolve_provider_identity(
            flask_app.app.config["DATABASE"],
            "github",
            "12345",
            "login",
            "github:12345",
            "100.00",
        )

        self.assertEqual(logged_in_user_id, user_id)
        account = get_account(
            flask_app.app.config["DATABASE"],
            logged_in_user_id,
            "100.00",
        )
        self.assertEqual(account["balance"], 90.0)
        self.assertEqual(account["holdings"]["NVDA"]["shares"], 1)

    def test_provider_login_migrates_an_existing_legacy_account(self):
        database = flask_app.app.config["DATABASE"]
        execute_trade(
            database,
            "github:54321",
            "100.00",
            "legacy-trade",
            "NVDA",
            "buy",
            1,
            10,
        )

        user_id = resolve_provider_identity(
            database,
            "github",
            "54321",
            "login",
            "github:54321",
            "100.00",
        )

        self.assertEqual(user_id, "github:54321")
        account = get_account(database, user_id, "100.00")
        self.assertEqual(account["balance"], 90.0)
        self.assertEqual(account["holdings"]["NVDA"]["shares"], 1)

    def test_provider_login_does_not_silently_create_a_fresh_account(self):
        with self.assertRaises(TradeError) as error:
            resolve_provider_identity(
                flask_app.app.config["DATABASE"],
                "google",
                "unknown-google-user",
                "login",
                "unknown-google-user",
                "100.00",
            )

        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(error.exception.error_code, "identity_not_registered")


if __name__ == "__main__":
    unittest.main()
