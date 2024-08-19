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

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ferry_routes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ferry_trips (
    id INTEGER PRIMARY KEY,
    route_id INTEGER NOT NULL REFERENCES ferry_routes(id),
    departs_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    created_at TEXT NOT NULL,
    UNIQUE (route_id, departs_at)
);
CREATE TABLE IF NOT EXISTS ferry_tickets (
    id INTEGER PRIMARY KEY,
    trip_id INTEGER NOT NULL REFERENCES ferry_trips(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ferry_trips_route_time
    ON ferry_trips (route_id, status, departs_at);
CREATE INDEX IF NOT EXISTS ferry_tickets_trip_status
    ON ferry_tickets (trip_id, status);
CREATE INDEX IF NOT EXISTS ferry_tickets_customer
    ON ferry_tickets (customer_id, status);
"""

TRIP_STATUSES = ("scheduled", "departed", "cancelled", "completed")
TICKET_STATUSES = ("booked", "boarded", "cancelled")
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"
# Tickets in 'booked'/'boarded' still hold seats against trip capacity
# and still count as revenue; a cancelled ticket holds and earns nothing.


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
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM ferry_routes WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_ferry_route_code",
                "code {clean_code} already exists in ferry_routes",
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
    with store.write_transaction(conn):
        get_route(conn, route_id)
        conn.execute(
            "UPDATE ferry_routes SET fare_cents = ? WHERE id = ?",
            (fare_cents, route_id),
        )
        store.audit(conn, actor, "fare", "ferry_route", route_id, str(fare_cents))
    return get_route(conn, route_id)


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
    "(SELECT COALESCE(SUM(seats), 0) FROM ferry_tickets "
    "WHERE trip_id = t.id AND status IN ('booked', 'boarded')) AS seats_sold, "
    "(SELECT COALESCE(SUM(seats), 0) FROM ferry_tickets "
    "WHERE trip_id = t.id AND status = 'boarded') AS seats_boarded, "
    "(SELECT COALESCE(SUM(fare_cents), 0) FROM ferry_tickets "
    "WHERE trip_id = t.id AND status IN ('booked', 'boarded')) AS revenue_cents "
    "FROM ferry_trips t JOIN ferry_routes r ON r.id = t.route_id"
)


def _with_seats_available(trip: dict[str, object]) -> dict[str, object]:
    trip["seats_available"] = store.as_int(trip["capacity"]) - store.as_int(trip["seats_sold"])
    return trip


def get_trip(conn: sqlite3.Connection, trip_id: int) -> dict[str, object]:
    trip = store.fetch_by_id(
        conn, _TRIP_SELECT + " WHERE t.id = ?", trip_id, "trip_id", "ferry_trip"
    )
    return _with_seats_available(trip)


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
    return [_with_seats_available(trip) for trip in trips]


def _set_trip_status(
    conn: sqlite3.Connection, actor: str, trip_id: int, status: str, action: str
) -> None:
    # store.set_status's allowlist does not cover this table yet.
    conn.execute("UPDATE ferry_trips SET status = ? WHERE id = ?", (status, trip_id))
    store.audit(conn, actor, action, "ferry_trip", trip_id, status)


def depart_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        trip = get_trip(conn, trip_id)
        store.require_state(
            trip,
            "scheduled",
            "invalid_ferry_trip_transition",
            "ferry trip",
            trip_id,
            "departed",
        )
        _set_trip_status(conn, actor, trip_id, "departed", "depart")
    return get_trip(conn, trip_id)


def complete_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        trip = get_trip(conn, trip_id)
        store.require_state(
            trip,
            "departed",
            "invalid_ferry_trip_transition",
            "ferry trip",
            trip_id,
            "completed",
        )
        _set_trip_status(conn, actor, trip_id, "completed", "complete")
    return get_trip(conn, trip_id)


def cancel_trip(conn: sqlite3.Connection, actor: str, trip_id: int) -> dict[str, object]:
    """Cancel a scheduled trip and every ticket still holding seats."""
    with store.write_transaction(conn):
        trip = get_trip(conn, trip_id)
        store.require_state(
            trip,
            "scheduled",
            "invalid_ferry_trip_transition",
            "ferry trip",
            trip_id,
            "cancelled",
        )
        held = store.fetch_all(
            conn,
            "SELECT id FROM ferry_tickets WHERE trip_id = ? "
            "AND status IN ('booked', 'boarded') ORDER BY id",
            (trip_id,),
        )
        conn.execute(
            "UPDATE ferry_tickets SET status = 'cancelled' "
            "WHERE trip_id = ? AND status IN ('booked', 'boarded')",
            (trip_id,),
        )
        for ticket in held:
            store.audit(
                conn,
                actor,
                "cancel",
                "ferry_ticket",
                store.as_int(ticket["id"]),
                "trip cancelled",
            )
        _set_trip_status(conn, actor, trip_id, "cancelled", "cancel")
    return get_trip(conn, trip_id)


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
        store.require_state(trip, "scheduled", "ferry_trip_not_bookable", "ferry trip", trip_id)
        if customer_id:
            customer = get_customer(conn, customer_id)
            store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        # Re-read the seat count inside the lock: get_trip above is the
        # same transaction, but the aggregate is the capacity authority.
        sold = store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(seats), 0) FROM ferry_tickets "
            "WHERE trip_id = ? AND status IN ('booked', 'boarded')",
            (trip_id,),
        )
        capacity = store.as_int(trip["capacity"])
        if sold + seats > capacity:
            raise ConflictError(
                "ferry_trip_full",
                "trip {trip_id} has {capacity - sold} seat(s) left, " "cannot book {seats}",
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


def _set_ticket_status(
    conn: sqlite3.Connection, actor: str, ticket_id: int, status: str, action: str
) -> None:
    # store.set_status's allowlist does not cover this table yet.
    conn.execute("UPDATE ferry_tickets SET status = ? WHERE id = ?", (status, ticket_id))
    store.audit(conn, actor, action, "ferry_ticket", ticket_id, status)


def board_ticket(conn: sqlite3.Connection, actor: str, ticket_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the trip departs."""
    with store.write_transaction(conn):
        ticket = get_ticket(conn, ticket_id)
        store.require_state(
            ticket,
            "booked",
            "invalid_ferry_ticket_transition",
            "ferry ticket",
            ticket_id,
            "boarded",
        )
        if ticket["trip_status"] != "scheduled":
            raise StateError(
                "ferry_trip_not_boarding",
                "trip {ticket['trip_id']} is {ticket['trip_status']}; " "boarding is closed",
            )
        _set_ticket_status(conn, actor, ticket_id, "boarded", "board")
    return get_ticket(conn, ticket_id)


def cancel_ticket(conn: sqlite3.Connection, actor: str, ticket_id: int) -> dict[str, object]:
    """Cancel a booked ticket, freeing its seats for resale."""
    with store.write_transaction(conn):
        ticket = get_ticket(conn, ticket_id)
        store.require_state(
            ticket,
            "booked",
            "invalid_ferry_ticket_transition",
            "ferry ticket",
            ticket_id,
            "cancelled",
        )
        _set_ticket_status(conn, actor, ticket_id, "cancelled", "cancel")
    return get_ticket(conn, ticket_id)


def ferry_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Counts, seats, and revenue; cancelled tickets earn nothing."""
    trips_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM ferry_trips GROUP BY status", TRIP_STATUSES
    )
    tickets_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM ferry_tickets GROUP BY status",
        TICKET_STATUSES,
    )
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(seats), 0) AS seats_sold, "
        "COALESCE(SUM(fare_cents), 0) AS revenue_cents FROM ferry_tickets "
        "WHERE status IN ('booked', 'boarded')",
    )[0]
    seats_boarded = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(seats), 0) FROM ferry_tickets " "WHERE status = 'boarded'",
    )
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
        "occupancy_basis_points": (
            seats_sold * 10000 // capacity_offered if capacity_offered else None
        ),
        "by_route": by_route,
    }
