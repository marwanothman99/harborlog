"""Marina water taxi: boats, pier-to-pier trips and seat bookings.

A taxi boat has a fixed seat capacity and a fare per seat in integer
USD cents. A trip is one scheduled crossing of one boat from a pickup
pier to a different drop-off pier; it snapshots the boat's capacity and
fare, so repricing or refitting the boat never rewrites a trip already
on sale. A booking holds seats on one trip for a named passenger,
optionally tied to a customer record; walk-up passengers book with no
customer and pay at the pier, so only named bookings can be invoiced.

Capacity is counted over bookings still holding seats (``booked`` and
``boarded``); cancelling frees seats at once and a booking that does
not fit whole is refused whole. A boat cannot be in two places at
once: trips occupy the half-open window from departure for their
duration, touching trips are allowed, and cancelling a trip cancels
every booking still holding seats on it.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import billing, booking_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError

BOAT_STATUSES = ("available", "maintenance", "retired")
TRIP_STATUSES = booking_common.DEPARTURE_STATUSES
BOOKING_STATUSES = booking_common.TICKET_STATUSES
_DATETIME_FORMAT = booking_common.DATETIME_FORMAT
_MAX_DURATION_MINUTES = 240


def add_boat(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    fare_cents: int,
) -> dict[str, object]:
    """Add one taxi boat; codes are unique case-insensitively."""
    clean_code = validate.require_code(code, "code").upper()
    clean_name = validate.require_text(name, "name")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(fare_cents, "fare_cents")
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn, "SELECT id FROM taxi_boats WHERE code = ? COLLATE NOCASE", (clean_code,)
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_taxi_boat_code", f"taxi boat code {clean_code!r} already exists"
            )
        boat_id = store.insert_row(
            conn,
            "INSERT INTO taxi_boats (code, name, capacity, fare_cents, status, "
            "created_at) VALUES (?, ?, ?, ?, 'available', ?)",
            (clean_code, clean_name, capacity, fare_cents, store.utc_now()),
        )
        store.audit(conn, actor, "add", "taxi_boat", boat_id, clean_code)
    return get_boat(conn, boat_id)


def get_boat(conn: sqlite3.Connection, boat_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM taxi_boats WHERE id = ?", boat_id, "boat_id", "taxi_boat"
    )


def list_boats(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOAT_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM taxi_boats WHERE (? = '' OR status = ?) ORDER BY code, id LIMIT ?",
        (status, status, limit),
    )


def set_boat_status(
    conn: sqlite3.Connection,
    actor: str,
    boat_id: int,
    status: str,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """Set a boat's status; out of service is refused under live trips."""
    validate.require_choice(status, "status", BOAT_STATUSES)
    moment = (now or datetime.now()).strftime(_DATETIME_FORMAT)
    with store.write_transaction(conn):
        boat = get_boat(conn, boat_id)
        if status != "available" and boat["status"] == "available":
            live = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM taxi_trips WHERE boat_id = ? "
                "AND status = 'scheduled' AND departs_at >= ?",
                (boat_id, moment),
            )
            if live:
                raise StateError(
                    "taxi_boat_has_trips",
                    f"taxi boat {boat_id} has {live} upcoming trip(s); "
                    "cancel them before taking it out of service",
                )
        conn.execute("UPDATE taxi_boats SET status = ? WHERE id = ?", (status, boat_id))
        store.audit(conn, actor, "status", "taxi_boat", boat_id, status)
    return get_boat(conn, boat_id)


def reprice_boat(
    conn: sqlite3.Connection, actor: str, boat_id: int, fare_cents: int
) -> dict[str, object]:
    """Change the fare per seat for future trips; sold trips keep theirs."""
    validate.require_non_negative(fare_cents, "fare_cents")
    with store.write_transaction(conn):
        get_boat(conn, boat_id)
        conn.execute("UPDATE taxi_boats SET fare_cents = ? WHERE id = ?", (fare_cents, boat_id))
        store.audit(conn, actor, "reprice", "taxi_boat", boat_id, f"fare {fare_cents}")
    return get_boat(conn, boat_id)


def schedule_trip(
    conn: sqlite3.Connection,
    actor: str,
    *,
    boat_id: int,
    from_pier: str,
    to_pier: str,
    departs_at: str,
    duration_minutes: int,
) -> dict[str, object]:
    """Schedule one crossing, snapshotting capacity and fare.

    The boat must be available and free for the whole half-open
    window; a trip departing exactly when the previous one arrives
    is allowed.
    """
    clean_from = validate.require_text(from_pier, "from_pier")
    clean_to = validate.require_text(to_pier, "to_pier")
    if clean_from.casefold() == clean_to.casefold():
        raise ValidationError("taxi_same_pier", "pickup and drop-off piers must be different")
    departs = parse_datetime(departs_at, "departs_at")
    validate.require_positive(duration_minutes, "duration_minutes")
    if duration_minutes > _MAX_DURATION_MINUTES:
        raise ValidationError(
            "taxi_trip_too_long",
            f"duration_minutes must be at most {_MAX_DURATION_MINUTES}",
        )
    arrives = departs + timedelta(minutes=duration_minutes)
    with store.write_transaction(conn):
        boat = get_boat(conn, boat_id)
        store.require_state(boat, "available", "taxi_boat_not_available", "taxi boat", boat_id)
        clash = store.fetch_first(
            conn,
            "SELECT id FROM taxi_trips WHERE boat_id = ? AND status != 'cancelled' "
            "AND departs_at < ? AND arrives_at > ?",
            (
                boat_id,
                arrives.strftime(_DATETIME_FORMAT),
                departs.strftime(_DATETIME_FORMAT),
            ),
        )
        if clash is not None:
            raise ConflictError(
                "taxi_boat_busy",
                f"taxi boat {boat_id} already has trip {clash[0]} in that window",
            )
        trip_id = store.insert_row(
            conn,
            "INSERT INTO taxi_trips (boat_id, from_pier, to_pier, departs_at, "
            "arrives_at, duration_minutes, capacity, fare_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?)",
            (
                boat_id,
                clean_from,
                clean_to,
                departs.strftime(_DATETIME_FORMAT),
                arrives.strftime(_DATETIME_FORMAT),
                duration_minutes,
                store.as_int(boat["capacity"]),
                store.as_int(boat["fare_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "schedule", "taxi_trip", trip_id, f"{clean_from} to {clean_to}")
    return get_trip(conn, trip_id)


_TRIP_SELECT = (
    "SELECT t.*, b.code AS boat_code, b.name AS boat_name, "
    + booking_common.seat_subqueries("taxi_bookings", "t", revenue=True)
    + "FROM taxi_trips t JOIN taxi_boats b ON b.id = t.boat_id"
)


def get_trip(conn: sqlite3.Connection, trip_id: int) -> dict[str, object]:
    trip = store.fetch_by_id(
        conn, _TRIP_SELECT + " WHERE t.id = ?", trip_id, "trip_id", "taxi_trip"
    )
    return booking_common.with_seats_available(trip, "seats_booked", occupancy=True)


def list_trips(
    conn: sqlite3.Connection,
    *,
    boat_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", TRIP_STATUSES))
    trips = store.fetch_all(
        conn,
        _TRIP_SELECT + " WHERE (? = 0 OR t.boat_id = ?) AND (? = '' OR t.status = ?) "
        "ORDER BY t.departs_at, t.id LIMIT ?",
        (boat_id, boat_id, status, status, limit),
    )
    return [
        booking_common.with_seats_available(trip, "seats_booked", occupancy=True) for trip in trips
    ]


def depart_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_trip,
        table="taxi_trips",
        record_id=trip_id,
        allowed="scheduled",
        target="departed",
        action="depart",
        code="invalid_taxi_trip_transition",
        label="taxi trip",
    )


def complete_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_trip,
        table="taxi_trips",
        record_id=trip_id,
        allowed="departed",
        target="completed",
        action="complete",
        code="invalid_taxi_trip_transition",
        label="taxi trip",
    )


def cancel_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    """Cancel a scheduled trip and every booking still holding seats."""
    return booking_common.cancel_departure(
        conn,
        actor,
        get=get_trip,
        table="taxi_trips",
        booking_table="taxi_bookings",
        record_id=trip_id,
        code="invalid_taxi_trip_transition",
        label="taxi trip",
        booking_detail="trip cancelled",
    )


def book_seats(
    conn: sqlite3.Connection,
    actor: str,
    *,
    trip_id: int,
    passenger_name: str,
    seats: int = 1,
    customer_id: int = 0,
) -> dict[str, object]:
    """Book seats at the trip's snapshotted fare.

    ``customer_id`` 0 is a walk-up passenger. The whole booking is
    refused when the remaining seats cannot hold it.
    """
    clean_name = validate.require_text(passenger_name, "passenger_name")
    validate.require_positive(seats, "seats")
    with store.write_transaction(conn):
        trip = get_trip(conn, trip_id)
        booking_common.check_bookable(
            conn,
            trip,
            booking_table="taxi_bookings",
            parent_id=trip_id,
            seats=seats,
            customer_id=customer_id,
            not_bookable_code="taxi_trip_not_bookable",
            label="taxi trip",
            full_code="taxi_trip_full",
            full_message=f"trip {trip_id} has {{remaining}} seat(s) left, cannot book {{seats}}",
        )
        fare = seats * store.as_int(trip["fare_cents"])
        booking_id = store.insert_row(
            conn,
            "INSERT INTO taxi_bookings (trip_id, customer_id, passenger_name, "
            "seats, fare_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'booked', ?)",
            (trip_id, customer_id or None, clean_name, seats, fare, store.utc_now()),
        )
        store.audit(
            conn, actor, "book", "taxi_booking", booking_id, f"trip {trip_id} seats {seats}"
        )
    return get_booking(conn, booking_id)


_BOOKING_SELECT = (
    "SELECT bk.*, t.from_pier AS from_pier, t.to_pier AS to_pier, "
    "t.departs_at AS departs_at, t.status AS trip_status, "
    "t.fare_cents AS fare_per_seat_cents, bk.invoice_id AS invoiced_invoice_id, "
    "c.name AS customer_name "
    "FROM taxi_bookings bk "
    "JOIN taxi_trips t ON t.id = bk.trip_id "
    "LEFT JOIN customers c ON c.id = bk.customer_id"
)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _BOOKING_SELECT + " WHERE bk.id = ?", booking_id, "booking_id", "taxi_booking"
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    trip_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return store.fetch_all(
        conn,
        _BOOKING_SELECT + " WHERE (? = 0 OR bk.trip_id = ?) AND (? = 0 OR bk.customer_id = ?) "
        "AND (? = '' OR bk.status = ?) ORDER BY t.departs_at, bk.id LIMIT ?",
        (trip_id, trip_id, customer_id, customer_id, status, status, limit),
    )


def board_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the trip departs."""
    return booking_common.board_booking(
        conn,
        actor,
        get=get_booking,
        table="taxi_bookings",
        booking_id=booking_id,
        code="invalid_taxi_booking_transition",
        label="taxi booking",
        parent_status_key="trip_status",
        parent_id_key="trip_id",
        not_boarding_code="taxi_not_boarding",
        not_boarding_message="trip {parent_id} is {parent_status}; boarding is closed",
    )


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Cancel a booked booking, freeing its seats for resale."""
    return booking_common.cancel_booking(
        conn,
        actor,
        get=get_booking,
        table="taxi_bookings",
        booking_id=booking_id,
        code="invalid_taxi_booking_transition",
        label="taxi booking",
    )


def invoice_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, *, due_date: str
) -> dict[str, object]:
    """Invoice one named booking once at its snapshotted fare total."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["status"] == "cancelled":
            raise StateError("taxi_booking_cancelled", f"taxi booking {booking_id} is cancelled")
        store.require_not_invoiced(
            booking, "taxi_booking_already_invoiced", "taxi booking", booking_id
        )
        if booking["customer_id"] is None:
            raise StateError(
                "taxi_booking_has_no_customer",
                f"taxi booking {booking_id} is a walk-up with no customer to invoice",
            )
        fare = store.as_int(booking["fare_cents"])
        if fare == 0:
            raise StateError("no_taxi_fare", f"taxi booking {booking_id} has a zero fare")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Water taxi {booking['from_pier']} to {booking['to_pier']} "
                    f"{booking['departs_at']}",
                    store.as_int(booking["seats"]),
                    store.as_int(booking["fare_per_seat_cents"]),
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE taxi_bookings SET invoice_id = ? WHERE id = ?", (invoice_id, booking_id)
        )
        store.audit(conn, actor, "invoice", "taxi_booking", booking_id, f"invoice {invoice_id}")
    return get_booking(conn, booking_id)


def taxi_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Boat, trip and booking counts with occupancy and fare revenue.

    Occupancy is held seats over the capacity of trips that were not
    cancelled; ``None`` when no trip has offered capacity yet.
    """
    boats_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM taxi_boats GROUP BY status", BOAT_STATUSES
    )
    trips_by_status = booking_common.status_counts(conn, "taxi_trips", TRIP_STATUSES)
    bookings_by_status = booking_common.status_counts(conn, "taxi_bookings", BOOKING_STATUSES)
    held = booking_common.held_totals(conn, "taxi_bookings")
    capacity_offered = store.fetch_count(
        conn, "SELECT COALESCE(SUM(capacity), 0) FROM taxi_trips WHERE status != 'cancelled'"
    )
    invoiced = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(fare_cents), 0) FROM taxi_bookings WHERE invoice_id IS NOT NULL",
    )
    return {
        "boats_by_status": boats_by_status,
        "trips_by_status": trips_by_status,
        "bookings_by_status": bookings_by_status,
        "seats_booked": store.as_int(held["seats_sold"]),
        "seats_boarded": booking_common.boarded_seats(conn, "taxi_bookings"),
        "capacity_offered": capacity_offered,
        "occupancy_basis_points": booking_common.occupancy_basis_points(
            store.as_int(held["seats_sold"]), capacity_offered
        ),
        "revenue_cents": store.as_int(held["revenue_cents"]),
        "invoiced_cents": invoiced,
    }
