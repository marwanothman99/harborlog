"""Parasailing: timed flight slots and passenger seat bookings.

A slot is one departure of the parasail boat at a fixed time with a
fixed seat capacity and a per-seat price. A booking holds seats on one
slot for a named passenger, optionally tied to a customer record;
walk-up passengers book with no customer. The fare is snapshotted at
booking time (seats times the slot price), so repricing a slot never
rewrites tickets already sold.

Capacity is counted over bookings still holding seats (``booked`` and
``boarded``); cancelling a booking frees its seats at once, and a
booking that does not fit whole is refused whole, never partly made.
Boarding closes when the slot departs. Cancelling a slot cancels
every booking still holding seats on it, since none of them can fly,
and frees the departure time for a replacement slot.

Wind is the safety gate: the crew records the observed wind in knots
on a scheduled slot, and departure is refused while the recorded wind
is over the 25-knot limit. Exactly 25 knots may still fly. A slot
with no wind recorded may depart; the limit bites only on a recorded
reading, so an unrecorded slot is never silently grounded or cleared
by a fabricated figure.
"""

from __future__ import annotations

import sqlite3

from moorwise import booking_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError

SLOT_STATUSES = booking_common.DEPARTURE_STATUSES
BOOKING_STATUSES = booking_common.TICKET_STATUSES
WIND_LIMIT_KNOTS = 25
_DATETIME_FORMAT = booking_common.DATETIME_FORMAT


def schedule_slot(
    conn: sqlite3.Connection,
    actor: str,
    *,
    departs_at: str,
    capacity: int,
    price_cents: int,
) -> dict[str, object]:
    """Schedule one parasail departure.

    There is one boat, so two live slots may not depart at the same
    minute. A cancelled slot holds no departure, so its time may be
    scheduled again.
    """
    departs = parse_datetime(departs_at, "departs_at").strftime(_DATETIME_FORMAT)
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(price_cents, "price_cents")
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn,
            "SELECT id FROM parasail_slots WHERE departs_at = ? " "AND status != 'cancelled'",
            (departs,),
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_parasail_slot",
                f"slot {clash[0]} already departs at {departs}",
            )
        slot_id = store.insert_row(
            conn,
            "INSERT INTO parasail_slots (departs_at, capacity, price_cents, "
            "status, wind_knots, created_at) "
            "VALUES (?, ?, ?, 'scheduled', NULL, ?)",
            (departs, capacity, price_cents, store.utc_now()),
        )
        store.audit(conn, actor, "schedule", "parasail_slot", slot_id, departs)
    return get_slot(conn, slot_id)


_SLOT_SELECT = (
    "SELECT s.*, "
    + booking_common.seat_subqueries("parasail_bookings", "s", revenue=True)
    + "FROM parasail_slots s"
)


def _with_occupancy(slot: dict[str, object]) -> dict[str, object]:
    booking_common.with_seats_available(slot, "seats_booked", occupancy=True)
    wind = slot["wind_knots"]
    slot["over_wind_limit"] = wind is not None and store.as_int(wind) > WIND_LIMIT_KNOTS
    return slot


def get_slot(conn: sqlite3.Connection, slot_id: int) -> dict[str, object]:
    slot = store.fetch_by_id(
        conn, _SLOT_SELECT + " WHERE s.id = ?", slot_id, "slot_id", "parasail_slot"
    )
    return _with_occupancy(slot)


def list_slots(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SLOT_STATUSES))
    slots = store.fetch_all(
        conn,
        _SLOT_SELECT + " WHERE (? = '' OR s.status = ?) " "ORDER BY s.departs_at, s.id LIMIT ?",
        (status, status, limit),
    )
    return [_with_occupancy(slot) for slot in slots]


def set_slot_price(
    conn: sqlite3.Connection, actor: str, slot_id: int, *, price_cents: int
) -> dict[str, object]:
    """Reprice a scheduled slot; sold fares keep their snapshot."""
    validate.require_non_negative(price_cents, "price_cents")
    return booking_common.set_price(
        conn,
        actor,
        get=get_slot,
        table="parasail_slots",
        column="price_cents",
        record_id=slot_id,
        cents=price_cents,
        action="price",
        scheduled_code="parasail_slot_not_scheduled",
        label="parasail slot",
    )


def record_wind(
    conn: sqlite3.Connection, actor: str, slot_id: int, *, wind_knots: int
) -> dict[str, object]:
    """Record the observed wind on a scheduled slot, in knots.

    A later reading replaces the earlier one: conditions at departure
    are what the gate judges, not the worst reading of the day.
    """
    validate.require_non_negative(wind_knots, "wind_knots")
    with store.write_transaction(conn):
        slot = get_slot(conn, slot_id)
        store.require_state(
            slot, "scheduled", "parasail_slot_not_scheduled", "parasail slot", slot_id
        )
        conn.execute(
            "UPDATE parasail_slots SET wind_knots = ? WHERE id = ?",
            (wind_knots, slot_id),
        )
        store.audit(conn, actor, "wind", "parasail_slot", slot_id, f"{wind_knots} knots")
    return get_slot(conn, slot_id)


def depart_slot(conn: sqlite3.Connection, actor: str, slot_id: int) -> dict[str, object]:
    """Depart a scheduled slot, unless the recorded wind is too high.

    The wind reading is re-read inside the write transaction, so the
    figure judged is the latest one on record, not a stale copy.
    """
    with store.write_transaction(conn):
        slot = get_slot(conn, slot_id)
        store.require_state(
            slot,
            "scheduled",
            "invalid_parasail_slot_transition",
            "parasail slot",
            slot_id,
            "departed",
        )
        wind = slot["wind_knots"]
        if wind is not None and store.as_int(wind) > WIND_LIMIT_KNOTS:
            raise StateError(
                "parasail_wind_too_high",
                f"slot {slot_id} wind is {wind} knots, over the "
                f"{WIND_LIMIT_KNOTS}-knot limit; departure refused",
            )
        booking_common.set_status(conn, actor, "parasail_slots", slot_id, "departed", "depart")
    return get_slot(conn, slot_id)


def complete_slot(conn: sqlite3.Connection, actor: str, slot_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_slot,
        table="parasail_slots",
        record_id=slot_id,
        allowed="departed",
        target="completed",
        action="complete",
        code="invalid_parasail_slot_transition",
        label="parasail slot",
    )


def cancel_slot(conn: sqlite3.Connection, actor: str, slot_id: int) -> dict[str, object]:
    """Cancel a scheduled slot and every booking still holding seats."""
    return booking_common.cancel_departure(
        conn,
        actor,
        get=get_slot,
        table="parasail_slots",
        booking_table="parasail_bookings",
        record_id=slot_id,
        code="invalid_parasail_slot_transition",
        label="parasail slot",
        booking_detail="slot cancelled",
    )


def book_seats(
    conn: sqlite3.Connection,
    actor: str,
    *,
    slot_id: int,
    passenger_name: str,
    seats: int = 1,
    customer_id: int = 0,
) -> dict[str, object]:
    """Book seats on a scheduled slot at the slot's current price.

    ``customer_id`` 0 is a walk-up passenger with no customer record.
    The whole booking is refused when the remaining seats cannot hold
    it; a partial booking is never silently made instead.
    """
    clean_name = validate.require_text(passenger_name, "passenger_name")
    validate.require_positive(seats, "seats")
    with store.write_transaction(conn):
        slot = get_slot(conn, slot_id)
        booking_common.check_bookable(
            conn,
            slot,
            booking_table="parasail_bookings",
            parent_id=slot_id,
            seats=seats,
            customer_id=customer_id,
            not_bookable_code="parasail_slot_not_bookable",
            label="parasail slot",
            full_code="parasail_slot_full",
            full_message=f"slot {slot_id} has {{remaining}} seat(s) left, cannot book {{seats}}",
        )
        fare_cents = seats * store.as_int(slot["price_cents"])
        booking_id = store.insert_row(
            conn,
            "INSERT INTO parasail_bookings (slot_id, customer_id, passenger_name, "
            "seats, fare_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'booked', ?)",
            (slot_id, customer_id or None, clean_name, seats, fare_cents, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "book",
            "parasail_booking",
            booking_id,
            f"slot {slot_id} seats {seats} fare {fare_cents}",
        )
    return get_booking(conn, booking_id)


_BOOKING_SELECT = (
    "SELECT b.*, s.departs_at AS departs_at, s.status AS slot_status, "
    "c.name AS customer_name "
    "FROM parasail_bookings b "
    "JOIN parasail_slots s ON s.id = b.slot_id "
    "LEFT JOIN customers c ON c.id = b.customer_id"
)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        _BOOKING_SELECT + " WHERE b.id = ?",
        booking_id,
        "booking_id",
        "parasail_booking",
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    slot_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return store.fetch_all(
        conn,
        _BOOKING_SELECT + " WHERE (? = 0 OR b.slot_id = ?) "
        "AND (? = 0 OR b.customer_id = ?) AND (? = '' OR b.status = ?) "
        "ORDER BY s.departs_at, b.id LIMIT ?",
        (slot_id, slot_id, customer_id, customer_id, status, status, limit),
    )


def board_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the slot departs."""
    return booking_common.board_booking(
        conn,
        actor,
        get=get_booking,
        table="parasail_bookings",
        booking_id=booking_id,
        code="invalid_parasail_booking_transition",
        label="parasail booking",
        parent_status_key="slot_status",
        parent_id_key="slot_id",
        not_boarding_code="parasail_not_boarding",
        not_boarding_message="slot {parent_id} is {parent_status}; boarding is closed",
    )


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Cancel a booked booking, freeing its seats for resale.

    A boarded passenger is already on the boat and cannot cancel.
    """
    return booking_common.cancel_booking(
        conn,
        actor,
        get=get_booking,
        table="parasail_bookings",
        booking_id=booking_id,
        code="invalid_parasail_booking_transition",
        label="parasail booking",
    )


def parasailing_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Slot and booking counts with occupancy and fare revenue.

    Occupancy and revenue cover slots that were not cancelled: a
    cancelled slot offered no seats and its fares were not earned, so
    it counts in neither. ``None`` occupancy when no slot has offered
    capacity yet, never a fabricated zero percent.
    """
    slots_by_status = booking_common.status_counts(conn, "parasail_slots", SLOT_STATUSES)
    bookings_by_status = booking_common.status_counts(conn, "parasail_bookings", BOOKING_STATUSES)
    seats_booked = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(b.seats), 0) FROM parasail_bookings b "
        "JOIN parasail_slots s ON s.id = b.slot_id "
        "WHERE b.status IN ('booked', 'boarded') AND s.status != 'cancelled'",
    )
    seats_boarded = booking_common.boarded_seats(conn, "parasail_bookings")
    capacity_offered = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(capacity), 0) FROM parasail_slots WHERE status != 'cancelled'",
    )
    revenue_cents = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(b.fare_cents), 0) FROM parasail_bookings b "
        "JOIN parasail_slots s ON s.id = b.slot_id "
        "WHERE b.status IN ('booked', 'boarded') AND s.status != 'cancelled'",
    )
    slots_over_wind_limit = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM parasail_slots " "WHERE wind_knots IS NOT NULL AND wind_knots > ?",
        (WIND_LIMIT_KNOTS,),
    )
    return {
        "slots_by_status": slots_by_status,
        "bookings_by_status": bookings_by_status,
        "seats_booked": seats_booked,
        "seats_boarded": seats_boarded,
        "capacity_offered": capacity_offered,
        "occupancy_basis_points": booking_common.occupancy_basis_points(
            seats_booked, capacity_offered
        ),
        "revenue_cents": revenue_cents,
        "slots_over_wind_limit": slots_over_wind_limit,
    }
