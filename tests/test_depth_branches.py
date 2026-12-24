"""Branch tests for the newest depth modules (rounds 25-26).

Each test pins a refusal, filter or boundary branch that the module's
own happy-path tests do not reach: list filters, out-of-service guards
taken from a non-default state, zero-charge invoicing, and validation
of boolean / out-of-range scalars.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from harborlog import (
    buoy_work,
    buoys,
    catering,
    clubhouse,
    courtesy,
    cranes,
    gym,
    icebait,
    icebait_sales,
    picnic,
    ramp,
)
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def code_of(fn: object, *args: object, **kwargs: object) -> str:
    with pytest.raises(MoorwiseError) as caught:
        fn(*args, **kwargs)  # type: ignore[operator]
    return caught.value.code


# --- courtesy cars -------------------------------------------------------


def _car(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "CAR1",
        "plate": "AB123C",
        "seats": 5,
        "hourly_cents": 1200,
        "fuel_percent": 80,
        "odometer_km": 10000,
    }
    kwargs.update(overrides)
    return courtesy.create_car(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _book_car(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "car_id": 1,
        "customer_id": 1,
        "starts_at": "2027-03-01T09:00",
        "ends_at": "2027-03-01T12:00",
        "licence": "DL12345",
        "licence_expires_on": "2028-01-01",
    }
    kwargs.update(overrides)
    return courtesy.book_car(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_courtesy_scalar_validation_and_licence_normalisation(
    seeded: sqlite3.Connection,
) -> None:
    assert courtesy.normalise_licence(" dl-123 45 ") == "DL12345"
    assert code_of(courtesy.normalise_licence, "x1") == "invalid_licence"
    # Booleans are not percents, and the range is never clamped.
    assert code_of(courtesy.fuel_charge_cents, True, 50) == "invalid_fuel_percent"
    assert code_of(courtesy.fuel_charge_cents, 50, 101) == "invalid_fuel_percent"
    # Returning fuller than it left earns no credit.
    assert courtesy.fuel_charge_cents(40, 90) == 0
    assert code_of(_car, seeded, fuel_percent=-1) == "invalid_fuel_percent"


def test_courtesy_list_filters(seeded: sqlite3.Connection) -> None:
    _car(seeded)
    _car(seeded, code="CAR2", plate="XY99Z")
    courtesy.set_car_status(seeded, ACTOR, 2, "maintenance")
    assert [row["code"] for row in courtesy.list_cars(seeded, status="available")] == ["CAR1"]
    assert courtesy.list_cars(seeded, status="retired") == []

    booking = _book_car(seeded)
    assert booking["status"] == "booked"
    assert len(courtesy.list_bookings(seeded, car_id=1)) == 1
    assert courtesy.list_bookings(seeded, car_id=2) == []
    assert len(courtesy.list_bookings(seeded, customer_id=1, status="booked")) == 1
    assert courtesy.list_bookings(seeded, customer_id=1, status="returned") == []
    assert courtesy.list_bookings(seeded, car_id=1, customer_id=2) == []


def test_courtesy_booking_window_refusals(seeded: sqlite3.Connection) -> None:
    _car(seeded)
    assert code_of(_book_car, seeded, ends_at="2027-03-01T09:00") == "invalid_window"
    assert code_of(_book_car, seeded, ends_at="2027-03-02T09:01") == "courtesy_booking_too_long"


def test_courtesy_out_car_refuses_status_and_refuel(seeded: sqlite3.Connection) -> None:
    _car(seeded)
    _book_car(seeded)
    courtesy.check_out(seeded, ACTOR, 1, at="2027-03-01T09:00")
    assert code_of(courtesy.set_car_status, seeded, ACTOR, 1, "maintenance") == "car_out"
    assert code_of(courtesy.refuel_car, seeded, ACTOR, 1, 90) == "car_out"


def test_courtesy_return_before_start_and_zero_charge_invoice(
    seeded: sqlite3.Connection,
) -> None:
    _car(seeded, hourly_cents=0)
    _book_car(seeded)
    courtesy.check_out(seeded, ACTOR, 1, at="2027-03-01T09:00")
    assert (
        code_of(
            courtesy.return_car,
            seeded,
            ACTOR,
            1,
            fuel_in_percent=80,
            odometer_km=10010,
            at="2027-03-01T08:59",
        )
        == "invalid_window"
    )
    returned = courtesy.return_car(
        seeded, ACTOR, 1, fuel_in_percent=80, odometer_km=10010, at="2027-03-01T10:00"
    )
    assert returned["charge_cents"] == 0
    assert (
        code_of(courtesy.invoice_booking, seeded, ACTOR, booking_id=1, due_date="2027-04-01")
        == "nothing_to_invoice"
    )


# --- harbour cranes ------------------------------------------------------


def _crane(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "CR1",
        "name": "Crane One",
        "capacity_tonnes": 20,
        "base_fee_cents": 15000,
        "per_tonne_cents": 1200,
    }
    kwargs.update(overrides)
    return cranes.add_crane(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _lift(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "crane_id": 1,
        "vessel_id": 1,
        "customer_id": 1,
        "vessel_weight_kg": 8500,
        "starts_at": "2027-05-01T09:00",
        "duration_minutes": 60,
    }
    kwargs.update(overrides)
    return cranes.book_lift(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_crane_list_lift_filters(seeded: sqlite3.Connection) -> None:
    _crane(seeded)
    _lift(seeded)
    assert len(cranes.list_lifts(seeded, status="scheduled")) == 1
    assert cranes.list_lifts(seeded, status="completed") == []
    assert len(cranes.list_lifts(seeded, crane_id=1, customer_id=1, vessel_id=1)) == 1
    assert cranes.list_lifts(seeded, crane_id=2) == []
    assert cranes.list_lifts(seeded, customer_id=2) == []
    assert cranes.list_lifts(seeded, vessel_id=2) == []
    # Negative filter ids are refused, not treated as "no filter".
    assert code_of(cranes.list_lifts, seeded, crane_id=-1) != ""


def test_crane_invoice_single_component_lines(seeded: sqlite3.Connection) -> None:
    # Base fee only: the weight line is omitted entirely.
    _crane(seeded, per_tonne_cents=0)
    _lift(seeded)
    cranes.start_lift(seeded, ACTOR, 1)
    cranes.complete_lift(seeded, ACTOR, 1)
    invoice = cranes.invoice_lift(seeded, ACTOR, 1, due_date="2027-06-01")
    assert invoice["total_cents"] == 15000
    lines = seeded.execute(
        "SELECT description FROM invoice_lines WHERE invoice_id = ?", (invoice["id"],)
    ).fetchall()
    assert len(lines) == 1


def test_crane_invoice_weight_only_and_overdue_type_check(
    seeded: sqlite3.Connection,
) -> None:
    _crane(seeded, base_fee_cents=0)
    _lift(seeded)  # 8500 kg bills 9 tonnes at 1200 = 10800.
    cranes.start_lift(seeded, ACTOR, 1)
    cranes.complete_lift(seeded, ACTOR, 1)
    invoice = cranes.invoice_lift(seeded, ACTOR, 1, due_date="2027-06-01")
    assert invoice["total_cents"] == 10800
    assert code_of(cranes.overdue_lifts, seeded, "2027-05-02") == "invalid_datetime"
    assert cranes.overdue_lifts(seeded, datetime(2027, 5, 2)) == []


# --- ice and bait --------------------------------------------------------


def _item(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "ICE5",
        "name": "Ice bag",
        "kind": "ice",
        "unit": "bag",
        "price_cents": 600,
        "reorder_level": 3,
    }
    kwargs.update(overrides)
    return icebait.create_item(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_icebait_item_lookup_filters_and_status(seeded: sqlite3.Connection) -> None:
    _item(seeded)
    _item(seeded, code="SHRIMP", name="Shrimp tub", kind="bait", unit="tub")
    assert code_of(icebait.get_item, seeded, 99) == "bait_item_not_found"
    assert code_of(icebait.get_item, seeded, True) == "invalid_integer"
    assert [row["code"] for row in icebait.list_items(seeded, kind="bait")] == ["SHRIMP"]
    assert len(icebait.list_items(seeded, status="active")) == 2
    assert icebait.list_items(seeded, kind="ice", status="discontinued") == []
    assert (
        code_of(icebait.set_item_status, seeded, ACTOR, 1, "active") == "bait_item_status_unchanged"
    )


def test_icebait_batch_filters_expiry_flag_and_discard_reasons(
    seeded: sqlite3.Connection,
) -> None:
    _item(seeded)
    icebait.receive_batch(
        seeded,
        ACTOR,
        item_id=1,
        batch_code="B1",
        quantity=5,
        received_on="2027-01-01",
        expires_on="2027-02-01",
        cost_cents=200,
    )
    icebait.receive_batch(
        seeded,
        ACTOR,
        item_id=1,
        batch_code="B2",
        quantity=4,
        received_on="2027-01-05",
        expires_on="2027-03-01",
        cost_cents=200,
    )
    as_of = date(2027, 2, 2)
    batches = icebait.list_batches(seeded, item_id=1, as_of=as_of)
    assert [row["batch_code"] for row in batches] == ["B1", "B2"]
    assert batches[0]["expired"] is True
    assert batches[1]["expired"] is False
    assert icebait.list_batches(seeded, item_id=2) == []
    assert len(icebait.list_batches(seeded, status="active")) == 2

    discarded = icebait.discard_batch(seeded, ACTOR, 1, reason="melted")
    assert discarded["status"] == "discarded"
    assert discarded["quantity_remaining"] == 0
    # Discarding without a reason writes the bare write-off audit detail.
    assert icebait.discard_batch(seeded, ACTOR, 2)["status"] == "discarded"
    details = [
        row[0]
        for row in seeded.execute(
            "SELECT detail FROM audit_log WHERE action = 'discard' ORDER BY id"
        )
    ]
    assert details == ["5 written off: melted", "4 written off"]


def test_icebait_sale_basket_refusals_and_zero_total_invoice(
    seeded: sqlite3.Connection,
) -> None:
    _item(seeded, price_cents=0)
    icebait.receive_batch(
        seeded,
        ACTOR,
        item_id=1,
        batch_code="B1",
        quantity=5,
        received_on="2027-01-01",
        expires_on="2027-12-01",
    )
    assert code_of(icebait_sales.sell, seeded, ACTOR, lines=[], customer_id=1) == "no_sale_lines"
    assert (
        code_of(icebait_sales.sell, seeded, ACTOR, lines=[(1, 1), (1, 2)], customer_id=1)
        == "duplicate_sale_line"
    )
    assert (
        code_of(icebait_sales.sell, seeded, ACTOR, lines=[(True, 1)], customer_id=1)
        == "invalid_integer"
    )
    sale = icebait_sales.sell(seeded, ACTOR, lines=[(1, 2)], customer_id=1, sold_on="2027-02-01")
    assert sale["total_cents"] == 0
    assert (
        code_of(icebait_sales.invoice_sale, seeded, ACTOR, 1, due_date="2027-03-01")
        == "sale_total_not_positive"
    )


# --- navigation buoys ----------------------------------------------------


def _buoy(conn: sqlite3.Connection, code: str = "CH1") -> dict[str, object]:
    return buoys.create_buoy(
        conn,
        ACTOR,
        code=code,
        name="Channel entrance",
        kind="channel",
        latitude_e6=31_200_000,
        longitude_e6=29_900_000,
        inspection_interval_days=90,
        installed_on="2027-01-01",
        today=date(2027, 3, 1),
    )


def test_buoy_boolean_scalars_and_removed_is_terminal(conn: sqlite3.Connection) -> None:
    assert (
        code_of(
            buoys.create_buoy,
            conn,
            ACTOR,
            code="CH9",
            name="x",
            kind="channel",
            latitude_e6=True,
            longitude_e6=0,
            today=date(2027, 3, 1),
        )
        == "invalid_integer"
    )
    _buoy(conn)
    assert buoys.set_buoy_status(conn, ACTOR, 1, "removed")["status"] == "removed"
    # Re-removing is a no-op state, but a removed buoy never comes back.
    assert buoys.set_buoy_status(conn, ACTOR, 1, "removed")["status"] == "removed"
    assert code_of(buoys.set_buoy_status, conn, ACTOR, 1, "active") == "buoy_removed"


def test_buoy_defect_filters_and_resolve_before_reported(
    conn: sqlite3.Connection,
) -> None:
    _buoy(conn)
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-10",
        severity="high",
        description="light out",
        today=date(2027, 3, 1),
    )
    assert len(buoys.list_defects(conn, buoy_id=1, status="open")) == 1
    assert buoys.list_defects(conn, buoy_id=2) == []
    assert buoys.list_defects(conn, status="resolved") == []
    assert (
        code_of(
            buoys.resolve_defect,
            conn,
            ACTOR,
            1,
            resolved_on="2027-02-09",
            today=date(2027, 3, 1),
        )
        == "resolved_before_reported"
    )


def test_buoy_work_filters_and_defect_state_branches(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-10",
        severity="low",
        description="paint peeling",
        today=date(2027, 3, 1),
    )
    # Work with no linked defect: completing touches no defect.
    plain = buoy_work.schedule_work(
        conn, ACTOR, buoy_id=1, kind="cleaning", scheduled_on="2027-03-05"
    )
    assert plain["defect_id"] is None
    assert len(buoy_work.list_work(conn, buoy_id=1, status="scheduled")) == 1
    assert buoy_work.list_work(conn, buoy_id=2) == []
    assert buoy_work.list_work(conn, status="completed") == []
    buoy_work.complete_work(
        conn, ACTOR, 1, completed_on="2027-03-05", actual_cents=500, today=date(2027, 3, 6)
    )
    assert buoys.get_defect(conn, 1)["status"] == "open"

    # Cancelling work whose defect was resolved meanwhile leaves it resolved.
    linked = buoy_work.schedule_work(
        conn, ACTOR, buoy_id=1, kind="repair", scheduled_on="2027-03-07", defect_id=1
    )
    assert buoys.get_defect(conn, 1)["status"] == "in_progress"
    buoys.resolve_defect(conn, ACTOR, 1, resolved_on="2027-03-06", today=date(2027, 3, 6))
    buoy_work.cancel_work(conn, ACTOR, int(linked["id"]))  # type: ignore[arg-type]
    assert buoys.get_defect(conn, 1)["status"] == "resolved"


def test_buoy_complete_work_with_already_resolved_defect(
    conn: sqlite3.Connection,
) -> None:
    _buoy(conn)
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-10",
        severity="medium",
        description="battery weak",
        today=date(2027, 3, 1),
    )
    buoy_work.schedule_work(
        conn, ACTOR, buoy_id=1, kind="battery", scheduled_on="2027-03-05", defect_id=1
    )
    buoys.resolve_defect(conn, ACTOR, 1, resolved_on="2027-03-04", today=date(2027, 3, 4))
    done = buoy_work.complete_work(
        conn, ACTOR, 1, completed_on="2027-03-05", actual_cents=900, today=date(2027, 3, 6)
    )
    assert done["status"] == "completed"
    defect = buoys.get_defect(conn, 1)
    assert defect["status"] == "resolved"
    assert defect["resolved_on"] == "2027-03-04"


# --- gym, picnic, clubhouse, catering, ramp ------------------------------


def test_gym_status_back_to_available_and_booking_filters(
    seeded: sqlite3.Connection,
) -> None:
    gym.create_room(seeded, ACTOR, code="GYM1", name="Fitness", capacity=10, hourly_cents=2000)
    equipment = gym.add_equipment(
        seeded, ACTOR, room_id=1, code="ROWER", name="Rowers", kind="cardio", quantity=3
    )
    now = datetime(2027, 3, 1, 8, 0)
    gym.set_room_status(seeded, ACTOR, 1, "maintenance", now=now)
    # Returning to service never consults the future-booking guard.
    assert gym.set_room_status(seeded, ACTOR, 1, "available", now=now)["status"] == "available"
    gym.set_equipment_status(seeded, ACTOR, int(equipment["id"]), "maintenance", now=now)  # type: ignore[arg-type]
    assert (
        gym.set_equipment_status(seeded, ACTOR, int(equipment["id"]), "available", now=now)[  # type: ignore[arg-type]
            "status"
        ]
        == "available"
    )
    assert (
        code_of(
            gym.book_room,
            seeded,
            ACTOR,
            room_id=1,
            customer_id=1,
            starts_at="2027-03-02T09:00",
            ends_at="2027-03-02T10:00",
            people=2,
            equipment=["NOPE:1"],
        )
        == "gym_equipment_not_found"
    )
    gym.book_room(
        seeded,
        ACTOR,
        room_id=1,
        customer_id=1,
        starts_at="2027-03-02T09:00",
        ends_at="2027-03-02T10:00",
        people=2,
    )
    assert len(gym.list_bookings(seeded, status="booked")) == 1
    assert gym.list_bookings(seeded, status="completed") == []


def test_picnic_and_clubhouse_status_back_to_available_and_filters(
    seeded: sqlite3.Connection,
) -> None:
    picnic.create_area(
        seeded,
        ACTOR,
        code="BBQ1",
        name="Grill lawn",
        capacity=20,
        grills=2,
        hourly_cents=1500,
        deposit_cents=5000,
    )
    now = datetime(2027, 3, 1, 8, 0)
    picnic.set_area_status(seeded, ACTOR, 1, "closed", now=now)
    assert picnic.set_area_status(seeded, ACTOR, 1, "available", now=now)["status"] == "available"
    picnic.book_area(
        seeded,
        ACTOR,
        area_id=1,
        customer_id=1,
        starts_at="2027-03-02T10:00",
        ends_at="2027-03-02T12:00",
        guests=6,
    )
    assert len(picnic.list_bookings(seeded, status="booked")) == 1
    assert picnic.list_bookings(seeded, status="cancelled") == []

    clubhouse.create_room(
        seeded,
        ACTOR,
        code="HALL1",
        name="Main hall",
        capacity=50,
        hourly_cents=4000,
        deposit_cents=20000,
    )
    clubhouse.set_room_status(seeded, ACTOR, 1, "maintenance", now=now)
    assert (
        clubhouse.set_room_status(seeded, ACTOR, 1, "available", now=now)["status"] == "available"
    )


def test_catering_list_filter(seeded: sqlite3.Connection) -> None:
    catering.create_catering_item(
        seeded, ACTOR, code="COFFEE", name="Coffee", unit="pot", unit_cents=900
    )
    catering.create_catering_item(
        seeded, ACTOR, code="CAKE", name="Cake", unit="slice", unit_cents=450
    )
    catering.set_catering_status(seeded, ACTOR, 2, "discontinued")
    assert [row["code"] for row in catering.list_catering_items(seeded, status="active")] == [
        "COFFEE"
    ]
    assert [row["code"] for row in catering.list_catering_items(seeded, status="discontinued")] == [
        "CAKE"
    ]


def test_ramp_lane_status_between_out_of_service_states(
    seeded: sqlite3.Connection,
) -> None:
    ramp.create_lane(seeded, ACTOR, code="R1", name="North ramp", max_length_cm=900, fee_cents=2500)
    ramp.schedule_slot(
        seeded,
        ACTOR,
        lane_id=1,
        starts_at="2027-03-05T08:00",
        ends_at="2027-03-05T10:00",
        capacity=4,
    )
    # Out of service under a future slot is refused from available...
    assert (
        code_of(
            ramp.set_lane_status,
            seeded,
            ACTOR,
            1,
            "maintenance",
            today="2027-03-01T00:00",
        )
        == "ramp_lane_has_future_slots"
    )
    # Once the slot is in the past the lane can leave service...
    ramp.set_lane_status(seeded, ACTOR, 1, "maintenance", today="2027-03-05T11:00")
    # ...and moving between out-of-service states skips the slot guard,
    # even with the clock wound back before that slot.
    assert (
        ramp.set_lane_status(seeded, ACTOR, 1, "closed", today="2027-03-01T00:00")["status"]
        == "closed"
    )


def test_buoy_maintenance_status_and_report_open_severities(
    conn: sqlite3.Connection,
) -> None:
    _buoy(conn)
    assert buoys.set_buoy_status(conn, ACTOR, 1, "maintenance")["status"] == "maintenance"
    assert buoys.set_buoy_status(conn, ACTOR, 1, "active")["status"] == "active"
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-10",
        severity="critical",
        description="off station",
        today=date(2027, 3, 1),
    )
    report = buoy_work.buoys_report(conn, as_of="2027-03-01")
    assert report["open_defects_by_severity"] == {
        "low": 0,
        "medium": 0,
        "high": 0,
        "critical": 1,
    }


def test_buoy_cancel_unlinked_work_and_reopens_linked_defect(
    conn: sqlite3.Connection,
) -> None:
    _buoy(conn)
    plain = buoy_work.schedule_work(
        conn, ACTOR, buoy_id=1, kind="cleaning", scheduled_on="2027-03-05"
    )
    assert buoy_work.cancel_work(conn, ACTOR, int(plain["id"]))["status"] == "cancelled"  # type: ignore[arg-type]
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-10",
        severity="high",
        description="light out",
        today=date(2027, 3, 1),
    )
    linked = buoy_work.schedule_work(
        conn, ACTOR, buoy_id=1, kind="repair", scheduled_on="2027-03-07", defect_id=1
    )
    assert buoys.get_defect(conn, 1)["status"] == "in_progress"
    buoy_work.cancel_work(conn, ACTOR, int(linked["id"]))  # type: ignore[arg-type]
    assert buoys.get_defect(conn, 1)["status"] == "open"


def test_gym_equipment_from_another_room_refused(seeded: sqlite3.Connection) -> None:
    gym.create_room(seeded, ACTOR, code="GYM1", name="Fitness", capacity=10, hourly_cents=2000)
    gym.create_room(seeded, ACTOR, code="GYM2", name="Studio", capacity=8, hourly_cents=1500)
    gym.add_equipment(seeded, ACTOR, room_id=2, code="MAT", name="Mats", kind="floor", quantity=5)
    assert (
        code_of(
            gym.book_room,
            seeded,
            ACTOR,
            room_id=1,
            customer_id=1,
            starts_at="2027-03-02T09:00",
            ends_at="2027-03-02T10:00",
            people=2,
            equipment=["MAT:1"],
        )
        == "gym_equipment_wrong_room"
    )
