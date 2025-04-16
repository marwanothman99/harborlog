"""Marina observatory deck hire.

A deck is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most six hours, so one party ending
at 22:00 and another starting at 22:00 do not clash. The hourly
deck rate, the optional guide rate and the refundable deposit are
snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, either returned or forfeited,
never silently netted against the bill. A booking may reserve up
to the deck's telescope count and may request a guide, billed per
started hour alongside the deck hire. The shared venue mechanics
live in ``venue_common``; this module carries the observatory
names, codes, telescope/guide rules and report shape.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import booking_common, store, validate, venue_common, window_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

DECK_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
PURPOSES = ("stargazing", "event", "photography", "private")
MAX_BOOKING = timedelta(hours=6)

_SPEC = venue_common.VenueSpec(
    venue_table="observatory_decks",
    booking_table="observatory_bookings",
    parent_key="deck_id",
    venue_entity="observatory_deck",
    booking_entity="observatory_booking",
    id_field="deck_id",
    code_alias="deck_code",
    label="observatory deck",
    booking_label="observatory booking",
    duplicate_code="duplicate_observatory_code",
    not_available_code="observatory_deck_not_available",
    occupied_code="observatory_deck_occupied",
    has_future_code="observatory_deck_has_future_bookings",
    invalid_transition_code="invalid_observatory_transition",
    interval_code="invalid_observatory_interval",
    too_long_code="observatory_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Observatory deck",
    not_finished_code="observatory_booking_not_finished",
    deposit_settled_code="observatory_deposit_already_settled",
    forfeit_code="observatory_deposit_forfeit_needs_completed",
    not_completed_code="observatory_booking_not_completed",
    already_invoiced_code="observatory_booking_already_invoiced",
)


def create_deck(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    telescopes: int,
    hourly_cents: int,
    guide_hourly_cents: int,
    deposit_cents: int,
) -> dict[str, object]:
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
            ("telescopes", telescopes, "non_negative"),
            ("guide_hourly_cents", guide_hourly_cents, "non_negative"),
        ),
    )


def get_deck(conn: sqlite3.Connection, deck_id: int) -> dict[str, object]:
    return venue_common.get_venue(conn, _SPEC, deck_id)


def list_decks(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return window_common.list_by_status(
        conn, "observatory_decks", DECK_STATUSES, status=status, limit=limit
    )


def set_deck_status(
    conn: sqlite3.Connection,
    actor: str,
    deck_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    return venue_common.set_venue_status(conn, actor, _SPEC, deck_id, status, now)


def book_deck(
    conn: sqlite3.Connection,
    actor: str,
    *,
    deck_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
    purpose: str = "stargazing",
    telescopes: int = 0,
    guide: bool = False,
) -> dict[str, object]:
    """Book a deck exclusively, snapshotting rates and deposit.

    Guests must fit the deck capacity and reserved telescopes must
    not exceed the deck's telescope count; both are refused whole,
    never clamped. Overlap is refused, adjacent bookings allowed.
    """
    validate.require_positive(guests, "guests")
    validate.require_non_negative(telescopes, "telescopes")
    validate.require_choice(purpose, "purpose", PURPOSES)
    if not isinstance(guide, bool):
        raise ValidationError("invalid_guide", "guide must be true or false")
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        deck = venue_common.fetch_bookable(conn, _SPEC, deck_id, customer_id)
        booking_common.require_guests_fit(
            guests,
            deck["capacity"],
            f"{guests} guests exceed observatory deck capacity {deck['capacity']}",
        )
        if telescopes > store.as_int(deck["telescopes"]):
            raise ValidationError(
                "observatory_telescopes_exceed_deck",
                f"{telescopes} telescopes exceed deck {deck['code']} "
                f"count {deck['telescopes']}",
            )
        booking_common.require_window_free(
            conn,
            table=_SPEC.booking_table,
            parent_key=_SPEC.parent_key,
            parent_id=deck_id,
            starts_at=starts_at,
            ends_at=ends_at,
            code=_SPEC.occupied_code,
            message=f"observatory deck {deck['code']} already has booking "
            "{clash} in that window",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO observatory_bookings (deck_id, customer_id, starts_at, "
            "ends_at, guests, purpose, telescopes, guide_requested, hourly_cents, "
            "guide_hourly_cents, deposit_cents, deposit_status, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'held', 'booked', ?)",
            (
                deck_id,
                customer_id,
                starts_at,
                ends_at,
                guests,
                purpose,
                telescopes,
                1 if guide else 0,
                store.as_int(deck["hourly_cents"]),
                store.as_int(deck["guide_hourly_cents"]) if guide else 0,
                store.as_int(deck["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", _SPEC.booking_entity, booking_id, str(deck["code"]))
    return get_booking(conn, booking_id)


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
    deck. Double settlement is refused, never silently repeated.
    """
    return venue_common.settle_deposit(conn, actor, _SPEC, booking_id, outcome, get_booking)


def _guide_lines(
    conn: sqlite3.Connection, booking: dict[str, object]
) -> list[tuple[str, int, int]]:
    """Guide line per started hour, only when a guide was booked."""
    del conn  # the snapshotted booking row carries everything needed
    if not store.as_int(booking["guide_requested"]):
        return []
    start = parse_datetime(str(booking["starts_at"]), "starts_at")
    end = parse_datetime(str(booking["ends_at"]), "ends_at")
    return [
        (
            f"Observatory guide {booking['deck_code']} "
            f"{booking['starts_at']}..{booking['ends_at']}",
            booking_common.billable_hours(start, end),
            store.as_int(booking["guide_hourly_cents"]),
        )
    ]


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rates, once.

    The deck line always bills; a requested guide adds a second
    line at its own snapshotted hourly rate.
    """
    return venue_common.invoice_hourly(
        conn, actor, _SPEC, booking_id, due_date, get_booking, extra_lines=_guide_lines
    )


def observatory_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = venue_common.booking_counts(conn, _SPEC)
    held, forfeited = venue_common.deposit_totals(conn, _SPEC)
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(telescopes), 0) AS telescopes_reserved, "
        "COALESCE(SUM(guide_requested), 0) AS guided_bookings "
        "FROM observatory_bookings WHERE status != 'cancelled'",
    )[0]
    return {
        "decks": store.fetch_count(conn, "SELECT COUNT(*) FROM observatory_decks"),
        "telescopes": store.fetch_count(
            conn, "SELECT COALESCE(SUM(telescopes), 0) FROM observatory_decks"
        ),
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "telescopes_reserved": store.as_int(totals["telescopes_reserved"]),
        "guided_bookings": store.as_int(totals["guided_bookings"]),
        "deposits_held_cents": held,
        "deposits_forfeited_cents": forfeited,
        "revenue_by_month": venue_common.revenue_by_month(conn, _SPEC),
    }
