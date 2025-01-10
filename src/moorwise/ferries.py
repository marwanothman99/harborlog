"""Harbour ferry: routes, scheduled trips, and seat tickets.

A route fixes the crossing (origin, destination), the vessel capacity in
seats, and the per-seat fare. A trip is one scheduled departure on a
route; a ticket books seats on one trip and snapshots the fare total at
booking time, so repricing a route never rewrites tickets already sold.

Capacity is counted over tickets still holding seats (``booked`` and
``boarded``); cancelling a ticket frees its seats at once. Boarding
closes when the trip departs. Cancelling a trip cancels every ticket
still holding seats on it, since none of them can travel.
"""

from __future__ import annotations

import sqlite3

from moorwise import booking_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, ValidationError

TRIP_STATUSES = booking_common.DEPARTURE_STATUSES
TICKET_STATUSES = booking_common.TICKET_STATUSES
_DATETIME_FORMAT = booking_common.DATETIME_FORMAT


def create_route(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    origin: str,
    destination: str,
    capacity: int,
    fare_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_origin = validate.require_text(origin, "origin")
    clean_destination = validate.require_text(destination, "destination")
    if clean_origin.casefold() == clean_destination.casefold():
        raise ValidationError(
            "same_origin_destination",
            "origin and destination are both {clean_origin!r}",
        )
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(fare_cents, "fare_cents")
    with store.write_transaction(conn):
        booking_common.require_unique_code(
            conn,
            "ferry_routes",
            clean_code,
            "duplicate_ferry_route_code",
            "code {{clean_code}} already exists in ferry_routes",
        )
        route_id = store.insert_row(
            conn,
            "INSERT INTO ferry_routes (code, origin, destination, capacity, "
            "fare_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_origin,
                clean_destination,
                capacity,
                fare_cents,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "ferry_route", route_id, clean_code)
    return get_route(conn, route_id)


def get_route(conn: sqlite3.Connection, route_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM ferry_routes WHERE id = ?",
        route_id,
        "route_id",
        "ferry_route",
    )


def list_routes(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(conn, "SELECT * FROM ferry_routes ORDER BY code LIMIT ?", (limit,))


def set_route_fare(
    conn: sqlite3.Connection, actor: str, route_id: int, fare_cents: int
) -> dict[str, object]:
    """Reprice a route; tickets already sold keep their snapshot fare."""
    validate.require_non_negative(fare_cents, "fare_cents")
    return booking_common.set_price(
        conn,
        actor,
        get=get_route,
        table="ferry_routes",
        column="fare_cents",
        record_id=route_id,
        cents=fare_cents,
        action="fare",
    )


def schedule_trip(
    conn: sqlite3.Connection,
    actor: str,
    *,
    route_id: int,
    departs_at: str,
) -> dict[str, object]:
    departs = parse_datetime(departs_at, "departs_at").strftime(_DATETIME_FORMAT)
    with store.write_transaction(conn):
        route = get_route(conn, route_id)
        clash = store.fetch_first(
            conn,
            "SELECT id FROM ferry_trips WHERE route_id = ? AND departs_at = ?",
            (route_id, departs),
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_ferry_trip",
                "route {route['code']} already has trip {clash[0]} at {departs}",
            )
        trip_id = store.insert_row(
            conn,
            "INSERT INTO ferry_trips (route_id, departs_at, status, created_at) "
            "VALUES (?, ?, 'scheduled', ?)",
            (route_id, departs, store.utc_now()),
        )
        store.audit(conn, actor, "schedule", "ferry_trip", trip_id, f"{route['code']} {departs}")
    return get_trip(conn, trip_id)


_TRIP_SELECT = (
    "SELECT t.*, r.code AS route_code, r.origin AS origin, "
    "r.destination AS destination, r.capacity AS capacity, "
    "r.fare_cents AS route_fare_cents, "
    + booking_common.seat_subqueries("ferry_tickets", "t", held_alias="seats_sold", revenue=True)
    + "FROM ferry_trips t JOIN ferry_routes r ON r.id = t.route_id"
)


def get_trip(conn: sqlite3.Connection, trip_id: int) -> dict[str, object]:
    trip = store.fetch_by_id(
        conn, _TRIP_SELECT + " WHERE t.id = ?", trip_id, "trip_id", "ferry_trip"
    )
    return booking_common.with_seats_available(trip, "seats_sold")


def list_trips(
    conn: sqlite3.Connection,
    *,
    route_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", TRIP_STATUSES))
    trips = store.fetch_all(
        conn,
        _TRIP_SELECT + " WHERE (? = 0 OR t.route_id = ?) AND (? = '' OR t.status = ?) "
        "ORDER BY t.departs_at, t.id LIMIT ?",
        (route_id, route_id, status, status, limit),
    )
    return [booking_common.with_seats_available(trip, "seats_sold") for trip in trips]


def depart_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_trip,
        table="ferry_trips",
        record_id=trip_id,
        allowed="scheduled",
        target="departed",
        action="depart",
        code="invalid_ferry_trip_transition",
        label="ferry trip",
    )


def complete_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_trip,
        table="ferry_trips",
        record_id=trip_id,
        allowed="departed",
        target="completed",
        action="complete",
        code="invalid_ferry_trip_transition",
        label="ferry trip",
    )


def cancel_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    """Cancel a scheduled trip and every ticket still holding seats."""
    return booking_common.cancel_departure(
        conn,
        actor,
        get=get_trip,
        table="ferry_trips",
        booking_table="ferry_tickets",
        record_id=trip_id,
        code="invalid_ferry_trip_transition",
        label="ferry trip",
        booking_detail="trip cancelled",
    )


def book_ticket(
    conn: sqlite3.Connection,
    actor: str,
    *,
    trip_id: int,
    passenger_name: str,
    seats: int = 1,
    customer_id: int = 0,
) -> dict[str, object]:
    """Book seats on a scheduled trip, snapshotting the fare total.

    ``customer_id`` 0 is a walk-up passenger with no customer record.
    The whole booking is refused when the remaining seats cannot hold
    it; a partial booking is never silently made instead.
    """
    clean_name = validate.require_text(passenger_name, "passenger_name")
    validate.require_positive(seats, "seats")
    with store.write_transaction(conn):
        trip = get_trip(conn, trip_id)
        booking_common.check_bookable(
            conn,
            trip,
            booking_table="ferry_tickets",
            parent_id=trip_id,
            seats=seats,
            customer_id=customer_id,
            not_bookable_code="ferry_trip_not_bookable",
            label="ferry trip",
            full_code="ferry_trip_full",
            full_message=(
                "trip {{trip_id}} has {{capacity - sold}} seat(s) left, " "cannot book {{seats}}"
            ),
        )
        fare_cents = seats * store.as_int(trip["route_fare_cents"])
        ticket_id = store.insert_row(
            conn,
            "INSERT INTO ferry_tickets (trip_id, customer_id, passenger_name, "
            "seats, fare_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'booked', ?)",
            (
                trip_id,
                customer_id or None,
                clean_name,
                seats,
                fare_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "ferry_ticket",
            ticket_id,
            "trip {trip_id} seats {seats}",
        )
    return get_ticket(conn, ticket_id)


_TICKET_SELECT = (
    "SELECT tk.*, t.departs_at AS departs_at, t.status AS trip_status, "
    "r.code AS route_code, r.origin AS origin, r.destination AS destination, "
    "c.name AS customer_name FROM ferry_tickets tk "
    "JOIN ferry_trips t ON t.id = tk.trip_id "
    "JOIN ferry_routes r ON r.id = t.route_id "
    "LEFT JOIN customers c ON c.id = tk.customer_id"
)


def get_ticket(conn: sqlite3.Connection, ticket_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        _TICKET_SELECT + " WHERE tk.id = ?",
        ticket_id,
        "ticket_id",
        "ferry_ticket",
    )


def list_tickets(
    conn: sqlite3.Connection,
    *,
    trip_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", TICKET_STATUSES))
    return store.fetch_all(
        conn,
        _TICKET_SELECT + " WHERE (? = 0 OR tk.trip_id = ?) "
        "AND (? = 0 OR tk.customer_id = ?) AND (? = '' OR tk.status = ?) "
        "ORDER BY t.departs_at, tk.id LIMIT ?",
        (trip_id, trip_id, customer_id, customer_id, status, status, limit),
    )


def board_ticket(conn: sqlite3.Connection, actor: str, ticket_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the trip departs."""
    return booking_common.board_booking(
        conn,
        actor,
        get=get_ticket,
        table="ferry_tickets",
        booking_id=ticket_id,
        code="invalid_ferry_ticket_transition",
        label="ferry ticket",
        parent_status_key="trip_status",
        parent_id_key="trip_id",
        not_boarding_code="ferry_trip_not_boarding",
        not_boarding_message=(
            "trip {{ticket['trip_id']}} is {{ticket['trip_status']}}; " "boarding is closed"
        ),
    )


def cancel_ticket(conn: sqlite3.Connection, actor: str, ticket_id: int) -> dict[str, object]:
    """Cancel a booked ticket, freeing its seats for resale."""
    return booking_common.cancel_booking(
        conn,
        actor,
        get=get_ticket,
        table="ferry_tickets",
        booking_id=ticket_id,
        code="invalid_ferry_ticket_transition",
        label="ferry ticket",
    )


def ferry_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Counts, seats, and revenue; cancelled tickets earn nothing."""
    trips_by_status = booking_common.status_counts(conn, "ferry_trips", TRIP_STATUSES)
    tickets_by_status = booking_common.status_counts(conn, "ferry_tickets", TICKET_STATUSES)
    totals = booking_common.held_totals(conn, "ferry_tickets")
    seats_boarded = booking_common.boarded_seats(conn, "ferry_tickets")
    capacity_offered = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(r.capacity), 0) FROM ferry_trips t "
        "JOIN ferry_routes r ON r.id = t.route_id WHERE t.status != 'cancelled'",
    )
    seats_sold = store.as_int(totals["seats_sold"])
    by_route = store.fetch_all(
        conn,
        "SELECT r.code AS route_code, COUNT(DISTINCT t.id) AS trips, "
        "COALESCE(SUM(CASE WHEN tk.status IN ('booked', 'boarded') THEN tk.seats END), 0) "
        "AS seats_sold, "
        "COALESCE(SUM(CASE WHEN tk.status IN ('booked', 'boarded') "
        "THEN tk.fare_cents END), 0) AS revenue_cents "
        "FROM ferry_routes r "
        "LEFT JOIN ferry_trips t ON t.route_id = r.id AND t.status != 'cancelled' "
        "LEFT JOIN ferry_tickets tk ON tk.trip_id = t.id "
        "GROUP BY r.id ORDER BY r.code",
    )
    return {
        "routes": store.fetch_count(conn, "SELECT COUNT(*) FROM ferry_routes"),
        "trips_by_status": trips_by_status,
        "tickets_by_status": tickets_by_status,
        "seats_sold": seats_sold,
        "seats_boarded": seats_boarded,
        "revenue_cents": store.as_int(totals["revenue_cents"]),
        "capacity_offered": capacity_offered,
        "occupancy_basis_points": booking_common.occupancy_basis_points(
            seats_sold, capacity_offered
        ),
        "by_route": by_route,
    }
