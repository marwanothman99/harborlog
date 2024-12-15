"""Harbour tours: guided trips, scheduled departures, and seat tickets.

A tour fixes the running time, the vessel capacity in seats, and the
per-seat price. A departure is one scheduled sailing of a tour; its
return time is derived from the tour duration, and two live departures
of the same tour may not overlap, since one boat runs them. A ticket
books seats on one departure and snapshots the fare total at booking
time, so repricing a tour never rewrites tickets already sold.

Capacity is counted over tickets still holding seats (``booked`` and
``boarded``); cancelling a ticket frees its seats at once. Boarding
closes when the departure sails. Cancelling a departure cancels every
ticket still holding seats on it, since none of them can travel.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tours (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tour_departures (
    id INTEGER PRIMARY KEY,
    tour_id INTEGER NOT NULL REFERENCES tours(id),
    departs_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS tour_departures_live_slot
    ON tour_departures (tour_id, departs_at) WHERE status != 'cancelled';
CREATE TABLE IF NOT EXISTS tour_tickets (
    id INTEGER PRIMARY KEY,
    departure_id INTEGER NOT NULL REFERENCES tour_departures(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tour_departures_tour_time
    ON tour_departures (tour_id, status, departs_at);
CREATE INDEX IF NOT EXISTS tour_tickets_departure_status
    ON tour_tickets (departure_id, status);
CREATE INDEX IF NOT EXISTS tour_tickets_customer
    ON tour_tickets (customer_id, status);
"""

DEPARTURE_STATUSES = ("scheduled", "departed", "cancelled", "completed")
TICKET_STATUSES = ("booked", "boarded", "cancelled")
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def create_tour(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    duration_minutes: int,
    capacity: int,
    price_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    validate.require_positive(duration_minutes, "duration_minutes")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(price_cents, "price_cents")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM tours WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_tour_code",
                f"code {clean_code} already exists in tours",
            )
        tour_id = store.insert_row(
            conn,
            "INSERT INTO tours (code, name, duration_minutes, capacity, "
            "price_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                duration_minutes,
                capacity,
                price_cents,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "tour", tour_id, clean_code)
    return get_tour(conn, tour_id)


def get_tour(conn: sqlite3.Connection, tour_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM tours WHERE id = ?",
        tour_id,
        "tour_id",
        "tour",
    )


def list_tours(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(conn, "SELECT * FROM tours ORDER BY code LIMIT ?", (limit,))


def set_tour_price(
    conn: sqlite3.Connection, actor: str, tour_id: int, price_cents: int
) -> dict[str, object]:
    """Reprice a tour; tickets already sold keep their snapshot fare."""
    validate.require_non_negative(price_cents, "price_cents")
    with store.write_transaction(conn):
        get_tour(conn, tour_id)
        conn.execute(
            "UPDATE tours SET price_cents = ? WHERE id = ?",
            (price_cents, tour_id),
        )
        store.audit(conn, actor, "price", "tour", tour_id, str(price_cents))
    return get_tour(conn, tour_id)


def schedule_departure(
    conn: sqlite3.Connection,
    actor: str,
    *,
    tour_id: int,
    departs_at: str,
) -> dict[str, object]:
    """Schedule one sailing; live sailings of a tour may not overlap.

    The occupied interval is half-open, ``[departs_at, returns_at)``,
    so a departure exactly when the previous one returns is allowed.
    Cancelled departures free their slot.
    """
    departs = parse_datetime(departs_at, "departs_at")
    with store.write_transaction(conn):
        tour = get_tour(conn, tour_id)
        duration = timedelta(minutes=store.as_int(tour["duration_minutes"]))
        returns = departs + duration
        live = store.fetch_all(
            conn,
            "SELECT id, departs_at FROM tour_departures "
            "WHERE tour_id = ? AND status != 'cancelled' ORDER BY departs_at",
            (tour_id,),
        )
        for other in live:
            other_departs = datetime.strptime(str(other["departs_at"]), _DATETIME_FORMAT)
            if other_departs == departs:
                raise ConflictError(
                    "duplicate_tour_departure",
                    f"tour {tour['code']} already departs at "
                    f"{departs.strftime(_DATETIME_FORMAT)}",
                )
            if departs < other_departs + duration and other_departs < returns:
                raise ConflictError(
                    "tour_departure_overlap",
                    f"tour {tour['code']} departure {other['id']} at "
                    f"{other['departs_at']} overlaps "
                    f"{departs.strftime(_DATETIME_FORMAT)}",
                )
        departure_id = store.insert_row(
            conn,
            "INSERT INTO tour_departures (tour_id, departs_at, status, created_at) "
            "VALUES (?, ?, 'scheduled', ?)",
            (tour_id, departs.strftime(_DATETIME_FORMAT), store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "schedule",
            "tour_departure",
            departure_id,
            f"{tour['code']} {departs.strftime(_DATETIME_FORMAT)}",
        )
    return get_departure(conn, departure_id)


_DEPARTURE_SELECT = (
    "SELECT d.*, t.code AS tour_code, t.name AS tour_name, "
    "t.duration_minutes AS duration_minutes, t.capacity AS capacity, "
    "t.price_cents AS tour_price_cents, "
    "(SELECT COALESCE(SUM(seats), 0) FROM tour_tickets "
    "WHERE departure_id = d.id AND status IN ('booked', 'boarded')) AS seats_sold, "
    "(SELECT COALESCE(SUM(seats), 0) FROM tour_tickets "
    "WHERE departure_id = d.id AND status = 'boarded') AS seats_boarded, "
    "(SELECT COALESCE(SUM(fare_cents), 0) FROM tour_tickets "
    "WHERE departure_id = d.id AND status IN ('booked', 'boarded')) AS revenue_cents "
    "FROM tour_departures d JOIN tours t ON t.id = d.tour_id"
)


def _decorate_departure(departure: dict[str, object]) -> dict[str, object]:
    departure["seats_available"] = store.as_int(departure["capacity"]) - store.as_int(
        departure["seats_sold"]
    )
    departs = datetime.strptime(str(departure["departs_at"]), _DATETIME_FORMAT)
    returns = departs + timedelta(minutes=store.as_int(departure["duration_minutes"]))
    departure["returns_at"] = returns.strftime(_DATETIME_FORMAT)
    return departure


def get_departure(conn: sqlite3.Connection, departure_id: int) -> dict[str, object]:
    departure = store.fetch_by_id(
        conn,
        _DEPARTURE_SELECT + " WHERE d.id = ?",
        departure_id,
        "departure_id",
        "tour_departure",
    )
    return _decorate_departure(departure)


def list_departures(
    conn: sqlite3.Connection,
    *,
    tour_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", DEPARTURE_STATUSES))
    departures = store.fetch_all(
        conn,
        _DEPARTURE_SELECT + " WHERE (? = 0 OR d.tour_id = ?) AND (? = '' OR d.status = ?) "
        "ORDER BY d.departs_at, d.id LIMIT ?",
        (tour_id, tour_id, status, status, limit),
    )
    return [_decorate_departure(departure) for departure in departures]


def _set_departure_status(
    conn: sqlite3.Connection, actor: str, departure_id: int, status: str, action: str
) -> None:
    # store.set_status's allowlist does not cover this table yet.
    conn.execute("UPDATE tour_departures SET status = ? WHERE id = ?", (status, departure_id))
    store.audit(conn, actor, action, "tour_departure", departure_id, status)


def depart_departure(conn: sqlite3.Connection, actor: str, departure_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        departure = get_departure(conn, departure_id)
        store.require_state(
            departure,
            "scheduled",
            "invalid_tour_departure_transition",
            "tour departure",
            departure_id,
            "departed",
        )
        _set_departure_status(conn, actor, departure_id, "departed", "depart")
    return get_departure(conn, departure_id)


def complete_departure(
    conn: sqlite3.Connection, actor: str, departure_id: int
) -> dict[str, object]:
    with store.write_transaction(conn):
        departure = get_departure(conn, departure_id)
        store.require_state(
            departure,
            "departed",
            "invalid_tour_departure_transition",
            "tour departure",
            departure_id,
            "completed",
        )
        _set_departure_status(conn, actor, departure_id, "completed", "complete")
    return get_departure(conn, departure_id)


def cancel_departure(conn: sqlite3.Connection, actor: str, departure_id: int) -> dict[str, object]:
    """Cancel a scheduled departure and every ticket holding seats."""
    with store.write_transaction(conn):
        departure = get_departure(conn, departure_id)
        store.require_state(
            departure,
            "scheduled",
            "invalid_tour_departure_transition",
            "tour departure",
            departure_id,
            "cancelled",
        )
        held = store.fetch_all(
            conn,
            "SELECT id FROM tour_tickets WHERE departure_id = ? "
            "AND status IN ('booked', 'boarded') ORDER BY id",
            (departure_id,),
        )
        conn.execute(
            "UPDATE tour_tickets SET status = 'cancelled' "
            "WHERE departure_id = ? AND status IN ('booked', 'boarded')",
            (departure_id,),
        )
        for ticket in held:
            store.audit(
                conn,
                actor,
                "cancel",
                "tour_ticket",
                store.as_int(ticket["id"]),
                "departure cancelled",
            )
        _set_departure_status(conn, actor, departure_id, "cancelled", "cancel")
    return get_departure(conn, departure_id)


def book_ticket(
    conn: sqlite3.Connection,
    actor: str,
    *,
    departure_id: int,
    passenger_name: str,
    seats: int = 1,
    customer_id: int = 0,
) -> dict[str, object]:
    """Book seats on a scheduled departure, snapshotting the fare.

    ``customer_id`` 0 is a walk-up passenger with no customer record.
    The whole booking is refused when the remaining seats cannot hold
    it; a partial booking is never silently made instead.
    """
    clean_name = validate.require_text(passenger_name, "passenger_name")
    validate.require_positive(seats, "seats")
    with store.write_transaction(conn):
        departure = get_departure(conn, departure_id)
        store.require_state(
            departure,
            "scheduled",
            "tour_departure_not_bookable",
            "tour departure",
            departure_id,
        )
        if customer_id:
            customer = get_customer(conn, customer_id)
            store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        sold = store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(seats), 0) FROM tour_tickets "
            "WHERE departure_id = ? AND status IN ('booked', 'boarded')",
            (departure_id,),
        )
        capacity = store.as_int(departure["capacity"])
        if sold + seats > capacity:
            raise ConflictError(
                "tour_departure_full",
                f"departure {departure_id} has {capacity - sold} seat(s) left, "
                f"cannot book {seats}",
            )
        fare_cents = seats * store.as_int(departure["tour_price_cents"])
        ticket_id = store.insert_row(
            conn,
            "INSERT INTO tour_tickets (departure_id, customer_id, passenger_name, "
            "seats, fare_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'booked', ?)",
            (
                departure_id,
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
            "tour_ticket",
            ticket_id,
            f"departure {departure_id} seats {seats}",
        )
    return get_ticket(conn, ticket_id)


_TICKET_SELECT = (
    "SELECT tk.*, d.departs_at AS departs_at, d.status AS departure_status, "
    "t.code AS tour_code, t.name AS tour_name, "
    "c.name AS customer_name FROM tour_tickets tk "
    "JOIN tour_departures d ON d.id = tk.departure_id "
    "JOIN tours t ON t.id = d.tour_id "
    "LEFT JOIN customers c ON c.id = tk.customer_id"
)


def get_ticket(conn: sqlite3.Connection, ticket_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        _TICKET_SELECT + " WHERE tk.id = ?",
        ticket_id,
        "ticket_id",
        "tour_ticket",
    )


def list_tickets(
    conn: sqlite3.Connection,
    *,
    departure_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", TICKET_STATUSES))
    return store.fetch_all(
        conn,
        _TICKET_SELECT + " WHERE (? = 0 OR tk.departure_id = ?) "
        "AND (? = 0 OR tk.customer_id = ?) AND (? = '' OR tk.status = ?) "
        "ORDER BY d.departs_at, tk.id LIMIT ?",
        (departure_id, departure_id, customer_id, customer_id, status, status, limit),
    )


def _set_ticket_status(
    conn: sqlite3.Connection, actor: str, ticket_id: int, status: str, action: str
) -> None:
    # store.set_status's allowlist does not cover this table yet.
    conn.execute("UPDATE tour_tickets SET status = ? WHERE id = ?", (status, ticket_id))
    store.audit(conn, actor, action, "tour_ticket", ticket_id, status)


def board_ticket(conn: sqlite3.Connection, actor: str, ticket_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the tour sails."""
    with store.write_transaction(conn):
        ticket = get_ticket(conn, ticket_id)
        store.require_state(
            ticket,
            "booked",
            "invalid_tour_ticket_transition",
            "tour ticket",
            ticket_id,
            "boarded",
        )
        if ticket["departure_status"] != "scheduled":
            raise StateError(
                "tour_departure_not_boarding",
                f"departure {ticket['departure_id']} is "
                f"{ticket['departure_status']}; boarding is closed",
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
            "invalid_tour_ticket_transition",
            "tour ticket",
            ticket_id,
            "cancelled",
        )
        _set_ticket_status(conn, actor, ticket_id, "cancelled", "cancel")
    return get_ticket(conn, ticket_id)


def tour_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Counts, seats, and revenue; cancelled tickets earn nothing."""
    departures_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM tour_departures GROUP BY status",
        DEPARTURE_STATUSES,
    )
    tickets_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM tour_tickets GROUP BY status",
        TICKET_STATUSES,
    )
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(seats), 0) AS seats_sold, "
        "COALESCE(SUM(fare_cents), 0) AS revenue_cents FROM tour_tickets "
        "WHERE status IN ('booked', 'boarded')",
    )[0]
    seats_boarded = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(seats), 0) FROM tour_tickets WHERE status = 'boarded'",
    )
    capacity_offered = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(t.capacity), 0) FROM tour_departures d "
        "JOIN tours t ON t.id = d.tour_id WHERE d.status != 'cancelled'",
    )
    seats_sold = store.as_int(totals["seats_sold"])
    by_tour = store.fetch_all(
        conn,
        "SELECT t.code AS tour_code, COUNT(DISTINCT d.id) AS departures, "
        "COALESCE(SUM(CASE WHEN tk.status IN ('booked', 'boarded') THEN tk.seats END), 0) "
        "AS seats_sold, "
        "COALESCE(SUM(CASE WHEN tk.status IN ('booked', 'boarded') "
        "THEN tk.fare_cents END), 0) AS revenue_cents "
        "FROM tours t "
        "LEFT JOIN tour_departures d ON d.tour_id = t.id AND d.status != 'cancelled' "
        "LEFT JOIN tour_tickets tk ON tk.departure_id = d.id "
        "GROUP BY t.id ORDER BY t.code",
    )
    return {
        "tours": store.fetch_count(conn, "SELECT COUNT(*) FROM tours"),
        "departures_by_status": departures_by_status,
        "tickets_by_status": tickets_by_status,
        "seats_sold": seats_sold,
        "seats_boarded": seats_boarded,
        "revenue_cents": store.as_int(totals["revenue_cents"]),
        "capacity_offered": capacity_offered,
        "occupancy_basis_points": (
            seats_sold * 10000 // capacity_offered if capacity_offered else None
        ),
        "by_tour": by_tour,
    }
