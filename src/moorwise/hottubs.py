"""Marina hot tub bookings.

A tub is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one party ending
at 18:00 and another starting at 18:00 do not clash. Each tub
records what it is made of, how many guests it seats, how many of
those seats have jets, its water volume and the hottest temperature
it may be run at. The shape is checked as a whole: jet seats cannot
outnumber seats, every jet seat needs at least one jet, and the
volume must leave a sensible amount of water per guest, so a
transposed capacity is refused rather than stored.

A booking declares its guests, the youngest guest's age, the jet
seats and towels it will use and the water temperature it wants.
Children under five are not booked into a hot tub at all, the
requested temperature may not pass the tub's own maximum, and jet
seats or towels beyond the guests -- or beyond the tub -- are
refused whole rather than trimmed. The hourly rate, deposit and
per-towel hire price are snapshotted at booking time; the deposit
is held outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the hot
tub names, codes, shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

TUB_KINDS = ("cedar", "acrylic", "inflatable")
COVER_KINDS = ("hard", "soft", "none")
TUB_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_JETS = 200
MIN_VOLUME_LITRES = 200
MAX_VOLUME_LITRES = 10000
# Water each seated guest displaces room for; a tub claiming more
# seats than its volume supports is a data error, not a big tub.
LITRES_PER_GUEST = 150
# Safe soaking range in whole degrees Celsius. Forty is the
# recognised ceiling for a hot tub, so nothing here runs hotter.
TEMPERATURE_C = (32, 40)
MINIMUM_AGE = 5

_SPEC = venue_bookings.venue_spec(
    "hottub",
    "tub",
    MAX_BOOKING,
    venue_table="hot_tubs",
    booking_table="hot_tub_bookings",
    label="hot tub",
)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(("Towel hire", "towels", "towel_cents")),
    venue_filters=(("kind", TUB_KINDS),),
)


def create_tub(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "acrylic",
    capacity: int,
    jet_seats: int = 0,
    jets: int = 0,
    volume_litres: int,
    max_temperature_c: int = 38,
    cover: str = "hard",
    hourly_cents: int,
    deposit_cents: int,
    towel_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", TUB_KINDS)
    clean_cover = validate.require_choice(cover, "cover", COVER_KINDS)
    validate.require_positive(capacity, "capacity")
    _VENUE.require_range(jet_seats, 0, capacity, "jet_seats")
    _VENUE.require_range(jets, jet_seats, MAX_JETS, "jets")
    _VENUE.require_range(volume_litres, MIN_VOLUME_LITRES, MAX_VOLUME_LITRES, "volume_litres")
    if volume_litres < capacity * LITRES_PER_GUEST:
        raise ValidationError(
            "invalid_hottub_volume_litres",
            f"{volume_litres} litres is under {LITRES_PER_GUEST} litres per guest "
            f"for a hot tub seating {capacity}",
        )
    low, high = TEMPERATURE_C
    _VENUE.require_range(max_temperature_c, low, high, "max_temperature_c")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("jet_seats", jet_seats, "checked"),
            ("jets", jets, "checked"),
            ("volume_litres", volume_litres, "checked"),
            ("max_temperature_c", max_temperature_c, "checked"),
            ("cover", clean_cover, "checked"),
            ("towel_cents", towel_cents, "non_negative"),
        ),
    )


get_tub, list_tubs, set_tub_status = _VENUE.venue_methods()


def book_tub(
    conn: sqlite3.Connection,
    actor: str,
    *,
    tub_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
    youngest_age: int,
    jets_used: int = 0,
    towels: int = 0,
    temperature_c: int = 38,
) -> dict[str, object]:
    validate.require_positive(guests, "guests")
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "hottub_youngest_too_young",
            f"children under {MINIMUM_AGE} are not booked into a hot tub, "
            f"youngest guest is {youngest_age}",
        )
    _VENUE.require_range(jets_used, 0, guests, "jets_used")
    _VENUE.require_range(towels, 0, guests, "towels")
    low, high = TEMPERATURE_C
    _VENUE.require_range(temperature_c, low, high, "temperature_c")
    _VENUE.parse_booking_window(starts_at, ends_at)
    with store.write_transaction(conn):
        tub = _VENUE.fetch_bookable(conn, tub_id, customer_id, guests, "guests")
        if temperature_c > store.as_int(tub["max_temperature_c"]):
            raise ValidationError(
                "hottub_temperature_exceeds_tub",
                f"{temperature_c} C for hot tub {tub['code']} "
                f"limited to {tub['max_temperature_c']} C",
            )
        _VENUE.require_held(tub, ("jets", "jet seats", jets_used, "jet_seats"))
        return _VENUE.insert_booking(
            conn,
            actor,
            tub,
            venue_common.BookingShell(tub_id, customer_id, starts_at, ends_at, guests),
            extra=(
                ("youngest_age", youngest_age),
                ("jets_used", jets_used),
                ("towels", towels),
                ("temperature_c", temperature_c),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def hot_tub_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "tubs": _VENUE.venue_count(conn),
            "tubs_by_kind": _VENUE.venues_by(conn, "kind", TUB_KINDS),
            "tubs_by_cover": _VENUE.venues_by(conn, "cover", COVER_KINDS),
            **_VENUE.venue_sums(
                conn,
                ("jet_seats", "jet_seats"),
                ("jets", "jets"),
                ("volume_litres", "volume_litres"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("guests", "guests"),
                ("jets_used", "jets_used"),
                ("towels", "towels"),
            ),
        },
    )
