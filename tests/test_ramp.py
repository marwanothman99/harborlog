import sqlite3
from collections.abc import Iterator

import pytest

from harborlog.errors import ConflictError, NotFoundError, StateError, ValidationError
from harborlog.ramp import (
    book_permit,
    cancel_permit,
    cancel_slot,
    check_in_permit,
    create_lane,
    get_lane,
    get_permit,
    get_slot,
    invoice_permit,
    launch_permit,
    list_lanes,
    list_permits,
    list_slots,
    ramp_report,
    schedule_slot,
    set_lane_status,
)
from harborlog.registry import create_customer, set_customer_status
from harborlog.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def _lane(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "r1",
        "name": "North ramp",
        "max_length_cm": 900,
        "fee_cents": 2500,
    }
    kwargs.update(overrides)
    return create_lane(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _slot(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "lane_id": 1,
        "starts_at": "2027-03-02T08:00",
        "ends_at": "2027-03-02T10:00",
        "capacity": 2,
    }
    kwargs.update(overrides)
    return schedule_slot(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _permit(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "slot_id": 1,
        "customer_id": 1,
        "plate": "ab 123",
        "boat_length_cm": 700,
    }
    kwargs.update(overrides)
    return book_permit(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_lane_code_normalised_and_unique(conn: sqlite3.Connection) -> None:
    lane = _lane(conn)
    assert lane["code"] == "R1"
    assert lane["status"] == "available"
    assert get_lane(conn, 1)["fee_cents"] == 2500
    assert [row["code"] for row in list_lanes(conn)] == ["R1"]
    with pytest.raises(ConflictError) as exc:
        _lane(conn, code="R1")
    assert exc.value.code == "duplicate_ramp_lane"
    with pytest.raises(NotFoundError):
        get_lane(conn, 99)


def test_lane_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        _lane(conn, max_length_cm=0)
    with pytest.raises(ValidationError):
        _lane(conn, fee_cents=-1)
    with pytest.raises(ValidationError):
        _lane(conn, name="  ")


def test_slot_half_open_overlap(conn: sqlite3.Connection) -> None:
    _lane(conn)
    slot = _slot(conn)
    assert slot["permits_booked"] == 0
    assert slot["places_available"] == 2
    assert slot["occupancy_basis_points"] == 0
    touching = _slot(conn, starts_at="2027-03-02T10:00", ends_at="2027-03-02T11:00")
    assert touching["id"] == 2
    with pytest.raises(ConflictError) as exc:
        _slot(conn, starts_at="2027-03-02T09:59", ends_at="2027-03-02T10:30")
    assert exc.value.code == "ramp_slot_overlap"
    with pytest.raises(ValidationError) as exc:
        _slot(conn, starts_at="2027-03-02T12:00", ends_at="2027-03-02T12:00")
    assert exc.value.code == "invalid_ramp_slot_window"
    assert len(list_slots(conn, lane_id=1)) == 2


def test_slot_requires_available_lane(conn: sqlite3.Connection) -> None:
    _lane(conn)
    set_lane_status(conn, ACTOR, 1, "maintenance")
    with pytest.raises(StateError) as exc:
        _slot(conn)
    assert exc.value.code == "ramp_lane_not_available"


def test_lane_status_guard_future_slots(conn: sqlite3.Connection) -> None:
    _lane(conn)
    _slot(conn)
    with pytest.raises(StateError) as exc:
        set_lane_status(conn, ACTOR, 1, "closed", today="2027-03-01T00:00")
    assert exc.value.code == "ramp_lane_has_future_slots"
    cancel_slot(conn, ACTOR, 1)
    assert set_lane_status(conn, ACTOR, 1, "closed", today="2027-03-01T00:00")["status"] == (
        "closed"
    )


def test_book_permit_snapshots_fee_and_normalises_plate(conn: sqlite3.Connection) -> None:
    _lane(conn)
    _slot(conn)
    permit = _permit(conn)
    assert permit["plate"] == "AB123"
    assert permit["fee_cents"] == 2500
    assert permit["status"] == "booked"
    assert permit["lane_code"] == "R1"
    assert get_slot(conn, 1)["places_available"] == 1
    assert [row["id"] for row in list_permits(conn, plate="ab123")] == [1]


def test_book_permit_capacity_and_plate_unique(conn: sqlite3.Connection) -> None:
    _lane(conn)
    _slot(conn, capacity=1)
    _permit(conn)
    with pytest.raises(ConflictError) as exc:
        _permit(conn, customer_id=2, plate="CD456")
    assert exc.value.code == "ramp_slot_full"
    cancel_permit(conn, ACTOR, 1)
    again = _permit(conn, customer_id=2)
    assert again["id"] == 2
    with pytest.raises(ConflictError) as exc:
        _permit(conn, customer_id=2, plate="AB123")
    assert exc.value.code == "plate_already_permitted"


def test_book_permit_gates(conn: sqlite3.Connection) -> None:
    _lane(conn)
    _slot(conn)
    with pytest.raises(StateError) as exc:
        _permit(conn, boat_length_cm=901)
    assert exc.value.code == "boat_too_long_for_lane"
    assert _permit(conn, boat_length_cm=900)["boat_length_cm"] == 900
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _permit(conn, customer_id=2, plate="CD456")
    assert exc.value.code == "customer_not_active"
    with pytest.raises(ValidationError) as exc:
        _permit(conn, plate="   ")
    assert exc.value.code == "plate_required"
    with pytest.raises(ValidationError) as exc:
        _permit(conn, plate="X" * 17)
    assert exc.value.code == "plate_too_long"


def test_permit_lifecycle_and_invoice_once(conn: sqlite3.Connection) -> None:
    _lane(conn)
    _slot(conn)
    _permit(conn)
    with pytest.raises(StateError):
        launch_permit(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-03-16")
    assert exc.value.code == "ramp_permit_not_launched"
    assert check_in_permit(conn, ACTOR, 1)["status"] == "checked_in"
    with pytest.raises(StateError):
        cancel_permit(conn, ACTOR, 1)
    assert launch_permit(conn, ACTOR, 1)["status"] == "launched"
    invoiced = invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-03-16")
    assert invoiced["invoice_id"] == 1
    total = conn.execute(
        "SELECT SUM(quantity * unit_cents) FROM invoice_lines WHERE invoice_id = 1"
    ).fetchone()[0]
    assert total == 2500
    with pytest.raises(StateError) as exc:
        invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-03-16")
    assert exc.value.code == "ramp_permit_already_invoiced"
    assert get_permit(conn, 1)["status"] == "launched"


def test_zero_fee_permit_cannot_invoice(conn: sqlite3.Connection) -> None:
    _lane(conn, fee_cents=0)
    _slot(conn)
    _permit(conn)
    check_in_permit(conn, ACTOR, 1)
    launch_permit(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-03-16")
    assert exc.value.code == "no_launch_fee"


def test_cancel_slot_cancels_unlaunched_permits(conn: sqlite3.Connection) -> None:
    _lane(conn)
    _slot(conn)
    _permit(conn)
    _permit(conn, customer_id=2, plate="CD456")
    check_in_permit(conn, ACTOR, 2)
    launch_permit(conn, ACTOR, 2)
    cancelled = cancel_slot(conn, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert get_permit(conn, 1)["status"] == "cancelled"
    assert get_permit(conn, 2)["status"] == "launched"
    with pytest.raises(StateError):
        cancel_slot(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        _permit(conn, plate="EF789")
    assert exc.value.code == "ramp_slot_not_bookable"
    actions = [
        row[0]
        for row in conn.execute(
            "SELECT action FROM audit_log WHERE entity = 'ramp_permit' ORDER BY id"
        )
    ]
    assert actions == ["book", "book", "check-in", "launch", "cancel"]


def test_report_counts_occupancy_and_revenue(conn: sqlite3.Connection) -> None:
    empty = ramp_report(conn)
    assert empty["occupancy_basis_points"] is None
    assert empty["capacity_offered"] == 0
    _lane(conn)
    _slot(conn, capacity=4)
    _permit(conn)
    _permit(conn, customer_id=2, plate="CD456")
    check_in_permit(conn, ACTOR, 1)
    launch_permit(conn, ACTOR, 1)
    invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-03-16")
    report = ramp_report(conn)
    assert report["lanes_by_status"] == {"available": 1, "maintenance": 0, "closed": 0}
    assert report["slots_by_status"] == {"scheduled": 1, "cancelled": 0}
    assert report["permits_by_status"]["launched"] == 1
    assert report["permits_by_status"]["booked"] == 1
    assert report["capacity_offered"] == 4
    assert report["permits_booked"] == 2
    assert report["occupancy_basis_points"] == 5000
    assert report["revenue_cents"] == 5000
    assert report["invoiced_cents"] == 2500
