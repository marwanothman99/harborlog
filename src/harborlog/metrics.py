"""Operational metrics snapshot: one read-only, set-based query.

``metrics`` is the numbers companion to the ``health`` probe: entity
counts, schema version, database size, audit volume, and the open
invoice position, for dashboards and capacity checks. Everything is
aggregated in SQL in a single statement; no table is loaded into
Python. The command never creates or migrates the database (the CLI
opens it read-only), and an uninitialised database is a typed
environment error rather than a page of fabricated zeroes.
"""

from __future__ import annotations

import sqlite3

from harborlog.billing import invoice_paid_sql, invoice_total_sql
from harborlog.errors import EnvironmentProblem
from harborlog.schema import MIGRATIONS

# Tables the snapshot reads. Checked up front so an uninitialised (or
# pre-metrics-era) database fails with one clear code instead of a raw
# "no such table" from whichever subquery ran first.
_REQUIRED_TABLES = (
    "customers",
    "vessels",
    "berths",
    "reservations",
    "contracts",
    "invoices",
    "invoice_lines",
    "payments",
    "work_orders",
    "audit_log",
    "schema_migrations",
)

# One statement: scalar subqueries per count, so the snapshot is a
# single consistent read. Open invoices are issued/partial ones; their
# balance is lines minus payments, matching billing's derivation
# (drafts are not yet owed, void/paid owe nothing).
_SNAPSHOT_SQL = (
    """
SELECT
    (SELECT COUNT(*) FROM customers) AS customers,
    (SELECT COUNT(*) FROM customers WHERE status = 'active') AS active_customers,
    (SELECT COUNT(*) FROM vessels) AS vessels,
    (SELECT COUNT(*) FROM berths) AS berths,
    (SELECT COUNT(*) FROM reservations) AS reservations,
    (SELECT COUNT(*) FROM reservations
        WHERE status IN ('booked', 'checked_in')) AS active_reservations,
    (SELECT COUNT(*) FROM contracts) AS contracts,
    (SELECT COUNT(*) FROM contracts WHERE status = 'active') AS active_contracts,
    (SELECT COUNT(*) FROM invoices) AS invoices,
    (SELECT COUNT(*) FROM invoices
        WHERE status IN ('issued', 'partial')) AS open_invoices,
    (SELECT COALESCE(SUM(line_total - paid), 0) FROM (
        SELECT
            """  # noqa: S608 - totals fragments are allowlisted
    + invoice_total_sql("invoices.id")
    + """ AS line_total,
            """
    + invoice_paid_sql("invoices.id")
    + """ AS paid
        FROM invoices WHERE status IN ('issued', 'partial')
    )) AS open_invoice_balance_cents,
    (SELECT COUNT(*) FROM payments) AS payments,
    (SELECT COALESCE(SUM(amount_cents), 0) FROM payments) AS payments_cents,
    (SELECT COUNT(*) FROM work_orders) AS work_orders,
    (SELECT COUNT(*) FROM work_orders
        WHERE status IN ('open', 'in_progress', 'blocked')) AS open_work_orders,
    (SELECT COUNT(*) FROM audit_log) AS audit_events,
    (SELECT COALESCE(MAX(version), 0) FROM schema_migrations) AS schema_version,
    (SELECT COUNT(*) FROM sqlite_master WHERE type = 'table') AS tables,
    (SELECT page_count * page_size FROM pragma_page_count(), pragma_page_size())
        AS database_bytes
"""
)


def prometheus(snapshot: dict[str, object]) -> str:
    """Render a snapshot in Prometheus text exposition format.

    Every value is a gauge named ``harborlog_<key>``; keys are already
    valid metric-name suffixes, so no relabelling is needed and a
    scraper (or a textfile collector) can consume the output as-is.
    """
    lines = []
    for key in sorted(snapshot):
        lines.append(f"# TYPE harborlog_{key} gauge")
        lines.append(f"harborlog_{key} {snapshot[key]}")
    return "\n".join(lines)


def metrics(conn: sqlite3.Connection) -> dict[str, object]:
    """Return the metrics snapshot for an initialised database."""
    present = {
        str(row[0])
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    missing = [table for table in _REQUIRED_TABLES if table not in present]
    if missing:
        raise EnvironmentProblem(
            "db_not_initialised",
            "database is not initialised (missing " + ", ".join(missing) + "); run init first",
        )
    row = conn.execute(_SNAPSHOT_SQL).fetchone()
    snapshot: dict[str, object] = {key: int(value) for key, value in dict(row).items()}
    snapshot["expected_schema_version"] = len(MIGRATIONS)
    return snapshot
