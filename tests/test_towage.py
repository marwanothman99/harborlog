"""Towage: booking clashes, transitions, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.store import connect
from moorwise.towage import (
    SCHEMA_SQL,
    book_job,
    cancel_job,
    deliver_job,
    get_job,
    invoice_job,
    job_quote,
    list_jobs,
    overdue_jobs,
    start_job,
    towage_report,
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
    create_vessel(
        connection,
        ACTOR,
        customer_id=2,
        name="Compiler",
        registration="REG-2",
        length_cm=900,
        beam_cm=320,
        draft_cm=160,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def _book(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 1,
    customer_id: int = 1,
    tug_name: str = "Harbour Star",
    origin: str = "North Marina",
    destination: str = "South Yard",
    distance_km: int = 42,
    scheduled_on: str = "2027-04-01",
    rate_cents_per_km: int = 900,
) -> dict[str, object]:
    return book_job(
        conn,
        ACTOR,
        vessel_id=vessel_id,
        customer_id=customer_id,
        tug_name=tug_name,
        origin=origin,
        destination=destination,
        distance_km=distance_km,
        scheduled_on=scheduled_on,
        rate_cents_per_km=rate_cents_per_km,
    )


def _job_id(job: dict[str, object]) -> int:
    job_id = job["id"]
    assert isinstance(job_id, int)
    return job_id


def _delivered(
    conn: sqlite3.Connection,
    *,
    tug_name: str = "Harbour Star",
    scheduled_on: str = "2027-04-01",
    distance_km: int = 42,
    rate_cents_per_km: int = 900,
) -> dict[str, object]:
    job = _book(
        conn,
        tug_name=tug_name,
        scheduled_on=scheduled_on,
        distance_km=distance_km,
        rate_cents_per_km=rate_cents_per_km,
    )
    start_job(conn, ACTOR, _job_id(job))
    return deliver_job(conn, ACTOR, _job_id(job))


def test_booking_quotes_distance_times_rate(conn: sqlite3.Connection) -> None:
    job = _book(conn, tug_name="  Harbour Star  ")
    assert job["status"] == "booked"
    assert job["tug_name"] == "Harbour Star"
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    # 42 km at 900 cents/km.
    assert job["quote_cents"] == 37800
    assert job_quote(conn, 1) == {
        "job_id": 1,
        "tug_name": "Harbour Star",
        "distance_km": 42,
        "rate_cents_per_km": 900,
        "quote_cents": 37800,
    }
    assert get_job(conn, 1)["quote_cents"] == 37800
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "tow_job_not_found"


def test_booking_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _book(conn, origin="South Yard", destination="south yard")
    assert exc.value.code == "same_origin_destination"
    with pytest.raises(ValidationError) as exc:
        _book(conn, tug_name="  ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        _book(conn, distance_km=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        _book(conn, distance_km=True)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        _book(conn, rate_cents_per_km=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        _book(conn, scheduled_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    # A zero rate is a legitimate goodwill tow; only invoicing refuses it.
    assert _book(conn, rate_cents_per_km=0)["quote_cents"] == 0
    assert len(list_jobs(conn)) == 1


def test_booking_cross_entity_rules(conn: sqlite3.Connection) -> None:
    # Vessel 2 belongs to customer 2, not customer 1.
    with pytest.raises(StateError) as exc:
        _book(conn, vessel_id=2, customer_id=1)
    assert exc.value.code == "vessel_customer_mismatch"
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _book(conn, vessel_id=2, customer_id=2)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as exc:
        _book(conn, vessel_id=99)
    assert exc.value.code == "vessel_not_found"
    assert list_jobs(conn) == []


def test_one_tow_a_day_per_tug_and_per_vessel(conn: sqlite3.Connection) -> None:
    _book(conn)
    # Same tug, same day, another vessel: the tug is spoken for, and
    # the name match ignores case.
    with pytest.raises(ConflictError) as exc:
        _book(conn, vessel_id=2, customer_id=2, tug_name="harbour star")
    assert exc.value.code == "tug_already_booked"
    # Same vessel, same day, another tug: the vessel is spoken for.
    with pytest.raises(ConflictError) as exc:
        _book(conn, tug_name="Sea Mule")
    assert exc.value.code == "vessel_already_booked_tow"
    # Refused bookings wrote nothing.
    assert [j["id"] for j in list_jobs(conn)] == [1]
    # A different day is fine for both tug and vessel.
    _book(conn, scheduled_on="2027-04-02")
    # Cancelling frees the tug and the vessel for that day.
    cancel_job(conn, ACTOR, 1)
    assert _book(conn, vessel_id=2, customer_id=2)["id"] == 3
    # Delivering also frees the day.
    start_job(conn, ACTOR, 3)
    deliver_job(conn, ACTOR, 3)
    assert _book(conn, vessel_id=2, customer_id=2)["id"] == 4


def test_transitions_follow_the_tow(conn: sqlite3.Connection) -> None:
    _book(conn)
    with pytest.raises(StateError) as exc:
        deliver_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_tow_transition"
    assert start_job(conn, ACTOR, 1)["status"] == "in_tow"
    with pytest.raises(StateError) as exc:
        start_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_tow_transition"
    # A vessel already under tow cannot be cancelled.
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_tow_transition"
    assert deliver_job(conn, ACTOR, 1)["status"] == "delivered"
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_tow_transition"


def test_cancel_booked_job(conn: sqlite3.Connection) -> None:
    _book(conn)
    assert cancel_job(conn, ACTOR, 1)["status"] == "cancelled"
    with pytest.raises(StateError) as exc:
        start_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_tow_transition"
    assert [j["id"] for j in list_jobs(conn, status="cancelled")] == [1]
    assert list_jobs(conn, status="booked") == []
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="missing")
    assert exc.value.code == "invalid_choice"


def test_invoice_delivered_job_once_at_quote(conn: sqlite3.Connection) -> None:
    _book(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "tow_job_not_delivered"
    start_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "tow_job_not_delivered"
    deliver_job(conn, ACTOR, 1)
    invoice = invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert invoice["customer_id"] == 1
    assert invoice["status"] == "draft"
    lines = conn.execute(
        "SELECT description, quantity, unit_cents FROM invoice_lines WHERE invoice_id = ?",
        (invoice["id"],),
    ).fetchall()
    assert [(row[1], row[2]) for row in lines] == [(42, 900)]
    assert lines[0][0] == (
        "Towage by Harbour Star: Analytical (REG-1) " "North Marina -> South Yard on 2027-04-01"
    )
    # The invoiced total equals the accepted quote: 42 * 900.
    assert lines[0][1] * lines[0][2] == 37800
    assert get_job(conn, 1)["invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "tow_job_already_invoiced"
    # The refused second invoice raised nothing.
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_zero_rate_job_has_nothing_to_invoice(conn: sqlite3.Connection) -> None:
    _delivered(conn, rate_cents_per_km=0)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "no_towage_charge"
    assert get_job(conn, 1)["invoice_id"] is None


def test_list_jobs_filters(conn: sqlite3.Connection) -> None:
    _book(conn, scheduled_on="2027-04-02")
    _book(
        conn,
        vessel_id=2,
        customer_id=2,
        tug_name="Sea Mule",
        scheduled_on="2027-04-01",
        distance_km=18,
        rate_cents_per_km=1100,
    )
    # Ordered by scheduled date, then id.
    assert [j["id"] for j in list_jobs(conn)] == [2, 1]
    assert [j["quote_cents"] for j in list_jobs(conn)] == [19800, 37800]
    assert [j["id"] for j in list_jobs(conn, customer_id=2)] == [2]
    assert [j["id"] for j in list_jobs(conn, vessel_id=1)] == [1]
    assert [j["id"] for j in list_jobs(conn, tug_name="sea mule")] == [2]
    assert [j["id"] for j in list_jobs(conn, limit=1)] == [2]


def test_overdue_jobs(conn: sqlite3.Connection) -> None:
    _book(conn, scheduled_on="2027-03-28")
    _book(conn, tug_name="Sea Mule", scheduled_on="2027-03-31")
    moving = _book(conn, tug_name="Puffin", scheduled_on="2027-03-20")
    start_job(conn, ACTOR, _job_id(moving))
    overdue = overdue_jobs(conn, date(2027, 4, 1))
    # Only booked tows strictly before today; the in-tow job is away.
    assert [(j["id"], j["days_overdue"]) for j in overdue] == [(1, 4), (2, 1)]
    assert overdue[0]["quote_cents"] == 37800
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 4, 1, 9, 0))
    assert exc.value.code == "invalid_date"


def test_towage_report_exact(conn: sqlite3.Connection) -> None:
    assert towage_report(conn) == {
        "by_status": {
            "booked": 0,
            "in_tow": 0,
            "delivered": 0,
            "cancelled": 0,
        },
        "delivered_km": 0,
        "pipeline_quote_cents": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "invoiced_km": 0,
        "revenue_per_km_cents": None,
        "by_tug": [],
    }
    # Delivered and invoiced: 42 km at 900 = 37800.
    _delivered(conn)
    invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    # Delivered, not yet invoiced: 18 km at 1100 = 19800.
    _delivered(conn, scheduled_on="2027-04-02", distance_km=18, rate_cents_per_km=1100)
    # Booked pipeline: 25 km at 800 = 20000; in tow: 10 km at 700.
    _book(
        conn,
        vessel_id=2,
        customer_id=2,
        tug_name="Sea Mule",
        distance_km=25,
        rate_cents_per_km=800,
    )
    moving = _book(
        conn,
        tug_name="Sea Mule",
        scheduled_on="2027-04-03",
        distance_km=10,
        rate_cents_per_km=700,
    )
    start_job(conn, ACTOR, _job_id(moving))
    # Cancelled jobs count nowhere but by_status and their tug's jobs.
    spare = _book(conn, tug_name="Puffin", scheduled_on="2027-04-04")
    cancel_job(conn, ACTOR, _job_id(spare))
    assert towage_report(conn) == {
        "by_status": {
            "booked": 1,
            "in_tow": 1,
            "delivered": 2,
            "cancelled": 1,
        },
        "delivered_km": 60,
        "pipeline_quote_cents": 20000 + 7000,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 37800,
        "invoiced_km": 42,
        "revenue_per_km_cents": 900,
        "by_tug": [
            {
                "tug_name": "Harbour Star",
                "jobs": 2,
                "delivered_km": 60,
                "pipeline_quote_cents": 0,
            },
            {
                "tug_name": "Puffin",
                "jobs": 1,
                "delivered_km": 0,
                "pipeline_quote_cents": 0,
            },
            {
                "tug_name": "Sea Mule",
                "jobs": 2,
                "delivered_km": 0,
                "pipeline_quote_cents": 27000,
            },
        ],
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _delivered(conn)
    invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    _book(conn, tug_name="Sea Mule", distance_km=5, rate_cents_per_km=100)
    cancel_job(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'tow_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (
            ACTOR,
            "book",
            "tow_job",
            1,
            "Harbour Star towing Analytical North Marina -> South Yard "
            "42km on 2027-04-01, quote 37800 cents",
        ),
        (ACTOR, "start", "tow_job", 1, "in_tow"),
        (ACTOR, "deliver", "tow_job", 1, "delivered"),
        (ACTOR, "invoice", "tow_job", 1, "invoice 1 for 37800 cents"),
        (
            ACTOR,
            "book",
            "tow_job",
            2,
            "Sea Mule towing Analytical North Marina -> South Yard "
            "5km on 2027-04-01, quote 500 cents",
        ),
        (ACTOR, "cancel", "tow_job", 2, "cancelled"),
    ]
