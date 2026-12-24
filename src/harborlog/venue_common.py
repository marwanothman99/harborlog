"""Shared mechanics for bookable venues and timed window bookings.

Picnic areas, clubhouse rooms and pool lanes are the same shape: a coded venue
with a capacity, an hourly rate and a refundable deposit, hired
exclusively for a half-open window ``[starts_at, ends_at)``, with the
rate and deposit snapshotted at booking time and the deposit held
outside the invoice until it is returned or forfeited. Gym rooms
share the venue shell but sell shared capacity, so they reuse the
venue, transition, invoice and report helpers and keep their own
booking gate. Ramp slots, courtesy cars and crane lifts likewise
share the window-overlap, status-listing and fixed-fee invoice
mechanics below.

Each module keeps its own names, error codes, messages and audit
entities, carried on a :class:`VenueSpec` or passed explicitly, so
behaviour is unchanged. Table and column names are interpolated
into SQL, so they are restricted to the closed allowlists below
rather than trusted from callers, mirroring ``store`` and
``booking_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple

from harborlog import booking_common, store, validate
from harborlog.billing import create_invoice
from harborlog.crew import parse_datetime
from harborlog.errors import ValidationError
from harborlog.registry import get_customer
from harborlog.venue_extra_columns import EXTRA_COLUMNS as _EXTRA_COLUMNS
from harborlog.venue_guards import (
    HeldItem,
    require_advanced_instructor,
    require_asked,
    require_ceiling,
    require_daylight,
    require_flag,
    require_floodlit,
    require_held,
    require_inventory,
    require_range,
    require_room_for,
    require_used,
    require_wind,
)

__all__ = [
    "BOOKING_STATUSES",
    "DEPOSIT_STATUSES",
    "LEVELS",
    "VENUE_STATUSES",
    "BookingShell",
    "HeldItem",
    "VenueShell",
    "VenueSpec",
    "book_exclusive",
    "booking_counts",
    "create_venue",
    "deposit_totals",
    "fetch_bookable",
    "get_booking_row",
    "get_venue",
    "invoice_hourly",
    "list_booking_rows",
    "parse_booking_window",
    "require_advanced_instructor",
    "require_asked",
    "require_ceiling",
    "require_daylight",
    "require_flag",
    "require_floodlit",
    "require_held",
    "require_inventory",
    "require_range",
    "require_room_for",
    "require_used",
    "require_wind",
    "revenue_by_month",
    "set_venue_status",
    "settle_deposit",
    "transition_booking",
]

VENUE_STATUSES = ("available", "maintenance", "closed")
LEVELS = ("beginner", "intermediate", "advanced", "all-levels")
BOOKING_STATUSES = ("booked", "cancelled", "completed")
DEPOSIT_STATUSES = ("held", "returned", "forfeited")

Getter = Callable[[sqlite3.Connection, int], dict[str, object]]


class VenueShell(NamedTuple):
    """The shared venue shell every family creates: identity,
    capacity and the hourly/deposit prices snapshotted later.
    ``deposit_cents`` is ``None`` for deposit-free venues (gym)."""

    code: str
    name: str
    capacity: int
    hourly_cents: int
    deposit_cents: int | None = None


class BookingShell(NamedTuple):
    """The shared booking shell: which venue, which customer, the
    half-open window and the party size."""

    venue_id: int
    customer_id: int
    starts_at: str
    ends_at: str
    guests: int


@dataclass(frozen=True)
class VenueSpec:
    """One venue family's tables, labels and stable error codes."""

    venue_table: str
    booking_table: str
    parent_key: str
    venue_entity: str
    booking_entity: str
    id_field: str
    code_alias: str
    label: str
    booking_label: str
    duplicate_code: str
    not_available_code: str
    occupied_code: str
    has_future_code: str
    invalid_transition_code: str
    interval_code: str
    too_long_code: str
    max_booking: timedelta
    invoice_label: str
    # Naming-convention parts the shared guards derive codes from;
    # set by ``venue_bookings.venue_spec``, empty for hand-built specs.
    family: str = ""
    unit: str = ""
    # Deposit-venue codes; empty for venues without a deposit (gym).
    not_finished_code: str = ""
    deposit_settled_code: str = ""
    forfeit_code: str = ""
    not_completed_code: str = ""
    already_invoiced_code: str = ""


def _unknown(what: str) -> ValidationError:
    return ValidationError("unknown_table", f"no venue writer for {what}")


def create_venue(
    conn: sqlite3.Connection,
    actor: str,
    spec: VenueSpec,
    shell: VenueShell,
    *,
    extra: tuple[tuple[str, object, str], ...] = (),
) -> dict[str, object]:
    """Add one venue; codes are unique, stored as validated.

    ``extra`` carries venue-specific columns as ``(column, value, validation)`` where
    validation is ``non_negative``, ``flag`` (stored unvalidated, e.g. a boolean) or
    ``checked`` (the caller has already validated the value, e.g. a kind-dependent range).
    Validation order matches the modules: code, name, capacity,
    extras, hourly rate, deposit.
    """
    clean_code = validate.require_code(shell.code, "code")
    clean_name = validate.require_text(shell.name, "name")
    validate.require_positive(shell.capacity, "capacity")
    for column, value, validation in extra:
        if column not in _EXTRA_COLUMNS:
            raise _unknown(column)
        if validation == "non_negative":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError("negative_value", f"{column} must not be negative")
            validate.require_non_negative(value, column)
        elif validation not in ("flag", "checked"):
            raise _unknown(f"{column} validation {validation}")
    validate.require_non_negative(shell.hourly_cents, "hourly_cents")
    if shell.deposit_cents is not None:
        validate.require_non_negative(shell.deposit_cents, "deposit_cents")
    columns = ["code", "name", "capacity"]
    values: list[object] = [clean_code, clean_name, shell.capacity]
    for column, value, _validation in extra:
        columns.append(column)
        values.append(value)
    columns.append("hourly_cents")
    values.append(shell.hourly_cents)
    if shell.deposit_cents is not None:
        columns.append("deposit_cents")
        values.append(shell.deposit_cents)
    placeholders = ", ".join("?" for _ in values)
    with store.write_transaction(conn):
        store.require_unique(conn, spec.venue_table, "code", clean_code, spec.duplicate_code)
        venue_id = store.insert_row(
            conn,
            f"INSERT INTO {spec.venue_table} ({', '.join(columns)}, status, created_at) "  # noqa: S608
            f"VALUES ({placeholders}, 'available', ?)",
            (*values, store.utc_now()),
        )
        store.audit(conn, actor, "create", spec.venue_entity, venue_id, clean_code)
    return get_venue(conn, spec, venue_id)


def get_venue(conn: sqlite3.Connection, spec: VenueSpec, venue_id: int) -> dict[str, object]:
    query = f"SELECT * FROM {spec.venue_table} WHERE id = ?"  # noqa: S608
    return store.fetch_by_id(conn, query, venue_id, spec.id_field, spec.venue_entity)


def set_venue_status(
    conn: sqlite3.Connection,
    actor: str,
    spec: VenueSpec,
    venue_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    """Move a venue in/out of service, never under live bookings."""
    validate.require_choice(status, "status", VENUE_STATUSES)
    with store.write_transaction(conn):
        get_venue(conn, spec, venue_id)
        if status != "available":
            booking_common.require_no_future_bookings(
                conn,
                table=spec.booking_table,
                parent_key=spec.parent_key,
                parent_id=venue_id,
                now=now,
                code=spec.has_future_code,
                message=f"{spec.label} {venue_id} has {{count}} current/future booking(s)",
            )
        store.set_status(conn, actor, spec.venue_table, venue_id, status)
    return get_venue(conn, spec, venue_id)


def parse_booking_window(spec: VenueSpec, starts_at: str, ends_at: str) -> None:
    """Bound a booking window to the venue family's maximum length."""
    hours = int(spec.max_booking.total_seconds()) // 3600
    booking_common.parse_window(
        starts_at,
        ends_at,
        maximum=spec.max_booking,
        interval_code=spec.interval_code,
        interval_message="ends_at must be after starts_at",
        too_long_code=spec.too_long_code,
        too_long_message=f"{spec.booking_label}s are at most {hours} hours",
    )


def fetch_bookable(
    conn: sqlite3.Connection, spec: VenueSpec, venue_id: int, customer_id: int
) -> dict[str, object]:
    """Re-read venue and customer in the write transaction and gate
    both: the venue available, the customer active."""
    venue = get_venue(conn, spec, venue_id)
    customer = get_customer(conn, customer_id)
    store.require_state(venue, "available", spec.not_available_code, spec.label, venue["code"])
    store.require_active_customer(customer, customer_id)
    return venue


def book_exclusive(
    conn: sqlite3.Connection,
    actor: str,
    spec: VenueSpec,
    shell: BookingShell,
    *,
    get_booking: Getter,
) -> dict[str, object]:
    """Book a deposit venue exclusively for one party, snapshotting
    the hourly rate and deposit; overlap refused whole, adjacent
    bookings allowed."""
    validate.require_positive(shell.guests, "guests")
    parse_booking_window(spec, shell.starts_at, shell.ends_at)
    with store.write_transaction(conn):
        venue = fetch_bookable(conn, spec, shell.venue_id, shell.customer_id)
        booking_common.require_guests_fit(
            shell.guests,
            venue["capacity"],
            f"{shell.guests} guests exceed {spec.label} capacity {venue['capacity']}",
        )
        booking_common.require_window_free(
            conn,
            table=spec.booking_table,
            parent_key=spec.parent_key,
            parent_id=shell.venue_id,
            starts_at=shell.starts_at,
            ends_at=shell.ends_at,
            code=spec.occupied_code,
            message=f"{spec.label} {venue['code']} already has booking {{clash}} in that window",
        )
        booking_id = store.insert_row(
            conn,
            f"INSERT INTO {spec.booking_table} ({spec.parent_key}, customer_id, "  # noqa: S608
            "starts_at, ends_at, guests, hourly_cents, deposit_cents, "
            "deposit_status, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'held', 'booked', ?)",
            (
                shell.venue_id,
                shell.customer_id,
                shell.starts_at,
                shell.ends_at,
                shell.guests,
                store.as_int(venue["hourly_cents"]),
                store.as_int(venue["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", spec.booking_entity, booking_id, str(venue["code"]))
    return get_booking(conn, booking_id)


def _booking_select(spec: VenueSpec, extra_select: str = "") -> str:
    return (
        f"SELECT b.*, v.code AS {spec.code_alias}, c.name AS customer_name "
        f"{extra_select}FROM {spec.booking_table} b "
        f"JOIN {spec.venue_table} v ON v.id = b.{spec.parent_key} "
        "JOIN customers c ON c.id = b.customer_id "
    )


def get_booking_row(
    conn: sqlite3.Connection, spec: VenueSpec, booking_id: int
) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        _booking_select(spec) + "WHERE b.id = ?",
        booking_id,
        "booking_id",
        spec.booking_entity,
    )


def list_booking_rows(
    conn: sqlite3.Connection,
    spec: VenueSpec,
    *,
    status: str = "",
    limit: int = 500,
    extra_select: str = "",
) -> list[dict[str, object]]:
    return store.list_filtered(
        conn,
        _booking_select(spec, extra_select),
        [("b.status", status)],
        "b.starts_at, b.id",
        limit,
        choices=((status, "status", BOOKING_STATUSES),),
    )


def transition_booking(
    conn: sqlite3.Connection,
    actor: str,
    spec: VenueSpec,
    booking_id: int,
    target: str,
    get_booking: Getter,
) -> dict[str, object]:
    """Cancel or complete a booked venue booking."""
    validate.require_choice(target, "status", ("cancelled", "completed"))
    with store.write_transaction(conn):
        current = get_booking(conn, booking_id)
        store.require_state(
            current, "booked", spec.invalid_transition_code, spec.booking_label, booking_id, target
        )
        store.set_status(
            conn, actor, spec.booking_table, booking_id, target, action=target, detail=""
        )
    return get_booking(conn, booking_id)


def settle_deposit(
    conn: sqlite3.Connection,
    actor: str,
    spec: VenueSpec,
    booking_id: int,
    outcome: str,
    get_booking: Getter,
) -> dict[str, object]:
    """Return or forfeit a held deposit once the booking is finished.

    A cancelled booking's deposit can only be returned; forfeiting
    is for damage or mess left by a party that actually used the
    venue. Double settlement is refused, never silently repeated.
    """
    validate.require_choice(outcome, "deposit_status", ("returned", "forfeited"))
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            ("cancelled", "completed"),
            spec.not_finished_code,
            spec.booking_label,
            booking_id,
        )
        if booking["deposit_status"] != "held":
            store.require_state(
                {"status": booking["deposit_status"]},
                "held",
                spec.deposit_settled_code,
                f"{spec.booking_label.split()[0]} deposit",
                booking_id,
            )
        if outcome == "forfeited" and booking["status"] == "cancelled":
            store.require_state(
                booking, "completed", spec.forfeit_code, spec.booking_label, booking_id
            )
        query = f"UPDATE {spec.booking_table} SET deposit_status = ? WHERE id = ?"  # noqa: S608
        conn.execute(query, (outcome, booking_id))
        store.audit(
            conn,
            actor,
            "deposit_" + outcome,
            spec.booking_entity,
            booking_id,
            str(store.as_int(booking["deposit_cents"])),
        )
    return get_booking(conn, booking_id)


def invoice_hourly(
    conn: sqlite3.Connection,
    actor: str,
    spec: VenueSpec,
    booking_id: int,
    due_date: str,
    get_booking: Getter,
    extra_lines: Callable[[sqlite3.Connection, dict[str, object]], list[tuple[str, int, int]]]
    | None = None,
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rate, once.

    ``extra_lines`` appends venue-specific lines (catering add-ons)
    after the room-hire line, inside the same transaction.
    """
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "completed", spec.not_completed_code, spec.booking_label, booking_id
        )
        store.require_not_invoiced(
            booking, spec.already_invoiced_code, spec.booking_label, booking_id
        )
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        end = parse_datetime(str(booking["ends_at"]), "ends_at")
        lines: list[tuple[str, int, int]] = [
            (
                f"{spec.invoice_label} {booking[spec.code_alias]} "
                f"{booking['starts_at']}..{booking['ends_at']}",
                booking_common.billable_hours(start, end),
                store.as_int(booking["hourly_cents"]),
            )
        ]
        if extra_lines is not None:
            lines.extend(extra_lines(conn, booking))
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        store.mark_invoiced(
            conn, actor, spec.booking_table, booking_id, store.as_int(invoice["id"])
        )
    return invoice


def booking_counts(conn: sqlite3.Connection, spec: VenueSpec) -> dict[str, int]:
    """Booked/completed/cancelled counts for a venue report."""
    return booking_common.status_counts(conn, spec.booking_table, BOOKING_STATUSES)


def deposit_totals(conn: sqlite3.Connection, spec: VenueSpec) -> tuple[int, int]:
    """Deposits currently held and deposits forfeited, in cents."""
    row = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(CASE WHEN deposit_status = 'held' THEN deposit_cents END), 0) "  # noqa: S608
        "AS held, COALESCE(SUM(CASE WHEN deposit_status = 'forfeited' "
        f"THEN deposit_cents END), 0) AS forfeited FROM {spec.booking_table}",
    )[0]
    return store.as_int(row["held"]), store.as_int(row["forfeited"])


def revenue_by_month(conn: sqlite3.Connection, spec: VenueSpec) -> list[dict[str, object]]:
    """Invoiced revenue by booking month, shaped for reports."""
    rows = booking_common.monthly_revenue(conn, spec.booking_table, coalesce=False)
    return [
        {"month": str(row["month"]), "revenue_cents": store.as_int(row["revenue_cents"] or 0)}
        for row in rows
    ]
