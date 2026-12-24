"""Direct tests for the generic record/count/sum readers in ``store``.

Reports and getters across the subsystems ride on these helpers;
their allowlist refusals and zero-filled shapes are pinned here.
"""

import sqlite3
from datetime import date

import pytest

from harborlog import buoys, store
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def _buoy(conn: sqlite3.Connection) -> None:
    buoys.create_buoy(
        conn,
        ACTOR,
        code="CH1",
        name="Channel entrance",
        kind="channel",
        latitude_e6=31_200_000,
        longitude_e6=29_900_000,
        installed_on="2027-01-01",
        today=date(2027, 3, 1),
    )


def test_fetch_record_and_counts_by(seeded: sqlite3.Connection) -> None:
    _buoy(seeded)
    buoy = store.fetch_record(seeded, "buoys", 1, "buoy_id")
    assert buoy["code"] == "CH1"
    with pytest.raises(MoorwiseError) as exc:
        store.fetch_record(seeded, "buoys", 99, "buoy_id")
    assert exc.value.code == "buoy_not_found"
    with pytest.raises(MoorwiseError) as exc:
        store.fetch_record(seeded, "customers", 1, "customer_id")
    assert exc.value.code == "unknown_table"
    counts = store.counts_by(seeded, "patrols", "status", ("scheduled", "completed"))
    assert counts == {"scheduled": 0, "completed": 0}
    with pytest.raises(MoorwiseError) as exc:
        store.counts_by(seeded, "patrols", "code", ("P1",))
    assert exc.value.code == "unknown_table"


def test_sum_column_and_deposit_sums(seeded: sqlite3.Connection) -> None:
    assert store.sum_column(seeded, "solar_arrays", "panel_count") == 0
    for status, sale_cents in (("sold", 500), ("sold", 700), ("withdrawn", 900)):
        seeded.execute(
            "INSERT INTO listings (vessel_id, seller_customer_id, asking_cents,"
            " commission_bp, status, listed_on, sale_cents, created_at)"
            " VALUES (1, 1, 1000, 100, ?, '2027-01-01', ?, '2027-01-01T00:00:00Z')",
            (status, sale_cents),
        )
    assert store.sum_column(seeded, "listings", "sale_cents", status="sold") == 1200
    assert store.sum_column(seeded, "listings", "sale_cents", status_not="sold") == 900
    in_both = store.sum_column(seeded, "listings", "sale_cents", status_in=("sold", "withdrawn"))
    assert in_both == 2100
    assert store.sum_column(seeded, "listings", "sale_cents", status_in=()) == 0
    # Values are bound, never interpolated: a fragment-shaped status
    # simply matches nothing, and a fragment argument is refused.
    assert store.sum_column(seeded, "listings", "sale_cents", status="sold' OR '1'='1") == 0
    with pytest.raises(TypeError):
        store.sum_column(seeded, "listings", "sale_cents", "status = 'sold'")
    taxi = store.sum_column(seeded, "taxi_bookings", "fare_cents", invoice_column="invoice_id")
    assert taxi == 0
    seeded.execute(
        "INSERT INTO gym_rooms (code, name, capacity, hourly_cents, created_at)"
        " VALUES ('G1', 'Gym', 10, 100, '2027-01-01T00:00:00Z')"
    )
    for starts, ends, people, status in (
        ("2027-03-01T09:00", "2027-03-01T10:00", 3, "booked"),
        ("2027-03-01T10:00", "2027-03-01T11:00", 5, "booked"),
        ("2027-03-01T09:00", "2027-03-01T10:00", 7, "cancelled"),
    ):
        seeded.execute(
            "INSERT INTO gym_bookings (room_id, customer_id, starts_at, ends_at,"
            " people, hourly_cents, status, created_at)"
            " VALUES (1, 1, ?, ?, ?, 100, ?, '2027-01-01T00:00:00Z')",
            (starts, ends, people, status),
        )
    window = (1, "2027-03-01T09:30", "2027-03-01T10:00")
    assert store.sum_column(seeded, "gym_bookings", "people", room_window=window) == 3
    invoiced = store.sum_column(
        seeded, "gym_bookings", "people", invoice_column="invoiced_invoice_id"
    )
    assert invoiced == 0
    with pytest.raises(MoorwiseError) as exc:
        store.sum_column(seeded, "listings", "code")
    assert exc.value.code == "unknown_table"
    with pytest.raises(MoorwiseError) as exc:
        store.sum_column(seeded, "listings", "sale_cents", invoice_column="id; DROP TABLE listings")
    assert exc.value.code == "unknown_table"
    deposits = store.deposit_sums(seeded, "kennel_bookings", ("held", "returned"))
    assert deposits == {"held": 0, "returned": 0}


def test_active_customer_and_vessel_guards() -> None:
    store.require_active_customer({"status": "active"}, 1)
    store.require_active_vessel({"status": "active"}, 2)
    with pytest.raises(MoorwiseError) as exc:
        store.require_active_customer({"status": "suspended"}, 1)
    assert exc.value.code == "customer_not_active"
    assert exc.value.message == "customer 1 is suspended"
    with pytest.raises(MoorwiseError) as exc:
        store.require_active_vessel({"status": "sold"}, 2)
    assert exc.value.code == "vessel_not_active"
