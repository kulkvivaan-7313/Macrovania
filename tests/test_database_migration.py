import contextlib
import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

from paper_trading import (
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


if __name__ == "__main__":
    unittest.main()
