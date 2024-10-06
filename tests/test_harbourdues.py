"""Harbour dues: rates, open/close/invoice lifecycle, accrual, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.harbourdues import (
    SCHEMA_SQL,
    charge_amount,
    charge_days,
    close_charge,
    dues_report,
    get_charge,
    get_rate,
    invoice_charge,
    list_charges,
    list_rates,
    open_charge,
    open_charges,
    rate_for_class,
    set_rate,
)
from moorwise.registry import create_customer, create_vessel, set_customer_status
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
    create_vessel(
        connection,
        ACTOR,
        customer_id=2,
        name="Compiler",
        registration="REG-2",
        length_cm=1400,
        beam_cm=450,
        draft_cm=220,
        insurance_expiry="2027-12-31",
    )
    set_rate(connection, ACTOR, vessel_class="sailing yacht", cents_per_gt_per_day=12)
    set_rate(connection, ACTOR, vessel_class="motor yacht", cents_per_gt_per_day=25)
    yield connection
    connection.close()


def make_charge(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "customer_id": 1,
        "vessel_class": "sailing yacht",
        "gross_tonnage": 40,
        "arrived_on": "2027-03-01",
    }
    kwargs.update(overrides)
    return open_charge(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_rates_create_update_and_normalise_class(conn: sqlite3.Connection) -> None:
    rate = set_rate(conn, ACTOR, vessel_class="  Commercial ", cents_per_gt_per_day=8)
    assert rate["id"] == 3
    assert rate["vessel_class"] == "commercial"
    assert rate["cents_per_gt_per_day"] == 8
    # Repricing the same class replaces the rate in place.
    updated = set_rate(conn, ACTOR, vessel_class="COMMERCIAL", cents_per_gt_per_day=9)
    assert updated["id"] == 3
    assert updated["cents_per_gt_per_day"] == 9
    assert get_rate(conn, 3)["cents_per_gt_per_day"] == 9
    assert rate_for_class(conn, " Sailing  Yacht ")["cents_per_gt_per_day"] == 12
    assert [(r["vessel_class"], r["cents_per_gt_per_day"]) for r in list_rates(conn)] == [
        ("commercial", 9),
        ("motor yacht", 25),
        ("sailing yacht", 12),
    ]

    with pytest.raises(ValidationError) as exc:
        set_rate(conn, ACTOR, vessel_class="tug", cents_per_gt_per_day=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        set_rate(conn, ACTOR, vessel_class="tug", cents_per_gt_per_day=True)
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        set_rate(conn, ACTOR, vessel_class="  ", cents_per_gt_per_day=5)
    assert exc.value.code == "blank_field"
    with pytest.raises(NotFoundError) as exc:
        rate_for_class(conn, "tug")
    assert exc.value.code == "dues_rate_not_found"
    with pytest.raises(NotFoundError) as exc:
        get_rate(conn, 99)
    assert exc.value.code == "dues_rate_not_found"


def test_open_charge_and_validation(conn: sqlite3.Connection) -> None:
    charge = make_charge(conn, vessel_class=" Sailing  Yacht ")
    assert charge["id"] == 1
    assert charge["status"] == "open"
    assert charge["vessel_class"] == "sailing yacht"
    assert charge["gross_tonnage"] == 40
    assert charge["arrived_on"] == "2027-03-01"
    assert charge["departed_on"] is None
    assert charge["amount_cents"] is None
    assert charge["invoice_id"] is None
    assert charge["days_charged"] is None
    assert charge["vessel_name"] == "Analytical"
    assert charge["customer_name"] == "Ada Lovelace"
    assert [c["id"] for c in list_charges(conn, status="open")] == [1]
    assert list_charges(conn, status="closed") == []
    assert [c["id"] for c in list_charges(conn, vessel_class="SAILING YACHT")] == [1]
    assert list_charges(conn, customer_id=2) == []

    with pytest.raises(ConflictError) as exc:
        make_charge(conn, arrived_on="2027-03-02")
    assert exc.value.code == "duplicate_open_dues_charge"
    with pytest.raises(ValidationError) as exc:
        list_charges(conn, status="pending")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(NotFoundError) as exc:
        get_charge(conn, 99)
    assert exc.value.code == "dues_charge_not_found"
    # None of the refused openings wrote anything.
    assert [c["id"] for c in list_charges(conn)] == [1]


def test_open_charge_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(NotFoundError) as exc:
        make_charge(conn, vessel_class="tug")
    assert exc.value.code == "dues_rate_not_found"
    with pytest.raises(ConflictError) as exc:
        make_charge(conn, customer_id=2)
    assert exc.value.code == "vessel_customer_mismatch"
    with pytest.raises(ValidationError) as exc:
        make_charge(conn, gross_tonnage=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        make_charge(conn, gross_tonnage=True)
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        make_charge(conn, arrived_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    with pytest.raises(NotFoundError):
        make_charge(conn, vessel_id=99)
    with pytest.raises(NotFoundError):
        make_charge(conn, customer_id=99)

    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_charge(conn)
    assert exc.value.code == "customer_not_active"
    set_customer_status(conn, ACTOR, 1, "active")

    conn.execute("UPDATE vessels SET status = 'removed' WHERE id = 1")
    with pytest.raises(StateError) as exc:
        make_charge(conn)
    assert exc.value.code == "vessel_not_active"
    assert list_charges(conn) == []


def test_close_computes_days_tonnage_rate(conn: sqlite3.Connection) -> None:
    assert charge_days(date(2027, 3, 1), date(2027, 3, 4)) == 3
    assert charge_days(date(2027, 3, 1), date(2027, 3, 1)) == 1
    assert charge_amount(3, 40, 12) == 1440

    make_charge(conn)
    closed = close_charge(conn, ACTOR, 1, departed_on="2027-03-04")
    assert closed["status"] == "closed"
    assert closed["departed_on"] == "2027-03-04"
    assert closed["days_charged"] == 3
    # 3 days * 40 GT * 12 cents = 1440.
    assert closed["amount_cents"] == 1440

    # Closing frees the vessel for a new stay; same-day departure
    # still pays the one-day minimum: 1 * 40 * 12 = 480.
    make_charge(conn, arrived_on="2027-03-10")
    same_day = close_charge(conn, ACTOR, 2, departed_on="2027-03-10")
    assert same_day["days_charged"] == 1
    assert same_day["amount_cents"] == 480

    with pytest.raises(StateError) as exc:
        close_charge(conn, ACTOR, 1, departed_on="2027-03-05")
    assert exc.value.code == "invalid_dues_charge_transition"
    with pytest.raises(NotFoundError):
        close_charge(conn, ACTOR, 99, departed_on="2027-03-05")


def test_close_refuses_departure_before_arrival(conn: sqlite3.Connection) -> None:
    make_charge(conn)
    with pytest.raises(ValidationError) as exc:
        close_charge(conn, ACTOR, 1, departed_on="2027-02-28")
    assert exc.value.code == "departed_before_arrived"
    with pytest.raises(ValidationError) as exc:
        close_charge(conn, ACTOR, 1, departed_on="04/03/2027")
    assert exc.value.code == "invalid_date"
    charge = get_charge(conn, 1)
    assert charge["status"] == "open"
    assert charge["amount_cents"] is None


def test_repricing_applies_at_close_but_never_rewrites_closed(
    conn: sqlite3.Connection,
) -> None:
    make_charge(conn)
    set_rate(conn, ACTOR, vessel_class="sailing yacht", cents_per_gt_per_day=15)
    closed = close_charge(conn, ACTOR, 1, departed_on="2027-03-03")
    # The rate in force at closing applies: 2 * 40 * 15 = 1200.
    assert closed["amount_cents"] == 1200
    set_rate(conn, ACTOR, vessel_class="sailing yacht", cents_per_gt_per_day=99)
    assert get_charge(conn, 1)["amount_cents"] == 1200


def test_invoice_closed_charge_once_as_draft(conn: sqlite3.Connection) -> None:
    make_charge(conn)
    with pytest.raises(StateError) as exc:
        invoice_charge(conn, ACTOR, charge_id=1, due_date="2027-03-15")
    assert exc.value.code == "dues_charge_not_closed"

    close_charge(conn, ACTOR, 1, departed_on="2027-03-04")
    invoiced = invoice_charge(conn, ACTOR, charge_id=1, due_date="2027-03-15")
    assert invoiced["status"] == "invoiced"
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 1440
    assert invoice["balance_cents"] == 1440
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Harbour dues Analytical 2027-03-01 to 2027-03-04 (3 days, 40 GT, sailing yacht)", 1, 1440)
    ]

    with pytest.raises(StateError) as exc:
        invoice_charge(conn, ACTOR, charge_id=1, due_date="2027-03-16")
    assert exc.value.code == "dues_charge_already_invoiced"
    # The refused second invoicing raised no second invoice.
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1
    with pytest.raises(StateError) as exc:
        close_charge(conn, ACTOR, 1, departed_on="2027-03-05")
    assert exc.value.code == "invalid_dues_charge_transition"


def test_invoice_refuses_zero_amount(conn: sqlite3.Connection) -> None:
    set_rate(conn, ACTOR, vessel_class="tender", cents_per_gt_per_day=0)
    make_charge(conn, vessel_class="tender", gross_tonnage=5)
    closed = close_charge(conn, ACTOR, 1, departed_on="2027-03-03")
    assert closed["amount_cents"] == 0
    with pytest.raises(StateError) as exc:
        invoice_charge(conn, ACTOR, charge_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_harbour_dues"
    assert get_charge(conn, 1)["status"] == "closed"
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
    with pytest.raises(ValidationError) as exc:
        invoice_charge(conn, ACTOR, charge_id=1, due_date="15/03/2027")
    assert exc.value.code == "invalid_date"


def test_open_charges_accrual(conn: sqlite3.Connection) -> None:
    make_charge(conn)  # sailing, 40 GT at 12, arrived 2027-03-01
    make_charge(
        conn,
        vessel_id=2,
        customer_id=2,
        vessel_class="motor yacht",
        gross_tonnage=120,
        arrived_on="2027-03-05",
    )
    rows = open_charges(conn, date(2027, 3, 3))
    # Charge 1: 2 days so far, 2 * 40 * 12 = 960 accrued, which is
    # exactly what closing today would freeze. Charge 2 has not
    # arrived yet, so it has accrued nothing.
    assert [(r["id"], r["days_so_far"], r["accrued_cents"]) for r in rows] == [
        (1, 2, 960),
        (2, 0, 0),
    ]
    assert rows[0]["cents_per_gt_per_day"] == 12
    # On the arrival day itself the one-day minimum already accrues.
    rows = open_charges(conn, date(2027, 3, 1))
    assert [(r["id"], r["days_so_far"], r["accrued_cents"]) for r in rows] == [
        (1, 1, 480),
        (2, 0, 0),
    ]
    close_charge(conn, ACTOR, 1, departed_on="2027-03-03")
    assert [r["id"] for r in open_charges(conn, date(2027, 3, 3))] == [2]
    with pytest.raises(ValidationError) as exc:
        open_charges(conn, datetime(2027, 3, 3, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_dues_report(conn: sqlite3.Connection) -> None:
    make_charge(conn)  # sailing 1440, invoiced below
    close_charge(conn, ACTOR, 1, departed_on="2027-03-04")
    invoice_charge(conn, ACTOR, charge_id=1, due_date="2027-03-15")
    make_charge(conn, arrived_on="2027-03-10")  # sailing, closed uninvoiced
    close_charge(conn, ACTOR, 2, departed_on="2027-03-10")  # 1 * 40 * 12 = 480
    make_charge(
        conn,
        vessel_id=2,
        customer_id=2,
        vessel_class="motor yacht",
        gross_tonnage=120,
        arrived_on="2027-03-02",
    )  # open; at 2027-03-04, 2 days accrued: 2 * 120 * 25 = 6000

    assert dues_report(conn, date(2027, 3, 4)) == {
        "charges_by_status": {"open": 1, "closed": 1, "invoiced": 1},
        "open_charges": 1,
        "open_accrued_cents": 6000,
        "uninvoiced_closed_charges": 1,
        "uninvoiced_closed_cents": 480,
        "invoiced_charges": 1,
        "invoiced_revenue_cents": 1440,
        "by_class": {
            "sailing yacht": {
                "charges": 2,
                "open_charges": 0,
                "closed_charges": 1,
                "invoiced_charges": 1,
                "uninvoiced_cents": 480,
                "invoiced_revenue_cents": 1440,
                "open_accrued_cents": 0,
            },
            "motor yacht": {
                "charges": 1,
                "open_charges": 1,
                "closed_charges": 0,
                "invoiced_charges": 0,
                "uninvoiced_cents": 0,
                "invoiced_revenue_cents": 0,
                "open_accrued_cents": 6000,
            },
        },
    }


def test_dues_report_empty(conn: sqlite3.Connection) -> None:
    empty_class = {
        "charges": 0,
        "open_charges": 0,
        "closed_charges": 0,
        "invoiced_charges": 0,
        "uninvoiced_cents": 0,
        "invoiced_revenue_cents": 0,
        "open_accrued_cents": 0,
    }
    assert dues_report(conn, date(2027, 3, 4)) == {
        "charges_by_status": {"open": 0, "closed": 0, "invoiced": 0},
        "open_charges": 0,
        "open_accrued_cents": 0,
        "uninvoiced_closed_charges": 0,
        "uninvoiced_closed_cents": 0,
        "invoiced_charges": 0,
        "invoiced_revenue_cents": 0,
        "by_class": {
            "sailing yacht": empty_class,
            "motor yacht": empty_class,
        },
    }


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    set_rate(conn, ACTOR, vessel_class="sailing yacht", cents_per_gt_per_day=13)
    make_charge(conn)
    close_charge(conn, ACTOR, 1, departed_on="2027-03-04")
    invoice_charge(conn, ACTOR, charge_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('dues_rate', 'dues_charge') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "dues_rate", 1, "sailing yacht 12 cents/gt/day"),
        ("create", "dues_rate", 2, "motor yacht 25 cents/gt/day"),
        ("update", "dues_rate", 1, "sailing yacht 13 cents/gt/day"),
        ("open", "dues_charge", 1, "Analytical sailing yacht 40gt 2027-03-01"),
        # 3 days * 40 GT * 13 cents = 1560.
        ("close", "dues_charge", 1, "2027-03-04 3 days 1560 cents"),
        ("invoice", "dues_charge", 1, "invoice 1"),
    ]
