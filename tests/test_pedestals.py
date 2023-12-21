import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.pedestals import (
    SCHEMA_SQL,
    assign_pedestal,
    cancel_assignment,
    create_pedestal,
    end_assignment,
    get_assignment,
    get_pedestal,
    invoice_assignment,
    list_assignments,
    list_pedestals,
    pedestals_report,
    set_pedestal_status,
)
from moorwise.registry import create_berth, create_customer, create_vessel
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def seeded() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
    )
    create_berth(
        connection,
        ACTOR,
        code="A1",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
        has_power=True,
    )
    create_pedestal(connection, ACTOR, code="P1", amps=32, berth_id=1)
    yield connection
    connection.close()


def _assign(
    conn: sqlite3.Connection,
    start: str = "2027-06-01",
    end: str = "2027-06-08",
    vessel_amps: int = 32,
    daily_cents: int = 900,
) -> dict[str, object]:
    return assign_pedestal(
        conn,
        ACTOR,
        pedestal_id=1,
        vessel_id=1,
        vessel_amps=vessel_amps,
        starts_on=start,
        ends_on=end,
        daily_cents=daily_cents,
    )


def test_create_pedestal_validation(seeded: sqlite3.Connection) -> None:
    pedestal = get_pedestal(seeded, 1)
    assert pedestal["code"] == "P1"
    assert pedestal["amps"] == 32
    assert pedestal["berth_code"] == "A1"
    assert pedestal["status"] == "available"
    spare = create_pedestal(seeded, ACTOR, code="P2", amps=16)
    assert spare["berth_id"] is None
    assert spare["berth_code"] is None
    with pytest.raises(ConflictError) as exc:
        create_pedestal(seeded, ACTOR, code="P1", amps=63)
    assert exc.value.code == "duplicate_pedestal_code"
    with pytest.raises(ValidationError) as exc:
        create_pedestal(seeded, ACTOR, code="P3", amps=20)
    assert exc.value.code == "invalid_amps"
    with pytest.raises(ValidationError):
        create_pedestal(seeded, ACTOR, code="P3", amps=True)  # type: ignore[arg-type]
    assert [row["code"] for row in list_pedestals(seeded, amps=16)] == ["P2"]
    assert len(list_pedestals(seeded)) == 2


def test_assign_overlap_adjacency_and_amps(seeded: sqlite3.Connection) -> None:
    assignment = _assign(seeded)
    assert assignment["status"] == "active"
    assert assignment["pedestal_code"] == "P1"
    assert assignment["amps"] == 32
    assert assignment["customer_id"] == 1
    # Half-open: the departure day is free for the next vessel.
    adjacent = _assign(seeded, "2027-06-08", "2027-06-10")
    assert adjacent["id"] == 2
    with pytest.raises(ConflictError) as exc:
        _assign(seeded, "2027-06-07", "2027-06-09")
    assert exc.value.code == "pedestal_occupied"
    with pytest.raises(ValidationError) as exc:
        _assign(seeded, "2027-07-01", "2027-07-03", vessel_amps=63)
    assert exc.value.code == "insufficient_amps"
    # Exactly the rating is fine; one amp over is not.
    exact = _assign(seeded, "2027-07-01", "2027-07-03", vessel_amps=32)
    assert exact["id"] == 3
    with pytest.raises(ValidationError) as exc:
        _assign(seeded, "2027-08-01", "2027-08-03", vessel_amps=33)
    assert exc.value.code == "insufficient_amps"


def test_ended_and_cancelled_free_the_window(seeded: sqlite3.Connection) -> None:
    _assign(seeded)
    assert end_assignment(seeded, ACTOR, 1)["status"] == "ended"
    # The ended assignment no longer holds the socket.
    again = _assign(seeded, "2027-06-03", "2027-06-05")
    assert again["id"] == 2
    assert cancel_assignment(seeded, ACTOR, 2)["status"] == "cancelled"
    third = _assign(seeded, "2027-06-03", "2027-06-05")
    assert third["id"] == 3
    with pytest.raises(StateError) as exc:
        end_assignment(seeded, ACTOR, 1)
    assert exc.value.code == "invalid_assignment_transition"
    with pytest.raises(StateError) as exc:
        cancel_assignment(seeded, ACTOR, 2)
    assert exc.value.code == "invalid_assignment_transition"
    assert [row["id"] for row in list_assignments(seeded, status="active")] == [3]
    assert get_assignment(seeded, 3)["vessel_name"] == "Analytical"


def test_unavailable_pedestal_refuses_assignment(seeded: sqlite3.Connection) -> None:
    set_pedestal_status(seeded, ACTOR, 1, "maintenance", today=date(2027, 1, 1))
    with pytest.raises(StateError) as exc:
        _assign(seeded)
    assert exc.value.code == "pedestal_not_available"
    set_pedestal_status(seeded, ACTOR, 1, "available", today=date(2027, 1, 1))
    assert _assign(seeded)["status"] == "active"


def test_status_guard_future_assignments(seeded: sqlite3.Connection) -> None:
    _assign(seeded, "2027-06-01", "2027-06-08")
    with pytest.raises(StateError) as exc:
        set_pedestal_status(seeded, ACTOR, 1, "closed", today=date(2027, 6, 7))
    assert exc.value.code == "pedestal_has_future_assignments"
    # Ending exactly today does not block: the window is half-open.
    closed = set_pedestal_status(seeded, ACTOR, 1, "closed", today=date(2027, 6, 8))
    assert closed["status"] == "closed"


def test_invoice_assignment_once(seeded: sqlite3.Connection) -> None:
    _assign(seeded, "2027-06-01", "2027-06-08", daily_cents=900)
    invoice = invoice_assignment(seeded, ACTOR, assignment_id=1, due_date="2027-06-15")
    # 7 days x 900 cents, invoiced to the vessel's owner while still active.
    assert invoice["total_cents"] == 6300
    assert invoice["customer_id"] == 1
    assert invoice["status"] == "draft"
    assert get_assignment(seeded, 1)["invoiced_invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as exc:
        invoice_assignment(seeded, ACTOR, assignment_id=1, due_date="2027-06-16")
    assert exc.value.code == "assignment_already_invoiced"


def test_invoice_ended_but_not_cancelled(seeded: sqlite3.Connection) -> None:
    _assign(seeded, "2027-06-01", "2027-06-04", daily_cents=500)
    end_assignment(seeded, ACTOR, 1)
    invoice = invoice_assignment(seeded, ACTOR, assignment_id=1, due_date="2027-06-10")
    assert invoice["total_cents"] == 1500
    _assign(seeded, "2027-07-01", "2027-07-03", daily_cents=500)
    cancel_assignment(seeded, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_assignment(seeded, ACTOR, assignment_id=2, due_date="2027-07-10")
    assert exc.value.code == "assignment_cancelled"


def test_report_utilisation_and_revenue(seeded: sqlite3.Connection) -> None:
    create_pedestal(seeded, ACTOR, code="P2", amps=32)
    create_pedestal(seeded, ACTOR, code="P3", amps=16)
    set_pedestal_status(seeded, ACTOR, 3, "maintenance", today=date(2027, 1, 1))
    _assign(seeded, "2027-06-01", "2027-06-08", daily_cents=900)
    invoice_assignment(seeded, ACTOR, assignment_id=1, due_date="2027-06-15")
    report = pedestals_report(seeded, date(2027, 6, 3))
    assert report["pedestals_total"] == 3
    assert report["in_use_today"] == 1
    assert report["invoiced_revenue_cents"] == 6300
    by_amps = {row["amps"]: row for row in report["by_amps"]}  # type: ignore[union-attr]
    assert by_amps[32] == {
        "amps": 32,
        "pedestals": 2,
        "in_use_today": 1,
        "free_today": 1,
        "out_of_service": 0,
        "utilisation_basis_points": 5000,
        "invoiced_revenue_cents": 6300,
    }
    assert by_amps[16]["out_of_service"] == 1
    assert by_amps[16]["free_today"] == 0
    assert by_amps[63]["pedestals"] == 0
    assert by_amps[63]["utilisation_basis_points"] == 0
    # On the departure day the socket is free again.
    later = pedestals_report(seeded, date(2027, 6, 8))
    assert later["in_use_today"] == 0


def test_audit_trail(seeded: sqlite3.Connection) -> None:
    _assign(seeded, "2027-06-01", "2027-06-04", daily_cents=500)
    invoice_assignment(seeded, ACTOR, assignment_id=1, due_date="2027-06-10")
    end_assignment(seeded, ACTOR, 1)
    rows = seeded.execute(
        "SELECT action, entity FROM audit_log WHERE entity LIKE 'pedestal%' ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [
        ("create", "pedestal"),
        ("assign", "pedestal_assignment"),
        ("invoice", "pedestal_assignment"),
        ("ended", "pedestal_assignment"),
    ]
