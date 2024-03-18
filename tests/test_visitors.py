import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.bookings import book_reservation
from moorwise.contracts import create_contract
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_berth, create_customer, create_vessel
from moorwise.store import connect
from moorwise.visitors import (
    SCHEMA_SQL,
    arrive,
    assign_berth,
    cancel_visitor,
    depart,
    get_visitor,
    invoice_visitor,
    list_visitors,
    register_visitor,
    visitors_report,
)
from tests.conftest import ACTOR


@pytest.fixture()
def seeded() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2028-12-31",
    )
    create_berth(
        connection,
        ACTOR,
        code="A1",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
    )
    create_berth(
        connection,
        ACTOR,
        code="S1",
        pontoon="S",
        length_cm=900,
        beam_cm=300,
        draft_cm=150,
        nightly_cents=3000,
    )
    yield connection
    connection.close()


def _register(
    conn: sqlite3.Connection,
    registration: str = "VIS-1",
    arrived_on: str = "2027-06-01",
    nightly_cents: int = 5200,
    length_cm: int = 1000,
) -> dict[str, object]:
    return register_visitor(
        conn,
        ACTOR,
        vessel_name="Wanderer",
        registration=registration,
        owner_name="Grace Hopper",
        length_cm=length_cm,
        beam_cm=350,
        draft_cm=180,
        arrived_on=arrived_on,
        nightly_cents=nightly_cents,
    )


def test_register_assign_arrive_depart_invoice(seeded: sqlite3.Connection) -> None:
    visitor = _register(seeded)
    assert visitor["status"] == "expected"
    assert visitor["berth_id"] is None
    assert visitor["nights"] is None
    assert visitor["amount_cents"] is None

    assigned = assign_berth(seeded, ACTOR, 1, 1, departs_on="2027-06-05")
    assert assigned["berth_code"] == "A1"

    arrived = arrive(seeded, ACTOR, 1)
    assert arrived["status"] == "arrived"
    assert arrived["arrived_on"] == "2027-06-01"

    departed = depart(seeded, ACTOR, 1, "2027-06-05")
    assert departed["status"] == "departed"
    assert departed["nights"] == 4
    # 4 nights x 5200 = 20800.
    assert departed["amount_cents"] == 20800

    invoice = invoice_visitor(seeded, ACTOR, 1, customer_id=1, due_date="2027-06-15")
    assert invoice["status"] == "draft"
    assert invoice["total_cents"] == 20800
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert lines[0]["quantity"] == 4
    assert lines[0]["unit_cents"] == 5200
    assert get_visitor(seeded, 1)["invoiced_invoice_id"] == invoice["id"]

    with pytest.raises(StateError) as exc:
        invoice_visitor(seeded, ACTOR, 1, customer_id=1, due_date="2027-06-15")
    assert exc.value.code == "visitor_already_invoiced"

    actions = [
        row[0]
        for row in seeded.execute(
            "SELECT action FROM audit_log WHERE entity = 'visitor' ORDER BY id"
        ).fetchall()
    ]
    assert actions == ["register", "assign", "arrive", "depart", "invoice"]


def test_duplicate_registration_blocked_until_departed(
    seeded: sqlite3.Connection,
) -> None:
    _register(seeded)
    with pytest.raises(ConflictError) as exc:
        _register(seeded, arrived_on="2027-07-01")
    assert exc.value.code == "visitor_already_registered"

    arrive(seeded, ACTOR, 1)
    depart(seeded, ACTOR, 1, "2027-06-03")
    # A return visit after departure is a fresh registration.
    again = _register(seeded, arrived_on="2027-08-01")
    assert again["id"] == 2
    assert again["status"] == "expected"


def test_assign_rejects_unfit_and_unavailable_berth(
    seeded: sqlite3.Connection,
) -> None:
    _register(seeded)
    # Berth S1 is 900cm long; the visitor needs 1000 + 50 clearance.
    with pytest.raises(ConflictError) as exc:
        assign_berth(seeded, ACTOR, 1, 2, departs_on="2027-06-05")
    assert exc.value.code == "vessel_does_not_fit"
    assert "length" in str(exc.value)

    seeded.execute("UPDATE berths SET status = 'maintenance' WHERE id = 1")
    with pytest.raises(StateError) as exc:
        assign_berth(seeded, ACTOR, 1, 1, departs_on="2027-06-05")
    assert exc.value.code == "berth_not_available"
    assert get_visitor(seeded, 1)["berth_id"] is None


def test_assign_clashes_with_reservation_and_contract(
    seeded: sqlite3.Connection,
) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-06-03", end="2027-06-06")
    _register(seeded)
    with pytest.raises(ConflictError) as exc:
        assign_berth(seeded, ACTOR, 1, 1, departs_on="2027-06-05")
    assert exc.value.code == "berth_occupied"
    assert "reservation 1" in str(exc.value)
    # Departing the day the reservation starts is half-open: no clash.
    assigned = assign_berth(seeded, ACTOR, 1, 1, departs_on="2027-06-03")
    assert assigned["berth_id"] == 1

    create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-09-01",
        end="2028-03-01",
        monthly_cents=60000,
        activate=True,
    )
    _register(seeded, registration="VIS-2", arrived_on="2027-10-01")
    with pytest.raises(ConflictError) as exc:
        assign_berth(seeded, ACTOR, 2, 1, departs_on="2027-10-05")
    assert exc.value.code == "berth_occupied"
    assert "contract 1" in str(exc.value)


def test_assign_clashes_with_other_guest(seeded: sqlite3.Connection) -> None:
    _register(seeded)
    assign_berth(seeded, ACTOR, 1, 1, departs_on="2027-06-05")
    _register(seeded, registration="VIS-2", arrived_on="2027-06-04")
    with pytest.raises(ConflictError) as exc:
        assign_berth(seeded, ACTOR, 2, 1, departs_on="2027-06-08")
    assert exc.value.code == "berth_occupied"
    assert "visitor 1" in str(exc.value)

    # Once the first guest departs, the berth frees up.
    arrive(seeded, ACTOR, 1)
    depart(seeded, ACTOR, 1, "2027-06-05")
    assigned = assign_berth(seeded, ACTOR, 2, 1, departs_on="2027-06-08")
    assert assigned["berth_code"] == "A1"


def test_transition_rules(seeded: sqlite3.Connection) -> None:
    _register(seeded)
    with pytest.raises(StateError) as exc:
        depart(seeded, ACTOR, 1, "2027-06-05")
    assert exc.value.code == "invalid_visitor_transition"
    with pytest.raises(StateError) as exc:
        invoice_visitor(seeded, ACTOR, 1, customer_id=1, due_date="2027-06-15")
    assert exc.value.code == "visitor_not_departed"

    arrive(seeded, ACTOR, 1, "2027-06-02")
    assert get_visitor(seeded, 1)["arrived_on"] == "2027-06-02"
    with pytest.raises(StateError):
        arrive(seeded, ACTOR, 1)
    with pytest.raises(StateError):
        cancel_visitor(seeded, ACTOR, 1)
    # Same-day departure would be zero nights; refused, never billed as 0.
    with pytest.raises(ValidationError) as exc:
        depart(seeded, ACTOR, 1, "2027-06-02")
    assert exc.value.code == "invalid_interval"

    departed = depart(seeded, ACTOR, 1, "2027-06-03")
    assert departed["nights"] == 1
    assert departed["amount_cents"] == 5200
    with pytest.raises(StateError) as exc:
        assign_berth(seeded, ACTOR, 1, 1, departs_on="2027-06-10")
    assert exc.value.code == "visitor_not_assignable"


def test_cancel_and_zero_rate(seeded: sqlite3.Connection) -> None:
    _register(seeded, nightly_cents=0)
    cancelled = cancel_visitor(seeded, ACTOR, 1)
    assert cancelled["status"] == "cancelled"

    _register(seeded, registration="VIS-2", nightly_cents=0)
    arrive(seeded, ACTOR, 2)
    depart(seeded, ACTOR, 2, "2027-06-04")
    with pytest.raises(StateError) as exc:
        invoice_visitor(seeded, ACTOR, 2, customer_id=1, due_date="2027-06-15")
    assert exc.value.code == "no_visitor_charge"


def test_list_and_report(seeded: sqlite3.Connection) -> None:
    _register(seeded)
    assign_berth(seeded, ACTOR, 1, 1, departs_on="2027-06-05")
    arrive(seeded, ACTOR, 1)
    depart(seeded, ACTOR, 1, "2027-06-05")
    invoice_visitor(seeded, ACTOR, 1, customer_id=1, due_date="2027-06-15")

    _register(seeded, registration="VIS-2", arrived_on="2027-06-20")
    arrive(seeded, ACTOR, 2)
    _register(seeded, registration="VIS-3", arrived_on="2027-07-01")
    _register(seeded, registration="VIS-4", arrived_on="2027-07-02")
    cancel_visitor(seeded, ACTOR, 4)

    assert [v["id"] for v in list_visitors(seeded, status="arrived")] == [2]
    assert len(list_visitors(seeded)) == 4
    with pytest.raises(ValidationError):
        list_visitors(seeded, status="anchored")

    report = visitors_report(seeded)
    assert report["arrivals_by_month"] == [{"month": "2027-06", "arrivals": 2}]
    assert report["invoiced_revenue_cents"] == 20800
    assert report["in_port"] == 1
    assert report["expected"] == 1
    assert report["departed"] == 1
    assert report["cancelled"] == 1


def test_register_validation(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        _register(seeded, length_cm=0)
    with pytest.raises(ValidationError):
        _register(seeded, nightly_cents=-1)
    with pytest.raises(ValidationError):
        _register(seeded, arrived_on="01/06/2027")
    with pytest.raises(ValidationError):
        register_visitor(
            seeded,
            ACTOR,
            vessel_name="  ",
            registration="VIS-9",
            owner_name="Grace",
            length_cm=1000,
            beam_cm=350,
            draft_cm=180,
            arrived_on="2027-06-01",
            nightly_cents=5200,
        )
    assert list_visitors(seeded) == []
