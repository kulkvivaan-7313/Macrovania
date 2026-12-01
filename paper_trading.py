import json
import os
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext


MAX_CENTS = 2**63 - 1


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


def _connect(database_path):
    os.makedirs(os.path.dirname(os.path.abspath(database_path)), exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS accounts (
            user_id TEXT PRIMARY KEY,
            balance_cents INTEGER NOT NULL,
            starting_balance_cents INTEGER NOT NULL,
            holdings TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS transactions (
            user_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            request_fingerprint TEXT NOT NULL,
            response TEXT NOT NULL,
            PRIMARY KEY (user_id, request_id),
            FOREIGN KEY (user_id) REFERENCES accounts(user_id)
        );
        CREATE TABLE IF NOT EXISTS portfolio_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            snapshot_at TEXT NOT NULL,
            cash_cents INTEGER NOT NULL,
            holdings_value_cents INTEGER NOT NULL,
            portfolio_value_cents INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES accounts(user_id)
        );
        """
    )
    return connection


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
    connection = _connect(database_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            INSERT OR IGNORE INTO accounts
                (user_id, balance_cents, starting_balance_cents, holdings)
            VALUES (?, ?, ?, '{}')
            """,
            (user_id, starting_balance_cents, starting_balance_cents),
        )
        row = connection.execute(
            "SELECT * FROM accounts WHERE user_id = ?", (user_id,)
        ).fetchone()
        connection.commit()
        return _account_from_row(row)
    finally:
        connection.close()


def get_previous_trade(database_path, user_id, request_id, ticker, side, quantity):
    connection = _connect(database_path)
    try:
        previous = connection.execute(
            """
            SELECT request_fingerprint, response FROM transactions
            WHERE user_id = ? AND request_id = ?
            """,
            (user_id, request_id),
        ).fetchone()
        if not previous:
            return None
        if previous["request_fingerprint"] != _request_fingerprint(ticker, side, quantity):
            raise TradeError(
                "This submission key was already used for a different trade.",
                409,
                "duplicate_submission",
            )
        return json.loads(previous["response"])
    finally:
        connection.close()


def record_portfolio_snapshot(database_path, user_id, prices):
    connection = _connect(database_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        account = connection.execute(
            "SELECT balance_cents, holdings FROM accounts WHERE user_id = ?",
            (user_id,),
        ).fetchone()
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
            """
            INSERT INTO portfolio_snapshots
                (user_id, snapshot_at, cash_cents, holdings_value_cents, portfolio_value_cents)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                snapshot_at,
                account["balance_cents"],
                holdings_value_cents,
                portfolio_value_cents,
            ),
        )
        rows = connection.execute(
            """
            SELECT snapshot_at, cash_cents, holdings_value_cents, portfolio_value_cents
            FROM (
                SELECT snapshot_at, cash_cents, holdings_value_cents, portfolio_value_cents
                FROM portfolio_snapshots
                WHERE user_id = ?
                ORDER BY snapshot_at DESC
                LIMIT 100
            )
            ORDER BY snapshot_at ASC
            """,
            (user_id,),
        ).fetchall()
        connection.commit()
        return [
            {
                "timestamp": row["snapshot_at"],
                "cash_balance": row["cash_cents"] / 100,
                "holdings_value": row["holdings_value_cents"] / 100,
                "portfolio_value": row["portfolio_value_cents"] / 100,
            }
            for row in rows
        ]
    finally:
        connection.close()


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
    connection = _connect(database_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute(
            """
            SELECT request_fingerprint, response FROM transactions
            WHERE user_id = ? AND request_id = ?
            """,
            (user_id, request_id),
        ).fetchone()

        if previous:
            if previous["request_fingerprint"] != fingerprint:
                raise TradeError(
                    "This submission key was already used for a different trade.",
                    409,
                    "duplicate_submission",
                )
            response = json.loads(previous["response"])
            connection.commit()
            return response

        connection.execute(
            """
            INSERT OR IGNORE INTO accounts
                (user_id, balance_cents, starting_balance_cents, holdings)
            VALUES (?, ?, ?, '{}')
            """,
            (user_id, starting_balance_cents, starting_balance_cents),
        )
        row = connection.execute(
            "SELECT * FROM accounts WHERE user_id = ?", (user_id,)
        ).fetchone()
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
            "UPDATE accounts SET balance_cents = ?, holdings = ? WHERE user_id = ?",
            (balance_cents, holdings_json, user_id),
        )
        updated_row = connection.execute(
            "SELECT * FROM accounts WHERE user_id = ?", (user_id,)
        ).fetchone()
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
            """
            INSERT INTO transactions
                (user_id, request_id, request_fingerprint, response)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, request_id, fingerprint, json.dumps(response, separators=(",", ":"))),
        )
        connection.commit()
        return response
    finally:
        connection.close()
