"""Boat valeting: packages, price snapshots, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.store import connect
from moorwise.valeting import (
    SCHEMA_SQL,
    book_job,
    cancel_job,
    complete_job,
    create_package,
    get_job,
    get_package,
    invoice_job,
    list_jobs,
    list_packages,
    overdue_jobs,
    set_package_price,
    valeting_report,
)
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


def make_package(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "WASH",
        "name": "Basic wash",
        "price_cents": 12000,
        "hours_x10": 15,
    }
    kwargs.update(overrides)
    return create_package(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "package_id": 1,
        "vessel_id": 1,
        "customer_id": 1,
        "scheduled_on": "2027-03-01",
    }
    kwargs.update(overrides)
    return book_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_package_creation_and_validation(conn: sqlite3.Connection) -> None:
    package = make_package(conn)
    assert package["id"] == 1
    assert package["code"] == "WASH"
    assert package["name"] == "Basic wash"
    assert package["price_cents"] == 12000
    assert package["hours_x10"] == 15
    make_package(conn, code="DETAIL", name="Full detail", price_cents=45000, hours_x10=60)
    assert [p["code"] for p in list_packages(conn)] == ["DETAIL", "WASH"]
    assert get_package(conn, 2)["price_cents"] == 45000

    with pytest.raises(ConflictError) as exc:
        make_package(conn)
    assert exc.value.code == "duplicate_valeting_package_code"
    with pytest.raises(ValidationError) as exc:
        make_package(conn, code="bad code!")
    assert exc.value.code == "invalid_code"
    with pytest.raises(ValidationError) as exc:
        make_package(conn, code="X1", name="  ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        make_package(conn, code="X1", price_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError):
        make_package(conn, code="X1", price_cents=True)
    with pytest.raises(ValidationError) as exc:
        make_package(conn, code="X1", hours_x10=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(NotFoundError) as exc:
        get_package(conn, 99)
    assert exc.value.code == "valeting_package_not_found"
    assert [p["code"] for p in list_packages(conn)] == ["DETAIL", "WASH"]


def test_booking_snapshots_package_price(conn: sqlite3.Connection) -> None:
    make_package(conn)
    job = make_job(conn)
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["price_cents"] == 12000
    assert job["invoice_id"] is None
    assert job["package_code"] == "WASH"
    assert job["package_name"] == "Basic wash"
    assert job["package_hours_x10"] == 15
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"

    repriced = set_package_price(conn, ACTOR, 1, 15000)
    assert repriced["price_cents"] == 15000
    assert get_job(conn, 1)["price_cents"] == 12000
    later = make_job(conn, scheduled_on="2027-03-02")
    assert later["price_cents"] == 15000

    with pytest.raises(ValidationError) as exc:
        set_package_price(conn, ACTOR, 1, -5)
    assert exc.value.code == "negative_value"
    assert get_package(conn, 1)["price_cents"] == 15000


def test_booking_guards_and_double_booking(conn: sqlite3.Connection) -> None:
    make_package(conn)
    make_package(conn, code="POLISH", name="Polish", price_cents=20000, hours_x10=30)
    make_job(conn)

    with pytest.raises(ConflictError) as exc:
        make_job(conn)
    assert exc.value.code == "duplicate_valeting_job"
    # A different package for the same vessel that day is fine.
    polish = make_job(conn, package_id=2)
    assert polish["price_cents"] == 20000
    # Cancelling frees the slot for a replacement booking.
    cancel_job(conn, ACTOR, 1)
    replacement = make_job(conn)
    assert replacement["id"] == 3
    assert replacement["status"] == "scheduled"

    with pytest.raises(ConflictError) as exc:
        make_job(conn, customer_id=2, scheduled_on="2027-03-05")
    assert exc.value.code == "vessel_customer_mismatch"
    with pytest.raises(NotFoundError) as exc:
        make_job(conn, package_id=99, scheduled_on="2027-03-05")
    assert exc.value.code == "valeting_package_not_found"
    with pytest.raises(NotFoundError):
        make_job(conn, vessel_id=99, scheduled_on="2027-03-05")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_on="01/03/2027")
    assert exc.value.code == "invalid_date"

    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_job(conn, scheduled_on="2027-03-06")
    assert exc.value.code == "customer_not_active"
    set_customer_status(conn, ACTOR, 1, "active")

    assert [j["id"] for j in list_jobs(conn, status="scheduled")] == [2, 3]
    assert [j["id"] for j in list_jobs(conn, package_id=1)] == [1, 3]
    assert list_jobs(conn, customer_id=2) == []
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="polishing")
    assert exc.value.code == "invalid_choice"


def test_complete_cancel_and_invoice_once(conn: sqlite3.Connection) -> None:
    make_package(conn)
    make_job(conn)

    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "valeting_job_not_done"

    done = complete_job(conn, ACTOR, 1)
    assert done["status"] == "done"
    with pytest.raises(StateError) as exc:
        complete_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_valeting_job_transition"
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_valeting_job_transition"

    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 12000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Valeting Basic wash Analytical 2027-03-01", 1, 12000)
    ]

    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "valeting_job_already_invoiced"
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_zero_price_job_completes_but_cannot_invoice(conn: sqlite3.Connection) -> None:
    make_package(conn, code="FREE", name="Courtesy wash", price_cents=0, hours_x10=10)
    job = make_job(conn)
    assert job["price_cents"] == 0
    complete_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_valeting_fee"
    assert get_job(conn, 1)["invoice_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0


def test_overdue_jobs(conn: sqlite3.Connection) -> None:
    make_package(conn)
    make_job(conn, scheduled_on="2027-02-25")
    make_job(conn, scheduled_on="2027-03-01")
    make_job(conn, scheduled_on="2027-02-20")
    complete_job(conn, ACTOR, 3)

    overdue = overdue_jobs(conn, date(2027, 3, 1))
    assert [(j["id"], j["days_overdue"]) for j in overdue] == [(1, 4)]
    assert overdue[0]["package_code"] == "WASH"
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_report_by_package(conn: sqlite3.Connection) -> None:
    assert valeting_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "by_package": [],
        "overdue_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }

    make_package(conn)
    make_package(conn, code="DETAIL", name="Full detail", price_cents=45000, hours_x10=60)
    make_package(conn, code="POLISH", name="Polish", price_cents=20000, hours_x10=30)
    make_job(conn, scheduled_on="2027-02-25")
    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    make_job(conn, scheduled_on="2027-02-26")
    complete_job(conn, ACTOR, 2)
    make_job(conn, package_id=2, scheduled_on="2027-02-24")
    make_job(conn, package_id=2, scheduled_on="2027-03-10")
    cancel_job(conn, ACTOR, 4)

    assert valeting_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 1, "done": 2, "cancelled": 1},
        "by_package": [
            {
                "package_id": 2,
                "code": "DETAIL",
                "name": "Full detail",
                "jobs": 2,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            {
                "package_id": 3,
                "code": "POLISH",
                "name": "Polish",
                "jobs": 0,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            {
                "package_id": 1,
                "code": "WASH",
                "name": "Basic wash",
                "jobs": 2,
                "done_jobs": 2,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 12000,
                "uninvoiced_done_jobs": 1,
                "uninvoiced_done_cents": 12000,
            },
        ],
        "overdue_jobs": 1,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 12000,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_done_cents": 12000,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    make_package(conn)
    set_package_price(conn, ACTOR, 1, 15000)
    make_job(conn)
    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    make_job(conn, scheduled_on="2027-03-02")
    cancel_job(conn, ACTOR, 2)

    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity LIKE 'valeting%' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "valeting_package", 1, "WASH Basic wash 12000 cents"),
        ("price", "valeting_package", 1, "WASH 12000 -> 15000 cents"),
        ("book", "valeting_job", 1, "WASH Analytical 2027-03-01"),
        ("complete", "valeting_job", 1, ""),
        ("invoice", "valeting_job", 1, "invoice 1"),
        ("book", "valeting_job", 2, "WASH Analytical 2027-03-02"),
        ("cancel", "valeting_job", 2, ""),
    ]
