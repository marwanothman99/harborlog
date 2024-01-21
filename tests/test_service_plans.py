"""Maintenance service plans: generation, completion, invoicing."""

import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.billing import get_invoice
from moorwise.errors import StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.service_plans import (
    SCHEMA_SQL,
    cancel_plan,
    complete_visit,
    create_plan,
    due_visits,
    generate_visits,
    get_plan,
    invoice_visit,
    list_plans,
    list_visits,
    pause_plan,
    resume_plan,
    service_plans_report,
    skip_visit,
)
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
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


def make_plan(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "name": "Engine service",
        "interval_days": 90,
        "price_cents": 25000,
        "starts_on": "2027-01-01",
    }
    kwargs.update(overrides)
    return create_plan(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_create_plan_next_due_is_start_plus_interval(conn: sqlite3.Connection) -> None:
    plan = make_plan(conn)
    assert plan["id"] == 1
    assert plan["status"] == "active"
    assert plan["next_due_on"] == "2027-04-01"  # 2027-01-01 + 90 days
    assert plan["vessel_name"] == "Analytical"
    assert plan["customer_id"] == 1
    assert [p["id"] for p in list_plans(conn, status="active")] == [1]
    assert list_plans(conn, status="paused") == []


def test_create_plan_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        make_plan(conn, interval_days=0)
    with pytest.raises(ValidationError):
        make_plan(conn, price_cents=-1)
    with pytest.raises(ValidationError):
        make_plan(conn, starts_on="2027-02-30")
    with pytest.raises(ValidationError):
        make_plan(conn, name="  ")


def test_generate_visits_advances_and_is_idempotent(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    created = generate_visits(conn, ACTOR, "2027-12-31")
    assert [v["due_on"] for v in created] == [
        "2027-04-01",
        "2027-06-30",
        "2027-09-28",
        "2027-12-27",
    ]
    assert all(v["status"] == "scheduled" for v in created)
    assert get_plan(conn, 1)["next_due_on"] == "2028-03-26"
    # Same and earlier horizons create nothing new.
    assert generate_visits(conn, ACTOR, "2027-12-31") == []
    assert generate_visits(conn, ACTOR, "2027-06-01") == []
    assert len(list_visits(conn, plan_id=1)) == 4
    # A later horizon picks up exactly where generation left off.
    more = generate_visits(conn, ACTOR, "2028-03-26")
    assert [v["due_on"] for v in more] == ["2028-03-26"]


def test_generate_visits_horizon_before_first_due(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    assert generate_visits(conn, ACTOR, "2027-03-31") == []
    assert get_plan(conn, 1)["next_due_on"] == "2027-04-01"


def test_paused_and_cancelled_plans_generate_nothing(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    make_plan(conn, name="Hull polish", interval_days=30, price_cents=9000)
    pause_plan(conn, ACTOR, 1)
    created = generate_visits(conn, ACTOR, "2027-03-01")
    assert {v["plan_id"] for v in created} == {2}
    assert get_plan(conn, 1)["next_due_on"] == "2027-04-01"
    resume_plan(conn, ACTOR, 1)
    cancel_plan(conn, ACTOR, 2)
    created = generate_visits(conn, ACTOR, "2027-04-01")
    assert [v["plan_id"] for v in created] == [1]


def test_plan_transitions(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    with pytest.raises(StateError) as exc:
        resume_plan(conn, ACTOR, 1)
    assert exc.value.code == "invalid_plan_transition"
    assert pause_plan(conn, ACTOR, 1)["status"] == "paused"
    with pytest.raises(StateError):
        pause_plan(conn, ACTOR, 1)
    assert resume_plan(conn, ACTOR, 1)["status"] == "active"
    assert cancel_plan(conn, ACTOR, 1)["status"] == "cancelled"
    with pytest.raises(StateError):
        cancel_plan(conn, ACTOR, 1)
    with pytest.raises(StateError):
        resume_plan(conn, ACTOR, 1)


def test_generate_visits_refuses_huge_horizon(conn: sqlite3.Connection) -> None:
    make_plan(conn, interval_days=1)
    with pytest.raises(ValidationError) as exc:
        generate_visits(conn, ACTOR, "2030-01-01")
    assert exc.value.code == "horizon_too_far"
    assert list_visits(conn) == []
    assert get_plan(conn, 1)["next_due_on"] == "2027-01-02"


def test_complete_skip_and_invoice_visit(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    generate_visits(conn, ACTOR, "2027-09-28")
    with pytest.raises(StateError) as exc:
        invoice_visit(conn, ACTOR, visit_id=1, due_date="2027-04-15")
    assert exc.value.code == "visit_not_done"

    done = complete_visit(conn, ACTOR, 1, "2027-04-03")
    assert done["status"] == "done"
    assert done["completed_on"] == "2027-04-03"
    with pytest.raises(StateError):
        complete_visit(conn, ACTOR, 1, "2027-04-04")
    with pytest.raises(StateError):
        skip_visit(conn, ACTOR, 1)

    invoiced = invoice_visit(conn, ACTOR, visit_id=1, due_date="2027-04-15")
    assert invoiced["invoiced_invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 25000
    assert invoice["lines"][0]["description"] == "Engine service service visit 2027-04-01"  # type: ignore[index]
    with pytest.raises(StateError) as exc:
        invoice_visit(conn, ACTOR, visit_id=1, due_date="2027-04-16")
    assert exc.value.code == "visit_already_invoiced"

    skipped = skip_visit(conn, ACTOR, 2)
    assert skipped["status"] == "skipped"
    assert skipped["completed_on"] is None
    with pytest.raises(StateError):
        invoice_visit(conn, ACTOR, visit_id=2, due_date="2027-07-15")


def test_invoice_zero_price_visit_refused(conn: sqlite3.Connection) -> None:
    make_plan(conn, price_cents=0)
    generate_visits(conn, ACTOR, "2027-04-01")
    complete_visit(conn, ACTOR, 1, "2027-04-01")
    with pytest.raises(StateError) as exc:
        invoice_visit(conn, ACTOR, visit_id=1, due_date="2027-04-15")
    assert exc.value.code == "no_visit_fee"


def test_due_visits_and_report(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    make_plan(conn, name="Hull polish", interval_days=30, price_cents=9000)
    generate_visits(conn, ACTOR, "2027-04-01")
    # Plan 1: due 2027-04-01. Plan 2: 2027-01-31, 2027-03-02, 2027-04-01.
    due = due_visits(conn, date(2027, 4, 1))
    assert [(v["plan_id"], v["due_on"], v["days_overdue"]) for v in due] == [
        (2, "2027-01-31", 60),
        (2, "2027-03-02", 30),
        (1, "2027-04-01", 0),
        (2, "2027-04-01", 0),
    ]
    complete_visit(conn, ACTOR, int(due[0]["id"]), "2027-04-01")  # type: ignore[arg-type]
    invoice_visit(conn, ACTOR, visit_id=int(due[0]["id"]), due_date="2027-04-15")  # type: ignore[arg-type]
    complete_visit(conn, ACTOR, int(due[1]["id"]), "2027-04-01")  # type: ignore[arg-type]

    report = service_plans_report(conn, date(2027, 4, 1))
    assert report["active_plans"] == 2
    assert report["plans_by_status"] == {"active": 2, "paused": 0, "cancelled": 0}
    assert report["visits_by_status"] == {"scheduled": 2, "done": 2, "skipped": 0}
    # Both remaining scheduled visits are due today, not yet overdue.
    assert report["overdue_visits"] == 0
    assert report["invoiced_revenue_cents"] == 9000
    assert report["uninvoiced_done_visits"] == 1
    assert report["uninvoiced_done_cents"] == 9000
    assert service_plans_report(conn, date(2027, 4, 2))["overdue_visits"] == 2


def test_audit_trail(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    generate_visits(conn, ACTOR, "2027-04-01")
    complete_visit(conn, ACTOR, 1, "2027-04-01")
    invoice_visit(conn, ACTOR, visit_id=1, due_date="2027-04-15")
    rows = conn.execute(
        "SELECT action, entity FROM audit_log "
        "WHERE entity IN ('service_plan', 'plan_visit') ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [
        ("create", "service_plan"),
        ("generate", "service_plan"),
        ("done", "plan_visit"),
        ("invoice", "plan_visit"),
    ]
