import argparse
import hashlib
import json
import os
import sqlite3
from pathlib import Path

from sqlalchemy import select, text

from paper_trading import (
    _database_url,
    _engine,
    _ensure_schema,
    accounts_table,
    auth_identities_table,
    portfolio_snapshots_table,
    transactions_table,
)


BATCH_SIZE = 500
TABLES = (
    (accounts_table, ("user_id",)),
    (auth_identities_table, ("provider", "provider_user_id")),
    (transactions_table, ("user_id", "request_id")),
    (portfolio_snapshots_table, ("id",)),
)


def _update_digest(digest, values):
    digest.update(
        json.dumps(values, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    digest.update(b"\n")


def _source_connection(path):
    source_uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"
    connection = sqlite3.connect(source_uri, uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _migrate(source_path, target_url, dry_run=False):
    source = _source_connection(source_path)
    engine = _engine(target_url)
    try:
        _ensure_schema(target_url, engine)
        source.execute("BEGIN")
        violations = source.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError("The SQLite source contains foreign-key violations.")

        source_tables = {
            row[0]
            for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        source_counts = {
            table.name: (
                source.execute(f'SELECT COUNT(*) FROM "{table.name}"').fetchone()[0]
                if table.name in source_tables
                else 0
            )
            for table, _keys in TABLES
        }

        if dry_run:
            with engine.connect() as target:
                target_counts = {
                    table.name: target.execute(
                        text(f'SELECT COUNT(*) FROM "{table.name}"')
                    ).scalar_one()
                    for table, _keys in TABLES
                }
            if any(target_counts.values()):
                raise RuntimeError(
                    "The PostgreSQL target is not empty; no data was imported."
                )
            print("Dry run passed. SQLite rows: " + json.dumps(source_counts, sort_keys=True))
            return

        with engine.begin() as target:
            if target.dialect.name == "postgresql":
                target.exec_driver_sql(
                    "LOCK TABLE accounts, auth_identities, transactions, portfolio_snapshots "
                    "IN ACCESS EXCLUSIVE MODE"
                )
            target_counts = {
                table.name: target.execute(
                    text(f'SELECT COUNT(*) FROM "{table.name}"')
                ).scalar_one()
                for table, _keys in TABLES
            }
            if any(target_counts.values()):
                raise RuntimeError(
                    "The PostgreSQL target is not empty; no data was imported."
                )

            source_digests = {}
            for table, key_names in TABLES:
                source_digests[table.name] = hashlib.sha256().hexdigest()
                if source_counts[table.name] == 0:
                    continue
                columns = list(table.columns)
                source_columns = {
                    row["name"]
                    for row in source.execute(
                        f'PRAGMA table_info("{table.name}")'
                    )
                }
                column_sql = ", ".join(
                    f'"{column.name}"'
                    if column.name in source_columns
                    else f'NULL AS "{column.name}"'
                    for column in columns
                )
                order_sql = ", ".join(f'"{key}"' for key in key_names)
                cursor = source.execute(
                    f'SELECT {column_sql} FROM "{table.name}" ORDER BY {order_sql}'
                )
                digest = hashlib.sha256()
                while True:
                    rows = cursor.fetchmany(BATCH_SIZE)
                    if not rows:
                        break
                    batch = [dict(row) for row in rows]
                    for row in batch:
                        _update_digest(digest, [row[column.name] for column in columns])
                    target.execute(table.insert(), batch)
                source_digests[table.name] = digest.hexdigest()

            if target.dialect.name == "postgresql":
                target.execute(
                    text(
                        """
                        SELECT setval(
                            pg_get_serial_sequence('portfolio_snapshots', 'id'),
                            COALESCE(MAX(id), 1),
                            MAX(id) IS NOT NULL
                        )
                        FROM portfolio_snapshots
                        """
                    )
                )

            for table, key_names in TABLES:
                columns = list(table.columns)
                statement = select(*columns).order_by(
                    *(table.c[key] for key in key_names)
                )
                result = target.execute(statement).mappings()
                digest = hashlib.sha256()
                copied_count = 0
                while True:
                    rows = result.fetchmany(BATCH_SIZE)
                    if not rows:
                        break
                    for row in rows:
                        _update_digest(
                            digest,
                            [row[column.name] for column in columns],
                        )
                        copied_count += 1
                if copied_count != source_counts[table.name]:
                    raise RuntimeError(
                        f"Row-count verification failed for {table.name}."
                    )
                if digest.hexdigest() != source_digests[table.name]:
                    raise RuntimeError(
                        f"Content verification failed for {table.name}."
                    )

        print(
            "Migration verified. Imported rows: "
            + json.dumps(source_counts, sort_keys=True)
        )
    finally:
        source.close()
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Copy Macrovania's SQLite trading data to an empty PostgreSQL database."
    )
    parser.add_argument("--source", required=True, help="SQLite backup file to read")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check the source and verify the PostgreSQL target is empty without importing",
    )
    args = parser.parse_args()

    raw_target_url = os.getenv("MACROVANIA_POSTGRES_URL")
    if not raw_target_url or not _database_url(raw_target_url):
        parser.error("Set MACROVANIA_POSTGRES_URL to a PostgreSQL connection URL.")

    _migrate(args.source, raw_target_url, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
