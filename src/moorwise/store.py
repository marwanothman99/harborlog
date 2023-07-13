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
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from moorwise.errors import EnvironmentProblem, NotFoundError
from moorwise.validate import require_actor

# Append-only migrations. Never edit a shipped migration; add the next one.
MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            phone TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL CHECK (kind IN ('individual', 'company')),
            status TEXT NOT NULL CHECK (status IN ('active', 'suspended', 'closed')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE vessels (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            name TEXT NOT NULL,
            registration TEXT NOT NULL UNIQUE,
            vessel_type TEXT NOT NULL,
            length_cm INTEGER NOT NULL CHECK (length_cm > 0),
            beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
            draft_cm INTEGER NOT NULL CHECK (draft_cm > 0),
            insurance_expiry TEXT,
            status TEXT NOT NULL CHECK (status IN ('active', 'sold', 'removed')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE berths (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            pontoon TEXT NOT NULL,
            length_cm INTEGER NOT NULL CHECK (length_cm > 0),
            beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
            draft_cm INTEGER NOT NULL CHECK (draft_cm > 0),
            has_power INTEGER NOT NULL CHECK (has_power IN (0, 1)),
            has_water INTEGER NOT NULL CHECK (has_water IN (0, 1)),
            nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
            status TEXT NOT NULL CHECK (status IN ('available', 'maintenance', 'closed')),
            created_at TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        """
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY,
            vessel_id INTEGER NOT NULL REFERENCES vessels(id),
            berth_id INTEGER NOT NULL REFERENCES berths(id),
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN
                ('booked', 'checked_in', 'completed', 'cancelled', 'no_show')),
            quoted_cents INTEGER NOT NULL CHECK (quoted_cents >= 0),
            created_at TEXT NOT NULL,
            CHECK (end_date > start_date)
        );
        CREATE INDEX reservations_berth_dates
            ON reservations (berth_id, start_date, end_date);
        CREATE TABLE contracts (
            id INTEGER PRIMARY KEY,
            vessel_id INTEGER NOT NULL REFERENCES vessels(id),
            berth_id INTEGER NOT NULL REFERENCES berths(id),
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
            deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
            status TEXT NOT NULL CHECK (status IN
                ('draft', 'active', 'ended', 'terminated')),
            created_at TEXT NOT NULL,
            CHECK (end_date > start_date)
        );
        CREATE INDEX contracts_berth_dates ON contracts (berth_id, start_date, end_date);
        """,
    ),
    (
        3,
        """
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            issued_date TEXT,
            due_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN
                ('draft', 'issued', 'partial', 'paid', 'void')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE invoice_lines (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            description TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0)
        );
        CREATE TABLE payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL CHECK (method IN ('card', 'transfer', 'cash', 'other')),
            received_date TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE meter_readings (
            id INTEGER PRIMARY KEY,
            berth_id INTEGER NOT NULL REFERENCES berths(id),
            utility TEXT NOT NULL CHECK (utility IN ('electricity', 'water')),
            reading INTEGER NOT NULL CHECK (reading >= 0),
            reading_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (berth_id, utility, reading_date)
        );
        """,
    ),
    (
        4,
        """
        CREATE TABLE work_orders (
            id INTEGER PRIMARY KEY,
            berth_id INTEGER REFERENCES berths(id),
            vessel_id INTEGER REFERENCES vessels(id),
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
            status TEXT NOT NULL CHECK (status IN
                ('open', 'in_progress', 'blocked', 'done', 'cancelled')),
            assignee TEXT NOT NULL DEFAULT '',
            due_date TEXT,
            estimated_cents INTEGER NOT NULL DEFAULT 0 CHECK (estimated_cents >= 0),
            actual_cents INTEGER CHECK (actual_cents >= 0),
            created_at TEXT NOT NULL,
            completed_at TEXT,
            CHECK (berth_id IS NOT NULL OR vessel_id IS NOT NULL)
        );
        CREATE TABLE waitlist (
            id INTEGER PRIMARY KEY,
            vessel_id INTEGER NOT NULL REFERENCES vessels(id),
            desired_start TEXT NOT NULL,
            desired_end TEXT NOT NULL,
            needs_power INTEGER NOT NULL CHECK (needs_power IN (0, 1)),
            needs_water INTEGER NOT NULL CHECK (needs_water IN (0, 1)),
            status TEXT NOT NULL CHECK (status IN ('waiting', 'offered', 'placed', 'withdrawn')),
            created_at TEXT NOT NULL,
            CHECK (desired_end > desired_start)
        );
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX audit_entity ON audit_log (entity, entity_id);
        """,
    ),
    (
        5,
        """
        ALTER TABLE reservations ADD COLUMN deposit_cents INTEGER NOT NULL DEFAULT 0
            CHECK (deposit_cents >= 0);
        ALTER TABLE work_orders ADD COLUMN recurrence_days INTEGER
            CHECK (recurrence_days > 0);
        """,
    ),
)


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
    conn.execute("PRAGMA foreign_keys = ON")
    if read_only:
        return conn
    conn.execute("PRAGMA journal_mode = WAL")
    if not existed and str(path) != ":memory:":
        os.chmod(db_path, 0o600)
    migrate(conn)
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
            for statement in sql.split(";"):
                if statement.strip():
                    conn.execute(statement)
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
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (require_actor(actor), action, entity, entity_id, detail, utc_now()),
    )


def row_dict(row: sqlite3.Row | None) -> dict[str, object] | None:
    return dict(row) if row is not None else None


def integrity_ok(conn: sqlite3.Connection) -> bool:
    result = conn.execute("PRAGMA integrity_check").fetchone()
    return bool(result and result[0] == "ok")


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
