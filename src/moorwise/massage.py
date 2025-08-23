"""Marina massage room bookings.

A room is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one treatment
ending at 11:00 and another starting at 11:00 do not clash. Rooms
are single, couples or suite rooms with a stated table and shower
inventory: a single room carries exactly one table, a couples room
exactly two, and a suite at least two, so a transposed kind is
refused rather than recorded. A booking declares its guests,
treatment and pressure, and the tables and showers it will use:
hot-stone work belongs on heated tables only, deep-tissue work is
firm pressure only, prenatal work is never firm, and tables,
showers or aromatherapy packs beyond the guests -- or beyond the
room's inventory -- are refused whole rather than trimmed.

The hourly rate, deposit and per-pack aromatherapy price are
snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never
netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the massage names, codes,
the room-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

ROOM_KINDS = ("single", "couples", "suite")
TREATMENTS = (
    "swedish",
    "deep-tissue",
    "sports",
    "hot-stone",
    "prenatal",
    "reflexology",
)
PRESSURES = ("light", "medium", "firm")
ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
TEMPERATURE_C = (20, 30)

_SPEC = venue_bookings.venue_spec("massage", "room", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Aromatherapy packs", "aromatherapy_packs", "aromatherapy_cents")
    ),
    venue_filters=(("kind", ROOM_KINDS),),
)


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    tables: int,
    showers: int = 0,
    heated_tables: bool = False,
    aromatherapy: bool = False,
    temperature_c: int = 24,
    hourly_cents: int,
    deposit_cents: int,
    aromatherapy_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", ROOM_KINDS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        tables,
        1,
        capacity,
        "invalid_massage_tables",
        "tables must be a whole number",
        f"a massage room of capacity {capacity} takes 1..{capacity} tables, not {tables}",
    )
    if clean_kind == "single" and tables != 1:
        raise ValidationError(
            "massage_single_room_tables",
            f"a single massage room carries exactly one table, not {tables}",
        )
    if clean_kind == "couples" and tables != 2:
        raise ValidationError(
            "massage_couples_room_tables",
            f"a couples massage room carries exactly two tables, not {tables}",
        )
    if clean_kind == "suite" and tables < 2:
        raise ValidationError(
            "massage_suite_room_tables",
            f"a massage suite carries at least two tables, not {tables}",
        )
    validate.require_int_range(
        showers,
        0,
        capacity,
        "invalid_massage_showers",
        "showers must be a whole number",
        f"a massage room of capacity {capacity} takes 0..{capacity} showers, not {showers}",
    )
    for value, field in ((heated_tables, "heated_tables"), (aromatherapy, "aromatherapy")):
        if not isinstance(value, bool):
            raise ValidationError(f"invalid_massage_{field}", f"{field} must be true or false")
    low, high = TEMPERATURE_C
    validate.require_int_range(
        temperature_c,
        low,
        high,
        "invalid_massage_temperature_c",
        "temperature_c must be a whole number",
        f"a massage room runs at {low}..{high} C, not {temperature_c}",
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
            ("tables", tables, "checked"),
            ("showers", showers, "checked"),
            ("heated_tables", int(heated_tables), "checked"),
            ("aromatherapy", int(aromatherapy), "checked"),
            ("temperature_c", temperature_c, "checked"),
            ("aromatherapy_cents", aromatherapy_cents, "non_negative"),
        ),
    )


get_room, list_rooms, set_room_status = _VENUE.venue_methods()


def book_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
    treatment: str = "swedish",
    pressure: str = "medium",
    therapist: str = "",
    tables_used: int = 1,
    showers_used: int = 0,
    aromatherapy_packs: int = 0,
) -> dict[str, object]:
    clean_treatment = validate.require_choice(treatment, "treatment", TREATMENTS)
    clean_pressure = validate.require_choice(pressure, "pressure", PRESSURES)
    clean_therapist = therapist.strip() if isinstance(therapist, str) else therapist
    if not isinstance(clean_therapist, str) or len(clean_therapist) > 120:
        raise ValidationError(
            "invalid_massage_therapist", "therapist must be a name of at most 120 characters"
        )
    validate.require_positive(guests, "guests")
    validate.require_int_range(
        tables_used,
        1,
        guests,
        "invalid_massage_tables_used",
        "tables_used must be a whole number",
        f"{guests} guests use 1..{guests} tables, not {tables_used}",
    )
    validate.require_int_range(
        showers_used,
        0,
        guests,
        "invalid_massage_showers_used",
        "showers_used must be a whole number",
        f"{guests} guests use at most {guests} showers, not {showers_used}",
    )
    validate.require_int_range(
        aromatherapy_packs,
        0,
        guests,
        "invalid_massage_aromatherapy_packs",
        "aromatherapy_packs must be a whole number",
        f"{guests} guests take at most {guests} aromatherapy packs, not {aromatherapy_packs}",
    )
    if clean_treatment == "deep-tissue" and clean_pressure != "firm":
        raise ValidationError(
            "massage_deep_tissue_needs_firm",
            "deep-tissue massage is firm pressure only",
        )
    if clean_treatment == "prenatal" and clean_pressure == "firm":
        raise ValidationError(
            "massage_prenatal_pressure",
            "prenatal massage is never firm pressure",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        room = venue_common.fetch_bookable(conn, _SPEC, room_id, customer_id)
        booking_common.require_guests_fit(
            guests,
            room["capacity"],
            f"{guests} guests exceed massage room capacity {room['capacity']}",
        )
        if clean_treatment == "hot-stone" and not store.as_int(room["heated_tables"]):
            raise ValidationError(
                "massage_hot_stone_needs_heated_tables",
                f"massage room {room['code']} has no heated tables, "
                "so it cannot host hot-stone work",
            )
        if aromatherapy_packs and not store.as_int(room["aromatherapy"]):
            raise ValidationError(
                "massage_aromatherapy_not_offered",
                f"massage room {room['code']} does not offer aromatherapy",
            )
        if tables_used > store.as_int(room["tables"]):
            raise ValidationError(
                "massage_tables_exceed_room",
                f"{tables_used} tables for massage room {room['code']} "
                f"with {room['tables']} tables",
            )
        if showers_used > store.as_int(room["showers"]):
            raise ValidationError(
                "massage_showers_exceed_room",
                f"{showers_used} showers for massage room {room['code']} "
                f"with {room['showers']} showers",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            room,
            venue_id=room_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=guests,
            extra=(
                ("treatment", clean_treatment),
                ("pressure", clean_pressure),
                ("therapist", clean_therapist),
                ("tables_used", tables_used),
                ("showers_used", showers_used),
                ("aromatherapy_packs", aromatherapy_packs),
                ("aromatherapy_cents", store.as_int(room["aromatherapy_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def massage_report(conn: sqlite3.Connection) -> dict[str, object]:
    rooms = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(tables), 0) AS tables, "
        "COALESCE(SUM(showers), 0) AS showers, "
        "COALESCE(SUM(heated_tables), 0) AS heated_table_rooms, "
        "COALESCE(SUM(aromatherapy), 0) AS aromatherapy_rooms FROM massage_rooms",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS guests, "
        "COALESCE(SUM(tables_used), 0) AS tables_used, "
        "COALESCE(SUM(showers_used), 0) AS showers_used, "
        "COALESCE(SUM(aromatherapy_packs), 0) AS aromatherapy_packs "
        "FROM massage_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM massage_rooms"),
            "rooms_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM massage_rooms GROUP BY kind", ROOM_KINDS
            ),
            "heated_table_rooms": store.as_int(rooms["heated_table_rooms"]),
            "aromatherapy_rooms": store.as_int(rooms["aromatherapy_rooms"]),
            "tables": store.as_int(rooms["tables"]),
            "showers": store.as_int(rooms["showers"]),
            "guests": store.as_int(totals["guests"]),
            "tables_used": store.as_int(totals["tables_used"]),
            "showers_used": store.as_int(totals["showers_used"]),
            "aromatherapy_packs": store.as_int(totals["aromatherapy_packs"]),
            "bookings_by_treatment": store.grouped_counts(
                conn,
                "SELECT treatment, COUNT(*) FROM massage_bookings "
                "WHERE status != 'cancelled' GROUP BY treatment",
                TREATMENTS,
            ),
            "bookings_by_pressure": store.grouped_counts(
                conn,
                "SELECT pressure, COUNT(*) FROM massage_bookings "
                "WHERE status != 'cancelled' GROUP BY pressure",
                PRESSURES,
            ),
        },
    )
