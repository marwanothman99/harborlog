"""SQLite persistence: migrations, transactions, and the audit trail.

One transaction boundary per multi-row write. ``write_transaction`` takes
``BEGIN IMMEDIATE`` so check-then-write rules (overlap, balance) re-read
inside the lock; nested calls join the outer transaction instead of
committing early. The database file is created mode 0600: it holds customer
contact details and payment history.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from harborlog.audit_chain import AUDIT_GENESIS_HASH, append_entry, verify_audit_chain
from harborlog.errors import ConflictError, EnvironmentProblem, StateError
from harborlog.schema import MIGRATIONS
from harborlog.store_queries import (
    as_int,
    fetch_all,
    fetch_by_id,
    fetch_count,
    fetch_first,
    fetch_one,
    list_filtered,
    require_list_options,
    row_dict,
    rows_to_dicts,
)
from harborlog.store_tables import (
    COUNT_COLUMNS,
    INVOICED_TABLES,
    RECORD_TABLES,
    STATUS_TABLES,
    SUM_COLUMNS,
    SUM_INVOICE_COLUMNS,
    UNIQUE_TABLES,
)
from harborlog.validate import require_actor

__all__ = [
    "AUDIT_GENESIS_HASH",
    "MIGRATIONS",
    "as_int",
    "audit",
    "connect",
    "counts_by",
    "deposit_sums",
    "fetch_all",
    "fetch_by_id",
    "fetch_count",
    "fetch_first",
    "fetch_one",
    "fetch_record",
    "grouped_counts",
    "health",
    "insert_row",
    "integrity_ok",
    "list_filtered",
    "mark_invoiced",
    "migrate",
    "require_active_customer",
    "require_active_vessel",
    "require_list_options",
    "require_no_clash",
    "require_not_invoiced",
    "require_state",
    "require_unique",
    "row_dict",
    "rows_to_dicts",
    "set_status",
    "sum_column",
    "utc_now",
    "verify_audit_chain",
    "write_transaction",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open the database, migrating unless ``read_only``.

    Read-only opens use SQLite's ``mode=ro`` URI: they never create the
    file, never migrate, and cannot write, so reporting commands are safe
    to run against a live marina database.
    """
    db_path = Path(path)
    if str(path) != ":memory:":
        parent = db_path.parent
        if str(parent) and not parent.exists():
            raise EnvironmentProblem(
                "db_directory_missing", f"database directory does not exist: {parent}"
            )
        existed = db_path.exists()
        if read_only and not existed:
            raise EnvironmentProblem(
                "db_not_found",
                f"database does not exist: {db_path}; run init first",
            )
    else:
        existed = True
    try:
        if read_only and str(path) != ":memory:":
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, isolation_level=None)
        else:
            conn = sqlite3.connect(str(path), isolation_level=None)
    except sqlite3.Error as exc:
        raise EnvironmentProblem("db_unusable", f"cannot open database: {exc}") from exc
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if read_only:
            return conn
        conn.execute("PRAGMA journal_mode = WAL")
        if not existed and str(path) != ":memory:":
            os.chmod(db_path, 0o600)
        migrate(conn)
    except sqlite3.Error as exc:
        # A corrupt or non-SQLite file surfaces here, not at connect()
        # time; report it through the typed contract, not as a crash.
        conn.close()
        raise EnvironmentProblem(
            "db_unusable", f"database is corrupt or unreadable: {exc}"
        ) from exc
    return conn


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Apply pending migrations atomically; return versions applied now."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations "
        "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    applied = {int(row[0]) for row in conn.execute("SELECT version FROM schema_migrations")}
    expected = [version for version, _ in MIGRATIONS]
    if expected != list(range(1, len(expected) + 1)):
        raise EnvironmentProblem("migration_gap", "migration versions are not contiguous")
    done: list[int] = []
    for version, sql in MIGRATIONS:
        if version in applied:
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            # complete_statement knows where a statement really ends, so a
            # semicolon inside a literal or trigger body cannot split it.
            buffer = ""
            for chunk in sql.splitlines(keepends=True):
                buffer += chunk
                if sqlite3.complete_statement(buffer):
                    if buffer.strip(" \n;"):
                        conn.execute(buffer)
                    buffer = ""
            if buffer.strip():
                raise EnvironmentProblem(
                    "migration_incomplete",
                    f"migration {version} ends mid-statement",
                )
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, utc_now()),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        done.append(version)
    return done


@contextmanager
def write_transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Join an outer transaction, or own one with BEGIN IMMEDIATE."""
    if conn.in_transaction:
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity: str,
    entity_id: int,
    detail: str = "",
) -> None:
    """Append one hash-chained audit entry in the caller's transaction.

    Joins the outer write transaction, or owns one, so the chain
    append serialises with other writers and cannot fork.
    """
    checked_actor = require_actor(actor)
    with write_transaction(conn):
        append_entry(conn, checked_actor, action, entity, entity_id, detail, utc_now())


def integrity_ok(conn: sqlite3.Connection) -> bool:
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error:
        # A file that is not a database at all fails the check by
        # raising; that is a failed check, not a crash.
        return False
    return bool(result and result[0] == "ok")


def health(conn: sqlite3.Connection) -> dict[str, object]:
    """Read-only liveness probe for container healthchecks and monitors.

    Healthy means the database answers, its schema is at the version
    this build expects, and ``PRAGMA quick_check`` passes. A database
    that exists but was never initialised (or is behind/ahead on
    migrations) reports unhealthy rather than raising: the caller maps
    that to exit 1, while a missing file stays exit 2 via the
    read-only open in ``connect``.
    """
    expected = len(MIGRATIONS)
    try:
        return _health_probe(conn, expected)
    except sqlite3.Error:
        # Corrupt file: the probe's job is to say so, not to raise.
        return {
            "status": "unhealthy",
            "database": "unreachable",
            "schema_version": 0,
            "expected_schema_version": expected,
            "integrity": "failed",
            "tables": 0,
        }


def _health_probe(conn: sqlite3.Connection, expected: int) -> dict[str, object]:
    tables = int(
        conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    )
    has_migrations = bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
        ).fetchone()
    )
    schema_version = 0
    if has_migrations:
        row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        schema_version = int(row[0]) if row and row[0] is not None else 0
    quick = conn.execute("PRAGMA quick_check").fetchone()
    integrity = "ok" if quick and quick[0] == "ok" else "failed"
    healthy = integrity == "ok" and schema_version == expected
    return {
        "status": "healthy" if healthy else "unhealthy",
        "database": "reachable",
        "schema_version": schema_version,
        "expected_schema_version": expected,
        "integrity": integrity,
        "tables": tables,
    }


def fetch_record(
    conn: sqlite3.Connection, table: str, record_id: int, field: str
) -> dict[str, object]:
    """One whole row by id, or the family's not-found refusal.

    The label in that refusal is the table's singular form, as
    everywhere else; ``field`` names the id argument for the
    positive-id check.
    """
    if table not in RECORD_TABLES:
        raise EnvironmentProblem("unknown_table", f"no record reader for {table}")
    query = f"SELECT * FROM {table} WHERE id = ?"  # noqa: S608
    return fetch_by_id(conn, query, record_id, field, _entity_name(table))


def counts_by(
    conn: sqlite3.Connection, table: str, column: str, keys: Iterable[str]
) -> dict[str, int]:
    """Zero-filled counts of one column's values over a whole table."""
    if table not in RECORD_TABLES or column not in COUNT_COLUMNS:
        raise EnvironmentProblem("unknown_table", f"no count reader for {table}.{column}")
    query = f"SELECT {column}, COUNT(*) FROM {table} GROUP BY {column}"  # noqa: S608
    return grouped_counts(conn, query, keys)


def sum_column(
    conn: sqlite3.Connection,
    table: str,
    column: str,
    *,
    status: str | None = None,
    status_not: str | None = None,
    status_in: Iterable[str] | None = None,
    deposit_status: str | None = None,
    invoice_column: str | None = None,
    room_window: tuple[int, str, str] | None = None,
) -> int:
    """Sum one column over a table, zero when nothing matches.

    Conditions are structured, never caller-supplied SQL: each given
    condition adds one fixed clause here and every value rides as a
    bound parameter. ``invoice_column`` names the invoice link that
    must be non-null and is restricted to ``SUM_INVOICE_COLUMNS``.
    ``room_window`` is ``(room_id, starts_at, ends_at)`` and matches
    booked rows for that room overlapping the half-open window.
    """
    if table not in RECORD_TABLES or column not in SUM_COLUMNS:
        raise EnvironmentProblem("unknown_table", f"no sum reader for {table}.{column}")
    if invoice_column is not None and invoice_column not in SUM_INVOICE_COLUMNS:
        raise EnvironmentProblem("unknown_table", f"no sum reader for {table}.{invoice_column}")
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if status_not is not None:
        clauses.append("status != ?")
        params.append(status_not)
    if status_in is not None:
        statuses = tuple(status_in)
        if statuses:
            clauses.append(f"status IN ({', '.join('?' for _ in statuses)})")
            params.extend(statuses)
        else:
            clauses.append("1 = 0")
    if deposit_status is not None:
        clauses.append("deposit_status = ?")
        params.append(deposit_status)
    if invoice_column is not None:
        clauses.append(f"{invoice_column} IS NOT NULL")
    if room_window is not None:
        room_id, starts_at, ends_at = room_window
        clauses.append("room_id = ? AND status = 'booked' AND starts_at < ? AND ? < ends_at")
        params.extend((room_id, ends_at, starts_at))
    query = f"SELECT COALESCE(SUM({column}), 0) FROM {table}"  # noqa: S608
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    return fetch_count(conn, query, tuple(params))


def deposit_sums(conn: sqlite3.Connection, table: str, statuses: Iterable[str]) -> dict[str, int]:
    """Deposit cents held under each deposit status, zero-filled."""
    return {
        status: sum_column(conn, table, "deposit_cents", deposit_status=status)
        for status in statuses
    }


def grouped_counts(
    conn: sqlite3.Connection,
    query: str,
    keys: Iterable[str],
    params: tuple[object, ...] = (),
) -> dict[str, int]:
    """Zero-filled counts from a ``SELECT key, COUNT(*) ... GROUP BY`` query."""
    counts = {key: 0 for key in keys}
    for row in conn.execute(query, params).fetchall():
        counts[str(row[0])] = int(row[1])
    return counts


def _entity_name(table: str) -> str:
    """Audit entity for a table: its singular form (venues -> venue)."""
    if table.endswith("sses"):
        return table[:-2]
    if table.endswith("ies"):
        return table[:-3] + "y"
    return table.removesuffix("s")


def require_unique(
    conn: sqlite3.Connection, table: str, column: str, value: object, code: str
) -> None:
    """Refuse with ``code`` when ``table.column`` already holds ``value``."""
    if table not in UNIQUE_TABLES or column not in {"code", "name", "email"}:
        raise EnvironmentProblem("unknown_table", f"no unique check for {table}.{column}")
    query = f"SELECT id FROM {table} WHERE {column} = ?"  # noqa: S608
    if fetch_first(conn, query, (value,)) is not None:
        raise ConflictError(code, f"{column} {value} already exists in {table}")


def insert_row(conn: sqlite3.Connection, query: str, params: tuple[object, ...]) -> int:
    """Insert one row and return its id."""
    cur = conn.execute(query, params)
    return int(cur.lastrowid or 0)


def set_status(
    conn: sqlite3.Connection,
    actor: str,
    table: str,
    record_id: int,
    status: str,
    *,
    action: str = "status",
    detail: str | None = None,
) -> None:
    """Move one row to ``status`` and audit it, in the caller's transaction."""
    if table not in STATUS_TABLES:
        raise EnvironmentProblem("unknown_table", f"no status writer for {table}")
    query = f"UPDATE {table} SET status = ? WHERE id = ?"  # noqa: S608
    conn.execute(query, (status, record_id))
    audit(conn, actor, action, _entity_name(table), record_id, status if detail is None else detail)


def mark_invoiced(
    conn: sqlite3.Connection, actor: str, table: str, record_id: int, invoice_id: int
) -> None:
    """Link a row to its invoice and audit it, in the caller's transaction."""
    if table not in INVOICED_TABLES:
        raise EnvironmentProblem("unknown_table", f"no invoice marker for {table}")
    query = f"UPDATE {table} SET invoiced_invoice_id = ? WHERE id = ?"  # noqa: S608
    conn.execute(query, (invoice_id, record_id))
    audit(conn, actor, "invoice", _entity_name(table), record_id)


def require_state(
    record: dict[str, object],
    allowed: str | tuple[str, ...],
    code: str,
    label: str,
    record_id: object,
    target: str = "",
) -> None:
    """Refuse unless ``record`` is in an allowed status, with ``code``."""
    status = record["status"]
    if status not in ((allowed,) if isinstance(allowed, str) else allowed):
        suffix = f"; cannot become {target}" if target else ""
        raise StateError(code, f"{label} {record_id} is {status}{suffix}")


def require_active_customer(customer: dict[str, object], customer_id: int) -> None:
    """Refuse billing or booking for a customer who is not active."""
    require_state(customer, "active", "customer_not_active", "customer", customer_id)


def require_active_vessel(vessel: dict[str, object], vessel_id: int) -> None:
    """Refuse work on a vessel that is not active."""
    require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)


def require_not_invoiced(record: dict[str, object], code: str, label: str, record_id: int) -> None:
    """Refuse invoicing a record that already links to an invoice."""
    invoice_id = record["invoiced_invoice_id"]
    if invoice_id is not None:
        raise StateError(code, f"{label} {record_id} was already invoiced as invoice {invoice_id}")


def require_no_clash(
    conn: sqlite3.Connection,
    query: str,
    params: tuple[object, ...],
    code: str,
    message: str,
) -> None:
    """Refuse with ``code`` when an overlap probe finds a row.

    ``message`` may contain ``{clash}``, filled with the probe row's
    first column (usually the clashing record's id).
    """
    clash = fetch_first(conn, query, params)
    if clash is not None:
        raise ConflictError(code, message.format(clash=clash[0]))
