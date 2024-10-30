"""Marine plumbing: scheduling guards, urgent surcharge, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.plumbing import (
    SCHEMA_SQL,
    cancel_job,
    complete_job,
    get_job,
    invoice_job,
    job_total_cents,
    list_jobs,
    overdue_jobs,
    plumbing_report,
    schedule_job,
    urgent_surcharge_cents,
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
    yield connection
    connection.close()


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "customer_id": 1,
        "kind": "freshwater",
        "scheduled_on": "2027-03-01",
        "price_cents": 10001,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_urgent_surcharge_floored() -> None:
    # 25% of 10001 is 2500.25, floored to 2500; never rounded up.
    assert urgent_surcharge_cents(10001, True) == 2500
    assert job_total_cents(10001, True) == 12501
    assert urgent_surcharge_cents(10000, True) == 2500
    assert job_total_cents(10000, True) == 12500
    # A price under four cents floors the surcharge to zero.
    assert urgent_surcharge_cents(3, True) == 0
    assert job_total_cents(3, True) == 3
    assert urgent_surcharge_cents(10001, False) == 0
    assert job_total_cents(10001, False) == 10001
    with pytest.raises(ValidationError) as exc:
        urgent_surcharge_cents(-1, True)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        job_total_cents(10001, 1)  # type: ignore[arg-type]
    assert exc.value.code == "invalid_boolean"


def test_schedule_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn, urgent=True)
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["kind"] == "freshwater"
    assert job["urgent"] == 1
    assert job["price_cents"] == 10001
    assert job["urgent_surcharge_cents"] == 2500
    assert job["total_cents"] == 12501
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    plain = make_job(conn, kind="bilge", scheduled_on="2027-03-02", price_cents=8000)
    assert plain["urgent"] == 0
    assert plain["urgent_surcharge_cents"] == 0
    assert plain["total_cents"] == 8000
    assert [j["id"] for j in list_jobs(conn, status="scheduled")] == [1, 2]
    assert [j["id"] for j in list_jobs(conn, urgent_only=True)] == [1]
    assert [j["id"] for j in list_jobs(conn, kind="bilge", vessel_id=1)] == [2]
    assert list_jobs(conn, kind="seacock") == []
    assert list_jobs(conn, customer_id=2) == []
    assert list_jobs(conn, status="done") == []

    with pytest.raises(ValidationError) as exc:
        make_job(conn, kind="engine", scheduled_on="2027-03-03")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, price_cents=-1, scheduled_on="2027-03-03")
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError):
        make_job(conn, price_cents=True, scheduled_on="2027-03-03")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, urgent=1, scheduled_on="2027-03-03")
    assert exc.value.code == "invalid_boolean"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="running")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "plumbing_job_not_found"
    with pytest.raises(NotFoundError):
        make_job(conn, vessel_id=99, scheduled_on="2027-03-03")
    with pytest.raises(NotFoundError):
        make_job(conn, customer_id=99, scheduled_on="2027-03-03")
    # None of the refused bookings wrote anything.
    assert [j["id"] for j in list_jobs(conn)] == [1, 2]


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
        make_job(conn, price_cents=11000, urgent=True)
    assert exc.value.code == "duplicate_plumbing_job"
    # A different kind or a different day is a different booking.
    make_job(conn, kind="seacock", price_cents=20000)
    make_job(conn, scheduled_on="2027-03-02")
    # Cancelling frees the original slot for a replacement.
    cancel_job(conn, ACTOR, 1)
    replacement = make_job(conn, price_cents=12000)
    assert replacement["id"] == 4
    assert replacement["price_cents"] == 12000
    # Completing also frees it: a second freshwater job later the
    # same day is a new booking once the first is done.
    complete_job(conn, ACTOR, 4)
    again = make_job(conn, price_cents=13000)
    assert again["id"] == 5


def test_complete_and_cancel_transitions(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, kind="wastewater", scheduled_on="2027-03-03", price_cents=9000)
    done = complete_job(conn, ACTOR, 1)
    assert done["status"] == "done"
    cancelled = cancel_job(conn, ACTOR, 2)
    assert cancelled["status"] == "cancelled"

    for action in (complete_job, cancel_job):
        for job_id in (1, 2):
            with pytest.raises(StateError) as exc:
                action(conn, ACTOR, job_id)
            assert exc.value.code == "invalid_plumbing_job_transition"
    with pytest.raises(NotFoundError):
        complete_job(conn, ACTOR, 99)


def test_invoice_urgent_job_once_with_surcharge_line(conn: sqlite3.Connection) -> None:
    make_job(conn, urgent=True)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "plumbing_job_not_done"

    complete_job(conn, ACTOR, 1)
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 12501
    assert invoice["balance_cents"] == 12501
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Plumbing freshwater system Analytical 2027-03-01", 1, 10001),
        ("Plumbing freshwater system Analytical 2027-03-01 urgent surcharge 25%", 1, 2500),
    ]

    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "plumbing_job_already_invoiced"
    # The refused second invoicing raised no second invoice.
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_plain_and_tiny_urgent_jobs_single_line(conn: sqlite3.Connection) -> None:
    make_job(conn, kind="bilge", price_cents=8000)
    # Urgent, but the surcharge floors to zero: no zero line is raised.
    make_job(conn, kind="seacock", scheduled_on="2027-03-02", price_cents=3, urgent=True)
    complete_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert get_invoice(conn, 1)["total_cents"] == 8000
    tiny = get_invoice(conn, 2)
    assert tiny["total_cents"] == 3
    lines = tiny["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["unit_cents"]) for line in lines] == [
        ("Plumbing seacock Analytical 2027-03-02", 3)
    ]


def test_invoice_refuses_cancelled_and_zero_price(conn: sqlite3.Connection) -> None:
    make_job(conn, kind="wastewater", price_cents=0, urgent=True)
    make_job(conn, kind="bilge", scheduled_on="2027-03-02", price_cents=8000)
    cancel_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "plumbing_job_not_done"

    complete_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_plumbing_fee"
    assert get_job(conn, 1)["invoice_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
    with pytest.raises(ValidationError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="15/03/2027")
    assert exc.value.code == "invalid_date"


def test_overdue_jobs_urgent_first_strictly_before_today(conn: sqlite3.Connection) -> None:
    make_job(conn, scheduled_on="2027-02-25")
    make_job(conn, kind="bilge", scheduled_on="2027-03-01", price_cents=8000)
    make_job(conn, kind="seacock", scheduled_on="2027-02-27", price_cents=20000, urgent=True)
    make_job(conn, kind="wastewater", scheduled_on="2027-02-20", price_cents=9000)
    complete_job(conn, ACTOR, 4)
    overdue = overdue_jobs(conn, date(2027, 3, 1))
    # Due today is not overdue and the completed job never appears;
    # the urgent job leads even though it is the more recent of the two.
    assert [(j["id"], j["days_overdue"], j["total_cents"]) for j in overdue] == [
        (3, 2, 25000),
        (1, 4, 10001),
    ]
    assert overdue_jobs(conn, date(2027, 2, 25)) == []
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_plumbing_report_by_kind_and_urgency(conn: sqlite3.Connection) -> None:
    make_job(conn, urgent=True)  # freshwater 10001 urgent, invoiced below at 12501
    make_job(conn, kind="bilge", scheduled_on="2027-03-05", price_cents=8000)  # done uninvoiced
    make_job(conn, kind="seacock", scheduled_on="2027-02-20", price_cents=20000, urgent=True)
    make_job(conn, kind="wastewater", scheduled_on="2027-03-02", price_cents=0)  # cancelled
    make_job(conn, scheduled_on="2027-03-03", price_cents=12000, urgent=True)  # still scheduled
    complete_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 2)
    cancel_job(conn, ACTOR, 4)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")

    report = plumbing_report(conn, date(2027, 3, 1))
    assert report == {
        "jobs_by_status": {"scheduled": 2, "done": 2, "cancelled": 1},
        "jobs_by_kind": {
            "freshwater": 2,
            "wastewater": 1,
            "bilge": 1,
            "seacock": 1,
        },
        "by_kind": {
            "freshwater": {
                "jobs": 2,
                "urgent_jobs": 2,
                "done_jobs": 1,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 12501,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            "wastewater": {
                "jobs": 1,
                "urgent_jobs": 0,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            "bilge": {
                "jobs": 1,
                "urgent_jobs": 0,
                "done_jobs": 1,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 1,
                "uninvoiced_done_cents": 8000,
            },
            "seacock": {
                "jobs": 1,
                "urgent_jobs": 1,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
        },
        "urgent_jobs": 3,
        "urgent_scheduled_jobs": 2,
        "overdue_jobs": 1,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 12501,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_done_cents": 8000,
    }


def test_plumbing_report_empty(conn: sqlite3.Connection) -> None:
    empty_kind = {
        "jobs": 0,
        "urgent_jobs": 0,
        "done_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }
    assert plumbing_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "jobs_by_kind": {"freshwater": 0, "wastewater": 0, "bilge": 0, "seacock": 0},
        "by_kind": {
            "freshwater": empty_kind,
            "wastewater": empty_kind,
            "bilge": empty_kind,
            "seacock": empty_kind,
        },
        "urgent_jobs": 0,
        "urgent_scheduled_jobs": 0,
        "overdue_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn, urgent=True)
    make_job(conn, kind="bilge", scheduled_on="2027-03-02", price_cents=8000)
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'plumbing_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("schedule", "plumbing_job", 1, "freshwater Analytical 2027-03-01 urgent"),
        ("schedule", "plumbing_job", 2, "bilge Analytical 2027-03-02"),
        ("complete", "plumbing_job", 1, ""),
        ("cancel", "plumbing_job", 2, ""),
        ("invoice", "plumbing_job", 1, "invoice 1"),
    ]
