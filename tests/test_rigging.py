"""Rigging: scheduling guards, items, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.rigging import (
    SCHEMA_SQL,
    add_item,
    cancel_job,
    complete_job,
    get_job,
    invoice_job,
    list_items,
    list_jobs,
    overdue_jobs,
    remove_item,
    rigging_report,
    schedule_job,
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


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "customer_id": 1,
        "kind": "standing",
        "scheduled_on": "2027-03-01",
        "price_cents": 40000,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_schedule_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn)
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["kind"] == "standing"
    assert job["price_cents"] == 40000
    assert job["item_count"] == 0
    assert job["items_cents"] == 0
    assert job["total_cents"] == 40000
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    assert [j["id"] for j in list_jobs(conn, status="scheduled")] == [1]
    assert list_jobs(conn, status="done") == []
    assert [j["id"] for j in list_jobs(conn, kind="standing", vessel_id=1)] == [1]
    assert list_jobs(conn, kind="tuning") == []
    assert list_jobs(conn, customer_id=2) == []

    with pytest.raises(ValidationError) as exc:
        make_job(conn, kind="splicing", scheduled_on="2027-03-02")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, price_cents=-1, scheduled_on="2027-03-02")
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError):
        make_job(conn, price_cents=True, scheduled_on="2027-03-02")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="running")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "rigging_job_not_found"
    with pytest.raises(NotFoundError):
        make_job(conn, vessel_id=99, scheduled_on="2027-03-02")
    with pytest.raises(NotFoundError):
        make_job(conn, customer_id=99, scheduled_on="2027-03-02")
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
        make_job(conn, price_cents=41000)
    assert exc.value.code == "duplicate_rigging_job"
    make_job(conn, kind="tuning", price_cents=9000)
    make_job(conn, scheduled_on="2027-03-02")
    cancel_job(conn, ACTOR, 1)
    replacement = make_job(conn, price_cents=42000)
    assert replacement["id"] == 4
    complete_job(conn, ACTOR, 4)
    again = make_job(conn, price_cents=43000)
    assert again["id"] == 5


def test_items_total_and_removal(conn: sqlite3.Connection) -> None:
    make_job(conn)
    wire = add_item(conn, ACTOR, job_id=1, description="8mm wire", quantity=2, unit_cents=12500)
    assert wire["line_cents"] == 25000
    add_item(conn, ACTOR, job_id=1, description="Swage terminal", quantity=4, unit_cents=1800)
    job = get_job(conn, 1)
    assert job["item_count"] == 2
    assert job["items_cents"] == 32200
    # Total is labour plus items: 40000 + 25000 + 7200.
    assert job["total_cents"] == 72200
    assert [(i["description"], i["line_cents"]) for i in list_items(conn, job_id=1)] == [
        ("8mm wire", 25000),
        ("Swage terminal", 7200),
    ]

    removed = remove_item(conn, ACTOR, 2)
    assert removed["description"] == "Swage terminal"
    job = get_job(conn, 1)
    assert job["item_count"] == 1
    assert job["total_cents"] == 65000
    with pytest.raises(NotFoundError) as exc:
        remove_item(conn, ACTOR, 2)
    assert exc.value.code == "rigging_item_not_found"
    with pytest.raises(NotFoundError):
        list_items(conn, job_id=99)


def test_item_validation(conn: sqlite3.Connection) -> None:
    make_job(conn)
    for kwargs, code in [
        ({"description": "  ", "quantity": 1, "unit_cents": 100}, "blank_field"),
        ({"description": "Wire", "quantity": 0, "unit_cents": 100}, "not_positive"),
        ({"description": "Wire", "quantity": True, "unit_cents": 100}, "not_positive"),
        ({"description": "Wire", "quantity": 1, "unit_cents": -1}, "negative_value"),
    ]:
        with pytest.raises(ValidationError) as exc:
            add_item(conn, ACTOR, job_id=1, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    with pytest.raises(NotFoundError):
        add_item(conn, ACTOR, job_id=99, description="Wire", quantity=1, unit_cents=100)
    assert list_items(conn, job_id=1) == []


def test_items_frozen_once_job_leaves_scheduled(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, kind="running", scheduled_on="2027-03-02", price_cents=20000)
    add_item(conn, ACTOR, job_id=1, description="Wire", quantity=1, unit_cents=5000)
    add_item(conn, ACTOR, job_id=2, description="Sheet", quantity=1, unit_cents=3000)
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    for job_id, item_id in [(1, 1), (2, 2)]:
        with pytest.raises(StateError) as exc:
            add_item(conn, ACTOR, job_id=job_id, description="Block", quantity=1, unit_cents=100)
        assert exc.value.code == "rigging_job_not_scheduled"
        with pytest.raises(StateError) as exc:
            remove_item(conn, ACTOR, item_id)
        assert exc.value.code == "rigging_job_not_scheduled"
    # Nothing changed behind the refusals.
    assert get_job(conn, 1)["total_cents"] == 45000
    assert get_job(conn, 2)["total_cents"] == 23000


def test_complete_and_cancel_transitions(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, kind="tuning", scheduled_on="2027-03-03", price_cents=9000)
    assert complete_job(conn, ACTOR, 1)["status"] == "done"
    assert cancel_job(conn, ACTOR, 2)["status"] == "cancelled"
    for action in (complete_job, cancel_job):
        for job_id in (1, 2):
            with pytest.raises(StateError) as exc:
                action(conn, ACTOR, job_id)
            assert exc.value.code == "invalid_rigging_job_transition"
    with pytest.raises(NotFoundError):
        complete_job(conn, ACTOR, 99)


def test_invoice_done_job_once_labour_plus_items(conn: sqlite3.Connection) -> None:
    make_job(conn)
    add_item(conn, ACTOR, job_id=1, description="8mm wire", quantity=2, unit_cents=12500)
    add_item(conn, ACTOR, job_id=1, description="Swage terminal", quantity=4, unit_cents=1800)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "rigging_job_not_done"

    complete_job(conn, ACTOR, 1)
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 72200
    assert invoice["balance_cents"] == 72200
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Rigging standing rigging Analytical 2027-03-01", 1, 40000),
        ("8mm wire", 2, 12500),
        ("Swage terminal", 4, 1800),
    ]

    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "rigging_job_already_invoiced"
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_parts_only_and_zero_total(conn: sqlite3.Connection) -> None:
    # Zero labour with priced parts invoices the parts alone.
    make_job(conn, kind="inspection", price_cents=0)
    add_item(conn, ACTOR, job_id=1, description="Split pins", quantity=10, unit_cents=50)
    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice = get_invoice(conn, 1)
    assert invoice["total_cents"] == 500
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Split pins", 10, 50)
    ]

    make_job(conn, kind="tuning", scheduled_on="2027-03-02", price_cents=0)
    make_job(conn, kind="running", scheduled_on="2027-03-03", price_cents=20000)
    cancel_job(conn, ACTOR, 3)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=3, due_date="2027-03-15")
    assert exc.value.code == "rigging_job_not_done"

    complete_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "no_rigging_fee"
    assert get_job(conn, 2)["invoice_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1
    with pytest.raises(ValidationError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="15/03/2027")
    assert exc.value.code == "invalid_date"


def test_overdue_jobs_strictly_before_today(conn: sqlite3.Connection) -> None:
    make_job(conn, scheduled_on="2027-02-25")
    make_job(conn, kind="tuning", scheduled_on="2027-03-01", price_cents=9000)
    make_job(conn, kind="running", scheduled_on="2027-02-20", price_cents=20000)
    complete_job(conn, ACTOR, 3)
    overdue = overdue_jobs(conn, date(2027, 3, 1))
    assert [(j["id"], j["days_overdue"]) for j in overdue] == [(1, 4)]
    assert overdue_jobs(conn, date(2027, 2, 25)) == []
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_rigging_report_by_kind(conn: sqlite3.Connection) -> None:
    make_job(conn)  # standing 40000 + 25000 items, invoiced below
    add_item(conn, ACTOR, job_id=1, description="8mm wire", quantity=2, unit_cents=12500)
    make_job(conn, scheduled_on="2027-03-05")  # standing 40000, done uninvoiced
    add_item(conn, ACTOR, job_id=2, description="Terminal", quantity=1, unit_cents=1800)
    make_job(conn, kind="tuning", scheduled_on="2027-02-20", price_cents=9000)  # overdue
    make_job(conn, kind="inspection", scheduled_on="2027-03-02", price_cents=0)  # cancelled
    make_job(conn, kind="running", scheduled_on="2027-03-03", price_cents=20000)  # invoiced
    complete_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 2)
    cancel_job(conn, ACTOR, 4)
    complete_job(conn, ACTOR, 5)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice_job(conn, ACTOR, job_id=5, due_date="2027-03-15")

    report = rigging_report(conn, date(2027, 3, 1))
    assert report == {
        "jobs_by_status": {"scheduled": 1, "done": 3, "cancelled": 1},
        "jobs_by_kind": {"standing": 2, "running": 1, "tuning": 1, "inspection": 1},
        "by_kind": {
            "standing": {
                "jobs": 2,
                "done_jobs": 2,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 65000,
                "uninvoiced_done_jobs": 1,
                "uninvoiced_done_cents": 41800,
            },
            "running": {
                "jobs": 1,
                "done_jobs": 1,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 20000,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            "tuning": {
                "jobs": 1,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            "inspection": {
                "jobs": 1,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
        },
        "overdue_jobs": 1,
        "invoiced_jobs": 2,
        "invoiced_revenue_cents": 85000,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_done_cents": 41800,
    }


def test_rigging_report_empty(conn: sqlite3.Connection) -> None:
    empty_kind = {
        "jobs": 0,
        "done_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }
    assert rigging_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "jobs_by_kind": {"standing": 0, "running": 0, "tuning": 0, "inspection": 0},
        "by_kind": {
            "standing": empty_kind,
            "running": empty_kind,
            "tuning": empty_kind,
            "inspection": empty_kind,
        },
        "overdue_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn)
    add_item(conn, ACTOR, job_id=1, description="8mm wire", quantity=2, unit_cents=12500)
    add_item(conn, ACTOR, job_id=1, description="Terminal", quantity=1, unit_cents=1800)
    remove_item(conn, ACTOR, 2)
    make_job(conn, kind="tuning", scheduled_on="2027-03-02", price_cents=9000)
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity LIKE 'rigging%' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("schedule", "rigging_job", 1, "standing Analytical 2027-03-01"),
        ("add_item", "rigging_item", 1, "job 1 2 x 8mm wire at 12500"),
        ("add_item", "rigging_item", 2, "job 1 1 x Terminal at 1800"),
        ("remove_item", "rigging_item", 2, "job 1 1 x Terminal"),
        ("schedule", "rigging_job", 2, "tuning Analytical 2027-03-02"),
        ("complete", "rigging_job", 1, ""),
        ("cancel", "rigging_job", 2, ""),
        ("invoice", "rigging_job", 1, "invoice 1"),
    ]
