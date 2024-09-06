"""Marine electronics: scheduling guards, warranty windows, invoicing."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.electronics import (
    SCHEMA_SQL,
    cancel_job,
    complete_job,
    electronics_report,
    get_job,
    invoice_job,
    list_jobs,
    overdue_jobs,
    schedule_job,
    warranty_check,
)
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
        "device": "chartplotter",
        "kind": "install",
        "scheduled_on": "2027-03-01",
        "price_cents": 45000,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_schedule_defaults_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn)
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["warranty_months"] == 12
    assert job["completed_on"] is None
    assert job["warranty_until"] is None
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"

    with pytest.raises(ValidationError) as exc:
        make_job(conn, kind="rewire")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, device="  ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, price_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, price_cents=True)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, warranty_months=-3)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    assert len(list_jobs(conn)) == 1


def test_schedule_cross_entity_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        make_job(conn, customer_id=2)
    assert exc.value.code == "vessel_customer_mismatch"
    with pytest.raises(NotFoundError):
        make_job(conn, vessel_id=99)
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_job(conn)
    assert exc.value.code == "customer_not_active"
    assert list_jobs(conn) == []


def test_duplicate_scheduled_job_refused_until_freed(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(ConflictError) as exc:
        make_job(conn, price_cents=46000)
    assert exc.value.code == "duplicate_electronics_job"
    # A different kind for the same device that day is separate work.
    make_job(conn, kind="calibrate", price_cents=9000)
    cancel_job(conn, ACTOR, 1)
    replacement = make_job(conn, price_cents=46000)
    assert replacement["id"] == 3
    complete_job(conn, ACTOR, 3, completed_on="2027-03-01")
    assert make_job(conn)["id"] == 4


def test_complete_stamps_date_and_warranty_window(conn: sqlite3.Connection) -> None:
    make_job(conn, scheduled_on="2027-01-15")
    done = complete_job(conn, ACTOR, 1, completed_on="2027-01-31")
    assert done["status"] == "done"
    assert done["completed_on"] == "2027-01-31"
    # Twelve calendar months from 31 January, clamped to month end.
    assert done["warranty_until"] == "2028-01-31"

    before = warranty_check(conn, 1, date(2027, 1, 30))
    assert before["in_warranty"] is False
    assert before["reason"] == "not_yet_started"
    first = warranty_check(conn, 1, date(2027, 1, 31))
    assert first["in_warranty"] is True
    assert first["reason"] == "in_warranty"
    assert first["warranty_until"] == "2028-01-31"
    last = warranty_check(conn, 1, date(2028, 1, 30))
    assert last["in_warranty"] is True
    lapsed = warranty_check(conn, 1, date(2028, 1, 31))
    assert lapsed["in_warranty"] is False
    assert lapsed["reason"] == "expired"

    with pytest.raises(StateError) as exc:
        complete_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_electronics_job_transition"
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_electronics_job_transition"
    with pytest.raises(ValidationError) as exc:
        warranty_check(conn, 1, datetime(2027, 6, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_warranty_month_end_clamping_and_zero_term(conn: sqlite3.Connection) -> None:
    make_job(conn, device="radar", kind="repair", warranty_months=1)
    done = complete_job(conn, ACTOR, 1, completed_on="2027-01-31")
    assert done["warranty_until"] == "2027-02-28"
    assert warranty_check(conn, 1, date(2027, 2, 27))["in_warranty"] is True
    assert warranty_check(conn, 1, date(2027, 2, 28))["in_warranty"] is False

    make_job(conn, device="vhf radio", kind="repair", warranty_months=0)
    done = complete_job(conn, ACTOR, 2, completed_on="2027-03-01")
    assert done["warranty_until"] == "2027-03-01"
    check = warranty_check(conn, 2, date(2027, 3, 1))
    assert check["in_warranty"] is False
    assert check["reason"] == "expired"

    make_job(conn, device="ais transponder", kind="calibrate")
    check = warranty_check(conn, 3, date(2027, 3, 1))
    assert check["in_warranty"] is False
    assert check["reason"] == "not_completed"
    assert check["warranty_until"] is None


def test_invoice_done_once_at_booked_price(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "electronics_job_not_done"
    complete_job(conn, ACTOR, 1, completed_on="2027-03-02")
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    lines = conn.execute("SELECT description, quantity, unit_cents FROM invoice_lines").fetchall()
    assert [tuple(row) for row in lines] == [
        ("Electronics installation chartplotter Analytical 2027-03-02", 1, 45000)
    ]
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "electronics_job_already_invoiced"
    count = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
    assert count == 1


def test_zero_price_and_cancelled_jobs_cannot_invoice(conn: sqlite3.Connection) -> None:
    make_job(conn, price_cents=0)
    complete_job(conn, ACTOR, 1, completed_on="2027-03-01")
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_electronics_fee"

    make_job(conn, device="radar", kind="repair")
    cancel_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "electronics_job_not_done"
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0


def test_list_filters_and_overdue(conn: sqlite3.Connection) -> None:
    make_job(conn, scheduled_on="2027-02-25")
    make_job(conn, device="radar", kind="repair", scheduled_on="2027-03-01")
    make_job(conn, device="vhf radio", kind="calibrate", scheduled_on="2027-03-05")
    complete_job(conn, ACTOR, 3, completed_on="2027-03-05")
    assert [job["id"] for job in list_jobs(conn, kind="repair")] == [2]
    assert [job["id"] for job in list_jobs(conn, status="done")] == [3]
    assert [job["id"] for job in list_jobs(conn, vessel_id=1)] == [1, 2, 3]
    assert list_jobs(conn, customer_id=2) == []
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="pending")
    assert exc.value.code == "invalid_choice"

    overdue = overdue_jobs(conn, date(2027, 3, 1))
    assert [(job["id"], job["days_overdue"]) for job in overdue] == [(1, 4)]
    with pytest.raises(NotFoundError):
        get_job(conn, 99)


def test_report_exact(conn: sqlite3.Connection) -> None:
    assert electronics_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "jobs_by_kind": {"install": 0, "repair": 0, "calibrate": 0},
        "by_kind": {
            kind: {
                "jobs": 0,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            }
            for kind in ("install", "repair", "calibrate")
        },
        "overdue_jobs": 0,
        "in_warranty_jobs": 0,
        "warranty_expiring_within_30_days": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }

    make_job(conn, scheduled_on="2027-02-25")
    complete_job(conn, ACTOR, 1, completed_on="2027-03-02")
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    make_job(conn, device="radar", kind="repair", price_cents=22000)
    complete_job(conn, ACTOR, 2, completed_on="2026-03-20")
    make_job(
        conn, device="vhf radio", kind="calibrate", price_cents=9000, scheduled_on="2027-02-20"
    )
    make_job(conn, device="depth sounder", kind="repair", price_cents=11000)
    cancel_job(conn, ACTOR, 4)

    report = electronics_report(conn, date(2027, 3, 1))
    assert report["jobs_by_status"] == {"scheduled": 1, "done": 2, "cancelled": 1}
    assert report["jobs_by_kind"] == {"install": 1, "repair": 2, "calibrate": 1}
    assert report["overdue_jobs"] == 1
    # Job 1 completed after the report date, so only job 2 is covered;
    # its warranty lapses 2027-03-20, inside the thirty-day horizon.
    assert report["in_warranty_jobs"] == 1
    assert report["warranty_expiring_within_30_days"] == 1
    assert report["invoiced_jobs"] == 1
    assert report["invoiced_revenue_cents"] == 45000
    assert report["uninvoiced_done_jobs"] == 1
    assert report["uninvoiced_done_cents"] == 22000
    by_kind = report["by_kind"]
    assert isinstance(by_kind, dict)
    assert by_kind["install"]["invoiced_revenue_cents"] == 45000
    assert by_kind["repair"]["uninvoiced_done_cents"] == 22000
    assert by_kind["calibrate"]["jobs"] == 1


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, device="radar", kind="repair", scheduled_on="2027-03-02")
    complete_job(conn, ACTOR, 1, completed_on="2027-03-02")
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'electronics_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("schedule", "electronics_job", 1, "install chartplotter Analytical 2027-03-01"),
        ("schedule", "electronics_job", 2, "repair radar Analytical 2027-03-02"),
        ("complete", "electronics_job", 1, "2027-03-02"),
        ("cancel", "electronics_job", 2, ""),
        ("invoice", "electronics_job", 1, "invoice 1"),
    ]
