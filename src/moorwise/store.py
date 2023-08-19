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
from moorwise.schema import MIGRATIONS

__all__ = [
    "MIGRATIONS",
    "as_int",
    "audit",
    "connect",
    "fetch_one",
    "integrity_ok",
    "migrate",
    "row_dict",
    "rows_to_dicts",
    "utc_now",
    "write_transaction",
]
from moorwise.validate import require_actor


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
