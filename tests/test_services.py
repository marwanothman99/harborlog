import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.services import (
    SCHEMA_SQL,
    book_service,
    get_service,
    invoice_service,
    list_services,
    services_report,
    transition_service,
)
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def test_default_and_override_pricing(conn: sqlite3.Connection) -> None:
    pump = book_service(
        conn,
        ACTOR,
        kind="pump_out",
        customer_id=1,
        vessel_id=1,
        scheduled_at="2027-03-01T09:00",
    )
    assert pump["unit_cents"] == 2500
    assert pump["status"] == "booked"
    assert pump["vessel_name"] == "Analytical"
    laundry = book_service(
        conn,
        ACTOR,
        kind="laundry",
        customer_id=1,
        scheduled_at="2027-03-01T10:00",
        units=3,
        unit_cents=700,
    )
    assert laundry["unit_cents"] == 700
    assert laundry["vessel_id"] is None
    assert get_service(conn, int(str(pump["id"])))["customer_name"] == "Ada Lovelace"


def test_crane_lift_requires_own_vessel(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        book_service(
            conn,
            ACTOR,
            kind="crane_lift",
            customer_id=1,
            scheduled_at="2027-03-02T08:00",
        )
    assert exc.value.code == "vessel_required"
    with pytest.raises(ValidationError) as exc:
        book_service(
            conn,
            ACTOR,
            kind="crane_lift",
            customer_id=2,
            vessel_id=1,
            scheduled_at="2027-03-02T08:00",
        )
    assert exc.value.code == "vessel_customer_mismatch"


def test_crane_capacity_per_day(conn: sqlite3.Connection) -> None:
    for hour in (8, 9, 10, 11):
        book_service(
            conn,
            ACTOR,
            kind="crane_lift",
            customer_id=1,
            vessel_id=1,
            scheduled_at=f"2027-03-03T{hour:02d}:00",
        )
    with pytest.raises(ConflictError) as exc:
        book_service(
            conn,
            ACTOR,
            kind="crane_lift",
            customer_id=1,
            vessel_id=1,
            scheduled_at="2027-03-03T12:00",
        )
    assert exc.value.code == "crane_capacity_reached"
    # Another day is fine, and cancelling frees a slot on the full day.
    book_service(
        conn,
        ACTOR,
        kind="crane_lift",
        customer_id=1,
        vessel_id=1,
        scheduled_at="2027-03-04T08:00",
    )
    transition_service(conn, ACTOR, 1, "cancelled")
    freed = book_service(
        conn,
        ACTOR,
        kind="crane_lift",
        customer_id=1,
        vessel_id=1,
        scheduled_at="2027-03-03T12:00",
    )
    assert freed["status"] == "booked"


def test_duplicate_booking_refused(conn: sqlite3.Connection) -> None:
    book_service(
        conn,
        ACTOR,
        kind="battery_charge",
        customer_id=1,
        vessel_id=1,
        scheduled_at="2027-03-05T09:00",
    )
    with pytest.raises(ConflictError) as exc:
        book_service(
            conn,
            ACTOR,
            kind="battery_charge",
            customer_id=1,
            vessel_id=1,
            scheduled_at="2027-03-05T09:00",
        )
    assert exc.value.code == "duplicate_service_booking"
    # Cancelled bookings do not block rebooking the same slot.
    transition_service(conn, ACTOR, 1, "cancelled")
    again = book_service(
        conn,
        ACTOR,
        kind="battery_charge",
        customer_id=1,
        vessel_id=1,
        scheduled_at="2027-03-05T09:00",
    )
    assert again["id"] == 2


def test_invoice_done_service_once_exact(conn: sqlite3.Connection) -> None:
    book_service(
        conn,
        ACTOR,
        kind="laundry",
        customer_id=1,
        scheduled_at="2027-03-06T10:00",
        units=3,
    )
    with pytest.raises(StateError) as exc:
        invoice_service(conn, ACTOR, service_id=1, due_date="2027-03-20")
    assert exc.value.code == "service_not_done"
    transition_service(conn, ACTOR, 1, "done")
    invoice = invoice_service(conn, ACTOR, service_id=1, due_date="2027-03-20")
    assert invoice["total_cents"] == 3 * 800
    assert get_service(conn, 1)["invoiced_invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as exc:
        invoice_service(conn, ACTOR, service_id=1, due_date="2027-03-21")
    assert exc.value.code == "service_already_invoiced"
    with pytest.raises(StateError) as exc:
        transition_service(conn, ACTOR, 1, "cancelled")
    assert exc.value.code == "invalid_service_transition"


def test_list_filters_and_report(conn: sqlite3.Connection) -> None:
    book_service(
        conn,
        ACTOR,
        kind="pump_out",
        customer_id=1,
        vessel_id=1,
        scheduled_at="2027-03-01T09:00",
        units=2,
    )
    book_service(
        conn,
        ACTOR,
        kind="laundry",
        customer_id=2,
        scheduled_at="2027-03-01T10:00",
    )
    book_service(
        conn,
        ACTOR,
        kind="pump_out",
        customer_id=1,
        vessel_id=1,
        scheduled_at="2027-04-01T09:00",
    )
    assert len(list_services(conn, kind="pump_out")) == 2
    assert len(list_services(conn, date="2027-03-01")) == 2
    assert len(list_services(conn, status="booked")) == 3
    transition_service(conn, ACTOR, 1, "done")
    invoice_service(conn, ACTOR, service_id=1, due_date="2027-03-15")
    transition_service(conn, ACTOR, 3, "done")
    invoice_service(conn, ACTOR, service_id=3, due_date="2027-04-15")
    report = services_report(conn)
    assert report["counts_by_status"] == {"booked": 1, "done": 2, "cancelled": 0}
    assert report["revenue_by_kind_month"] == [
        {"kind": "pump_out", "month": "2027-03", "revenue_cents": 5000},
        {"kind": "pump_out", "month": "2027-04", "revenue_cents": 2500},
    ]
    assert report["total_revenue_cents"] == 7500
    actions = [
        row[0]
        for row in conn.execute(
            "SELECT action FROM audit_log WHERE entity = 'service_booking' ORDER BY id"
        ).fetchall()
    ]
    assert actions == ["book", "book", "book", "done", "invoice", "done", "invoice"]
