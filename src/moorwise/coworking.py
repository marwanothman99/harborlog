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

from moorwise import booking_common, store, validate, venue_bookings, venue_common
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
    validate.require_int_range(
        desks,
        1,
        capacity,
        "invalid_coworking_desks",
        "desks must be a whole number",
        f"a coworking zone of capacity {capacity} takes 1..{capacity} desks, not {desks}",
    )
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
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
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


get_zone = _VENUE.get_venue


def list_zones(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return _VENUE.list_venues(
        conn, status=status, limit=limit, filters=(("kind", kind, ZONE_KINDS),)
    )


set_zone_status = _VENUE.set_venue_status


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
        zone = venue_common.fetch_bookable(conn, _SPEC, zone_id, customer_id)
        booking_common.require_guests_fit(
            workers,
            zone["capacity"],
            f"{workers} workers exceed coworking zone capacity {zone['capacity']}",
        )
        if clean_purpose == "team" and zone["kind"] != "team":
            raise ValidationError(
                "coworking_team_needs_team_zone",
                f"coworking zone {zone['code']} is a {zone['kind']} zone, not a team zone",
            )
        if desks_used > store.as_int(zone["desks"]):
            raise ValidationError(
                "coworking_desks_exceed_zone",
                f"{desks_used} desks for coworking zone {zone['code']} "
                f"with {zone['desks']} desks",
            )
        if monitors_used > store.as_int(zone["monitors"]):
            raise ValidationError(
                "coworking_monitors_exceed_zone",
                f"{monitors_used} monitors for coworking zone {zone['code']} "
                f"with {zone['monitors']} monitors",
            )
        if booths_used > store.as_int(zone["phone_booths"]):
            raise ValidationError(
                "coworking_booths_exceed_zone",
                f"{booths_used} phone booths for coworking zone {zone['code']} "
                f"with {zone['phone_booths']} phone booths",
            )
        if lockers_used > store.as_int(zone["lockers"]):
            raise ValidationError(
                "coworking_lockers_exceed_zone",
                f"{lockers_used} lockers for coworking zone {zone['code']} "
                f"with {zone['lockers']} lockers",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            zone,
            venue_id=zone_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=workers,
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


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def coworking_report(conn: sqlite3.Connection) -> dict[str, object]:
    zones = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(desks), 0) AS desks, "
        "COALESCE(SUM(monitors), 0) AS monitors, "
        "COALESCE(SUM(phone_booths), 0) AS phone_booths, "
        "COALESCE(SUM(lockers), 0) AS lockers FROM coworking_zones",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS workers, "
        "COALESCE(SUM(desks_used), 0) AS desks_used, "
        "COALESCE(SUM(monitors_used), 0) AS monitors_used, "
        "COALESCE(SUM(booths_used), 0) AS booths_used, "
        "COALESCE(SUM(lockers_used), 0) AS lockers_used "
        "FROM coworking_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "zones": store.fetch_count(conn, "SELECT COUNT(*) FROM coworking_zones"),
            "zones_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM coworking_zones GROUP BY kind", ZONE_KINDS
            ),
            "desks": store.as_int(zones["desks"]),
            "monitors": store.as_int(zones["monitors"]),
            "phone_booths": store.as_int(zones["phone_booths"]),
            "lockers": store.as_int(zones["lockers"]),
            "workers": store.as_int(totals["workers"]),
            "desks_used": store.as_int(totals["desks_used"]),
            "monitors_used": store.as_int(totals["monitors_used"]),
            "booths_used": store.as_int(totals["booths_used"]),
            "lockers_used": store.as_int(totals["lockers_used"]),
            "bookings_by_purpose": store.grouped_counts(
                conn,
                "SELECT purpose, COUNT(*) FROM coworking_bookings "
                "WHERE status != 'cancelled' GROUP BY purpose",
                PURPOSES,
            ),
        },
    )
