"""Boat shows: date rules, stand lifecycle, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.boatshow import (
    SCHEMA_SQL,
    boat_show_report,
    cancel_stand,
    confirm_stand,
    create_show,
    get_show,
    get_stand,
    invoice_stand,
    list_shows,
    list_stands,
    reserve_stand,
    show_report,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from tests.conftest import ACTOR

BEFORE_SHOW = date(2027, 6, 1)


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def make_show(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "name": "Harbour Boat Show",
        "starts_on": "2027-06-10",
        "ends_on": "2027-06-12",
    }
    kwargs.update(overrides)
    return create_show(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def make_stand(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "show_id": 1,
        "exhibitor": "Analytical Yachts",
        "stand_code": "A1",
        "area_m2": 20,
        "price_cents": 100000,
        "customer_id": 1,
        "today": BEFORE_SHOW,
    }
    kwargs.update(overrides)
    return reserve_stand(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_create_show_dates(conn: sqlite3.Connection) -> None:
    show = make_show(conn)
    assert show["id"] == 1
    assert show["name"] == "Harbour Boat Show"
    assert show["starts_on"] == "2027-06-10"
    assert show["ends_on"] == "2027-06-12"
    # A one-day show starts and ends on the same day.
    one_day = make_show(conn, name="Open Day", starts_on="2027-07-01", ends_on="2027-07-01")
    assert one_day["id"] == 2
    assert [s["id"] for s in list_shows(conn)] == [1, 2]
    assert get_show(conn, 1)["name"] == "Harbour Boat Show"

    with pytest.raises(ValidationError) as exc:
        make_show(conn, starts_on="2027-06-12", ends_on="2027-06-10")
    assert exc.value.code == "invalid_interval"
    with pytest.raises(ValidationError) as exc:
        make_show(conn, starts_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        make_show(conn, name="  ")
    assert exc.value.code == "blank_field"
    with pytest.raises(NotFoundError) as exc:
        get_show(conn, 99)
    assert exc.value.code == "boat_show_not_found"
    assert [s["id"] for s in list_shows(conn)] == [1, 2]


def test_reserve_stand_and_validation(conn: sqlite3.Connection) -> None:
    make_show(conn)
    stand = make_stand(conn, stand_code="a1")
    assert stand["id"] == 1
    assert stand["status"] == "reserved"
    assert stand["stand_code"] == "A1"
    assert stand["area_m2"] == 20
    assert stand["price_cents"] == 100000
    assert stand["customer_id"] == 1
    assert stand["customer_name"] == "Ada Lovelace"
    assert stand["show_name"] == "Harbour Boat Show"
    assert stand["invoice_id"] is None
    assert [s["id"] for s in list_stands(conn, show_id=1, status="reserved")] == [1]
    assert list_stands(conn, status="confirmed") == []
    assert [s["id"] for s in list_stands(conn, customer_id=1)] == [1]
    assert list_stands(conn, customer_id=2) == []

    # The same code in another spelling is the same physical pitch.
    with pytest.raises(ConflictError) as exc:
        make_stand(conn, stand_code="A1", exhibitor="Other Yachts")
    assert exc.value.code == "duplicate_stand_code"
    # The same code at a different show is a different pitch.
    make_show(conn, name="Autumn Show", starts_on="2027-09-01", ends_on="2027-09-03")
    other = make_stand(conn, show_id=2)
    assert other["stand_code"] == "A1"

    for overrides, code in [
        ({"stand_code": "A2", "area_m2": 0}, "not_positive"),
        ({"stand_code": "A2", "area_m2": True}, "invalid_integer"),
        ({"stand_code": "A2", "area_m2": 12.5}, "invalid_integer"),
        ({"stand_code": "A2", "price_cents": -1}, "negative_value"),
        ({"stand_code": "A2", "price_cents": True}, "invalid_integer"),
        ({"stand_code": "A 2"}, "invalid_code"),
        ({"stand_code": "A2", "exhibitor": " "}, "blank_field"),
        ({"stand_code": "A2", "customer_id": -1}, "negative_value"),
    ]:
        with pytest.raises(ValidationError) as exc:
            make_stand(conn, **overrides)
        assert exc.value.code == code
    with pytest.raises(ValidationError) as exc:
        list_stands(conn, status="held")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(NotFoundError) as exc:
        get_stand(conn, 99)
    assert exc.value.code == "exhibitor_stand_not_found"
    with pytest.raises(NotFoundError):
        make_stand(conn, show_id=99, stand_code="A2")
    with pytest.raises(NotFoundError):
        make_stand(conn, stand_code="A2", customer_id=99)
    # None of the refused reservations wrote anything.
    assert [s["id"] for s in list_stands(conn)] == [1, 2]


def test_reserve_customer_must_be_active_or_absent(conn: sqlite3.Connection) -> None:
    make_show(conn)
    walk_up = make_stand(conn, customer_id=0)
    assert walk_up["customer_id"] is None
    assert walk_up["customer_name"] is None

    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_stand(conn, stand_code="A2")
    assert exc.value.code == "customer_not_active"
    assert [s["id"] for s in list_stands(conn)] == [1]


def test_reserve_and_confirm_refused_after_show_ends(conn: sqlite3.Connection) -> None:
    make_show(conn)
    # The last day of the show is still bookable.
    stand = make_stand(conn, today=date(2027, 6, 12))
    confirmed = confirm_stand(conn, ACTOR, 1, today=date(2027, 6, 12))
    assert confirmed["status"] == "confirmed"
    assert stand["status"] == "reserved"

    with pytest.raises(StateError) as exc:
        make_stand(conn, stand_code="A2", today=date(2027, 6, 13))
    assert exc.value.code == "boat_show_ended"
    make_stand(conn, stand_code="A2")
    with pytest.raises(StateError) as exc:
        confirm_stand(conn, ACTOR, 2, today=date(2027, 6, 13))
    assert exc.value.code == "boat_show_ended"
    assert get_stand(conn, 2)["status"] == "reserved"
    with pytest.raises(ValidationError) as exc:
        make_stand(conn, stand_code="A3", today=datetime(2027, 6, 1, 9, 0))
    assert exc.value.code == "invalid_date"


def test_confirm_and_cancel_transitions(conn: sqlite3.Connection) -> None:
    make_show(conn)
    make_stand(conn)
    make_stand(conn, stand_code="A2")
    make_stand(conn, stand_code="A3")
    assert confirm_stand(conn, ACTOR, 1, today=BEFORE_SHOW)["status"] == "confirmed"
    # A confirmed but uninvoiced stand can still be cancelled.
    assert cancel_stand(conn, ACTOR, 1)["status"] == "cancelled"
    assert cancel_stand(conn, ACTOR, 2)["status"] == "cancelled"

    for stand_id in (1, 2):
        with pytest.raises(StateError) as exc:
            confirm_stand(conn, ACTOR, stand_id, today=BEFORE_SHOW)
        assert exc.value.code == "invalid_exhibitor_stand_transition"
        with pytest.raises(StateError) as exc:
            cancel_stand(conn, ACTOR, stand_id)
        assert exc.value.code == "invalid_exhibitor_stand_transition"
    confirm_stand(conn, ACTOR, 3, today=BEFORE_SHOW)
    with pytest.raises(StateError) as exc:
        confirm_stand(conn, ACTOR, 3, today=BEFORE_SHOW)
    assert exc.value.code == "invalid_exhibitor_stand_transition"
    with pytest.raises(NotFoundError):
        confirm_stand(conn, ACTOR, 99, today=BEFORE_SHOW)
    # A cancelled stand's code stays on the plan and cannot be reissued.
    with pytest.raises(ConflictError) as exc:
        make_stand(conn, stand_code="A2", exhibitor="Replacement Yachts")
    assert exc.value.code == "duplicate_stand_code"


def test_invoice_confirmed_stand_once_as_draft(conn: sqlite3.Connection) -> None:
    make_show(conn)
    make_stand(conn)
    with pytest.raises(StateError) as exc:
        invoice_stand(conn, ACTOR, stand_id=1, due_date="2027-06-20")
    assert exc.value.code == "exhibitor_stand_not_confirmed"

    confirm_stand(conn, ACTOR, 1, today=BEFORE_SHOW)
    invoiced = invoice_stand(conn, ACTOR, stand_id=1, due_date="2027-06-20")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 100000
    assert invoice["balance_cents"] == 100000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Boat show stand A1 Harbour Boat Show 2027-06-10 to 2027-06-12", 1, 100000)
    ]

    with pytest.raises(StateError) as exc:
        invoice_stand(conn, ACTOR, stand_id=1, due_date="2027-06-21")
    assert exc.value.code == "exhibitor_stand_already_invoiced"
    # The refused second invoicing raised no second invoice, and an
    # invoiced stand can no longer be cancelled out from under it.
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1
    with pytest.raises(StateError) as exc:
        cancel_stand(conn, ACTOR, 1)
    assert exc.value.code == "exhibitor_stand_invoiced"
    assert get_stand(conn, 1)["status"] == "confirmed"


def test_invoice_refuses_cancelled_customerless_and_zero_price(
    conn: sqlite3.Connection,
) -> None:
    make_show(conn)
    make_stand(conn, customer_id=0)
    make_stand(conn, stand_code="A2", price_cents=0)
    make_stand(conn, stand_code="A3")
    confirm_stand(conn, ACTOR, 1, today=BEFORE_SHOW)
    confirm_stand(conn, ACTOR, 2, today=BEFORE_SHOW)
    cancel_stand(conn, ACTOR, 3)

    with pytest.raises(StateError) as exc:
        invoice_stand(conn, ACTOR, stand_id=3, due_date="2027-06-20")
    assert exc.value.code == "exhibitor_stand_not_confirmed"
    with pytest.raises(StateError) as exc:
        invoice_stand(conn, ACTOR, stand_id=1, due_date="2027-06-20")
    assert exc.value.code == "exhibitor_stand_has_no_customer"
    with pytest.raises(StateError) as exc:
        invoice_stand(conn, ACTOR, stand_id=2, due_date="2027-06-20")
    assert exc.value.code == "no_stand_fee"
    with pytest.raises(ValidationError) as exc:
        invoice_stand(conn, ACTOR, stand_id=2, due_date="20/06/2027")
    assert exc.value.code == "invalid_date"
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
    assert get_stand(conn, 1)["invoice_id"] is None


def test_show_report_occupancy_and_revenue(conn: sqlite3.Connection) -> None:
    make_show(conn)
    make_stand(conn)  # A1 20m2 100000, confirmed and invoiced
    make_stand(conn, stand_code="A2", area_m2=10, price_cents=50000)  # confirmed
    make_stand(conn, stand_code="B1", area_m2=30, price_cents=75000, customer_id=0)  # reserved
    make_stand(conn, stand_code="B2", area_m2=40, price_cents=20000, customer_id=2)  # cancelled
    confirm_stand(conn, ACTOR, 1, today=BEFORE_SHOW)
    confirm_stand(conn, ACTOR, 2, today=BEFORE_SHOW)
    cancel_stand(conn, ACTOR, 4)
    invoice_stand(conn, ACTOR, stand_id=1, due_date="2027-06-20")

    report = show_report(conn, 1)
    show = report.pop("show")
    assert isinstance(show, dict)
    assert show["name"] == "Harbour Boat Show"
    assert report == {
        "stands": 4,
        "stands_by_status": {"reserved": 1, "confirmed": 2, "cancelled": 1},
        "occupied_stands": 3,
        "occupancy_basis_points": 7500,
        "total_area_m2": 100,
        "occupied_area_m2": 60,
        "area_occupancy_basis_points": 6000,
        "reserved_cents": 75000,
        "uninvoiced_confirmed_stands": 1,
        "uninvoiced_confirmed_cents": 50000,
        "invoiced_stands": 1,
        "invoiced_revenue_cents": 100000,
    }
    with pytest.raises(NotFoundError):
        show_report(conn, 99)


def test_boat_show_report_across_shows_and_empty(conn: sqlite3.Connection) -> None:
    assert boat_show_report(conn) == {
        "shows": 0,
        "stands": 0,
        "stands_by_status": {"reserved": 0, "confirmed": 0, "cancelled": 0},
        "occupied_stands": 0,
        "occupancy_basis_points": None,
        "total_area_m2": 0,
        "occupied_area_m2": 0,
        "area_occupancy_basis_points": None,
        "reserved_cents": 0,
        "uninvoiced_confirmed_stands": 0,
        "uninvoiced_confirmed_cents": 0,
        "invoiced_stands": 0,
        "invoiced_revenue_cents": 0,
        "by_show": [],
    }

    make_show(conn)
    make_stand(conn)  # 20m2 100000 invoiced
    make_stand(conn, stand_code="B2", area_m2=40, price_cents=20000, customer_id=2)
    confirm_stand(conn, ACTOR, 1, today=BEFORE_SHOW)
    cancel_stand(conn, ACTOR, 2)
    invoice_stand(conn, ACTOR, stand_id=1, due_date="2027-06-20")
    make_show(conn, name="Autumn Show", starts_on="2027-09-01", ends_on="2027-09-03")
    make_stand(
        conn,
        show_id=2,
        stand_code="C1",
        area_m2=10,
        price_cents=30000,
        today=date(2027, 8, 1),
    )
    confirm_stand(conn, ACTOR, 3, today=date(2027, 8, 1))
    invoice_stand(conn, ACTOR, stand_id=3, due_date="2027-09-10")

    report = boat_show_report(conn)
    by_show = report.pop("by_show")
    assert report == {
        "shows": 2,
        "stands": 3,
        "stands_by_status": {"reserved": 0, "confirmed": 2, "cancelled": 1},
        "occupied_stands": 2,
        "occupancy_basis_points": 6666,
        "total_area_m2": 70,
        "occupied_area_m2": 30,
        "area_occupancy_basis_points": 4285,
        "reserved_cents": 0,
        "uninvoiced_confirmed_stands": 0,
        "uninvoiced_confirmed_cents": 0,
        "invoiced_stands": 2,
        "invoiced_revenue_cents": 130000,
    }
    assert isinstance(by_show, list)
    assert [
        (entry["show_id"], entry["name"], entry["invoiced_revenue_cents"]) for entry in by_show
    ] == [(1, "Harbour Boat Show", 100000), (2, "Autumn Show", 30000)]
    assert by_show[1]["occupancy_basis_points"] == 10000
    assert by_show[1]["area_occupancy_basis_points"] == 10000


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_show(conn)
    make_stand(conn)
    make_stand(conn, stand_code="A2")
    confirm_stand(conn, ACTOR, 1, today=BEFORE_SHOW)
    cancel_stand(conn, ACTOR, 2)
    invoice_stand(conn, ACTOR, stand_id=1, due_date="2027-06-20")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('boat_show', 'exhibitor_stand') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "boat_show", 1, "Harbour Boat Show 2027-06-10 to 2027-06-12"),
        ("reserve", "exhibitor_stand", 1, "A1 Analytical Yachts at Harbour Boat Show"),
        ("reserve", "exhibitor_stand", 2, "A2 Analytical Yachts at Harbour Boat Show"),
        ("confirm", "exhibitor_stand", 1, ""),
        ("cancel", "exhibitor_stand", 2, ""),
        ("invoice", "exhibitor_stand", 1, "invoice 1"),
    ]
