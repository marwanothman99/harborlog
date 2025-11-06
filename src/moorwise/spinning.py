"""Marina spinning studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most two hours, so one class ending
at 09:00 and another starting at 09:00 do not clash. Studios are
rhythm, endurance or mixed rooms, and the kind is held to the
equipment actually installed: a rhythm studio carries at least
one screen to ride to, an endurance studio at least one fan, and
a mixed studio both, so a transposed kind is refused rather than
recorded. A booking declares its riders, style and level, and
the bikes, heart-rate monitors and shoe pairs it will use: every
rider rides a bike, so the bikes used must equal the riders, and
monitors or shoes beyond the riders -- or beyond the studio's
inventory -- are refused whole rather than trimmed. A rhythm
class needs a rhythm or mixed studio and an endurance class an
endurance or mixed one; a HIIT class is never a beginner class,
and an advanced class must name its instructor.

The hourly rate, deposit and per-monitor and per-shoe hire prices
are snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never
netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the spinning names, codes,
the studio-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

STUDIO_KINDS = ("rhythm", "endurance", "mixed")
STYLES = ("rhythm", "endurance", "hiit", "recovery")


_VENUE = venue_bookings.bind_venue(
    "spinning",
    "studio",
    2,
    priced_lines=(
        ("Heart-rate monitor hire", "monitors_used", "monitor_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
    ),
    kinds=STUDIO_KINDS,
)


def create_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    bikes: int,
    screens: int = 0,
    fans: int = 0,
    heart_monitors: int = 0,
    shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    monitor_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    validate.require_positive(capacity, "capacity")
    _VENUE.require_inventory(bikes, capacity, "bikes", low=1)
    _VENUE.require_range(screens, 0, 12, "screens")
    _VENUE.require_inventory(fans, capacity, "fans")
    _VENUE.require_inventory(heart_monitors, capacity, "heart_monitors")
    _VENUE.require_inventory(shoe_pairs, capacity, "shoe_pairs")
    if clean_kind in {"rhythm", "mixed"} and not screens:
        raise ValidationError(
            "spinning_rhythm_studio_needs_screens",
            "a rhythm or mixed spinning studio carries at least one screen",
        )
    if clean_kind in {"endurance", "mixed"} and not fans:
        raise ValidationError(
            "spinning_endurance_studio_needs_fans",
            "an endurance or mixed spinning studio carries at least one fan",
        )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=(
            "monitor_cents",
            "shoe_cents",
        ),
        kind=clean_kind,
        bikes=bikes,
        screens=screens,
        fans=fans,
        heart_monitors=heart_monitors,
        shoe_pairs=shoe_pairs,
        monitor_cents=monitor_cents,
        shoe_cents=shoe_cents,
    )


get_studio, list_studios, set_studio_status = _VENUE.venues()


def book_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    studio_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    riders: int,
    style: str = "recovery",
    level: str = "all-levels",
    instructor: str = "",
    bikes_used: int = 0,
    monitors_used: int = 0,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_style = validate.require_choice(style, "style", STYLES)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_instructor = _VENUE.optional_name(instructor, "instructor")
    _VENUE.require_advanced_instructor(
        "spinning", clean_instructor, needed=clean_level == "advanced"
    )
    if clean_style == "hiit" and clean_level == "beginner":
        raise ValidationError(
            "spinning_hiit_needs_experience",
            "a HIIT spinning class is never a beginner class",
        )
    validate.require_positive(riders, "riders")
    _VENUE.require_used(
        riders, "riders", bikes=bikes_used, monitors=monitors_used, shoes=shoes_used
    )
    if bikes_used != riders:
        raise ValidationError(
            "spinning_each_rider_needs_a_bike",
            f"each of the {riders} spinning riders rides a bike, not {bikes_used} bikes",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    with store.write_transaction(conn):
        studio = _VENUE.fetch_bookable(conn, studio_id, customer_id, riders, "riders")
        if clean_style in {"rhythm", "endurance"} and studio["kind"] not in {
            clean_style,
            "mixed",
        }:
            raise ValidationError(
                f"spinning_{clean_style}_needs_{clean_style}_studio",
                f"a {clean_style} spinning class needs a {clean_style} or mixed studio, "
                f"not the {studio['kind']} studio {studio['code']}",
            )
        _VENUE.require_held(
            studio,
            bikes=(bikes_used, "bikes"),
            monitors=(monitors_used, "heart_monitors"),
            shoes=(shoes_used, "shoe_pairs"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            studio,
            venue_common.BookingShell(studio_id, customer_id, starts_at, ends_at, riders),
            style=clean_style,
            level=clean_level,
            instructor=clean_instructor,
            bikes_used=bikes_used,
            monitors_used=monitors_used,
            shoes_used=shoes_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def spinning_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "studios": _VENUE.venue_count(conn),
            "studios_by_kind": _VENUE.venues_by(conn, "kind", STUDIO_KINDS),
            **_VENUE.venue_sums(
                conn,
                bikes="bikes",
                screens="screens",
                fans="fans",
                heart_monitors="heart_monitors",
                shoe_pairs="shoe_pairs",
            ),
            **_VENUE.booking_sums(
                conn,
                riders="guests",
                bikes_used="bikes_used",
                monitors_used="monitors_used",
                shoes_used="shoes_used",
            ),
            "bookings_by_style": _VENUE.bookings_by(conn, "style", STYLES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", venue_common.LEVELS),
        },
    )
