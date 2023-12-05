import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.drystack import (
    SCHEMA_SQL,
    book_stack,
    create_slot,
    drystack_report,
    get_booking,
    invoice_booking_months,
    list_bookings,
    list_moves,
    list_slots,
    record_move,
    set_slot_status,
    transition_booking,
)
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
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
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Dinghy",
        registration="REG-2",
        length_cm=800,
        beam_cm=200,
        draft_cm=60,
    )
    yield connection
    connection.close()


def _slot(
    conn: sqlite3.Connection,
    code: str = "S1",
    *,
    level: int = 1,
    max_length_cm: int = 1200,
    max_weight_kg: int = 5000,
    monthly_cents: int = 25000,
) -> dict[str, object]:
    return create_slot(
        conn,
        ACTOR,
        code=code,
        level=level,
        max_length_cm=max_length_cm,
        max_weight_kg=max_weight_kg,
        monthly_cents=monthly_cents,
    )


def _book(
    conn: sqlite3.Connection,
    slot_id: int = 1,
    vessel_id: int = 1,
    vessel_weight_kg: int = 3000,
    starts_on: str = "2027-01-01",
    ends_on: str = "2027-06-01",
) -> dict[str, object]:
    return book_stack(
        conn,
        ACTOR,
        slot_id=slot_id,
        vessel_id=vessel_id,
        vessel_weight_kg=vessel_weight_kg,
        starts_on=starts_on,
        ends_on=ends_on,
    )


def test_slot_crud_and_duplicate_code(conn: sqlite3.Connection) -> None:
    slot = _slot(conn, "S2", level=2)
    assert slot["code"] == "S2"
    assert slot["level"] == 2
    assert slot["status"] == "available"
    _slot(conn, "S1", level=1)
    assert [row["code"] for row in list_slots(conn)] == ["S1", "S2"]
    assert [row["code"] for row in list_slots(conn, level=2)] == ["S2"]
    with pytest.raises(ConflictError) as exc:
        _slot(conn, "S1")
    assert exc.value.code == "duplicate_stack_slot_code"
    with pytest.raises(ValidationError):
        _slot(conn, "S3", level=0)


def test_high_level_refuses_long_vessel(conn: sqlite3.Connection) -> None:
    _slot(conn, "TOP", level=4, max_length_cm=1500)
    with pytest.raises(StateError) as exc:
        _book(conn, vessel_id=1)
    assert exc.value.code == "vessel_too_large_for_level"
    # Exactly 800cm is allowed above level 3; level 3 itself is unrestricted.
    booking = _book(conn, vessel_id=2, vessel_weight_kg=400)
    assert booking["status"] == "booked"
    assert booking["monthly_cents"] == 25000
    _slot(conn, "MID", level=3, max_length_cm=1200)
    assert _book(conn, slot_id=2, vessel_id=1)["slot_code"] == "MID"


def test_length_and_weight_fit(conn: sqlite3.Connection) -> None:
    _slot(conn, max_length_cm=900)
    with pytest.raises(ValidationError) as exc:
        _book(conn)
    assert exc.value.code == "vessel_too_long"
    _slot(conn, "S2", max_weight_kg=2000)
    with pytest.raises(ValidationError) as exc:
        _book(conn, slot_id=2, vessel_weight_kg=2001)
    assert exc.value.code == "vessel_too_heavy"
    assert _book(conn, slot_id=2, vessel_weight_kg=2000)["vessel_weight_kg"] == 2000


def test_overlap_adjacency_and_cancel_frees_slot(conn: sqlite3.Connection) -> None:
    _slot(conn)
    _book(conn)
    with pytest.raises(ConflictError) as exc:
        _book(conn, starts_on="2027-05-01", ends_on="2027-08-01")
    assert exc.value.code == "stack_slot_occupied"
    adjacent = _book(conn, starts_on="2027-06-01", ends_on="2027-09-01")
    assert adjacent["id"] == 2
    transition_booking(conn, ACTOR, 2, "cancelled")
    assert _book(conn, starts_on="2027-06-01", ends_on="2027-09-01")["id"] == 3
    assert [row["id"] for row in list_bookings(conn, status="booked")] == [1, 3]


def test_slot_status_guard(conn: sqlite3.Connection) -> None:
    _slot(conn)
    _book(conn)
    with pytest.raises(StateError) as exc:
        set_slot_status(conn, ACTOR, 1, "maintenance", today=date(2027, 3, 1))
    assert exc.value.code == "stack_slot_has_future_bookings"
    # A booking ending exactly today no longer blocks.
    slot = set_slot_status(conn, ACTOR, 1, "maintenance", today=date(2027, 6, 1))
    assert slot["status"] == "maintenance"
    with pytest.raises(StateError) as exc:
        _book(conn, starts_on="2027-07-01", ends_on="2027-10-01")
    assert exc.value.code == "stack_slot_not_available"


def test_transitions_and_invoice_months(conn: sqlite3.Connection) -> None:
    _slot(conn)
    _book(conn)
    with pytest.raises(StateError) as exc:
        transition_booking(conn, ACTOR, 1, "launched")
    assert exc.value.code == "invalid_stack_booking_transition"
    transition_booking(conn, ACTOR, 1, "stored")
    first = invoice_booking_months(conn, ACTOR, booking_id=1, months=2, due_date="2027-02-15")
    assert first["total_cents"] == 50000
    second = invoice_booking_months(conn, ACTOR, booking_id=1, months=3, due_date="2027-05-15")
    assert second["total_cents"] == 75000
    assert get_booking(conn, 1)["invoiced_months"] == 5
    with pytest.raises(StateError) as exc:
        invoice_booking_months(conn, ACTOR, booking_id=1, months=1, due_date="2027-06-15")
    assert exc.value.code == "stack_months_exceeded"
    transition_booking(conn, ACTOR, 1, "launched")
    assert get_booking(conn, 1)["status"] == "launched"


def test_cancelled_booking_not_invoiced(conn: sqlite3.Connection) -> None:
    _slot(conn)
    _book(conn)
    transition_booking(conn, ACTOR, 1, "cancelled")
    with pytest.raises(StateError) as exc:
        invoice_booking_months(conn, ACTOR, booking_id=1, months=1, due_date="2027-02-15")
    assert exc.value.code == "stack_booking_cancelled"


def test_moves_stored_only_and_daily_limit(conn: sqlite3.Connection) -> None:
    _slot(conn)
    _book(conn)
    with pytest.raises(StateError) as exc:
        record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-02T09:00", direction="in")
    assert exc.value.code == "stack_booking_not_stored"
    transition_booking(conn, ACTOR, 1, "stored")
    out = record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-02T09:00", direction="out")
    assert out["direction"] == "out"
    record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-02T17:30", direction="in")
    with pytest.raises(ConflictError) as exc:
        record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-02T18:00", direction="out")
    assert exc.value.code == "stack_move_limit_reached"
    # Next day the allowance resets.
    record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-03T09:00", direction="out")
    moves = list_moves(conn, booking_id=1)
    assert [row["direction"] for row in moves] == ["out", "in", "out"]
    assert moves[0]["slot_code"] == "S1"
    with pytest.raises(ValidationError):
        record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-04 09:00", direction="out")


def test_report_by_level_and_moves(conn: sqlite3.Connection) -> None:
    _slot(conn, "S1", level=1, monthly_cents=25000)
    _slot(conn, "S2", level=1, monthly_cents=25000)
    _slot(conn, "T1", level=4, max_length_cm=900, monthly_cents=15000)
    _book(conn, slot_id=1)
    _book(conn, slot_id=3, vessel_id=2, vessel_weight_kg=400)
    transition_booking(conn, ACTOR, 1, "stored")
    record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-10T09:00", direction="out")
    record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-10T17:00", direction="in")
    record_move(conn, ACTOR, booking_id=1, moved_at="2026-12-31T09:00", direction="in")
    report = drystack_report(conn, date(2027, 1, 15))
    assert report["by_level"] == [
        {"level": 1, "total": 2, "free": 1, "occupied": 1, "out_of_service": 0},
        {"level": 4, "total": 1, "free": 0, "occupied": 1, "out_of_service": 0},
    ]
    assert report["active_bookings"] == 2
    assert report["monthly_recurring_cents"] == 40000
    assert report["moves_this_month"] == 2
    assert report["moves_in_this_month"] == 1
    assert report["moves_out_this_month"] == 1


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _slot(conn)
    _book(conn)
    transition_booking(conn, ACTOR, 1, "stored")
    record_move(conn, ACTOR, booking_id=1, moved_at="2027-01-02T09:00", direction="out")
    rows = conn.execute(
        "SELECT action, entity FROM audit_log WHERE entity LIKE 'stack%' ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["entity"]) for row in rows] == [
        ("create", "stack_slot"),
        ("book", "stack_booking"),
        ("stored", "stack_booking"),
        ("move", "stack_booking"),
    ]
