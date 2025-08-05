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

from moorwise import booking_common, store, validate, venue_bookings, venue_common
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
    validate.require_int_range(
        jet_seats,
        0,
        capacity,
        "invalid_hottub_jet_seats",
        "jet_seats must be a whole number",
        f"a hot tub seating {capacity} takes 0..{capacity} jet seats, not {jet_seats}",
    )
    validate.require_int_range(
        jets,
        jet_seats,
        MAX_JETS,
        "invalid_hottub_jets",
        "jets must be a whole number",
        f"{jet_seats} jet seats need {jet_seats}..{MAX_JETS} jets, not {jets}",
    )
    validate.require_int_range(
        volume_litres,
        MIN_VOLUME_LITRES,
        MAX_VOLUME_LITRES,
        "invalid_hottub_volume_litres",
        "volume_litres must be a whole number",
        f"a hot tub holds {MIN_VOLUME_LITRES}..{MAX_VOLUME_LITRES} litres, " f"not {volume_litres}",
    )
    if volume_litres < capacity * LITRES_PER_GUEST:
        raise ValidationError(
            "invalid_hottub_volume_litres",
            f"{volume_litres} litres is under {LITRES_PER_GUEST} litres per guest "
            f"for a hot tub seating {capacity}",
        )
    low, high = TEMPERATURE_C
    validate.require_int_range(
        max_temperature_c,
        low,
        high,
        "invalid_hottub_max_temperature_c",
        "max_temperature_c must be a whole number",
        f"a hot tub runs at {low}..{high} C, not {max_temperature_c}",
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
            ("jet_seats", jet_seats, "checked"),
            ("jets", jets, "checked"),
            ("volume_litres", volume_litres, "checked"),
            ("max_temperature_c", max_temperature_c, "checked"),
            ("cover", clean_cover, "checked"),
            ("towel_cents", towel_cents, "non_negative"),
        ),
    )


get_tub = _VENUE.get_venue


list_tubs = _VENUE.list_venues


set_tub_status = _VENUE.set_venue_status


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
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_hottub_youngest_age",
        "youngest_age must be a whole number",
        f"youngest_age must be 0..120, not {youngest_age}",
    )
    if youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "hottub_youngest_too_young",
            f"children under {MINIMUM_AGE} are not booked into a hot tub, "
            f"youngest guest is {youngest_age}",
        )
    validate.require_int_range(
        jets_used,
        0,
        guests,
        "invalid_hottub_jets_used",
        "jets_used must be a whole number",
        f"{guests} guests use at most {guests} jet seats, not {jets_used}",
    )
    validate.require_int_range(
        towels,
        0,
        guests,
        "invalid_hottub_towels",
        "towels must be a whole number",
        f"{guests} guests use at most {guests} towels, not {towels}",
    )
    low, high = TEMPERATURE_C
    validate.require_int_range(
        temperature_c,
        low,
        high,
        "invalid_hottub_temperature_c",
        "temperature_c must be a whole number",
        f"a hot tub booking runs at {low}..{high} C, not {temperature_c}",
    )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        tub = venue_common.fetch_bookable(conn, _SPEC, tub_id, customer_id)
        booking_common.require_guests_fit(
            guests,
            tub["capacity"],
            f"{guests} guests exceed hot tub capacity {tub['capacity']}",
        )
        if temperature_c > store.as_int(tub["max_temperature_c"]):
            raise ValidationError(
                "hottub_temperature_exceeds_tub",
                f"{temperature_c} C for hot tub {tub['code']} "
                f"limited to {tub['max_temperature_c']} C",
            )
        if jets_used > store.as_int(tub["jet_seats"]):
            raise ValidationError(
                "hottub_jets_exceed_tub",
                f"{jets_used} jet seats for hot tub {tub['code']} "
                f"with {tub['jet_seats']} jet seats",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            tub,
            venue_id=tub_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=guests,
            extra=(
                ("youngest_age", youngest_age),
                ("jets_used", jets_used),
                ("towels", towels),
                ("temperature_c", temperature_c),
                ("towel_cents", store.as_int(tub["towel_cents"])),
            ),
        )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def hot_tub_report(conn: sqlite3.Connection) -> dict[str, object]:
    tubs = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(jet_seats), 0) AS jet_seats, "
        "COALESCE(SUM(jets), 0) AS jets, "
        "COALESCE(SUM(volume_litres), 0) AS volume_litres FROM hot_tubs",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS guests, "
        "COALESCE(SUM(jets_used), 0) AS jets_used, "
        "COALESCE(SUM(towels), 0) AS towels "
        "FROM hot_tub_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "tubs": store.fetch_count(conn, "SELECT COUNT(*) FROM hot_tubs"),
            "tubs_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM hot_tubs GROUP BY kind", TUB_KINDS
            ),
            "tubs_by_cover": store.grouped_counts(
                conn, "SELECT cover, COUNT(*) FROM hot_tubs GROUP BY cover", COVER_KINDS
            ),
            "jet_seats": store.as_int(tubs["jet_seats"]),
            "jets": store.as_int(tubs["jets"]),
            "volume_litres": store.as_int(tubs["volume_litres"]),
            "guests": store.as_int(totals["guests"]),
            "jets_used": store.as_int(totals["jets_used"]),
            "towels": store.as_int(totals["towels"]),
        },
    )
