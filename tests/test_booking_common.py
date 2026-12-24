"""Direct tests for the shared booking mechanics in ``booking_common``."""

import sqlite3
from datetime import datetime, timedelta

import pytest

from harborlog import booking_common, store
from harborlog.errors import ConflictError, StateError, ValidationError
from tests.conftest import ACTOR

RUN_SELECT = "SELECT r.* FROM shuttle_runs r "


def add_run(conn: sqlite3.Connection, *, capacity: int = 8, status: str = "scheduled") -> int:
    cursor = conn.execute(
        "INSERT INTO shuttle_runs (route, departs_at, capacity, status, created_at) "
        "VALUES ('Airport', '2027-03-01T09:00', ?, ?, '2027-01-01T00:00:00Z')",
        (capacity, status),
    )
    return int(cursor.lastrowid or 0)


def add_booking(
    conn: sqlite3.Connection,
    run_id: int,
    *,
    seats: int = 2,
    status: str = "booked",
    passenger: str = "Ana",
) -> int:
    cursor = conn.execute(
        "INSERT INTO shuttle_bookings (run_id, customer_id, passenger_name, seats, "
        "status, created_at) VALUES (?, NULL, ?, ?, ?, '2027-01-01T00:00:00Z')",
        (run_id, passenger, seats, status),
    )
    return int(cursor.lastrowid or 0)


def get_run(conn: sqlite3.Connection, run_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, RUN_SELECT + "WHERE r.id = ?", run_id, "run_id", "shuttle_run")


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT b.*, r.status AS run_status FROM shuttle_bookings b "
        "JOIN shuttle_runs r ON r.id = b.run_id WHERE b.id = ?",
        booking_id,
        "booking_id",
        "shuttle_booking",
    )


def audit_rows(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for row in conn.execute(
            "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
        ).fetchall()
    ]


def test_occupancy_basis_points_floors_and_none() -> None:
    assert booking_common.occupancy_basis_points(3, 5) == 6000
    assert booking_common.occupancy_basis_points(2, 3) == 6666
    assert booking_common.occupancy_basis_points(0, 8) == 0
    assert booking_common.occupancy_basis_points(0, 0) is None


def test_with_seats_available() -> None:
    row: dict[str, object] = {"capacity": 8, "seats_booked": 3}
    decorated = booking_common.with_seats_available(row, "seats_booked", occupancy=True)
    assert decorated["seats_available"] == 5
    assert decorated["occupancy_basis_points"] == 3750
    plain = booking_common.with_seats_available({"capacity": 8, "held": 8}, "held")
    assert plain["seats_available"] == 0
    assert "occupancy_basis_points" not in plain


def test_seat_subqueries_count_held_boarded_and_revenue(conn: sqlite3.Connection) -> None:
    run_id = add_run(conn)
    add_booking(conn, run_id, seats=2, status="booked")
    add_booking(conn, run_id, seats=3, status="boarded", passenger="Bo")
    add_booking(conn, run_id, seats=4, status="cancelled", passenger="Cy")
    # Shuttle bookings carry no fare; use tour tickets for revenue.
    conn.execute(
        "INSERT INTO tours (code, name, duration_minutes, capacity, price_cents, "
        "created_at) VALUES ('T1', 'Harbour', 90, 20, 2500, '2027-01-01T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO tour_departures (tour_id, departs_at, status, created_at) "
        "VALUES (1, '2027-03-01T18:00', 'scheduled', '2027-01-01T00:00:00Z')"
    )
    for seats, fare, status in ((2, 5000, "booked"), (1, 2500, "boarded"), (5, 12500, "cancelled")):
        conn.execute(
            "INSERT INTO tour_tickets (departure_id, customer_id, passenger_name, "
            "seats, fare_cents, status, created_at) VALUES (1, NULL, 'Ana', ?, ?, ?, "
            "'2027-01-01T00:00:00Z')",
            (seats, fare, status),
        )
    row = store.fetch_all(
        conn,
        "SELECT d.id, "
        + booking_common.seat_subqueries("tour_tickets", "d", revenue=True)
        + "FROM tour_departures d",
    )[0]
    assert row["seats_booked"] == 3
    assert row["seats_boarded"] == 1
    assert row["revenue_cents"] == 7500
    held = store.fetch_all(
        conn,
        "SELECT r.id, "
        + booking_common.seat_subqueries("shuttle_bookings", "r", held_alias="held")
        + "FROM shuttle_runs r",
    )[0]
    assert held["held"] == 5
    assert held["seats_boarded"] == 3


def test_set_status_audits_under_mapped_entity(conn: sqlite3.Connection) -> None:
    run_id = add_run(conn)
    booking_common.set_status(conn, ACTOR, "shuttle_runs", run_id, "departed", "depart")
    assert get_run(conn, run_id)["status"] == "departed"
    assert audit_rows(conn)[-1] == (ACTOR, "depart", "shuttle_run", run_id, "departed")
    with pytest.raises(ValidationError) as caught:
        booking_common.set_status(conn, ACTOR, "customers", 1, "closed", "status")
    assert caught.value.code == "unknown_table"


def test_transition_departure_guard(conn: sqlite3.Connection) -> None:
    run_id = add_run(conn)
    departed = booking_common.transition_departure(
        conn,
        ACTOR,
        get=get_run,
        table="shuttle_runs",
        record_id=run_id,
        allowed="scheduled",
        target="departed",
        action="depart",
        code="invalid_shuttle_run_transition",
        label="shuttle_run",
    )
    assert departed["status"] == "departed"
    with pytest.raises(StateError) as caught:
        booking_common.transition_departure(
            conn,
            ACTOR,
            get=get_run,
            table="shuttle_runs",
            record_id=run_id,
            allowed="scheduled",
            target="departed",
            action="depart",
            code="invalid_shuttle_run_transition",
            label="shuttle_run",
        )
    assert caught.value.code == "invalid_shuttle_run_transition"


def test_cancel_departure_cancels_held_and_audits_in_order(conn: sqlite3.Connection) -> None:
    run_id = add_run(conn)
    first = add_booking(conn, run_id, status="booked")
    second = add_booking(conn, run_id, status="boarded", passenger="Bo")
    already = add_booking(conn, run_id, status="cancelled", passenger="Cy")
    cancelled = booking_common.cancel_departure(
        conn,
        ACTOR,
        get=get_run,
        table="shuttle_runs",
        booking_table="shuttle_bookings",
        record_id=run_id,
        code="invalid_shuttle_run_transition",
        label="shuttle_run",
        booking_detail="run cancelled",
    )
    assert cancelled["status"] == "cancelled"
    statuses = {
        row[0]: row[1]
        for row in conn.execute("SELECT id, status FROM shuttle_bookings ORDER BY id")
    }
    assert statuses == {first: "cancelled", second: "cancelled", already: "cancelled"}
    # Held bookings audited one by one before the departure itself; the
    # already-cancelled booking is not audited again.
    assert audit_rows(conn) == [
        (ACTOR, "cancel", "shuttle_booking", first, "run cancelled"),
        (ACTOR, "cancel", "shuttle_booking", second, "run cancelled"),
        (ACTOR, "cancel", "shuttle_run", run_id, "cancelled"),
    ]
    with pytest.raises(StateError) as caught:
        booking_common.cancel_departure(
            conn,
            ACTOR,
            get=get_run,
            table="shuttle_runs",
            booking_table="shuttle_bookings",
            record_id=run_id,
            code="invalid_shuttle_run_transition",
            label="shuttle_run",
            booking_detail="run cancelled",
        )
    assert caught.value.code == "invalid_shuttle_run_transition"


def test_require_active_customer_walk_up(seeded: sqlite3.Connection) -> None:
    booking_common.require_active_customer(seeded, 0)
    booking_common.require_active_customer(seeded, 1)
    seeded.execute("UPDATE customers SET status = 'suspended' WHERE id = 1")
    with pytest.raises(StateError) as caught:
        booking_common.require_active_customer(seeded, 1)
    assert caught.value.code == "customer_not_active"


def test_check_bookable_capacity_and_gates(seeded: sqlite3.Connection) -> None:
    run_id = add_run(seeded, capacity=5)
    add_booking(seeded, run_id, seats=3, status="booked")
    add_booking(seeded, run_id, seats=4, status="cancelled", passenger="Bo")
    parent = get_run(seeded, run_id)

    def check(seats: int, customer_id: int = 0) -> None:
        booking_common.check_bookable(
            seeded,
            parent,
            booking_table="shuttle_bookings",
            parent_id=run_id,
            seats=seats,
            customer_id=customer_id,
            not_bookable_code="shuttle_run_not_bookable",
            label="shuttle_run",
            full_code="shuttle_run_full",
            full_message="{remaining} left, cannot book {seats}",
        )

    check(2)  # exact fill fits; cancelled seats are free again
    with pytest.raises(ConflictError) as caught:
        check(3)
    assert caught.value.code == "shuttle_run_full"
    assert caught.value.message == "2 left, cannot book 3"
    seeded.execute("UPDATE customers SET status = 'closed' WHERE id = 1")
    with pytest.raises(StateError) as caught:
        check(1, customer_id=1)
    assert caught.value.code == "customer_not_active"
    departed = {**parent, "status": "departed"}
    with pytest.raises(StateError) as caught:
        booking_common.check_bookable(
            seeded,
            departed,
            booking_table="shuttle_bookings",
            parent_id=run_id,
            seats=1,
            customer_id=0,
            not_bookable_code="shuttle_run_not_bookable",
            label="shuttle_run",
            full_code="shuttle_run_full",
            full_message="{remaining} left",
        )
    assert caught.value.code == "shuttle_run_not_bookable"


def test_board_and_cancel_booking(conn: sqlite3.Connection) -> None:
    run_id = add_run(conn)
    booking_id = add_booking(conn, run_id)
    boarded = booking_common.board_booking(
        conn,
        ACTOR,
        get=get_booking,
        table="shuttle_bookings",
        booking_id=booking_id,
        code="invalid_shuttle_booking_transition",
        label="shuttle_booking",
        parent_status_key="run_status",
        parent_id_key="run_id",
        not_boarding_code="shuttle_not_boarding",
        not_boarding_message="run {parent_id} is {parent_status}",
    )
    assert boarded["status"] == "boarded"
    # A boarded passenger cannot cancel.
    with pytest.raises(StateError) as caught:
        booking_common.cancel_booking(
            conn,
            ACTOR,
            get=get_booking,
            table="shuttle_bookings",
            booking_id=booking_id,
            code="invalid_shuttle_booking_transition",
            label="shuttle_booking",
        )
    assert caught.value.code == "invalid_shuttle_booking_transition"
    # Boarding closes at departure.
    late_id = add_booking(conn, run_id, passenger="Bo")
    conn.execute("UPDATE shuttle_runs SET status = 'departed' WHERE id = ?", (run_id,))
    with pytest.raises(StateError) as caught:
        booking_common.board_booking(
            conn,
            ACTOR,
            get=get_booking,
            table="shuttle_bookings",
            booking_id=late_id,
            code="invalid_shuttle_booking_transition",
            label="shuttle_booking",
            parent_status_key="run_status",
            parent_id_key="run_id",
            not_boarding_code="shuttle_not_boarding",
            not_boarding_message="run {parent_id} is {parent_status}",
        )
    assert caught.value.code == "shuttle_not_boarding"
    assert caught.value.message == f"run {run_id} is departed"
    cancelled = booking_common.cancel_booking(
        conn,
        ACTOR,
        get=get_booking,
        table="shuttle_bookings",
        booking_id=late_id,
        code="invalid_shuttle_booking_transition",
        label="shuttle_booking",
    )
    assert cancelled["status"] == "cancelled"


def test_report_totals_and_allowlist(conn: sqlite3.Connection) -> None:
    run_id = add_run(conn)
    add_booking(conn, run_id, seats=2, status="booked")
    add_booking(conn, run_id, seats=3, status="boarded", passenger="Bo")
    add_booking(conn, run_id, seats=4, status="cancelled", passenger="Cy")
    assert booking_common.status_counts(
        conn, "shuttle_bookings", booking_common.TICKET_STATUSES
    ) == {"booked": 1, "boarded": 1, "cancelled": 1}
    assert booking_common.boarded_seats(conn, "shuttle_bookings") == 3
    totals = booking_common.held_totals(conn, "tour_tickets")
    assert totals == {"seats_sold": 0, "revenue_cents": 0}
    for call in (
        lambda: booking_common.status_counts(conn, "customers", ("active",)),
        lambda: booking_common.boarded_seats(conn, "customers"),
        lambda: booking_common.held_totals(conn, "customers"),
        lambda: booking_common.require_unique_code(conn, "customers", "X", "dup", "{code}"),
        lambda: booking_common.monthly_revenue(conn, "customers", coalesce=True),
    ):
        with pytest.raises(ValidationError) as caught:
            call()
        assert caught.value.code == "unknown_table"


def test_require_unique_code(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO tours (code, name, duration_minutes, capacity, price_cents, "
        "created_at) VALUES ('T1', 'Harbour', 90, 20, 2500, '2027-01-01T00:00:00Z')"
    )
    booking_common.require_unique_code(conn, "tours", "T2", "duplicate_tour_code", "code {code}")
    with pytest.raises(ConflictError) as caught:
        booking_common.require_unique_code(
            conn, "tours", "T1", "duplicate_tour_code", "code {code} exists"
        )
    assert caught.value.code == "duplicate_tour_code"
    assert caught.value.message == "code T1 exists"


def test_set_price_and_scheduled_gate(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO tours (code, name, duration_minutes, capacity, price_cents, "
        "created_at) VALUES ('T1', 'Harbour', 90, 20, 2500, '2027-01-01T00:00:00Z')"
    )

    def get_tour(c: sqlite3.Connection, tour_id: int) -> dict[str, object]:
        return store.fetch_by_id(c, "SELECT * FROM tours WHERE id = ?", tour_id, "tour_id", "tour")

    repriced = booking_common.set_price(
        conn,
        ACTOR,
        get=get_tour,
        table="tours",
        column="price_cents",
        record_id=1,
        cents=3000,
        action="price",
    )
    assert repriced["price_cents"] == 3000
    assert audit_rows(conn)[-1] == (ACTOR, "price", "tour", 1, "3000")
    with pytest.raises(ValidationError) as caught:
        booking_common.set_price(
            conn,
            ACTOR,
            get=get_tour,
            table="tours",
            column="capacity",
            record_id=1,
            cents=30,
            action="price",
        )
    assert caught.value.code == "unknown_table"
    # Parasail slots may only be repriced while scheduled.
    conn.execute(
        "INSERT INTO parasail_slots (departs_at, capacity, price_cents, status, "
        "created_at) VALUES ('2027-03-01T10:00', 6, 4500, 'departed', "
        "'2027-01-01T00:00:00Z')"
    )

    def get_slot(c: sqlite3.Connection, slot_id: int) -> dict[str, object]:
        return store.fetch_by_id(
            c, "SELECT * FROM parasail_slots WHERE id = ?", slot_id, "slot_id", "parasail_slot"
        )

    with pytest.raises(StateError) as caught:
        booking_common.set_price(
            conn,
            ACTOR,
            get=get_slot,
            table="parasail_slots",
            column="price_cents",
            record_id=1,
            cents=5000,
            action="price",
            scheduled_code="parasail_slot_not_scheduled",
            label="parasail_slot",
        )
    assert caught.value.code == "parasail_slot_not_scheduled"
    assert get_slot(conn, 1)["price_cents"] == 4500


def test_window_helpers() -> None:
    start, end = booking_common.parse_window(
        "2027-03-01T09:00",
        "2027-03-01T10:30",
        maximum=timedelta(hours=12),
        interval_code="invalid_interval",
        interval_message="ends before starts",
        too_long_code="window_too_long",
        too_long_message="over 12h",
    )
    assert booking_common.billable_hours(start, end) == 2
    assert booking_common.billable_hours(start, start + timedelta(minutes=60)) == 1
    assert booking_common.billable_hours(start, start + timedelta(minutes=61)) == 2
    for starts, ends, code in (
        ("2027-03-01T10:00", "2027-03-01T10:00", "invalid_interval"),
        ("2027-03-01T10:00", "2027-03-01T09:00", "invalid_interval"),
        ("2027-03-01T09:00", "2027-03-01T21:01", "window_too_long"),
        ("2027-03-01 09:00", "2027-03-01T10:00", "invalid_datetime"),
    ):
        with pytest.raises(ValidationError) as caught:
            booking_common.parse_window(
                starts,
                ends,
                maximum=timedelta(hours=12),
                interval_code="invalid_interval",
                interval_message="ends before starts",
                too_long_code="window_too_long",
                too_long_message="over 12h",
            )
        assert caught.value.code == code
    booking_common.require_guests_fit(6, 6, "too many")
    with pytest.raises(ValidationError) as caught:
        booking_common.require_guests_fit(7, 6, "too many")
    assert caught.value.code == "guests_exceed_capacity"


def add_charter(conn: sqlite3.Connection, **overrides: object) -> int:
    values: dict[str, object] = {
        "boat_id": 1,
        "customer_id": 1,
        "starts_at": "2027-03-01T09:00",
        "ends_at": "2027-03-01T11:00",
        "status": "booked",
        "invoiced_invoice_id": None,
    }
    values.update(overrides)
    conn.execute(
        "INSERT OR IGNORE INTO charter_boats (id, vessel_id, hourly_cents, "
        "max_guests, captain_required, status, created_at) VALUES "
        "(1, 1, 15000, 6, 0, 'available', '2027-01-01T00:00:00Z')"
    )
    cursor = conn.execute(
        "INSERT INTO charter_bookings (boat_id, customer_id, starts_at, ends_at, "
        "guests, captain_name, status, quoted_cents, invoiced_invoice_id, "
        "created_at) VALUES (?, ?, ?, ?, 4, '', ?, 30000, ?, '2027-01-01T00:00:00Z')",
        (
            values["boat_id"],
            values["customer_id"],
            values["starts_at"],
            values["ends_at"],
            values["status"],
            values["invoiced_invoice_id"],
        ),
    )
    return int(cursor.lastrowid or 0)


def test_require_window_free_half_open(seeded: sqlite3.Connection) -> None:
    add_charter(seeded)
    # Touching windows do not clash.
    booking_common.require_window_free(
        seeded,
        table="charter_bookings",
        parent_key="boat_id",
        parent_id=1,
        starts_at="2027-03-01T11:00",
        ends_at="2027-03-01T12:00",
        code="charter_overlap",
        message="clash {clash}",
    )
    with pytest.raises(ConflictError) as caught:
        booking_common.require_window_free(
            seeded,
            table="charter_bookings",
            parent_key="boat_id",
            parent_id=1,
            starts_at="2027-03-01T10:59",
            ends_at="2027-03-01T12:00",
            code="charter_overlap",
            message="clash {clash}",
        )
    assert caught.value.code == "charter_overlap"
    assert caught.value.message == "clash 1"
    with pytest.raises(ValidationError) as caught:
        booking_common.require_window_free(
            seeded,
            table="charter_bookings",
            parent_key="customer_id",
            parent_id=1,
            starts_at="2027-03-01T12:00",
            ends_at="2027-03-01T13:00",
            code="charter_overlap",
            message="clash {clash}",
        )
    assert caught.value.code == "unknown_table"


def test_require_no_future_bookings(seeded: sqlite3.Connection) -> None:
    add_charter(seeded)
    add_charter(
        seeded, starts_at="2027-02-01T09:00", ends_at="2027-02-01T11:00", status="cancelled"
    )
    booking_common.require_no_future_bookings(
        seeded,
        table="charter_bookings",
        parent_key="boat_id",
        parent_id=1,
        now=datetime(2027, 3, 1, 11, 0),
        code="boat_has_future_bookings",
        message="{count} future",
    )
    with pytest.raises(StateError) as caught:
        booking_common.require_no_future_bookings(
            seeded,
            table="charter_bookings",
            parent_key="boat_id",
            parent_id=1,
            now=datetime(2027, 3, 1, 10, 59),
            code="boat_has_future_bookings",
            message="{count} future booking(s)",
        )
    assert caught.value.code == "boat_has_future_bookings"
    assert caught.value.message == "1 future booking(s)"
    with pytest.raises(ValidationError) as caught:
        booking_common.require_no_future_bookings(
            seeded,
            table="event_bookings",
            parent_key="boat_id",
            parent_id=1,
            now=None,
            code="x",
            message="x",
        )
    assert caught.value.code == "unknown_table"


def test_monthly_revenue(seeded: sqlite3.Connection) -> None:
    assert booking_common.monthly_revenue(seeded, "charter_bookings", coalesce=True) == []
    seeded.execute(
        "INSERT INTO invoices (customer_id, due_date, status, created_at) "
        "VALUES (1, '2027-03-15', 'issued', '2027-01-01T00:00:00Z')"
    )
    seeded.execute(
        "INSERT INTO invoice_lines (invoice_id, description, quantity, unit_cents) "
        "VALUES (1, 'Charter', 2, 15000)"
    )
    add_charter(seeded, invoiced_invoice_id=1)
    add_charter(seeded, starts_at="2027-04-01T09:00", ends_at="2027-04-01T11:00")
    rows = booking_common.monthly_revenue(seeded, "charter_bookings", coalesce=False)
    assert rows == [{"month": "2027-03", "revenue_cents": 30000}]
