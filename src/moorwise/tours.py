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

from moorwise import booking_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError

DEPARTURE_STATUSES = booking_common.DEPARTURE_STATUSES
TICKET_STATUSES = booking_common.TICKET_STATUSES
_DATETIME_FORMAT = booking_common.DATETIME_FORMAT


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
        booking_common.require_unique_code(
            conn,
            "tours",
            clean_code,
            "duplicate_tour_code",
            "code {code} already exists in tours",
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
    return booking_common.set_price(
        conn,
        actor,
        get=get_tour,
        table="tours",
        column="price_cents",
        record_id=tour_id,
        cents=price_cents,
        action="price",
    )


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
    + booking_common.seat_subqueries("tour_tickets", "d", held_alias="seats_sold", revenue=True)
    + "FROM tour_departures d JOIN tours t ON t.id = d.tour_id"
)


def _decorate_departure(departure: dict[str, object]) -> dict[str, object]:
    booking_common.with_seats_available(departure, "seats_sold")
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


def depart_departure(conn: sqlite3.Connection, actor: str, departure_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_departure,
        table="tour_departures",
        record_id=departure_id,
        allowed="scheduled",
        target="departed",
        action="depart",
        code="invalid_tour_departure_transition",
        label="tour departure",
    )


def complete_departure(
    conn: sqlite3.Connection, actor: str, departure_id: int
) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_departure,
        table="tour_departures",
        record_id=departure_id,
        allowed="departed",
        target="completed",
        action="complete",
        code="invalid_tour_departure_transition",
        label="tour departure",
    )


def cancel_departure(conn: sqlite3.Connection, actor: str, departure_id: int) -> dict[str, object]:
    """Cancel a scheduled departure and every ticket holding seats."""
    return booking_common.cancel_departure(
        conn,
        actor,
        get=get_departure,
        table="tour_departures",
        booking_table="tour_tickets",
        record_id=departure_id,
        code="invalid_tour_departure_transition",
        label="tour departure",
        booking_detail="departure cancelled",
    )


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
        booking_common.check_bookable(
            conn,
            departure,
            booking_table="tour_tickets",
            parent_id=departure_id,
            seats=seats,
            customer_id=customer_id,
            not_bookable_code="tour_departure_not_bookable",
            label="tour departure",
            full_code="tour_departure_full",
            full_message=(
                f"departure {departure_id} has {{remaining}} seat(s) left, " "cannot book {seats}"
            ),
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


def board_ticket(conn: sqlite3.Connection, actor: str, ticket_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the tour sails."""
    return booking_common.board_booking(
        conn,
        actor,
        get=get_ticket,
        table="tour_tickets",
        booking_id=ticket_id,
        code="invalid_tour_ticket_transition",
        label="tour ticket",
        parent_status_key="departure_status",
        parent_id_key="departure_id",
        not_boarding_code="tour_departure_not_boarding",
        not_boarding_message="departure {parent_id} is {parent_status}; boarding is closed",
    )


def cancel_ticket(conn: sqlite3.Connection, actor: str, ticket_id: int) -> dict[str, object]:
    """Cancel a booked ticket, freeing its seats for resale."""
    return booking_common.cancel_booking(
        conn,
        actor,
        get=get_ticket,
        table="tour_tickets",
        booking_id=ticket_id,
        code="invalid_tour_ticket_transition",
        label="tour ticket",
    )


def tour_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Counts, seats, and revenue; cancelled tickets earn nothing."""
    departures_by_status = booking_common.status_counts(conn, "tour_departures", DEPARTURE_STATUSES)
    tickets_by_status = booking_common.status_counts(conn, "tour_tickets", TICKET_STATUSES)
    totals = booking_common.held_totals(conn, "tour_tickets")
    seats_boarded = booking_common.boarded_seats(conn, "tour_tickets")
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
        "occupancy_basis_points": booking_common.occupancy_basis_points(
            seats_sold, capacity_offered
        ),
        "by_tour": by_tour,
    }
