# Macrovania

## Sign-in providers

Google and GitHub sign-in both use the same authenticated paper-trading flow.
GitHub OAuth requires `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in `.env`.
Set the GitHub OAuth app's authorization callback URL to
`<your-app-origin>/auth/github/callback` (for example,
`http://127.0.0.1:5000/auth/github/callback` for local development).
Each provider identity is mapped to a persistent Macrovania account, so logging
back in with that same Google or GitHub identity keeps its balance and holdings.
Google and GitHub identities are not automatically linked to each other based
on email address; use the same provider you originally registered with.

## Paper trading

The authenticated web app starts each new account with the virtual balance
configured by `PAPER_STARTING_BALANCE` (defaults to `10000.00`). Local
development uses SQLite at `MACROVANIA_DATABASE` (defaults to Flask's
`instance/macrovania.sqlite3`). The application also accepts a PostgreSQL
connection URL through the same setting; configure that URL as a Render
environment variable for production and keep its credentials out of source
control.

For a free hosted PostgreSQL option, Neon currently offers a free plan with
usage and storage limits, and its compute can scale to zero after inactivity.
That can cause a cold-start delay and is not an availability guarantee. Check
the provider's current limits before relying on it:
[Neon pricing](https://neon.com/pricing).

To migrate an existing SQLite database, first make a separate backup and leave
the original file untouched. Set `MACROVANIA_POSTGRES_URL` to the empty
PostgreSQL database's connection URL. Run
`python -m scripts.migrate_sqlite_to_postgres --source <backup-file> --dry-run`
to check the source and target; remove `--dry-run` to import. The importer
refuses to proceed if any application table in the target already contains
rows, preserves account, identity, transaction, and snapshot records, verifies
row counts and content digests, and never modifies the SQLite source. Older
SQLite databases without an identity table are supported. Do not
use a working SQLite file as the source: create a consistent SQLite backup
first, and pause trading while taking the backup and switching databases. Do
not switch Render to the new database until the import has been verified.

The SQLite default remains intended for local development and a single
application instance. It should not be used as Render's production database
without persistent storage.

Trades use the latest available price returned by the existing Alpaca IEX
market-data integration. They use virtual money only and do not submit orders
to a broker.

The Portfolio page records a value snapshot each time it is opened. Its chart
shows recorded account and holdings values; it does not invent values for dates
before snapshots began or for days the page was not opened.