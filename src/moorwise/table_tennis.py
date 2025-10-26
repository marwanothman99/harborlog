"""Marina table tennis hall bookings.

A hall is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one session
ending at 18:00 and another starting at 18:00 do not clash.
Halls are indoor or outdoor, and the kind is held to the hall
actually built: a sprung-wood floor and air conditioning belong
indoors, where no wind is declared, while outdoors the wind is
declared and play stops above the limit a 40 mm ball can fly
true in. A booking declares how many of the hall's tables it
will use and its format -- singles is exactly two players per
table, doubles exactly four -- its purpose, game scoring and
best-of, the ball it will use and the bats, balls, shoes and
ball robots it will hire. Coaching names its coach, a
tournament names its umpire, fields at least two tables and
plays plastic balls over a best-of-five or seven, and a robot
feeds practice and coaching only, never a match. Equipment
beyond the players, beyond the tables in use, or beyond the
hall's inventory is refused whole rather than trimmed.

The hourly rate, deposit and per-bat, per-ball, per-shoe and
per-robot hire prices are snapshotted at booking time; the
deposit is held outside the invoice and settled explicitly,
returned or forfeited, never netted against the bill. The
shared venue mechanics live in ``venue_common``; this module
carries the table tennis names, codes, the hall-shape and
booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

HALL_KINDS = ("indoor", "outdoor")
FLOORS = ("sprung-wood", "synthetic", "concrete")
FORMATS = ("singles", "doubles")
PURPOSES = ("match", "practice", "coaching", "tournament")
SCORING = ("games-11", "games-21")
BALL_TYPES = ("plastic", "celluloid")
LEVELS = venue_common.LEVELS
HALL_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_TABLES = 12
PLAYERS_PER_TABLE = 4
MAX_SPECTATOR_SEATS = 300
MAX_BALLS = 72
# A table tennis ball is the lightest in racket sport; past this
# declared wind even a plastic ball will not fly true outdoors.
MAX_WIND_KNOTS = 12
# A best-of-seven needs room to finish; booking one into a
# short slot is a scheduling error, not a short match.
BEST_OF_SEVEN_MINIMUM = timedelta(minutes=90)

_SPEC = venue_bookings.venue_spec("table_tennis", "hall", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Bat hire", "bats_used", "bat_cents"),
        ("Balls", "balls_used", "ball_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
        ("Ball robot hire", "robots_used", "robot_cents"),
    ),
    venue_filters=(("kind", HALL_KINDS),),
)


def create_hall(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    floor: str = "synthetic",
    tables: int = 1,
    spectator_seats: int = 0,
    air_conditioned: bool = False,
    bat_sets: int = 0,
    shoe_pairs: int = 0,
    balls_available: int = 0,
    robots: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    bat_cents: int = 0,
    ball_cents: int = 0,
    shoe_cents: int = 0,
    robot_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", HALL_KINDS)
    clean_floor = validate.require_choice(floor, "floor", FLOORS)
    # Sprung wood is a hall floor; outdoors it would rot.
    if clean_floor == "sprung-wood" and clean_kind != "indoor":
        raise ValidationError(
            "table_tennis_wood_floor_needs_indoor",
            "a sprung-wood table tennis hall is an indoor hall",
        )
    _VENUE.require_range(tables, 1, MAX_TABLES, "tables")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(air_conditioned, "air_conditioned")
    if air_conditioned and clean_kind != "indoor":
        raise ValidationError(
            "table_tennis_air_conditioning_needs_indoor",
            "only an indoor table tennis hall is air-conditioned",
        )
    capacity = tables * PLAYERS_PER_TABLE
    _VENUE.require_inventory(bat_sets, capacity, "bat_sets")
    _VENUE.require_inventory(shoe_pairs, capacity, "shoe_pairs")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(robots, tables, "robots")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("floor", clean_floor, "checked"),
            ("tables", tables, "checked"),
            ("spectator_seats", spectator_seats, "checked"),
            ("air_conditioned", 1 if air_conditioned else 0, "checked"),
            ("bat_sets", bat_sets, "checked"),
            ("shoe_pairs", shoe_pairs, "checked"),
            ("balls_available", balls_available, "checked"),
            ("robots", robots, "checked"),
            ("bat_cents", bat_cents, "non_negative"),
            ("ball_cents", ball_cents, "non_negative"),
            ("shoe_cents", shoe_cents, "non_negative"),
            ("robot_cents", robot_cents, "non_negative"),
        ),
    )


get_hall, list_halls, set_hall_status = _VENUE.venue_methods()


def book_hall(
    conn: sqlite3.Connection,
    actor: str,
    *,
    hall_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    tables_used: int = 1,
    format: str = "singles",
    purpose: str = "match",
    scoring: str = "games-11",
    best_of: int = 5,
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "",
    youngest_age: int = 0,
    ball_type: str = "plastic",
    wind_knots: int = 0,
    bats_used: int = 0,
    balls_used: int = 1,
    shoes_used: int = 0,
    robots_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_scoring = validate.require_choice(scoring, "scoring", SCORING)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_ball = validate.require_choice(ball_type, "ball_type", BALL_TYPES)
    clean_coach = validate.require_optional_name(coach, "invalid_table_tennis_coach", "coach")
    clean_umpire = validate.require_optional_name(umpire, "invalid_table_tennis_umpire", "umpire")
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "table_tennis_coaching_needs_coach",
            "a table tennis coaching session must name its coach",
        )
    if clean_level == "advanced" and not clean_coach:
        raise ValidationError(
            "table_tennis_advanced_needs_coach",
            "an advanced table tennis session must name its coach",
        )
    if clean_purpose == "tournament":
        if not clean_umpire:
            raise ValidationError(
                "table_tennis_tournament_needs_umpire",
                "a table tennis tournament must name its umpire",
            )
        if clean_ball != "plastic":
            raise ValidationError(
                "table_tennis_tournament_needs_plastic",
                "a table tennis tournament plays plastic balls",
            )
        if best_of < 5:
            raise ValidationError(
                "table_tennis_tournament_best_of",
                "a table tennis tournament is best of 5 or 7",
            )
    _VENUE.require_range(best_of, 3, 7, "best_of")
    if best_of in (4, 6):
        raise ValidationError(
            "invalid_table_tennis_best_of",
            f"a table tennis match is best of 3, 5 or 7, not {best_of}",
        )
    _VENUE.require_range(tables_used, 1, MAX_TABLES, "tables_used")
    if clean_purpose == "tournament" and tables_used < 2:
        raise ValidationError(
            "table_tennis_tournament_needs_tables",
            "a table tennis tournament fields at least two tables",
        )
    validate.require_whole_number(
        players, "invalid_table_tennis_players", "players must be a whole number"
    )
    per_table = 2 if clean_format == "singles" else PLAYERS_PER_TABLE
    expected = per_table * tables_used
    if players != expected:
        raise ValidationError(
            "invalid_table_tennis_players",
            f"table tennis {clean_format} on {tables_used} table(s) is exactly "
            f"{expected} players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if 0 < youngest_age < 6:
        raise ValidationError(
            "table_tennis_youngest_too_young",
            "nobody under six plays table tennis in the hall",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    if balls_used < tables_used:
        raise ValidationError(
            "table_tennis_balls_per_table",
            "every table in use needs at least one ball",
        )
    venue_common.require_used("table_tennis", "players", bats_used, players, "bats")
    venue_common.require_used("table_tennis", "players", shoes_used, players, "shoes")
    venue_common.require_used("table_tennis", "tables", robots_used, tables_used, "robots")
    if robots_used and clean_purpose not in ("practice", "coaching"):
        raise ValidationError(
            "table_tennis_robot_needs_practice",
            "a ball robot feeds practice and coaching, never a match",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    if best_of == 7:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < BEST_OF_SEVEN_MINIMUM:
            raise ValidationError(
                "table_tennis_best_of_seven_too_short",
                "a best-of-seven table tennis match needs at least 90 minutes in the hall",
            )
    with store.write_transaction(conn):
        hall = venue_common.fetch_bookable(conn, _SPEC, hall_id, customer_id)
        if hall["kind"] == "indoor" and wind_knots:
            raise ValidationError(
                "table_tennis_indoor_wind",
                f"hall {hall['code']} is indoors; it declares no wind",
            )
        if wind_knots > MAX_WIND_KNOTS:
            raise ValidationError(
                "table_tennis_wind_too_strong",
                f"{wind_knots} knots of wind is over the {MAX_WIND_KNOTS}-knot limit",
            )
        if tables_used > store.as_int(hall["tables"]):
            raise ValidationError(
                "table_tennis_tables_exceed_hall",
                f"hall {hall['code']} has {hall['tables']} table(s), not {tables_used}",
            )
        _VENUE.require_held(
            hall,
            ("bats", "bats", bats_used, "bat_sets"),
            ("shoes", "shoes", shoes_used, "shoe_pairs"),
            ("balls", "balls", balls_used, "balls_available"),
            ("robots", "robots", robots_used, "robots"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            hall,
            venue_common.BookingShell(hall_id, customer_id, starts_at, ends_at, players),
            extra=(
                ("tables_used", tables_used),
                ("format", clean_format),
                ("purpose", clean_purpose),
                ("scoring", clean_scoring),
                ("best_of", best_of),
                ("level", clean_level),
                ("coach", clean_coach),
                ("umpire", clean_umpire),
                ("youngest_age", youngest_age),
                ("ball_type", clean_ball),
                ("wind_knots", wind_knots),
                ("bats_used", bats_used),
                ("balls_used", balls_used),
                ("shoes_used", shoes_used),
                ("robots_used", robots_used),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def table_tennis_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "halls": _VENUE.venue_count(conn),
            "halls_by_kind": _VENUE.venues_by(conn, "kind", HALL_KINDS),
            "halls_by_floor": _VENUE.venues_by(conn, "floor", FLOORS),
            "air_conditioned_halls": _VENUE.venues_flagged(conn, "air_conditioned"),
            **_VENUE.venue_sums(
                conn,
                ("tables", "tables"),
                ("spectator_seats", "spectator_seats"),
                ("bat_sets", "bat_sets"),
                ("shoe_pairs", "shoe_pairs"),
                ("balls_available", "balls_available"),
                ("robots", "robots"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("players", "guests"),
                ("tables_used", "tables_used"),
                ("bats_used", "bats_used"),
                ("balls_used", "balls_used"),
                ("shoes_used", "shoes_used"),
                ("robots_used", "robots_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_scoring": _VENUE.bookings_by(conn, "scoring", SCORING),
            "bookings_by_ball_type": _VENUE.bookings_by(conn, "ball_type", BALL_TYPES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
        },
    )
