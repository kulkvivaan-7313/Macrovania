# Macrovania

## Paper trading

The authenticated web app starts each new Google account with the virtual balance
configured by `PAPER_STARTING_BALANCE` (defaults to `10000.00`). Account cash,
share quantities, and cost basis are stored in SQLite at
`MACROVANIA_DATABASE` (defaults to Flask's `instance/macrovania.sqlite3`).
Keep this database on persistent storage; the default SQLite setup is intended
for one application instance, not multiple hosts.

Trades use the latest available price returned by the existing Alpaca IEX
market-data integration. They use virtual money only and do not submit orders
to a broker.

The Portfolio page records a value snapshot each time it is opened. Its chart
shows recorded account and holdings values; it does not invent values for dates
before snapshots began or for days the page was not opened.