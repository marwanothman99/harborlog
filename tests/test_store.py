import sqlite3
import stat
import sys
from pathlib import Path

import pytest

from harborlog.errors import EnvironmentProblem, ValidationError
from harborlog.store import (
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
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "customers",
        "vessels",
        "berths",
        "reservations",
        "invoices",
        "payments",
        "work_orders",
        "waitlist",
        "audit_log",
    } <= tables
    assert integrity_ok(conn)


@pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions")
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
    with pytest.raises(RuntimeError), write_transaction(conn):
        conn.execute(
            "INSERT INTO customers (name, email, kind, status, created_at) "
            "VALUES ('A', 'a@example.com', 'individual', 'active', 'now')"
        )
        raise RuntimeError("crash mid-write")
    assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0


def test_nested_transaction_joins_outer() -> None:
    conn = connect(":memory:")
    with pytest.raises(RuntimeError), write_transaction(conn):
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


def test_read_only_connect_never_creates_or_writes(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    with pytest.raises(EnvironmentProblem) as exc:
        connect(missing, read_only=True)
    assert exc.value.code == "db_not_found"
    assert not missing.exists()

    path = tmp_path / "marina.db"
    connect(path).close()
    reader = connect(path, read_only=True)
    assert integrity_ok(reader)
    with pytest.raises(sqlite3.OperationalError):
        reader.execute(
            "INSERT INTO customers (name, email, kind, status, created_at) "
            "VALUES ('A', 'a@example.com', 'individual', 'active', 'now')"
        )
    reader.close()


def test_concurrent_booking_waits_then_conflicts(tmp_path: Path) -> None:
    """BEGIN IMMEDIATE serialises writers: the second booking re-reads
    occupancy inside the lock and conflicts instead of double-booking."""
    import threading

    from harborlog.bookings import book_reservation
    from harborlog.errors import ConflictError
    from harborlog.registry import create_berth, create_customer, create_vessel
    from harborlog.store import write_transaction

    path = tmp_path / "marina.db"
    setup = connect(path)
    create_customer(setup, "op", name="Ada", email="ada@example.com")
    create_vessel(
        setup,
        "op",
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
    )
    create_berth(
        setup,
        "op",
        code="A1",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
    )
    setup.close()

    first_holding = threading.Event()
    release_first = threading.Event()
    results: dict[str, object] = {}

    def first() -> None:
        conn = connect(path)
        with write_transaction(conn):
            book_reservation(
                conn,
                "op",
                vessel_id=1,
                berth_id=1,
                start="2027-01-10",
                end="2027-01-17",
            )
            first_holding.set()
            release_first.wait(timeout=10)
        conn.close()

    def second() -> None:
        conn = connect(path)
        try:
            book_reservation(
                conn,
                "op",
                vessel_id=1,
                berth_id=1,
                start="2027-01-12",
                end="2027-01-15",
            )
            results["second"] = "booked"
        except ConflictError as exc:
            results["second"] = exc.code
        conn.close()

    t1 = threading.Thread(target=first)
    t1.start()
    assert first_holding.wait(timeout=10)
    t2 = threading.Thread(target=second)
    t2.start()
    release_first.set()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert results["second"] == "berth_occupied"
