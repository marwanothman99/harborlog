import sqlite3
from datetime import date

import pytest

from moorwise.billing import create_invoice, issue_invoice, record_payment
from moorwise.bookings import book_reservation
from moorwise.errors import StateError
from moorwise.operations import (
    arrears_report,
    create_work_order,
    occupancy_report,
    revenue_report,
    transition_work_order,
    work_queue,
)
from tests.conftest import ACTOR


def test_work_order_lifecycle(seeded: sqlite3.Connection) -> None:
    order = create_work_order(seeded, ACTOR, title="Replace cleat", berth_id=1,
                              priority="high", estimated_cents=12000)
    assert order["status"] == "open"
    with pytest.raises(StateError) as exc:
        transition_work_order(seeded, ACTOR, 1, "done")
    assert exc.value.code == "actual_cost_required"
    done = transition_work_order(seeded, ACTOR, 1, "done", actual_cents=11500)
    assert done["status"] == "done"
    assert done["actual_cents"] == 11500
    assert done["completed_at"]


def test_work_order_needs_target(seeded: sqlite3.Connection) -> None:
    with pytest.raises(StateError):
        create_work_order(seeded, ACTOR, title="Floating task")


def test_queue_orders_urgent_first(seeded: sqlite3.Connection) -> None:
    create_work_order(seeded, ACTOR, title="Paint", berth_id=1, priority="low")
    create_work_order(seeded, ACTOR, title="Leak", berth_id=1, priority="urgent")
    queue = work_queue(seeded, date.today())
    assert [o["title"] for o in queue] == ["Leak", "Paint"]


def test_occupancy_report(seeded: sqlite3.Connection) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1,
                     start="2027-01-10", end="2027-01-17")
    report = occupancy_report(seeded, "2027-01-01", "2027-01-15")
    # 5 occupied nights of 14 berth-nights = 3571 basis points (floored).
    assert report["berths"] == 1
    assert report["nights"] == 14
    assert report["occupancy_basis_points"] == 3571


def test_arrears_and_revenue_reports(seeded: sqlite3.Connection) -> None:
    invoice = create_invoice(seeded, ACTOR, customer_id=1, due_date="2027-01-01",
                             lines=[("Berthing", 1, 10000)])
    issue_invoice(seeded, ACTOR, int(str(invoice["id"])), "2026-12-15")
    record_payment(seeded, ACTOR, invoice_id=1, amount_cents=4000,
                   method="card", received_date="2026-12-20")
    arrears = arrears_report(seeded, date(2027, 2, 15))
    assert arrears["buckets_cents"]["days_31_60"] == 6000
    assert arrears["total_cents"] == 6000
    revenue = revenue_report(seeded)
    assert revenue["months"] == [{"month": "2026-12", "paid_cents": 4000}]
    assert revenue["total_paid_cents"] == 4000
