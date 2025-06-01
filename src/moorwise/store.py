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

from moorwise.audit_chain import AUDIT_GENESIS_HASH, append_entry, verify_audit_chain
from moorwise.errors import ConflictError, EnvironmentProblem, NotFoundError, StateError
from moorwise.schema import MIGRATIONS

__all__ = [
    "AUDIT_GENESIS_HASH",
    "MIGRATIONS",
    "as_int",
    "audit",
    "connect",
    "fetch_all",
    "fetch_by_id",
    "fetch_count",
    "fetch_first",
    "fetch_one",
    "grouped_counts",
    "health",
    "insert_row",
    "integrity_ok",
    "mark_invoiced",
    "migrate",
    "require_list_options",
    "require_no_clash",
    "require_not_invoiced",
    "require_state",
    "require_unique",
    "row_dict",
    "rows_to_dicts",
    "set_status",
    "utc_now",
    "verify_audit_chain",
    "write_transaction",
]
from moorwise.validate import require_actor, require_choice, require_positive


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


def row_dict(row: sqlite3.Row | None) -> dict[str, object] | None:
    return dict(row) if row is not None else None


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


def as_int(value: object) -> int:
    """Narrow a database value to int, failing loudly on anything else."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise EnvironmentProblem(
            "corrupt_row", f"expected an integer column, got {type(value).__name__}"
        )
    return value


def fetch_one(
    conn: sqlite3.Connection, query: str, record_id: int, label: str
) -> dict[str, object]:
    """Fetch one row by id or raise the typed not-found error for ``label``."""
    found = row_dict(conn.execute(query, (record_id,)).fetchone())
    if found is None:
        raise NotFoundError(f"{label}_not_found", f"{label} {record_id} does not exist")
    return found


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, object]]:
    return [dict(row) for row in rows]


def fetch_all(
    conn: sqlite3.Connection, query: str, params: tuple[object, ...] = ()
) -> list[dict[str, object]]:
    """Run a query and return every row as a dict."""
    return rows_to_dicts(conn.execute(query, params).fetchall())


def fetch_first(
    conn: sqlite3.Connection, query: str, params: tuple[object, ...] = ()
) -> sqlite3.Row | None:
    """First row of a query, or None: the clash/overlap probe shape."""
    row: sqlite3.Row | None = conn.execute(query, params).fetchone()
    return row


def fetch_count(conn: sqlite3.Connection, query: str, params: tuple[object, ...] = ()) -> int:
    """Single aggregate value (a COUNT/SUM query) as an int."""
    row = conn.execute(query, params).fetchone()
    return as_int(row[0]) if row is not None else 0


def fetch_by_id(
    conn: sqlite3.Connection, query: str, record_id: int, field: str, label: str
) -> dict[str, object]:
    """Validate an id argument, then fetch-or-raise for ``label``."""
    return fetch_one(conn, query, require_positive(record_id, field), label)


def require_list_options(limit: int, *filters: tuple[str, str, tuple[str, ...]]) -> None:
    """Validate a list limit and any non-empty choice filters."""
    require_positive(limit, "limit")
    for value, field, choices in filters:
        if value:
            require_choice(value, field, choices)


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


# Tables/columns the generic writers below may touch. The names are
# interpolated into SQL, so they are restricted to this closed set
# rather than trusted from callers.
_UNIQUE_TABLES = {
    "fuel_tanks",
    "lockers",
    "moorings",
    "pedestals",
    "seasonal_rates",
    "stack_slots",
    "venues",
    "picnic_areas",
    "gym_rooms",
    "gym_equipment",
    "clubhouse_rooms",
    "observatory_decks",
    "sauna_rooms",
    "pool_lanes",
    "courts",
    "bowling_lanes",
    "catering_items",
    "winter_spaces",
    "trailer_bays",
    "bait_freezer_lockers",
    "yard_spaces",
    "access_keys",
    "membership_tiers",
    "waste_containers",
    "tender_spots",
    "parking_zones",
    "staff",
}
_STATUS_TABLES = {
    "access_passes",
    "event_bookings",
    "locker_rentals",
    "lockers",
    "mooring_stays",
    "moorings",
    "credit_notes",
    "documents",
    "pedestal_assignments",
    "pedestals",
    "regatta_entries",
    "regattas",
    "service_bookings",
    "stack_bookings",
    "stack_slots",
    "venues",
    "picnic_areas",
    "picnic_bookings",
    "gym_rooms",
    "gym_equipment",
    "gym_bookings",
    "clubhouse_rooms",
    "clubhouse_bookings",
    "observatory_decks",
    "observatory_bookings",
    "sauna_rooms",
    "sauna_bookings",
    "pool_lanes",
    "pool_bookings",
    "courts",
    "court_bookings",
    "bowling_lanes",
    "bowling_bookings",
    "catering_items",
    "winter_bookings",
    "winter_spaces",
    "trailer_bays",
    "trailer_bookings",
    "bait_freezer_lockers",
    "bait_freezer_rentals",
    "yard_spaces",
    "access_keys",
    "bank_lines",
    "charter_boats",
    "charter_bookings",
    "incidents",
    "key_issues",
    "listings",
    "memberships",
    "offers",
    "plan_visits",
    "storm_events",
    "sublets",
    "waste_containers",
    "tender_spots",
    "tender_assignments",
    "visitors",
    "parking_zones",
    "parking_permits",
    "claims",
    "comms",
    "quotes",
    "surveys",
    "inspections",
    "staff",
    "shifts",
}
_INVOICED_TABLES = {
    "event_bookings",
    "picnic_bookings",
    "gym_bookings",
    "clubhouse_bookings",
    "observatory_bookings",
    "sauna_bookings",
    "pool_bookings",
    "court_bookings",
    "bowling_bookings",
    "fuel_sales",
    "haul_outs",
    "pedestal_assignments",
    "regatta_entries",
    "service_bookings",
    "charter_bookings",
    "parking_permits",
}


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
    if table not in _UNIQUE_TABLES or column not in {"code", "name", "email"}:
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
    if table not in _STATUS_TABLES:
        raise EnvironmentProblem("unknown_table", f"no status writer for {table}")
    query = f"UPDATE {table} SET status = ? WHERE id = ?"  # noqa: S608
    conn.execute(query, (status, record_id))
    audit(conn, actor, action, _entity_name(table), record_id, status if detail is None else detail)


def mark_invoiced(
    conn: sqlite3.Connection, actor: str, table: str, record_id: int, invoice_id: int
) -> None:
    """Link a row to its invoice and audit it, in the caller's transaction."""
    if table not in _INVOICED_TABLES:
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
