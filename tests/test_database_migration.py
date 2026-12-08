import contextlib
import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

from paper_trading import (
    get_trade_history,
    execute_trade,
    get_account,
    record_portfolio_snapshot,
    resolve_provider_identity,
)
from scripts.migrate_sqlite_to_postgres import _migrate


class SQLiteMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.source_path = os.path.join(self.temp_dir.name, "source.sqlite3")
        self.target_path = os.path.join(self.temp_dir.name, "target.sqlite3")
        get_account(self.source_path, "google-user", "100.00")
        execute_trade(
            self.source_path,
            "google-user",
            "100.00",
            "trade-1",
            "NVDA",
            "buy",
            2,
            10,
        )
        record_portfolio_snapshot(self.source_path, "google-user", {"NVDA": 12})
        resolve_provider_identity(
            self.source_path,
            "google",
            "google-subject",
            "login",
            "google-user",
            "100.00",
        )
        self.addCleanup(self.temp_dir.cleanup)

    def _rows(self, path, table, ordering):
        with closing(sqlite3.connect(path)) as connection:
            return connection.execute(
                f"SELECT * FROM {table} ORDER BY {ordering}"
            ).fetchall()

    def test_import_preserves_accounts_transactions_and_snapshots(self):
        source_data = (
            self._rows(self.source_path, "accounts", "user_id"),
            self._rows(self.source_path, "auth_identities", "provider, provider_user_id"),
            self._rows(self.source_path, "transactions", "user_id, request_id"),
            self._rows(self.source_path, "portfolio_snapshots", "id"),
        )

        with contextlib.redirect_stdout(io.StringIO()):
            _migrate(self.source_path, self.target_path)

        target_data = (
            self._rows(self.target_path, "accounts", "user_id"),
            self._rows(self.target_path, "auth_identities", "provider, provider_user_id"),
            self._rows(self.target_path, "transactions", "user_id, request_id"),
            self._rows(self.target_path, "portfolio_snapshots", "id"),
        )
        self.assertEqual(target_data, source_data)
        self.assertEqual(
            get_account(self.source_path, "google-user", "100.00"),
            get_account(self.target_path, "google-user", "100.00"),
        )

    def test_dry_run_does_not_import_data(self):
        with contextlib.redirect_stdout(io.StringIO()):
            _migrate(self.source_path, self.target_path, dry_run=True)

        for table in ("accounts", "transactions", "portfolio_snapshots"):
            with closing(sqlite3.connect(self.target_path)) as connection:
                count = connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
            self.assertEqual(count, 0)

    def test_import_refuses_a_nonempty_target_without_changing_either_database(self):
        get_account(self.target_path, "existing-user", "50.00")
        source_accounts = self._rows(self.source_path, "accounts", "user_id")

        with self.assertRaisesRegex(RuntimeError, "target is not empty"):
            _migrate(self.source_path, self.target_path)

        self.assertEqual(
            self._rows(self.source_path, "accounts", "user_id"),
            source_accounts,
        )
        self.assertEqual(
            get_account(self.target_path, "existing-user", "50.00")["balance"],
            50.0,
        )

    def test_import_supports_legacy_sources_without_identity_table(self):
        with closing(sqlite3.connect(self.source_path)) as connection:
            connection.execute("DROP TABLE auth_identities")
            connection.commit()

        with contextlib.redirect_stdout(io.StringIO()):
            _migrate(self.source_path, self.target_path)

        with closing(sqlite3.connect(self.target_path)) as connection:
            identity_count = connection.execute(
                "SELECT COUNT(*) FROM auth_identities"
            ).fetchone()[0]
        self.assertEqual(identity_count, 0)

    def test_existing_transactions_get_nullable_timestamps_without_data_loss(self):
        legacy_path = os.path.join(self.temp_dir.name, "legacy.sqlite3")
        response = (
            '{"ticker":"NVDA","side":"buy","quantity":1,"price":10,'
            '"total":10,"realized_profit_loss":null}'
        )
        with closing(sqlite3.connect(legacy_path)) as connection:
            connection.execute("""
                CREATE TABLE transactions (
                    user_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    request_fingerprint TEXT NOT NULL,
                    response TEXT NOT NULL,
                    PRIMARY KEY (user_id, request_id)
                )
            """)
            connection.execute(
                "INSERT INTO transactions VALUES (?, ?, ?, ?)",
                ("legacy-user", "legacy-trade", '["NVDA","buy",1]', response),
            )
            connection.commit()

        history = get_trade_history(legacy_path, "legacy-user")

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["ticker"], "NVDA")
        self.assertEqual(history[0]["side"], "buy")
        self.assertIsNone(history[0]["timestamp"])
        with closing(sqlite3.connect(legacy_path)) as connection:
            transaction_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(transactions)")
            }
        self.assertIn("created_at", transaction_columns)

    def test_import_supports_legacy_transactions_without_timestamps(self):
        with closing(sqlite3.connect(self.source_path)) as connection:
            connection.execute("ALTER TABLE transactions DROP COLUMN created_at")
            connection.commit()

        with contextlib.redirect_stdout(io.StringIO()):
            _migrate(self.source_path, self.target_path)

        history = get_trade_history(self.target_path, "google-user")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["ticker"], "NVDA")
        self.assertIsNone(history[0]["timestamp"])


if __name__ == "__main__":
    unittest.main()
