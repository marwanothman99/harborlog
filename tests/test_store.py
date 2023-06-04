import sqlite3
import stat
from pathlib import Path

import pytest

from moorwise.errors import EnvironmentProblem, ValidationError
from moorwise.store import (
    MIGRATIONS,
    audit,
    connect,
    integrity_ok,
    migrate,
    write_transaction,
)


def test_migrations_contiguous_and_idempotent() -> None:
    conn = connect(":memory:")
    assert [v for v, _ in MIGRATIONS] == list(range(1, len(MIGRATIONS) + 1))
    assert migrate(conn) == []
    tables = {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {"customers", "vessels", "berths", "reservations", "invoices",
            "payments", "work_orders", "waitlist", "audit_log"} <= tables
    assert integrity_ok(conn)


def test_database_file_created_0600(tmp_path: Path) -> None:
    path = tmp_path / "marina.db"
    conn = connect(path)
    conn.close()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_missing_directory_is_typed_error(tmp_path: Path) -> None:
    with pytest.raises(EnvironmentProblem) as exc:
        connect(tmp_path / "nope" / "marina.db")
    assert exc.value.code == "db_directory_missing"
    assert exc.value.exit_status == 2


def test_write_transaction_rolls_back_on_error() -> None:
    conn = connect(":memory:")
    with pytest.raises(RuntimeError):
        with write_transaction(conn):
            conn.execute(
                "INSERT INTO customers (name, email, kind, status, created_at) "
                "VALUES ('A', 'a@example.com', 'individual', 'active', 'now')"
            )
            raise RuntimeError("crash mid-write")
    assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0


def test_nested_transaction_joins_outer() -> None:
    conn = connect(":memory:")
    with pytest.raises(RuntimeError):
        with write_transaction(conn):
            with write_transaction(conn):
                conn.execute(
                    "INSERT INTO customers (name, email, kind, status, created_at) "
                    "VALUES ('A', 'a@example.com', 'individual', 'active', 'now')"
                )
            raise RuntimeError("outer fails after inner succeeded")
    assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0


def test_audit_requires_actor() -> None:
    conn = connect(":memory:")
    with pytest.raises(ValidationError):
        audit(conn, "  ", "create", "customer", 1)
    audit(conn, "ada", "create", "customer", 1, "detail")
    row = conn.execute("SELECT actor, action FROM audit_log").fetchone()
    assert tuple(row) == ("ada", "create")


def test_foreign_keys_enforced() -> None:
    conn = connect(":memory:")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO vessels (customer_id, name, registration, vessel_type, "
            "length_cm, beam_cm, draft_cm, status, created_at) VALUES "
            "(999, 'X', 'R1', 'sail', 100, 100, 100, 'active', 'now')"
        )
