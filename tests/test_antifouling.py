"""Antifouling: scheduling guards, completion, invoicing, paint usage."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.antifouling import (
    SCHEMA_SQL,
    antifouling_report,
    cancel_job,
    complete_job,
    get_job,
    invoice_job,
    list_jobs,
    overdue_jobs,
    schedule_job,
)
from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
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
    yield connection
    connection.close()


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "customer_id": 1,
        "scheduled_on": "2027-03-01",
        "coats": 2,
        "paint_litres_x10": 75,
        "price_cents": 45000,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_schedule_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn)
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["coats"] == 2
    assert job["paint_litres_x10"] == 75
    assert job["price_cents"] == 45000
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    assert [j["id"] for j in list_jobs(conn, status="scheduled")] == [1]
    assert list_jobs(conn, status="done") == []
    assert [j["id"] for j in list_jobs(conn, vessel_id=1)] == [1]
    assert list_jobs(conn, customer_id=2) == []

    with pytest.raises(ValidationError) as exc:
        make_job(conn, coats=0, scheduled_on="2027-03-02")
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, paint_litres_x10=0, scheduled_on="2027-03-02")
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError):
        make_job(conn, coats=True, scheduled_on="2027-03-02")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, price_cents=-1, scheduled_on="2027-03-02")
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="running")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "antifouling_job_not_found"
    with pytest.raises(NotFoundError):
        make_job(conn, vessel_id=99, scheduled_on="2027-03-02")
    with pytest.raises(NotFoundError):
        make_job(conn, customer_id=99, scheduled_on="2027-03-02")
    # None of the refused bookings wrote anything.
    assert [j["id"] for j in list_jobs(conn)] == [1]


def test_schedule_requires_owner_and_active_parties(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        make_job(conn, customer_id=2)
    assert exc.value.code == "vessel_customer_mismatch"

    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_job(conn)
    assert exc.value.code == "customer_not_active"
    set_customer_status(conn, ACTOR, 1, "active")

    conn.execute("UPDATE vessels SET status = 'removed' WHERE id = 1")
    with pytest.raises(StateError) as exc:
        make_job(conn)
    assert exc.value.code == "vessel_not_active"
    assert list_jobs(conn) == []


def test_duplicate_scheduled_job_refused_but_slot_frees(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(ConflictError) as exc:
        make_job(conn, coats=3, price_cents=60000)
    assert exc.value.code == "duplicate_antifouling_job"
    # A different day is a different booking.
    make_job(conn, scheduled_on="2027-03-02")
    # Cancelling frees the original slot for a replacement.
    cancel_job(conn, ACTOR, 1)
    replacement = make_job(conn, price_cents=47000)
    assert replacement["id"] == 3
    assert replacement["price_cents"] == 47000
    # Completing also frees it: a touch-up later the same day is a new
    # booking once the first job is done, not a double booking.
    complete_job(conn, ACTOR, 3)
    again = make_job(conn, coats=1, paint_litres_x10=30, price_cents=20000)
    assert again["id"] == 4


def test_complete_and_cancel_transitions(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, scheduled_on="2027-03-03", price_cents=50000)
    done = complete_job(conn, ACTOR, 1)
    assert done["status"] == "done"
    cancelled = cancel_job(conn, ACTOR, 2)
    assert cancelled["status"] == "cancelled"

    for action in (complete_job, cancel_job):
        for job_id in (1, 2):
            with pytest.raises(StateError) as exc:
                action(conn, ACTOR, job_id)
            assert exc.value.code == "invalid_antifouling_job_transition"
    with pytest.raises(NotFoundError):
        complete_job(conn, ACTOR, 99)


def test_invoice_done_job_once_as_draft(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "antifouling_job_not_done"

    complete_job(conn, ACTOR, 1)
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 45000
    assert invoice["balance_cents"] == 45000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Antifouling 2 coats Analytical 2027-03-01", 1, 45000)
    ]

    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "antifouling_job_already_invoiced"
    # The refused second invoicing raised no second invoice.
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_refuses_cancelled_and_zero_price(conn: sqlite3.Connection) -> None:
    make_job(conn, price_cents=0)
    make_job(conn, scheduled_on="2027-03-02", price_cents=30000)
    cancel_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "antifouling_job_not_done"

    complete_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_antifouling_fee"
    assert get_job(conn, 1)["invoice_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
    with pytest.raises(ValidationError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="15/03/2027")
    assert exc.value.code == "invalid_date"


def test_overdue_jobs_strictly_before_today(conn: sqlite3.Connection) -> None:
    make_job(conn, scheduled_on="2027-02-25")
    make_job(conn, scheduled_on="2027-03-01", price_cents=30000)
    make_job(conn, scheduled_on="2027-02-20", price_cents=50000)
    complete_job(conn, ACTOR, 3)
    overdue = overdue_jobs(conn, date(2027, 3, 1))
    # Due today is not overdue; the completed job never appears.
    assert [(j["id"], j["days_overdue"]) for j in overdue] == [(1, 4)]
    assert overdue_jobs(conn, date(2027, 2, 25)) == []
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_antifouling_report_paint_usage(conn: sqlite3.Connection) -> None:
    make_job(conn)  # 2 coats, 7.5 litres, 45000, invoiced below
    # 1 coat, 3.1 litres, done uninvoiced: 10.6 litres over 3 coats.
    make_job(conn, scheduled_on="2027-03-05", coats=1, paint_litres_x10=31, price_cents=20000)
    # Scheduled and overdue: its 5.0 litres are committed, not used.
    make_job(conn, scheduled_on="2027-02-20", coats=2, paint_litres_x10=50, price_cents=40000)
    # Cancelled: counts towards neither used nor scheduled paint.
    make_job(conn, scheduled_on="2027-03-02", coats=3, paint_litres_x10=90, price_cents=0)
    complete_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 2)
    cancel_job(conn, ACTOR, 4)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")

    assert antifouling_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 1, "done": 2, "cancelled": 1},
        "overdue_jobs": 1,
        "done_coats": 3,
        "paint_used_litres_x10": 106,
        "paint_scheduled_litres_x10": 50,
        # 10.6 litres / 3 coats = 3.53 litres per coat, floored.
        "paint_per_coat_litres_x100": 353,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 45000,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_done_cents": 20000,
    }


def test_antifouling_report_empty(conn: sqlite3.Connection) -> None:
    assert antifouling_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "overdue_jobs": 0,
        "done_coats": 0,
        "paint_used_litres_x10": 0,
        "paint_scheduled_litres_x10": 0,
        "paint_per_coat_litres_x100": None,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, scheduled_on="2027-03-02", coats=1, paint_litres_x10=40, price_cents=25000)
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'antifouling_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("schedule", "antifouling_job", 1, "Analytical 2027-03-01 2 coats 75 paint_litres_x10"),
        ("schedule", "antifouling_job", 2, "Analytical 2027-03-02 1 coats 40 paint_litres_x10"),
        ("complete", "antifouling_job", 1, ""),
        ("cancel", "antifouling_job", 2, ""),
        ("invoice", "antifouling_job", 1, "invoice 1"),
    ]
