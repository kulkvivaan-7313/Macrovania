import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from functools import lru_cache

from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    URL,
    create_engine,
    event,
    inspect,
    text,
)
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateTable


MAX_CENTS = 2**63 - 1
_SCHEMA_LOCK = threading.Lock()
_INITIALIZED_DATABASES = set()

metadata = MetaData()
accounts_table = Table(
    "accounts",
    metadata,
    Column("user_id", Text, primary_key=True),
    Column("balance_cents", BigInteger, nullable=False),
    Column("starting_balance_cents", BigInteger, nullable=False),
    Column("holdings", Text, nullable=False),
)
auth_identities_table = Table(
    "auth_identities",
    metadata,
    Column("provider", Text, primary_key=True),
    Column("provider_user_id", Text, primary_key=True),
    Column("user_id", Text, ForeignKey("accounts.user_id"), nullable=False),
)
transactions_table = Table(
    "transactions",
    metadata,
    Column("user_id", Text, ForeignKey("accounts.user_id"), primary_key=True, nullable=False),
    Column("request_id", Text, primary_key=True, nullable=False),
    Column("request_fingerprint", Text, nullable=False),
    Column("response", Text, nullable=False),
    Column("created_at", Text, nullable=True),
)
portfolio_snapshots_table = Table(
    "portfolio_snapshots",
    metadata,
    Column(
        "id",
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    ),
    Column("user_id", Text, ForeignKey("accounts.user_id"), nullable=False),
    Column("snapshot_at", Text, nullable=False),
    Column("cash_cents", BigInteger, nullable=False),
    Column("holdings_value_cents", BigInteger, nullable=False),
    Column("portfolio_value_cents", BigInteger, nullable=False),
)


class TradeError(Exception):
    def __init__(self, message, status_code, error_code):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


def _money_to_cents(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise TradeError("The configured starting balance is invalid.", 500, "invalid_configuration")

    if not amount.is_finite() or amount < 0:
        raise TradeError("The configured starting balance is invalid.", 500, "invalid_configuration")

    try:
        cents = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise TradeError("The configured starting balance is too large.", 500, "invalid_configuration")
    if cents > MAX_CENTS:
        raise TradeError("The configured starting balance is too large.", 500, "invalid_configuration")
    return cents


def _request_fingerprint(ticker, side, quantity):
    return json.dumps([ticker, side, quantity], separators=(",", ":"))


def _database_url(database_location):
    if database_location.startswith("postgres://"):
        return "postgresql+psycopg://" + database_location[len("postgres://"):]
    if database_location.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_location[len("postgresql://"):]
    if database_location.startswith("postgresql+psycopg://"):
        return database_location
    return None


@lru_cache(maxsize=32)
def _engine(database_location):
    database_url = _database_url(database_location)
    if database_url:
        return create_engine(database_url, pool_pre_ping=True)

    os.makedirs(os.path.dirname(os.path.abspath(database_location)), exist_ok=True)
    engine = create_engine(
        URL.create("sqlite", database=database_location),
        connect_args={"timeout": 10},
        poolclass=NullPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    return engine


def _ensure_schema(database_location, engine):
    if database_location in _INITIALIZED_DATABASES:
        return
    with _SCHEMA_LOCK:
        if database_location in _INITIALIZED_DATABASES:
            return
        with engine.begin() as connection:
            if connection.dialect.name == "postgresql":
                connection.execute(text("SELECT pg_advisory_xact_lock(724198311)"))
            for table in metadata.sorted_tables:
                connection.execute(CreateTable(table, if_not_exists=True))
            transaction_columns = {
                column["name"] for column in inspect(connection).get_columns("transactions")
            }
            if "created_at" not in transaction_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE transactions ADD COLUMN created_at TEXT"
                )
        _INITIALIZED_DATABASES.add(database_location)


@contextmanager
def _connect(database_location):
    engine = _engine(database_location)
    _ensure_schema(database_location, engine)
    with engine.connect() as connection:
        yield connection


@contextmanager
def _transaction(connection):
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    else:
        connection.begin()
    try:
        yield
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()


def _insert_account_if_missing(connection, user_id, starting_balance_cents):
    insert = (
        sqlite_insert(accounts_table)
        if connection.dialect.name == "sqlite"
        else postgresql_insert(accounts_table)
    )
    connection.execute(
        insert.values(
            user_id=user_id,
            balance_cents=starting_balance_cents,
            starting_balance_cents=starting_balance_cents,
            holdings="{}",
        ).on_conflict_do_nothing(index_elements=[accounts_table.c.user_id])
    )


def _account_from_row(row):
    stored_holdings = json.loads(row["holdings"])
    holdings = {
        ticker: {
            "shares": holding["shares"],
            "total_cost": holding["total_cost_cents"] / 100,
        }
        for ticker, holding in stored_holdings.items()
    }
    return {
        "balance": row["balance_cents"] / 100,
        "starting_balance": row["starting_balance_cents"] / 100,
        "holdings": holdings,
    }


def get_account(database_path, user_id, starting_balance):
    starting_balance_cents = _money_to_cents(starting_balance)
    with _connect(database_path) as connection:
        with _transaction(connection):
            _insert_account_if_missing(connection, user_id, starting_balance_cents)
            row = connection.execute(
                text("SELECT * FROM accounts WHERE user_id = :user_id"),
                {"user_id": user_id},
            ).mappings().one()
            return _account_from_row(row)


def resolve_provider_identity(
    database_path,
    provider,
    provider_user_id,
    mode,
    legacy_user_id,
    starting_balance,
):
    if provider not in ("google", "github") or not provider_user_id:
        raise TradeError("The provider account is invalid.", 400, "invalid_identity")
    if not isinstance(legacy_user_id, str) or not legacy_user_id:
        raise TradeError("The provider account is invalid.", 400, "invalid_identity")
    if mode not in ("signup", "login"):
        raise TradeError("Invalid authentication mode.", 400, "invalid_authentication_mode")

    starting_balance_cents = _money_to_cents(starting_balance)
    with _connect(database_path) as connection:
        with _transaction(connection):
            identity = connection.execute(
                text("""
                SELECT user_id
                FROM auth_identities
                WHERE provider = :provider AND provider_user_id = :provider_user_id
                """),
                {"provider": provider, "provider_user_id": str(provider_user_id)},
            ).mappings().first()

            if identity is not None:
                if mode == "signup":
                    raise TradeError(
                        "This identity is already registered. Please log in.",
                        409,
                        "identity_already_registered",
                    )
                user_id = identity["user_id"]
            else:
                legacy_account = connection.execute(
                    text("SELECT 1 FROM accounts WHERE user_id = :user_id"),
                    {"user_id": legacy_user_id},
                ).first()
                if mode == "login":
                    if legacy_account is None:
                        raise TradeError(
                            "No Macrovania account is registered with this identity. Please sign up first.",
                            404,
                            "identity_not_registered",
                        )
                    user_id = legacy_user_id
                else:
                    if legacy_account is not None:
                        raise TradeError(
                            "An account already exists with this identity. Please log in instead.",
                            409,
                            "identity_already_registered",
                        )
                    user_id = str(uuid.uuid4())

            _insert_account_if_missing(connection, user_id, starting_balance_cents)
            insert = (
                sqlite_insert(auth_identities_table)
                if connection.dialect.name == "sqlite"
                else postgresql_insert(auth_identities_table)
            )
            connection.execute(
                insert.values(
                    provider=provider,
                    provider_user_id=str(provider_user_id),
                    user_id=user_id,
                ).on_conflict_do_nothing(
                    index_elements=[
                        auth_identities_table.c.provider,
                        auth_identities_table.c.provider_user_id,
                    ]
                )
            )
            resolved_identity = connection.execute(
                text("""
                SELECT user_id
                FROM auth_identities
                WHERE provider = :provider AND provider_user_id = :provider_user_id
                """),
                {"provider": provider, "provider_user_id": str(provider_user_id)},
            ).mappings().one()
            resolved_user_id = resolved_identity["user_id"]
            if mode == "signup" and resolved_user_id != user_id:
                raise TradeError(
                    "This identity is already registered. Please log in.",
                    409,
                    "identity_already_registered",
                )
            user_id = resolved_user_id
            _insert_account_if_missing(connection, user_id, starting_balance_cents)
            return user_id


def get_previous_trade(database_path, user_id, request_id, ticker, side, quantity):
    with _connect(database_path) as connection:
        previous = connection.execute(
            text("""
            SELECT request_fingerprint, response FROM transactions
            WHERE user_id = :user_id AND request_id = :request_id
            """),
            {"user_id": user_id, "request_id": request_id},
        ).mappings().first()
        if not previous:
            return None
        if previous["request_fingerprint"] != _request_fingerprint(ticker, side, quantity):
            raise TradeError(
                "This submission key was already used for a different trade.",
                409,
                "duplicate_submission",
            )
        return json.loads(previous["response"])


def get_trade_history(database_path, user_id, limit=100):
    with _connect(database_path) as connection:
        rows = connection.execute(
            text("""
            SELECT request_id, created_at, response
            FROM transactions
            WHERE user_id = :user_id
            ORDER BY CASE WHEN created_at IS NULL THEN 1 ELSE 0 END,
                     created_at DESC, request_id DESC
            LIMIT :limit
            """),
            {"user_id": user_id, "limit": limit},
        ).mappings().all()
        history = []
        for row in rows:
            trade = json.loads(row["response"])
            history.append({
                "request_id": row["request_id"],
                "timestamp": row["created_at"],
                "ticker": trade["ticker"],
                "side": trade["side"],
                "quantity": trade["quantity"],
                "price": trade["price"],
                "total": trade["total"],
                "realized_profit_loss": trade["realized_profit_loss"],
            })
        return history


def record_portfolio_snapshot(database_path, user_id, prices):
    with _connect(database_path) as connection:
        with _transaction(connection):
            lock_clause = " FOR UPDATE" if connection.dialect.name == "postgresql" else ""
            account = connection.execute(
                text(
                    "SELECT balance_cents, holdings FROM accounts "
                    "WHERE user_id = :user_id" + lock_clause
                ),
                {"user_id": user_id},
            ).mappings().first()
            if account is None:
                raise TradeError("The paper-trading account was not found.", 404, "account_not_found")

            holdings = json.loads(account["holdings"])
            holdings_value_cents = 0
            for ticker, holding in holdings.items():
                try:
                    price = Decimal(str(prices[ticker]))
                except (KeyError, InvalidOperation, TypeError, ValueError):
                    raise TradeError(
                        "A current price is unavailable for one or more holdings.",
                        503,
                        "price_unavailable",
                    )
                if not price.is_finite() or price <= 0:
                    raise TradeError(
                        "A current price is unavailable for one or more holdings.",
                        503,
                        "price_unavailable",
                    )

                try:
                    with localcontext() as context:
                        context.prec = 50
                        holding_value_cents = int(
                            (price * holding["shares"] * 100).quantize(
                                Decimal("1"), rounding=ROUND_HALF_UP
                            )
                        )
                except InvalidOperation:
                    raise TradeError("The portfolio value is outside the supported range.", 400, "invalid_portfolio_value")
                holdings_value_cents += holding_value_cents
                if holdings_value_cents > MAX_CENTS:
                    raise TradeError("The portfolio value is outside the supported range.", 400, "invalid_portfolio_value")

            portfolio_value_cents = account["balance_cents"] + holdings_value_cents
            if portfolio_value_cents > MAX_CENTS:
                raise TradeError("The portfolio value is outside the supported range.", 400, "invalid_portfolio_value")

            snapshot_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            connection.execute(
                text("""
            INSERT INTO portfolio_snapshots
                (user_id, snapshot_at, cash_cents, holdings_value_cents, portfolio_value_cents)
            VALUES (:user_id, :snapshot_at, :cash_cents, :holdings_value_cents, :portfolio_value_cents)
            """),
                {
                    "user_id": user_id,
                    "snapshot_at": snapshot_at,
                    "cash_cents": account["balance_cents"],
                    "holdings_value_cents": holdings_value_cents,
                    "portfolio_value_cents": portfolio_value_cents,
                },
            )
            rows = connection.execute(
                text("""
            SELECT snapshot_at, cash_cents, holdings_value_cents, portfolio_value_cents
            FROM (
                SELECT snapshot_at, cash_cents, holdings_value_cents, portfolio_value_cents
                FROM portfolio_snapshots
                WHERE user_id = :user_id
                ORDER BY snapshot_at DESC
                LIMIT 100
            ) AS recent_snapshots
            ORDER BY snapshot_at ASC
            """),
                {"user_id": user_id},
            ).mappings().all()
            return [
                {
                    "timestamp": row["snapshot_at"],
                    "cash_balance": row["cash_cents"] / 100,
                    "holdings_value": row["holdings_value_cents"] / 100,
                    "portfolio_value": row["portfolio_value_cents"] / 100,
                }
                for row in rows
            ]


def execute_trade(
    database_path,
    user_id,
    starting_balance,
    request_id,
    ticker,
    side,
    quantity,
    price,
):
    starting_balance_cents = _money_to_cents(starting_balance)
    try:
        share_price = Decimal(str(price))
    except (InvalidOperation, ValueError):
        raise TradeError("The latest stock price is unavailable.", 503, "price_unavailable")
    if not share_price.is_finite() or share_price <= 0:
        raise TradeError("The latest stock price is unavailable.", 503, "price_unavailable")
    if type(quantity) is not int or quantity <= 0 or quantity > MAX_CENTS:
        raise TradeError("Quantity must be a positive whole number of shares.", 400, "invalid_quantity")
    if share_price > Decimal(MAX_CENTS) / 100:
        raise TradeError("The latest stock price is outside the supported range.", 503, "price_unavailable")

    try:
        with localcontext() as context:
            context.prec = 50
            total_cents = int(
                (share_price * quantity * 100).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )
    except InvalidOperation:
        raise TradeError("The trade total is outside the supported range.", 400, "invalid_quantity")
    if total_cents <= 0 or total_cents > MAX_CENTS:
        raise TradeError("The trade total is outside the supported range.", 400, "invalid_quantity")

    fingerprint = _request_fingerprint(ticker, side, quantity)
    with _connect(database_path) as connection:
        with _transaction(connection):
            _insert_account_if_missing(connection, user_id, starting_balance_cents)
            lock_clause = " FOR UPDATE" if connection.dialect.name == "postgresql" else ""
            row = connection.execute(
                text("SELECT * FROM accounts WHERE user_id = :user_id" + lock_clause),
                {"user_id": user_id},
            ).mappings().one()
            previous = connection.execute(
                text("""
            SELECT request_fingerprint, response FROM transactions
            WHERE user_id = :user_id AND request_id = :request_id
            """),
                {"user_id": user_id, "request_id": request_id},
            ).mappings().first()

            if previous:
                if previous["request_fingerprint"] != fingerprint:
                    raise TradeError(
                        "This submission key was already used for a different trade.",
                        409,
                        "duplicate_submission",
                    )
                return json.loads(previous["response"])

            holdings = json.loads(row["holdings"])

            if side == "buy":
                if row["balance_cents"] < total_cents:
                    raise TradeError("Insufficient virtual funds for this purchase.", 409, "insufficient_funds")

                holding = holdings.get(ticker, {"shares": 0, "total_cost_cents": 0})
                if holding["total_cost_cents"] + total_cents > MAX_CENTS:
                    raise TradeError("The purchase cost basis is outside the supported range.", 400, "invalid_quantity")
                holding["shares"] += quantity
                holding["total_cost_cents"] += total_cents
                holdings[ticker] = holding
                balance_cents = row["balance_cents"] - total_cents
                realized_profit_loss_cents = None
            else:
                holding = holdings.get(ticker)
                if not holding or holding["shares"] < quantity:
                    raise TradeError("You do not own enough shares to complete this sale.", 409, "insufficient_holdings")

                basis_sold_cents = (
                    holding["total_cost_cents"] * quantity + holding["shares"] // 2
                ) // holding["shares"]
                realized_profit_loss_cents = total_cents - basis_sold_cents
                balance_cents = row["balance_cents"] + total_cents
                holding["shares"] -= quantity
                holding["total_cost_cents"] -= basis_sold_cents
                if holding["shares"] == 0:
                    del holdings[ticker]
                else:
                    holdings[ticker] = holding

                if balance_cents > MAX_CENTS:
                    raise TradeError("The sale proceeds are outside the supported range.", 400, "invalid_quantity")

            holdings_json = json.dumps(holdings, separators=(",", ":"))
            connection.execute(
                text("UPDATE accounts SET balance_cents = :balance_cents, holdings = :holdings "
                     "WHERE user_id = :user_id"),
                {"balance_cents": balance_cents, "holdings": holdings_json, "user_id": user_id},
            )
            updated_row = connection.execute(
                text("SELECT * FROM accounts WHERE user_id = :user_id"),
                {"user_id": user_id},
            ).mappings().one()
            response = {
                "side": side,
                "ticker": ticker,
                "quantity": quantity,
                "price": float(share_price),
                "total": total_cents / 100,
                "realized_profit_loss": (
                    realized_profit_loss_cents / 100
                    if realized_profit_loss_cents is not None
                    else None
                ),
                "account": _account_from_row(updated_row),
            }
            connection.execute(
                text("""
            INSERT INTO transactions
                (user_id, request_id, request_fingerprint, response, created_at)
            VALUES (:user_id, :request_id, :fingerprint, :response, :created_at)
            """),
                {
                    "user_id": user_id,
                    "request_id": request_id,
                    "fingerprint": fingerprint,
                    "response": json.dumps(response, separators=(",", ":")),
                    "created_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                },
            )
            return response
