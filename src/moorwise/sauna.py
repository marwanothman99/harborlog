"""Marina sauna and steam room bookings.

A room is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one party ending
at 18:00 and another starting at 18:00 do not clash. Each room is
either a dry sauna or a steam room, with its operating temperature
recorded in whole degrees Celsius and held to the range that kind
of room actually runs at: a steam room recorded at sauna heat (or a
sauna recorded lukewarm) is a data error, refused rather than
stored. The hourly rate and refundable deposit are snapshotted at
booking time; the deposit is held outside the invoice and settled
explicitly, returned or forfeited, never netted against the bill.
The shared venue mechanics live in ``venue_common``; this module
carries the sauna names, codes, temperature ranges and report.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import store, validate, venue_common
from moorwise.errors import ValidationError

ROOM_KINDS = ("sauna", "steam")
ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
# Operating temperature ranges in degrees Celsius, inclusive. A dry
# sauna runs far hotter than a steam room; the ranges deliberately
# do not overlap, so a transposed kind is caught at entry.
TEMPERATURE_RANGES = {"sauna": (60, 110), "steam": (35, 55)}

_SPEC = venue_common.VenueSpec(
    venue_table="sauna_rooms",
    booking_table="sauna_bookings",
    parent_key="room_id",
    venue_entity="sauna_room",
    booking_entity="sauna_booking",
    id_field="room_id",
    code_alias="room_code",
    label="sauna room",
    booking_label="sauna booking",
    duplicate_code="duplicate_sauna_code",
    not_available_code="sauna_room_not_available",
    occupied_code="sauna_room_occupied",
    has_future_code="sauna_room_has_future_bookings",
    invalid_transition_code="invalid_sauna_transition",
    interval_code="invalid_sauna_interval",
    too_long_code="sauna_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Sauna room",
    not_finished_code="sauna_booking_not_finished",
    deposit_settled_code="sauna_deposit_already_settled",
    forfeit_code="sauna_deposit_forfeit_needs_completed",
    not_completed_code="sauna_booking_not_completed",
    already_invoiced_code="sauna_booking_already_invoiced",
)


def _require_temperature(kind: str, temperature_c: int) -> None:
    low, high = TEMPERATURE_RANGES[kind]
    if isinstance(temperature_c, bool) or not isinstance(temperature_c, int):
        raise ValidationError(
            "invalid_sauna_temperature", "temperature_c must be a whole number of degrees"
        )
    if not low <= temperature_c <= high:
        raise ValidationError(
            "invalid_sauna_temperature",
            f"a {kind} room runs at {low}..{high} degrees, not {temperature_c}",
        )


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    temperature_c: int,
    capacity: int,
    hourly_cents: int,
    deposit_cents: int,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", ROOM_KINDS)
    _require_temperature(clean_kind, temperature_c)
    return venue_common.create_venue(
        conn,
        actor,
        _SPEC,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("kind", clean_kind, "checked"),
            ("temperature_c", temperature_c, "checked"),
        ),
    )


def get_room(conn: sqlite3.Connection, room_id: int) -> dict[str, object]:
    return venue_common.get_venue(conn, _SPEC, room_id)


def list_rooms(
    conn: sqlite3.Connection, *, status: str = "", kind: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", ROOM_STATUSES), (kind, "kind", ROOM_KINDS))
    return store.fetch_all(
        conn,
        "SELECT * FROM sauna_rooms WHERE (? = '' OR status = ?) "
        "AND (? = '' OR kind = ?) ORDER BY code LIMIT ?",
        (status, status, kind, kind, limit),
    )


def set_room_status(
    conn: sqlite3.Connection,
    actor: str,
    room_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    return venue_common.set_venue_status(conn, actor, _SPEC, room_id, status, now)


def book_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
) -> dict[str, object]:
    return venue_common.book_exclusive(
        conn,
        actor,
        _SPEC,
        venue_id=room_id,
        customer_id=customer_id,
        starts_at=starts_at,
        ends_at=ends_at,
        guests=guests,
        get_booking=get_booking,
    )


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return venue_common.get_booking_row(conn, _SPEC, booking_id)


def list_bookings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return venue_common.list_booking_rows(conn, _SPEC, status=status, limit=limit)


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    return venue_common.transition_booking(conn, actor, _SPEC, booking_id, target, get_booking)


def settle_deposit(
    conn: sqlite3.Connection, actor: str, booking_id: int, outcome: str
) -> dict[str, object]:
    """Return or forfeit a held deposit once the booking is finished.

    A cancelled booking's deposit can only be returned; forfeiting
    is for damage or mess left by a party that actually used the
    room. Double settlement is refused, never silently repeated.
    """
    return venue_common.settle_deposit(conn, actor, _SPEC, booking_id, outcome, get_booking)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rate, once."""
    return venue_common.invoice_hourly(conn, actor, _SPEC, booking_id, due_date, get_booking)


def sauna_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = venue_common.booking_counts(conn, _SPEC)
    held, forfeited = venue_common.deposit_totals(conn, _SPEC)
    rooms_by_kind = store.grouped_counts(
        conn, "SELECT kind, COUNT(*) FROM sauna_rooms GROUP BY kind", ROOM_KINDS
    )
    return {
        "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM sauna_rooms"),
        "rooms_by_kind": rooms_by_kind,
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "deposits_held_cents": held,
        "deposits_forfeited_cents": forfeited,
        "revenue_by_month": venue_common.revenue_by_month(conn, _SPEC),
    }
