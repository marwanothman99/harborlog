"""Shared mechanics for seat and window bookings.

Shuttle runs, ferry trips, tour departures and parasail slots all sell
seats the same way: capacity counted over bookings still holding seats
(``booked`` and ``boarded``), a booking that does not fit whole refused
whole, boarding closed at departure, and cancelling a departure
cancelling every booking still holding seats on it. Charter and event
bookings instead occupy a half-open time window billed per started
hour. Those mechanics live here once; each module keeps its own names,
error codes, messages, audit entities and report shape, passed in
explicitly so behaviour is unchanged.

Table and column names are interpolated into SQL, so they are
restricted to the closed allowlists below rather than trusted from
callers, mirroring ``store``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta

from moorwise import store
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

DEPARTURE_STATUSES = ("scheduled", "departed", "cancelled", "completed")
TICKET_STATUSES = ("booked", "boarded", "cancelled")
DATETIME_FORMAT = "%Y-%m-%dT%H:%M"

# Departure/booking tables the generic writers may touch, with the
# audit entity each table's rows are recorded under.
_STATUS_ENTITIES = {
    "shuttle_runs": "shuttle_run",
    "shuttle_bookings": "shuttle_booking",
    "ferry_trips": "ferry_trip",
    "ferry_tickets": "ferry_ticket",
    "tour_departures": "tour_departure",
    "tour_tickets": "tour_ticket",
    "parasail_slots": "parasail_slot",
    "parasail_bookings": "parasail_booking",
    "taxi_trips": "taxi_trip",
    "taxi_bookings": "taxi_booking",
}
# Booking table -> foreign key naming its departure.
_BOOKING_PARENTS = {
    "shuttle_bookings": "run_id",
    "ferry_tickets": "trip_id",
    "tour_tickets": "departure_id",
    "parasail_bookings": "slot_id",
    "taxi_bookings": "trip_id",
}
_COUNT_TABLES = {
    "shuttle_runs",
    "shuttle_bookings",
    "ferry_trips",
    "ferry_tickets",
    "tour_departures",
    "tour_tickets",
    "parasail_slots",
    "parasail_bookings",
    "charter_bookings",
    "event_bookings",
    "picnic_bookings",
    "gym_bookings",
    "clubhouse_bookings",
    "observatory_bookings",
    "sauna_bookings",
    "pool_bookings",
    "taxi_trips",
    "taxi_bookings",
    "court_bookings",
    "bowling_bookings",
}
_PRICE_COLUMNS = {
    ("ferry_routes", "fare_cents"): "ferry_route",
    ("tours", "price_cents"): "tour",
    ("parasail_slots", "price_cents"): "parasail_slot",
}
_UNIQUE_CODE_TABLES = {"ferry_routes", "tours"}
_WINDOW_TABLES = {
    ("charter_bookings", "boat_id"),
    ("event_bookings", "venue_id"),
    ("picnic_bookings", "area_id"),
    ("gym_bookings", "room_id"),
    ("clubhouse_bookings", "room_id"),
    ("observatory_bookings", "deck_id"),
    ("sauna_bookings", "room_id"),
    ("pool_bookings", "lane_id"),
    ("court_bookings", "court_id"),
    ("bowling_bookings", "lane_id"),
}

Getter = Callable[[sqlite3.Connection, int], dict[str, object]]


def _entity(table: str) -> str:
    try:
        return _STATUS_ENTITIES[table]
    except KeyError:
        raise ValidationError("unknown_table", f"no booking writer for {table}") from None


def _parent_key(table: str) -> str:
    try:
        return _BOOKING_PARENTS[table]
    except KeyError:
        raise ValidationError("unknown_table", f"no booking writer for {table}") from None


def occupancy_basis_points(booked: int, capacity: int) -> int | None:
    """Floored occupancy, or ``None`` when no capacity was offered.

    Floored so a departure one seat short of full never reads as 100%;
    ``None`` rather than a fabricated zero percent when capacity is 0.
    """
    return booked * 10000 // capacity if capacity else None


def with_seats_available(
    row: dict[str, object], held_key: str, *, occupancy: bool = False
) -> dict[str, object]:
    """Decorate a departure row with seats left (and occupancy)."""
    capacity = store.as_int(row["capacity"])
    held = store.as_int(row[held_key])
    row["seats_available"] = capacity - held
    if occupancy:
        row["occupancy_basis_points"] = occupancy_basis_points(held, capacity)
    return row


def seat_subqueries(
    table: str, alias: str, *, held_alias: str = "seats_booked", revenue: bool = False
) -> str:
    """Held/boarded seat aggregates for a departure select.

    ``alias`` is the departure table's alias in the outer query; the
    booking table and its parent key come from the allowlist.
    """
    parent_key = _parent_key(table)
    held = (
        f"(SELECT COALESCE(SUM(seats), 0) FROM {table} "  # noqa: S608
        f"WHERE {parent_key} = {alias}.id "
        "AND status IN ('booked', 'boarded'))"
    )
    boarded = (
        f"(SELECT COALESCE(SUM(seats), 0) FROM {table} "  # noqa: S608
        f"WHERE {parent_key} = {alias}.id AND status = 'boarded')"
    )
    parts = [f"{held} AS {held_alias}", f"{boarded} AS seats_boarded"]
    if revenue:
        parts.append(
            f"(SELECT COALESCE(SUM(fare_cents), 0) FROM {table} "  # noqa: S608
            f"WHERE {parent_key} = {alias}.id "
            "AND status IN ('booked', 'boarded')) AS revenue_cents"
        )
    return ", ".join(parts) + " "


def set_status(
    conn: sqlite3.Connection, actor: str, table: str, record_id: int, status: str, action: str
) -> None:
    """Move one booking/departure row to ``status`` and audit it."""
    entity = _entity(table)
    query = f"UPDATE {table} SET status = ? WHERE id = ?"  # noqa: S608
    conn.execute(query, (status, record_id))
    store.audit(conn, actor, action, entity, record_id, status)


def transition_departure(
    conn: sqlite3.Connection,
    actor: str,
    *,
    get: Getter,
    table: str,
    record_id: int,
    allowed: str,
    target: str,
    action: str,
    code: str,
    label: str,
) -> dict[str, object]:
    """Depart/complete one departure from its one allowed status."""
    with store.write_transaction(conn):
        record = get(conn, record_id)
        store.require_state(record, allowed, code, label, record_id, target)
        set_status(conn, actor, table, record_id, target, action)
    return get(conn, record_id)


def cancel_departure(
    conn: sqlite3.Connection,
    actor: str,
    *,
    get: Getter,
    table: str,
    booking_table: str,
    record_id: int,
    code: str,
    label: str,
    booking_detail: str,
) -> dict[str, object]:
    """Cancel a scheduled departure and every booking holding seats.

    Held bookings are audited one by one before the departure itself,
    matching the order each module has always recorded.
    """
    parent_key = _parent_key(booking_table)
    with store.write_transaction(conn):
        record = get(conn, record_id)
        store.require_state(record, "scheduled", code, label, record_id, "cancelled")
        held = store.fetch_all(
            conn,
            f"SELECT id FROM {booking_table} WHERE {parent_key} = ? "  # noqa: S608
            "AND status IN ('booked', 'boarded') ORDER BY id",
            (record_id,),
        )
        conn.execute(
            f"UPDATE {booking_table} SET status = 'cancelled' "  # noqa: S608
            f"WHERE {parent_key} = ? AND status IN ('booked', 'boarded')",
            (record_id,),
        )
        for booking in held:
            store.audit(
                conn,
                actor,
                "cancel",
                _entity(booking_table),
                store.as_int(booking["id"]),
                booking_detail,
            )
        set_status(conn, actor, table, record_id, "cancelled", "cancel")
    return get(conn, record_id)


def require_active_customer(conn: sqlite3.Connection, customer_id: int) -> None:
    """A named customer must exist and be active; 0 is a walk-up."""
    if customer_id:
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)


def check_bookable(
    conn: sqlite3.Connection,
    parent: dict[str, object],
    *,
    booking_table: str,
    parent_id: int,
    seats: int,
    customer_id: int,
    not_bookable_code: str,
    label: str,
    full_code: str,
    full_message: str,
) -> None:
    """Gate a seat booking inside the caller's write transaction.

    The departure must still be scheduled, a named customer active,
    and the whole booking must fit the seats left. The seat count is
    re-read here, inside the lock: it is the capacity authority, not
    the figure the departure getter computed a moment ago.
    ``full_message`` may use ``{remaining}`` and ``{seats}``.
    """
    store.require_state(parent, "scheduled", not_bookable_code, label, parent_id)
    require_active_customer(conn, customer_id)
    parent_key = _parent_key(booking_table)
    held = store.fetch_count(
        conn,
        f"SELECT COALESCE(SUM(seats), 0) FROM {booking_table} "  # noqa: S608
        f"WHERE {parent_key} = ? AND status IN ('booked', 'boarded')",
        (parent_id,),
    )
    capacity = store.as_int(parent["capacity"])
    if held + seats > capacity:
        raise ConflictError(full_code, full_message.format(remaining=capacity - held, seats=seats))


def board_booking(
    conn: sqlite3.Connection,
    actor: str,
    *,
    get: Getter,
    table: str,
    booking_id: int,
    code: str,
    label: str,
    parent_status_key: str,
    parent_id_key: str,
    not_boarding_code: str,
    not_boarding_message: str,
) -> dict[str, object]:
    """Board a booked passenger; boarding closes at departure.

    ``not_boarding_message`` may use ``{parent_id}`` and
    ``{parent_status}``.
    """
    with store.write_transaction(conn):
        booking = get(conn, booking_id)
        store.require_state(booking, "booked", code, label, booking_id, "boarded")
        if booking[parent_status_key] != "scheduled":
            raise StateError(
                not_boarding_code,
                not_boarding_message.format(
                    parent_id=booking[parent_id_key],
                    parent_status=booking[parent_status_key],
                ),
            )
        set_status(conn, actor, table, booking_id, "boarded", "board")
    return get(conn, booking_id)


def cancel_booking(
    conn: sqlite3.Connection,
    actor: str,
    *,
    get: Getter,
    table: str,
    booking_id: int,
    code: str,
    label: str,
) -> dict[str, object]:
    """Cancel a booked booking, freeing its seats for resale.

    A boarded passenger is already aboard and cannot cancel.
    """
    with store.write_transaction(conn):
        booking = get(conn, booking_id)
        store.require_state(booking, "booked", code, label, booking_id, "cancelled")
        set_status(conn, actor, table, booking_id, "cancelled", "cancel")
    return get(conn, booking_id)


def status_counts(
    conn: sqlite3.Connection, table: str, statuses: tuple[str, ...]
) -> dict[str, int]:
    """Zero-filled row counts by status for a booking table."""
    if table not in _COUNT_TABLES:
        raise ValidationError("unknown_table", f"no status counts for {table}")
    query = f"SELECT status, COUNT(*) FROM {table} GROUP BY status"  # noqa: S608
    return store.grouped_counts(conn, query, statuses)


def boarded_seats(conn: sqlite3.Connection, booking_table: str) -> int:
    """Seats boarded across every departure of one booking table."""
    if booking_table not in _BOOKING_PARENTS:
        raise ValidationError("unknown_table", f"no seat totals for {booking_table}")
    return store.fetch_count(
        conn,
        f"SELECT COALESCE(SUM(seats), 0) FROM {booking_table} "  # noqa: S608
        "WHERE status = 'boarded'",
    )


def held_totals(conn: sqlite3.Connection, booking_table: str) -> dict[str, object]:
    """Held seats and fare revenue over one booking table."""
    if booking_table not in _BOOKING_PARENTS:
        raise ValidationError("unknown_table", f"no seat totals for {booking_table}")
    query = (
        "SELECT COALESCE(SUM(seats), 0) AS seats_sold, "  # noqa: S608
        f"COALESCE(SUM(fare_cents), 0) AS revenue_cents FROM {booking_table} "
        "WHERE status IN ('booked', 'boarded')"
    )
    return store.fetch_all(conn, query)[0]


def require_unique_code(
    conn: sqlite3.Connection, table: str, code_value: str, error_code: str, message: str
) -> None:
    """Refuse a duplicate ``code``; ``message`` may use ``{code}``."""
    if table not in _UNIQUE_CODE_TABLES:
        raise ValidationError("unknown_table", f"no code check for {table}")
    query = f"SELECT id FROM {table} WHERE code = ?"  # noqa: S608
    clash = store.fetch_first(conn, query, (code_value,))
    if clash is not None:
        raise ConflictError(error_code, message.format(code=code_value))


def set_price(
    conn: sqlite3.Connection,
    actor: str,
    *,
    get: Getter,
    table: str,
    column: str,
    record_id: int,
    cents: int,
    action: str,
    scheduled_code: str = "",
    label: str = "",
) -> dict[str, object]:
    """Reprice one row and audit it; sold fares keep their snapshot.

    With ``scheduled_code`` set, only a scheduled row may be repriced.
    The caller validates ``cents`` before calling.
    """
    entity = _PRICE_COLUMNS.get((table, column))
    if entity is None:
        raise ValidationError("unknown_table", f"no price writer for {table}.{column}")
    with store.write_transaction(conn):
        record = get(conn, record_id)
        if scheduled_code:
            store.require_state(record, "scheduled", scheduled_code, label, record_id)
        conn.execute(
            f"UPDATE {table} SET {column} = ? WHERE id = ?",  # noqa: S608
            (cents, record_id),
        )
        store.audit(conn, actor, action, entity, record_id, str(cents))
    return get(conn, record_id)


def billable_hours(start: datetime, end: datetime) -> int:
    """Started hours in the window; any partial hour bills whole."""
    minutes = int((end - start).total_seconds()) // 60
    return -(-minutes // 60)


def parse_window(
    starts_at: str,
    ends_at: str,
    *,
    maximum: timedelta,
    interval_code: str,
    interval_message: str,
    too_long_code: str,
    too_long_message: str,
) -> tuple[datetime, datetime]:
    """Parse a half-open booking window and bound its length."""
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError(interval_code, interval_message)
    if end - start > maximum:
        raise ValidationError(too_long_code, too_long_message)
    return start, end


def require_guests_fit(guests: int, capacity: object, message: str) -> None:
    """Refuse a party larger than the boat/venue; never clamp it."""
    if guests > store.as_int(capacity):
        raise ValidationError("guests_exceed_capacity", message)


def require_no_future_bookings(
    conn: sqlite3.Connection,
    *,
    table: str,
    parent_key: str,
    parent_id: int,
    now: datetime | None,
    code: str,
    message: str,
) -> None:
    """Refuse taking a boat/venue out of service under live bookings.

    ``message`` may use ``{count}``.
    """
    if (table, parent_key) not in _WINDOW_TABLES:
        raise ValidationError("unknown_table", f"no future-booking check for {table}")
    moment = (now or datetime.now()).strftime(DATETIME_FORMAT)
    booked = store.fetch_count(
        conn,
        f"SELECT COUNT(*) FROM {table} WHERE {parent_key} = ? "  # noqa: S608
        "AND status = 'booked' AND ends_at > ?",
        (parent_id, moment),
    )
    if booked:
        raise StateError(code, message.format(count=booked))


def require_window_free(
    conn: sqlite3.Connection,
    *,
    table: str,
    parent_key: str,
    parent_id: int,
    starts_at: str,
    ends_at: str,
    code: str,
    message: str,
) -> None:
    """Refuse a window overlapping a booked one (half-open, so a
    booking starting exactly when another ends does not clash).
    ``message`` may use ``{clash}``.
    """
    if (table, parent_key) not in _WINDOW_TABLES:
        raise ValidationError("unknown_table", f"no window check for {table}")
    store.require_no_clash(
        conn,
        f"SELECT id FROM {table} WHERE {parent_key} = ? AND status = 'booked' "  # noqa: S608
        "AND starts_at < ? AND ? < ends_at ORDER BY starts_at LIMIT 1",
        (parent_id, ends_at, starts_at),
        code,
        message,
    )


def monthly_revenue(
    conn: sqlite3.Connection, table: str, *, coalesce: bool
) -> list[dict[str, object]]:
    """Invoiced revenue by booking month for a window-booking table."""
    if table not in {
        "charter_bookings",
        "event_bookings",
        "picnic_bookings",
        "gym_bookings",
        "clubhouse_bookings",
        "observatory_bookings",
        "sauna_bookings",
        "pool_bookings",
        "court_bookings",
        "bowling_bookings",
    }:
        raise ValidationError("unknown_table", f"no monthly revenue for {table}")
    total = (
        "COALESCE(SUM(l.quantity * l.unit_cents), 0)"
        if coalesce
        else ("SUM(l.quantity * l.unit_cents)")
    )
    query = (
        "SELECT substr(b.starts_at, 1, 7) AS month, "  # noqa: S608
        f"{total} AS revenue_cents FROM {table} b "
        "JOIN invoice_lines l ON l.invoice_id = b.invoiced_invoice_id "
        "GROUP BY month ORDER BY month"
    )
    return store.fetch_all(conn, query)
