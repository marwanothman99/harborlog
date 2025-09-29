"""Marina coworking desk zone bookings.

A coworking zone is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most twelve hours, so one party
ending at 17:00 and another starting at 17:00 do not clash. Zones
are open, focus or team zones; team work belongs in a team zone
only and needs at least two workers, and call work must reserve at
least one phone booth. Both are refused whole rather than quietly
relabelled or dropped. A booking states its workers, the desks it
will use, and any monitors, phone booths and lockers it reserves;
desks cannot exceed workers or the zone's desks, monitors cannot
exceed desks used or the zone's monitors, and booths and lockers
cannot exceed workers or what the zone has.

The hourly rate, deposit and per-unit monitor and locker prices are
snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never netted
against the bill. The shared venue mechanics live in
``venue_common``; this module carries the coworking names, codes,
the zone-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

ZONE_KINDS = ("open", "focus", "team")
PURPOSES = ("solo", "team", "calls")
ZONE_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=12)

_SPEC = venue_bookings.venue_spec("coworking", "zone", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Monitor hire", "monitors_used", "monitor_cents"),
        ("Locker hire", "lockers_used", "locker_cents"),
    ),
    venue_filters=(("kind", ZONE_KINDS),),
)


def create_zone(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    desks: int,
    monitors: int,
    phone_booths: int,
    lockers: int,
    hourly_cents: int,
    deposit_cents: int,
    monitor_cents: int = 0,
    locker_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", ZONE_KINDS)
    validate.require_positive(capacity, "capacity")
    venue_common.require_inventory(_SPEC, desks, capacity, "desks", low=1)
    validate.require_int_range(
        monitors,
        0,
        desks,
        "invalid_coworking_monitors",
        "monitors must be a whole number",
        f"{desks} desks take at most {desks} monitors, not {monitors}",
    )
    validate.require_int_range(
        phone_booths,
        0,
        capacity,
        "invalid_coworking_phone_booths",
        "phone_booths must be a whole number",
        f"a coworking zone of capacity {capacity} takes at most {capacity} "
        f"phone booths, not {phone_booths}",
    )
    validate.require_int_range(
        lockers,
        0,
        capacity,
        "invalid_coworking_lockers",
        "lockers must be a whole number",
        f"a coworking zone of capacity {capacity} takes at most {capacity} "
        f"lockers, not {lockers}",
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("desks", desks, "checked"),
            ("monitors", monitors, "checked"),
            ("phone_booths", phone_booths, "checked"),
            ("lockers", lockers, "checked"),
            ("monitor_cents", monitor_cents, "non_negative"),
            ("locker_cents", locker_cents, "non_negative"),
        ),
    )


get_zone, list_zones, set_zone_status = _VENUE.venue_methods()


def book_zone(
    conn: sqlite3.Connection,
    actor: str,
    *,
    zone_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    workers: int,
    desks_used: int,
    purpose: str = "solo",
    monitors_used: int = 0,
    booths_used: int = 0,
    lockers_used: int = 0,
) -> dict[str, object]:
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    validate.require_positive(workers, "workers")
    validate.require_int_range(
        desks_used,
        1,
        workers,
        "invalid_coworking_desks_used",
        "desks_used must be a whole number",
        f"{workers} workers use 1..{workers} desks, not {desks_used}",
    )
    validate.require_int_range(
        monitors_used,
        0,
        desks_used,
        "invalid_coworking_monitors_used",
        "monitors_used must be a whole number",
        f"{desks_used} desks use at most {desks_used} monitors, not {monitors_used}",
    )
    validate.require_int_range(
        booths_used,
        0,
        workers,
        "invalid_coworking_booths_used",
        "booths_used must be a whole number",
        f"{workers} workers use at most {workers} phone booths, not {booths_used}",
    )
    validate.require_int_range(
        lockers_used,
        0,
        workers,
        "invalid_coworking_lockers_used",
        "lockers_used must be a whole number",
        f"{workers} workers use at most {workers} lockers, not {lockers_used}",
    )
    if clean_purpose == "team" and workers < 2:
        raise ValidationError(
            "coworking_team_needs_two_workers",
            f"team coworking needs at least two workers, not {workers}",
        )
    if clean_purpose == "calls" and booths_used < 1:
        raise ValidationError(
            "coworking_calls_need_booth",
            "call coworking must reserve at least one phone booth",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        zone = _VENUE.fetch_bookable(conn, zone_id, customer_id, workers, "workers")
        if clean_purpose == "team" and zone["kind"] != "team":
            raise ValidationError(
                "coworking_team_needs_team_zone",
                f"coworking zone {zone['code']} is a {zone['kind']} zone, not a team zone",
            )
        venue_common.require_held(
            _SPEC,
            zone,
            ("desks", "desks", desks_used, "desks"),
            ("monitors", "monitors", monitors_used, "monitors"),
            ("booths", "phone booths", booths_used, "phone_booths"),
            ("lockers", "lockers", lockers_used, "lockers"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            zone,
            venue_common.BookingShell(zone_id, customer_id, starts_at, ends_at, workers),
            extra=(
                ("purpose", clean_purpose),
                ("desks_used", desks_used),
                ("monitors_used", monitors_used),
                ("booths_used", booths_used),
                ("lockers_used", lockers_used),
                ("monitor_cents", store.as_int(zone["monitor_cents"])),
                ("locker_cents", store.as_int(zone["locker_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def coworking_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "zones": _VENUE.venue_count(conn),
            "zones_by_kind": _VENUE.venues_by(conn, "kind", ZONE_KINDS),
            **_VENUE.venue_sums(
                conn,
                ("desks", "desks"),
                ("monitors", "monitors"),
                ("phone_booths", "phone_booths"),
                ("lockers", "lockers"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("workers", "guests"),
                ("desks_used", "desks_used"),
                ("monitors_used", "monitors_used"),
                ("booths_used", "booths_used"),
                ("lockers_used", "lockers_used"),
            ),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
        },
    )
