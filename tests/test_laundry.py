import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.laundry import (
    SCHEMA_SQL,
    cancel_cycle,
    complete_cycle,
    complete_due_cycles,
    create_machine,
    get_cycle,
    get_machine,
    invoice_cycles,
    laundry_report,
    list_cycles,
    list_machines,
    set_machine_status,
    start_cycle,
)
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def _machine(
    conn: sqlite3.Connection,
    code: str = "W1",
    *,
    kind: str = "washer",
    price_cents: int = 600,
    cycle_minutes: int = 45,
) -> dict[str, object]:
    return create_machine(
        conn,
        ACTOR,
        code=code,
        kind=kind,
        price_cents=price_cents,
        cycle_minutes=cycle_minutes,
    )


def _cycle(
    conn: sqlite3.Connection,
    *,
    machine_id: int = 1,
    customer_id: int = 1,
    started_at: str = "2027-03-01T09:00",
) -> dict[str, object]:
    return start_cycle(
        conn,
        ACTOR,
        machine_id=machine_id,
        customer_id=customer_id,
        started_at=started_at,
    )


def test_machine_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    machine = _machine(conn)
    assert machine["status"] == "available"
    assert machine["price_cents"] == 600
    assert machine["cycle_minutes"] == 45
    assert get_machine(conn, 1)["code"] == "W1"
    _machine(conn, "D1", kind="dryer", price_cents=400, cycle_minutes=30)
    assert [m["code"] for m in list_machines(conn)] == ["D1", "W1"]
    assert [m["code"] for m in list_machines(conn, kind="washer")] == ["W1"]
    assert list_machines(conn, status="retired") == []
    with pytest.raises(ConflictError) as exc:
        _machine(conn)
    assert exc.value.code == "duplicate_machine_code"
    with pytest.raises(ValidationError) as exc:
        _machine(conn, "W2", kind="iron")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError):
        _machine(conn, "W2", price_cents=-1)
    with pytest.raises(ValidationError):
        _machine(conn, "W2", price_cents=True)
    with pytest.raises(ValidationError) as exc:
        _machine(conn, "W2", cycle_minutes=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(NotFoundError) as exc:
        get_machine(conn, 99)
    assert exc.value.code == "machine_not_found"


def test_start_cycle_snapshots_price_and_window(conn: sqlite3.Connection) -> None:
    _machine(conn)
    cycle = _cycle(conn)
    assert cycle["started_at"] == "2027-03-01T09:00"
    assert cycle["ends_at"] == "2027-03-01T09:45"
    assert cycle["price_cents"] == 600
    assert cycle["status"] == "running"
    assert cycle["machine_code"] == "W1"
    assert cycle["machine_kind"] == "washer"
    assert cycle["customer_name"] == "Ada Lovelace"
    assert cycle["invoiced_invoice_id"] is None
    assert get_cycle(conn, 1)["id"] == 1
    assert [c["id"] for c in list_cycles(conn, status="running")] == [1]
    assert list_cycles(conn, customer_id=2) == []
    with pytest.raises(ValidationError) as exc:
        _cycle(conn, started_at="2027-03-01 10:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(NotFoundError) as exc:
        _cycle(conn, machine_id=99, started_at="2027-03-01T12:00")
    assert exc.value.code == "machine_not_found"
    with pytest.raises(NotFoundError) as exc:
        _cycle(conn, customer_id=99, started_at="2027-03-01T12:00")
    assert exc.value.code == "customer_not_found"


def test_overlap_adjacency_and_freeing(conn: sqlite3.Connection) -> None:
    _machine(conn)
    _cycle(conn)  # 09:00..09:45 running
    with pytest.raises(ConflictError) as exc:
        _cycle(conn, customer_id=2, started_at="2027-03-01T09:44")
    assert exc.value.code == "machine_occupied"
    adjacent = _cycle(conn, customer_id=2, started_at="2027-03-01T09:45")
    assert adjacent["ends_at"] == "2027-03-01T10:30"
    # Cancelling frees the window for the same start minute.
    cancel_cycle(conn, ACTOR, 2)
    assert _cycle(conn, customer_id=2, started_at="2027-03-01T09:45")["id"] == 3
    # A manual finish frees the machine before its window ends.
    complete_cycle(conn, ACTOR, 1)
    early = _cycle(conn, started_at="2027-03-01T09:00")
    assert early["status"] == "running"


def test_start_cycle_gates(conn: sqlite3.Connection) -> None:
    _machine(conn)
    set_machine_status(conn, ACTOR, 1, "maintenance")
    with pytest.raises(StateError) as exc:
        _cycle(conn)
    assert exc.value.code == "machine_not_available"
    set_machine_status(conn, ACTOR, 1, "available")
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _cycle(conn, customer_id=2)
    assert exc.value.code == "customer_not_active"


def test_machine_status_guard(conn: sqlite3.Connection) -> None:
    _machine(conn)
    _cycle(conn)  # ends 09:45
    with pytest.raises(StateError) as exc:
        set_machine_status(conn, ACTOR, 1, "maintenance", now=datetime(2027, 3, 1, 9, 44))
    assert exc.value.code == "machine_has_running_cycle"
    # Ending exactly now does not block the half-open window.
    moved = set_machine_status(conn, ACTOR, 1, "maintenance", now=datetime(2027, 3, 1, 9, 45))
    assert moved["status"] == "maintenance"
    assert set_machine_status(conn, ACTOR, 1, "available")["status"] == "available"
    with pytest.raises(ValidationError):
        set_machine_status(conn, ACTOR, 1, "broken")


def test_complete_cancel_and_due_sweep(conn: sqlite3.Connection) -> None:
    _machine(conn)
    _machine(conn, "D1", kind="dryer", price_cents=400, cycle_minutes=30)
    _cycle(conn)  # W1 09:00..09:45
    _cycle(conn, machine_id=2, started_at="2027-03-01T09:15")  # D1 ..09:45
    assert complete_due_cycles(conn, ACTOR, now=datetime(2027, 3, 1, 9, 44)) == []
    due = complete_due_cycles(conn, ACTOR, now=datetime(2027, 3, 1, 9, 45))
    assert [c["id"] for c in due] == [1, 2]
    assert all(c["status"] == "done" for c in due)
    assert complete_due_cycles(conn, ACTOR, now=datetime(2027, 3, 1, 10, 0)) == []
    with pytest.raises(StateError) as exc:
        complete_cycle(conn, ACTOR, 1)
    assert exc.value.code == "invalid_cycle_transition"
    with pytest.raises(StateError) as exc:
        cancel_cycle(conn, ACTOR, 1)
    assert exc.value.code == "invalid_cycle_transition"
    third = _cycle(conn, started_at="2027-03-01T11:00")
    assert cancel_cycle(conn, ACTOR, 3)["status"] == "cancelled"
    assert third["id"] == 3
    with pytest.raises(StateError):
        complete_cycle(conn, ACTOR, 3)


def test_invoice_cycles_batches_per_customer(conn: sqlite3.Connection) -> None:
    _machine(conn)  # W1 washer 600
    _machine(conn, "D1", kind="dryer", price_cents=400, cycle_minutes=30)
    _machine(conn, "F1", price_cents=0, cycle_minutes=20)
    for machine_id, started in (
        (1, "2027-03-01T08:00"),
        (1, "2027-03-01T09:00"),
        (2, "2027-03-01T09:00"),
        (3, "2027-03-01T09:00"),
    ):
        cycle = _cycle(conn, machine_id=machine_id, started_at=started)
        complete_cycle(conn, ACTOR, int(str(cycle["id"])))
    _cycle(conn, started_at="2027-03-01T12:00")  # still running, not billed
    other = _cycle(conn, customer_id=2, started_at="2027-03-01T13:00")
    complete_cycle(conn, ACTOR, int(str(other["id"])))

    invoice = invoice_cycles(conn, ACTOR, customer_id=1, due_date="2027-03-15")
    assert invoice["status"] == "draft"
    assert invoice["total_cents"] == 1600  # 2x600 + 400; the free cycle rides along
    assert invoice["cycles_invoiced"] == 4
    assert invoice["cycle_ids"] == [1, 2, 3, 4]
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("laundry D1 (dryer)", 1, 400),
        ("laundry W1 (washer)", 2, 600),
    ]
    assert get_cycle(conn, 4)["invoiced_invoice_id"] == invoice["id"]
    assert get_cycle(conn, 5)["invoiced_invoice_id"] is None  # running
    assert get_cycle(conn, 6)["invoiced_invoice_id"] is None  # other customer
    with pytest.raises(StateError) as exc:
        invoice_cycles(conn, ACTOR, customer_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_laundry_cycles_to_invoice"


def test_invoice_cycles_refusals(conn: sqlite3.Connection) -> None:
    _machine(conn, "F1", price_cents=0, cycle_minutes=20)
    with pytest.raises(StateError) as exc:
        invoice_cycles(conn, ACTOR, customer_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_laundry_cycles_to_invoice"
    cycle = _cycle(conn)
    cancel_cycle(conn, ACTOR, 1)
    assert cycle["id"] == 1
    with pytest.raises(StateError) as exc:
        invoice_cycles(conn, ACTOR, customer_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_laundry_cycles_to_invoice"
    _cycle(conn, started_at="2027-03-01T10:00")
    complete_cycle(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_cycles(conn, ACTOR, customer_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_laundry_charge"
    assert get_cycle(conn, 2)["invoiced_invoice_id"] is None
    with pytest.raises(NotFoundError):
        invoice_cycles(conn, ACTOR, customer_id=99, due_date="2027-03-15")


def test_laundry_report_exact(conn: sqlite3.Connection) -> None:
    _machine(conn)  # W1 washer 600/45
    _machine(conn, "D1", kind="dryer", price_cents=400, cycle_minutes=30)
    _machine(conn, "W2")
    set_machine_status(conn, ACTOR, 3, "retired")
    _cycle(conn)  # W1 running 09:00..09:45, customer 1
    done = _cycle(conn, machine_id=2, started_at="2027-03-01T08:00")
    complete_cycle(conn, ACTOR, int(str(done["id"])))  # unbilled 400
    billed = _cycle(conn, machine_id=2, customer_id=2, started_at="2027-03-01T07:00")
    complete_cycle(conn, ACTOR, int(str(billed["id"])))
    invoice_cycles(conn, ACTOR, customer_id=2, due_date="2027-03-15")

    report = laundry_report(conn, now=datetime(2027, 3, 1, 9, 15))
    assert report == {
        "as_of": "2027-03-01T09:15",
        "machines_by_status": {"available": 2, "maintenance": 0, "retired": 1},
        "machines_by_kind": {"washer": 2, "dryer": 1},
        "cycles_by_status": {"running": 1, "done": 2, "cancelled": 0},
        "rentable_machines": 2,
        "machines_in_use_now": 1,
        "utilisation_basis_points": 5000,
        "unbilled_cycles": 1,
        "unbilled_cents": 400,
        "invoiced_cycles": 1,
        "invoiced_revenue_cents": 400,
    }


def test_laundry_report_empty(conn: sqlite3.Connection) -> None:
    report = laundry_report(conn, now=datetime(2027, 3, 1, 9, 15))
    assert report["utilisation_basis_points"] is None
    assert report["rentable_machines"] == 0
    assert report["machines_in_use_now"] == 0
    assert report["unbilled_cycles"] == 0
    assert report["unbilled_cents"] == 0
    assert report["invoiced_cycles"] == 0
    assert report["invoiced_revenue_cents"] == 0
    assert report["cycles_by_status"] == {"running": 0, "done": 0, "cancelled": 0}


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    _machine(conn)
    _cycle(conn)
    complete_cycle(conn, ACTOR, 1)
    invoice_cycles(conn, ACTOR, customer_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log "
        "WHERE entity IN ('machine', 'laundry_cycle') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "machine", 1),
        ("start", "laundry_cycle", 1),
        ("complete", "laundry_cycle", 1),
        ("invoice", "laundry_cycle", 1),
    ]
