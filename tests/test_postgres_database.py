import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.schema import CreateTable
from dotenv import dotenv_values

from paper_trading import (
    _INITIALIZED_DATABASES,
    _database_url,
    _engine,
    accounts_table,
    execute_trade,
    get_account,
    portfolio_snapshots_table,
    record_portfolio_snapshot,
    transactions_table,
)


POSTGRES_TEST_URL = os.getenv("MACROVANIA_TEST_POSTGRES_URL")
if not POSTGRES_TEST_URL and Path(".env.local").is_file():
    POSTGRES_TEST_URL = dotenv_values(".env.local").get(
        "MACROVANIA_TEST_POSTGRES_URL"
    )


def _database_identity(database_url):
    normalized_url = _database_url(database_url)
    if normalized_url is None:
        return None
    parsed_url = make_url(normalized_url)
    if not parsed_url.host or not parsed_url.database:
        return None
    host = parsed_url.host.lower().replace("-pooler.", ".")
    return host, parsed_url.port or 5432, parsed_url.database


def _configured_application_database_urls():
    database_urls = [os.getenv("MACROVANIA_DATABASE")]
    for env_file in (".env", ".env.local"):
        if Path(env_file).is_file():
            database_urls.append(
                dotenv_values(env_file).get("MACROVANIA_DATABASE")
            )
    return [database_url for database_url in database_urls if database_url]


def _validate_test_database_url(test_url, application_urls):
    identity = _database_identity(test_url)
    if identity is None or not make_url(_database_url(test_url)).host.endswith(".neon.tech"):
        raise ValueError(
            "MACROVANIA_TEST_POSTGRES_URL must be a Neon PostgreSQL connection URL."
        )
    for application_url in application_urls:
        if _database_identity(application_url) == identity:
            raise ValueError(
                "The PostgreSQL test URL matches MACROVANIA_DATABASE; refusing to run."
            )
    return _database_url(test_url)


class PostgreSQLDialectTests(unittest.TestCase):
    def test_test_database_guard_rejects_sqlite_urls(self):
        with self.assertRaisesRegex(ValueError, "Neon PostgreSQL"):
            _validate_test_database_url(
                r"C:\data\macrovania.sqlite3",
                [],
            )

    def test_test_database_guard_rejects_the_application_database(self):
        application_url = (
            "postgresql://user:secret@ep-example-pooler.us-east-2.aws.neon.tech/"
            "macrovania"
        )
        test_url = (
            "postgresql://user:other-secret@ep-example.us-east-2.aws.neon.tech/"
            "macrovania"
        )

        with self.assertRaisesRegex(ValueError, "matches MACROVANIA_DATABASE"):
            _validate_test_database_url(test_url, [application_url])

    def test_schema_and_account_upsert_compile_for_postgresql(self):
        snapshot_ddl = str(
            CreateTable(portfolio_snapshots_table, if_not_exists=True).compile(
                dialect=postgresql.dialect()
            )
        )
        transaction_ddl = str(
            CreateTable(transactions_table, if_not_exists=True).compile(
                dialect=postgresql.dialect()
            )
        )
        account_insert = postgresql_insert(accounts_table).values(
            user_id="test-user",
            balance_cents=10000,
            starting_balance_cents=10000,
            holdings="{}",
        ).on_conflict_do_nothing(index_elements=[accounts_table.c.user_id])
        upsert_sql = str(account_insert.compile(dialect=postgresql.dialect()))

        self.assertIn("BIGSERIAL", snapshot_ddl)
        self.assertNotIn("AUTOINCREMENT", snapshot_ddl)
        self.assertIn("created_at TEXT", transaction_ddl)
        self.assertIn("ON CONFLICT (user_id) DO NOTHING", upsert_sql)


@unittest.skipUnless(
    POSTGRES_TEST_URL,
    "Set MACROVANIA_TEST_POSTGRES_URL to a disposable PostgreSQL database to run.",
)
class PostgreSQLConcurrencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_url = _validate_test_database_url(
            POSTGRES_TEST_URL,
            _configured_application_database_urls(),
        )
        cls.schema = "macrovania_test_" + uuid.uuid4().hex
        cls.admin_engine = create_engine(cls.test_url)
        with cls.admin_engine.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA "{cls.schema}"')

        cls.database_location = cls.test_url
        engine = _engine(cls.database_location)

        def set_test_search_path(connection):
            connection.exec_driver_sql(
                f'SET LOCAL search_path TO "{cls.schema}"'
            )

        cls.set_test_search_path = set_test_search_path
        event.listen(engine, "begin", cls.set_test_search_path)
        get_account(cls.database_location, "concurrent-user", "100.00")

    @classmethod
    def tearDownClass(cls):
        engine = _engine(cls.database_location)
        event.remove(engine, "begin", cls.set_test_search_path)
        engine.dispose()
        _INITIALIZED_DATABASES.discard(cls.database_location)
        with cls.admin_engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{cls.schema}" CASCADE')
        cls.admin_engine.dispose()

    def test_concurrent_retries_apply_a_trade_only_once(self):
        def submit_trade(_):
            return execute_trade(
                self.database_location,
                "concurrent-user",
                "100.00",
                "same-request",
                "NVDA",
                "buy",
                1,
                10,
            )

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(submit_trade, range(8)))

        self.assertTrue(all(result == results[0] for result in results))
        account = get_account(self.database_location, "concurrent-user", "100.00")
        self.assertEqual(account["balance"], 90.0)
        self.assertEqual(account["holdings"]["NVDA"]["shares"], 1)

    def test_record_portfolio_snapshot_executes_on_postgres(self):
        get_account(self.database_location, "snapshot-user", "100.00")
        execute_trade(
            self.database_location,
            "snapshot-user",
            "100.00",
            "snapshot-trade",
            "NVDA",
            "buy",
            1,
            10,
        )

        snapshots = record_portfolio_snapshot(
            self.database_location,
            "snapshot-user",
            {"NVDA": 12},
        )

        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0]["cash_balance"], 90.0)
        self.assertEqual(snapshots[0]["holdings_value"], 12.0)
        self.assertEqual(snapshots[0]["portfolio_value"], 102.0)


if __name__ == "__main__":
    unittest.main()
