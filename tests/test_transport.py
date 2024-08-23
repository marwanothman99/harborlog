import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.store import connect
from moorwise.transport import (
    SCHEMA_SQL,
    book_job,
    cancel_job,
    deliver_job,
    get_job,
    invoice_job,
    job_quote,
    list_jobs,
    start_job,
    transport_report,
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
    origin: str = "North Marina",
    destination: str = "South Yard",
    distance_km: int = 120,
    scheduled_on: str = "2027-04-01",
    rate_cents_per_km: int = 350,
) -> dict[str, object]:
    return book_job(
        conn,
        ACTOR,
        vessel_id=vessel_id,
        customer_id=customer_id,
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
    distance_km: int = 120,
    rate_cents_per_km: int = 350,
) -> dict[str, object]:
    job = _book(conn, distance_km=distance_km, rate_cents_per_km=rate_cents_per_km)
    start_job(conn, ACTOR, _job_id(job))
    return deliver_job(conn, ACTOR, _job_id(job))


def test_booking_quotes_distance_times_rate(conn: sqlite3.Connection) -> None:
    job = _book(conn)
    assert job["status"] == "booked"
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    # 120 km at 350 cents/km.
    assert job["quote_cents"] == 42000
    assert job_quote(conn, 1) == {
        "job_id": 1,
        "distance_km": 120,
        "rate_cents_per_km": 350,
        "quote_cents": 42000,
    }
    assert get_job(conn, 1)["quote_cents"] == 42000
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "transport_job_not_found"


def test_booking_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _book(conn, origin="South Yard", destination="south yard")
    assert exc.value.code == "same_origin_destination"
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
    with pytest.raises(ValidationError) as exc:
        _book(conn, origin="  ")
    assert exc.value.code == "blank_field"
    # A zero rate is a legitimate goodwill move; only invoicing refuses it.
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


def test_transitions_follow_the_road(conn: sqlite3.Connection) -> None:
    _book(conn)
    with pytest.raises(StateError) as exc:
        deliver_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_transport_transition"
    assert start_job(conn, ACTOR, 1)["status"] == "in_transit"
    with pytest.raises(StateError) as exc:
        start_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_transport_transition"
    # A boat already on the trailer cannot be cancelled.
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_transport_transition"
    assert deliver_job(conn, ACTOR, 1)["status"] == "delivered"
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_transport_transition"


def test_cancel_booked_job(conn: sqlite3.Connection) -> None:
    _book(conn)
    assert cancel_job(conn, ACTOR, 1)["status"] == "cancelled"
    with pytest.raises(StateError) as exc:
        start_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_transport_transition"
    assert [j["id"] for j in list_jobs(conn, status="cancelled")] == [1]
    assert list_jobs(conn, status="booked") == []
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="missing")
    assert exc.value.code == "invalid_choice"


def test_invoice_delivered_job_once_at_quote(conn: sqlite3.Connection) -> None:
    _book(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "transport_job_not_delivered"
    start_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "transport_job_not_delivered"
    deliver_job(conn, ACTOR, 1)
    invoice = invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert invoice["customer_id"] == 1
    assert invoice["status"] == "draft"
    lines = conn.execute(
        "SELECT description, quantity, unit_cents FROM invoice_lines " "WHERE invoice_id = ?",
        (invoice["id"],),
    ).fetchall()
    assert [(row[1], row[2]) for row in lines] == [(120, 350)]
    assert "North Marina -> South Yard" in lines[0][0]
    # The invoiced total equals the accepted quote: 120 * 350.
    assert lines[0][1] * lines[0][2] == 42000
    assert get_job(conn, 1)["invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "transport_job_already_invoiced"


def test_zero_rate_job_has_nothing_to_invoice(conn: sqlite3.Connection) -> None:
    _delivered(conn, rate_cents_per_km=0)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    assert exc.value.code == "no_transport_charge"
    assert get_job(conn, 1)["invoice_id"] is None


def test_list_jobs_filters(conn: sqlite3.Connection) -> None:
    _book(conn, scheduled_on="2027-04-02")
    _book(
        conn,
        vessel_id=2,
        customer_id=2,
        scheduled_on="2027-04-01",
        distance_km=40,
        rate_cents_per_km=500,
    )
    # Ordered by scheduled date, then id.
    assert [j["id"] for j in list_jobs(conn)] == [2, 1]
    assert [j["quote_cents"] for j in list_jobs(conn)] == [20000, 42000]
    assert [j["id"] for j in list_jobs(conn, customer_id=2)] == [2]
    assert [j["id"] for j in list_jobs(conn, vessel_id=1)] == [1]
    assert [j["id"] for j in list_jobs(conn, limit=1)] == [2]


def test_transport_report_exact(conn: sqlite3.Connection) -> None:
    assert transport_report(conn) == {
        "by_status": {
            "booked": 0,
            "in_transit": 0,
            "delivered": 0,
            "cancelled": 0,
        },
        "delivered_km": 0,
        "pipeline_quote_cents": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "invoiced_km": 0,
        "revenue_per_km_cents": None,
    }
    # Delivered and invoiced: 120 km at 350 = 42000.
    _delivered(conn)
    invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    # Delivered, not yet invoiced: 30 km at 400 = 12000.
    _delivered(conn, distance_km=30, rate_cents_per_km=400)
    # Booked pipeline: 40 km at 500 = 20000; in transit: 10 km at 300.
    _book(conn, vessel_id=2, customer_id=2, distance_km=40, rate_cents_per_km=500)
    moving = _book(conn, distance_km=10, rate_cents_per_km=300)
    start_job(conn, ACTOR, _job_id(moving))
    # Cancelled jobs count nowhere but by_status.
    spare = _book(conn, distance_km=99, rate_cents_per_km=999)
    cancel_job(conn, ACTOR, _job_id(spare))
    assert transport_report(conn) == {
        "by_status": {
            "booked": 1,
            "in_transit": 1,
            "delivered": 2,
            "cancelled": 1,
        },
        "delivered_km": 150,
        "pipeline_quote_cents": 20000 + 3000,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 42000,
        "invoiced_km": 120,
        "revenue_per_km_cents": 350,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _delivered(conn)
    invoice_job(conn, ACTOR, 1, due_date="2027-04-15")
    _book(conn, distance_km=5, rate_cents_per_km=100)
    cancel_job(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'transport_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (
            ACTOR,
            "book",
            "transport_job",
            1,
            "Analytical North Marina -> South Yard 120km " "on 2027-04-01, quote 42000 cents",
        ),
        (ACTOR, "start", "transport_job", 1, "in_transit"),
        (ACTOR, "deliver", "transport_job", 1, "delivered"),
        (ACTOR, "invoice", "transport_job", 1, "invoice 1 for 42000 cents"),
        (
            ACTOR,
            "book",
            "transport_job",
            2,
            "Analytical North Marina -> South Yard 5km " "on 2027-04-01, quote 500 cents",
        ),
        (ACTOR, "cancel", "transport_job", 2, "cancelled"),
    ]
