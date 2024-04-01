import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.parking import (
    SCHEMA_SQL,
    cancel_permit,
    create_zone,
    end_permit,
    get_permit,
    get_zone,
    invoice_permit,
    issue_permit,
    list_permits,
    list_zones,
    parking_report,
    set_zone_status,
    zone_occupancy,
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


def _zone(
    conn: sqlite3.Connection,
    code: str = "P1",
    capacity: int = 2,
    daily_cents: int = 500,
) -> dict[str, object]:
    return create_zone(conn, ACTOR, code=code, capacity=capacity, daily_cents=daily_cents)


def _permit(
    conn: sqlite3.Connection,
    *,
    zone_id: int = 1,
    customer_id: int = 1,
    plate: str = "AB123CD",
    starts_on: str = "2027-01-01",
    ends_on: str = "2027-01-11",
) -> dict[str, object]:
    return issue_permit(
        conn,
        ACTOR,
        zone_id=zone_id,
        customer_id=customer_id,
        plate=plate,
        starts_on=starts_on,
        ends_on=ends_on,
    )


def test_zone_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    zone = _zone(conn)
    assert zone["status"] == "open"
    assert zone["capacity"] == 2
    assert get_zone(conn, 1)["code"] == "P1"
    assert [z["code"] for z in list_zones(conn)] == ["P1"]
    assert [z["code"] for z in list_zones(conn, status="open")] == ["P1"]
    assert list_zones(conn, status="closed") == []
    with pytest.raises(ConflictError) as exc:
        _zone(conn)
    assert exc.value.code == "duplicate_parking_zone_code"
    with pytest.raises(ValidationError):
        _zone(conn, code="P2", capacity=0)
    with pytest.raises(ValidationError):
        create_zone(conn, ACTOR, code="P2", capacity=True, daily_cents=500)
    with pytest.raises(ValidationError):
        _zone(conn, code="P2", daily_cents=-1)
    with pytest.raises(ValidationError):
        _zone(conn, code="not a code!")
    with pytest.raises(NotFoundError) as exc:
        get_zone(conn, 99)
    assert exc.value.code == "parking_zone_not_found"


def test_issue_permit_normalises_plate_and_snapshots_rate(
    conn: sqlite3.Connection,
) -> None:
    _zone(conn)
    permit = _permit(conn, plate=" ab 123 cd ")
    assert permit["plate"] == "AB123CD"
    assert permit["status"] == "active"
    assert permit["daily_cents"] == 500
    assert permit["days"] == 10
    assert permit["amount_cents"] == 5000
    assert permit["zone_code"] == "P1"
    assert permit["customer_name"] == "Ada Lovelace"
    assert permit["invoiced_invoice_id"] is None
    assert get_permit(conn, 1)["amount_cents"] == 5000
    # The snapshot is frozen: repricing the zone must not rewrite it.
    conn.execute("UPDATE parking_zones SET daily_cents = 900 WHERE id = 1")
    assert get_permit(conn, 1)["daily_cents"] == 500
    assert get_permit(conn, 1)["amount_cents"] == 5000


def test_issue_permit_validation(conn: sqlite3.Connection) -> None:
    _zone(conn)
    with pytest.raises(ValidationError) as exc:
        _permit(conn, plate="   ")
    assert exc.value.code == "plate_required"
    with pytest.raises(ValidationError) as exc:
        _permit(conn, plate="A" * 17)
    assert exc.value.code == "plate_too_long"
    with pytest.raises(ValidationError) as exc:
        _permit(conn, starts_on="2027-01-11", ends_on="2027-01-11")
    assert exc.value.code == "invalid_interval"
    with pytest.raises(ValidationError):
        _permit(conn, starts_on="01/01/2027")
    with pytest.raises(NotFoundError) as exc:
        _permit(conn, zone_id=99)
    assert exc.value.code == "parking_zone_not_found"
    with pytest.raises(NotFoundError) as exc:
        _permit(conn, customer_id=99)
    assert exc.value.code == "customer_not_found"
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _permit(conn, customer_id=2)
    assert exc.value.code == "customer_not_active"
    assert list_permits(conn) == []


def test_capacity_boundary_is_per_day(conn: sqlite3.Connection) -> None:
    _zone(conn, capacity=2)
    _permit(conn, plate="AAA111")
    _permit(conn, customer_id=2, plate="BBB222")
    # Both spaces are taken for the whole window; a third car is refused.
    with pytest.raises(ConflictError) as exc:
        _permit(conn, plate="CCC333")
    assert exc.value.code == "parking_zone_full"
    # Adjacency is free: starting on the day both permits end fits.
    adjacent = _permit(conn, plate="CCC333", starts_on="2027-01-11", ends_on="2027-01-21")
    assert adjacent["status"] == "active"
    # A window overlapping only the tail still sees a full day.
    with pytest.raises(ConflictError):
        _permit(conn, plate="DDD444", starts_on="2027-01-10", ends_on="2027-01-12")


def test_staggered_permits_do_not_block(conn: sqlite3.Connection) -> None:
    # Capacity 2, but the two existing permits never share a day, so a
    # permit threading across both still finds a free space every day.
    # A plain overlap count (2 overlapping >= capacity 2) would refuse it.
    _zone(conn, capacity=2)
    _permit(conn, plate="AAA111", starts_on="2027-01-01", ends_on="2027-01-10")
    _permit(conn, customer_id=2, plate="BBB222", starts_on="2027-01-10", ends_on="2027-01-20")
    threaded = _permit(conn, plate="CCC333", starts_on="2027-01-05", ends_on="2027-01-15")
    assert threaded["status"] == "active"
    # Now every day of that window has two cars; one more is refused.
    with pytest.raises(ConflictError) as exc:
        _permit(conn, plate="DDD444", starts_on="2027-01-05", ends_on="2027-01-15")
    assert exc.value.code == "parking_zone_full"
    # But once the threaded permit ends, a space frees up beside BBB222.
    seam = _permit(conn, plate="DDD444", starts_on="2027-01-15", ends_on="2027-01-16")
    assert seam["days"] == 1


def test_one_active_permit_per_plate_across_zones(conn: sqlite3.Connection) -> None:
    _zone(conn)
    _zone(conn, code="P2", capacity=5)
    _permit(conn, plate="ab 123")
    with pytest.raises(ConflictError) as exc:
        _permit(conn, zone_id=2, customer_id=2, plate="AB123")
    assert exc.value.code == "plate_already_permitted"
    # Adjacent window for the same plate is fine.
    _permit(conn, zone_id=2, plate="AB123", starts_on="2027-01-11", ends_on="2027-01-21")
    # Cancelling frees the plate for an overlapping permit elsewhere.
    cancel_permit(conn, ACTOR, 1)
    replacement = _permit(conn, zone_id=2, customer_id=2, plate="AB123")
    assert replacement["status"] == "active"
    # Ending also frees the plate.
    end_permit(conn, ACTOR, 3)
    again = _permit(conn, plate="AB123")
    assert again["status"] == "active"


def test_closed_zone_refuses_permits_and_guards_closing(
    conn: sqlite3.Connection,
) -> None:
    _zone(conn)
    _permit(conn)
    with pytest.raises(StateError) as exc:
        set_zone_status(conn, ACTOR, 1, "closed", today=date(2027, 1, 5))
    assert exc.value.code == "parking_zone_has_active_permits"
    # A permit ending exactly today no longer blocks closing.
    closed = set_zone_status(conn, ACTOR, 1, "closed", today=date(2027, 1, 11))
    assert closed["status"] == "closed"
    with pytest.raises(StateError) as exc:
        _permit(conn, plate="ZZZ999", starts_on="2027-02-01", ends_on="2027-02-05")
    assert exc.value.code == "parking_zone_closed"
    reopened = set_zone_status(conn, ACTOR, 1, "open")
    assert reopened["status"] == "open"
    with pytest.raises(ValidationError):
        set_zone_status(conn, ACTOR, 1, "maintenance")


def test_end_and_cancel_transitions(conn: sqlite3.Connection) -> None:
    _zone(conn, capacity=5)
    _permit(conn, plate="AAA111")
    _permit(conn, plate="BBB222")
    assert end_permit(conn, ACTOR, 1)["status"] == "ended"
    assert cancel_permit(conn, ACTOR, 2)["status"] == "cancelled"
    with pytest.raises(StateError) as exc:
        end_permit(conn, ACTOR, 1)
    assert exc.value.code == "invalid_permit_transition"
    with pytest.raises(StateError):
        cancel_permit(conn, ACTOR, 2)
    with pytest.raises(NotFoundError) as exc:
        end_permit(conn, ACTOR, 99)
    assert exc.value.code == "parking_permit_not_found"
    assert [p["plate"] for p in list_permits(conn, status="ended")] == ["AAA111"]
    assert [p["plate"] for p in list_permits(conn, plate=" bbb 222 ")] == ["BBB222"]
    assert len(list_permits(conn, zone_id=1, customer_id=1)) == 2
    assert list_permits(conn, customer_id=2) == []


def test_invoice_permit_once_for_whole_window(conn: sqlite3.Connection) -> None:
    _zone(conn)
    _permit(conn)
    invoice = invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-01-20")
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 5000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert len(lines) == 1
    assert lines[0]["quantity"] == 10
    assert lines[0]["unit_cents"] == 500
    assert get_permit(conn, 1)["invoiced_invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as exc:
        invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-01-21")
    assert exc.value.code == "permit_already_invoiced"


def test_invoice_refuses_cancelled_and_free_permits(conn: sqlite3.Connection) -> None:
    _zone(conn)
    _zone(conn, code="FREE", capacity=5, daily_cents=0)
    _permit(conn, plate="AAA111")
    cancel_permit(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-01-20")
    assert exc.value.code == "permit_cancelled"
    _permit(conn, zone_id=2, plate="BBB222")
    with pytest.raises(StateError) as exc:
        invoice_permit(conn, ACTOR, permit_id=2, due_date="2027-01-20")
    assert exc.value.code == "no_parking_charge"
    # An ended permit still bills its full issued window.
    _permit(conn, plate="CCC333", starts_on="2027-02-01", ends_on="2027-02-04")
    end_permit(conn, ACTOR, 3)
    invoice = invoice_permit(conn, ACTOR, permit_id=3, due_date="2027-02-10")
    assert invoice["total_cents"] == 1500


def test_zone_occupancy_exact(conn: sqlite3.Connection) -> None:
    _zone(conn, capacity=3)
    _permit(conn, plate="AAA111")
    occupancy = zone_occupancy(conn, 1, date(2027, 1, 5))
    assert occupancy == {
        "zone_id": 1,
        "zone_code": "P1",
        "status": "open",
        "date": "2027-01-05",
        "capacity": 3,
        "permits_active": 1,
        "free_spaces": 2,
        "utilisation_basis_points": 3333,
    }
    # Half-open: the departure day itself is free again.
    assert zone_occupancy(conn, 1, date(2027, 1, 11))["permits_active"] == 0
    assert zone_occupancy(conn, 1, date(2026, 12, 31))["permits_active"] == 0
    cancel_permit(conn, ACTOR, 1)
    assert zone_occupancy(conn, 1, date(2027, 1, 5))["permits_active"] == 0
    with pytest.raises(NotFoundError):
        zone_occupancy(conn, 99, date(2027, 1, 5))


def test_parking_report(conn: sqlite3.Connection) -> None:
    _zone(conn, capacity=3)
    _zone(conn, code="P2", capacity=1, daily_cents=700)
    _permit(conn, plate="AAA111")
    _permit(conn, customer_id=2, plate="BBB222", starts_on="2027-01-01", ends_on="2027-01-06")
    _permit(conn, zone_id=2, plate="CCC333", starts_on="2027-01-01", ends_on="2027-01-03")
    cancel_permit(conn, ACTOR, 3)
    invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-01-20")
    report = parking_report(conn, date(2027, 1, 5))
    assert report["as_of"] == "2027-01-05"
    assert report["total_capacity"] == 4
    assert report["permits_active_today"] == 2
    assert report["free_spaces_today"] == 2
    assert report["permits_by_status"] == {"active": 2, "ended": 0, "cancelled": 1}
    assert report["invoiced_permits"] == 1
    assert report["invoiced_revenue_cents"] == 5000
    zones = report["zones"]
    assert isinstance(zones, list)
    assert [z["zone_code"] for z in zones] == ["P1", "P2"]
    assert zones[0]["utilisation_basis_points"] == 6666
    assert zones[1]["permits_active"] == 0


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _zone(conn)
    _permit(conn)
    invoice_permit(conn, ACTOR, permit_id=1, due_date="2027-01-20")
    end_permit(conn, ACTOR, 1)
    set_zone_status(conn, ACTOR, 1, "closed", today=date(2027, 1, 11))
    rows = conn.execute(
        "SELECT action, entity, entity_id, actor FROM audit_log "
        "WHERE entity LIKE 'parking%' ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        ("create", "parking_zone", 1),
        ("issue", "parking_permit", 1),
        ("invoice", "parking_permit", 1),
        ("ended", "parking_permit", 1),
        ("status", "parking_zone", 1),
    ]
    assert {row[3] for row in rows} == {ACTOR}
