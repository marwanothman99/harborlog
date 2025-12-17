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
from moorwise.errors import ValidationError

HALL_KINDS = ("indoor", "outdoor")
FLOORS = ("sprung-wood", "synthetic", "concrete")
FORMATS = ("singles", "doubles")
PURPOSES = ("match", "practice", "coaching", "tournament")
SCORING = ("games-11", "games-21")
BALL_TYPES = ("plastic", "celluloid")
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


_VENUE = venue_bookings.bind_venue(
    "table_tennis",
    "hall",
    4,
    priced_lines=(
        ("Bat hire", "bats_used", "bat_cents"),
        ("Balls", "balls_used", "ball_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
        ("Ball robot hire", "robots_used", "robot_cents"),
    ),
    kinds=HALL_KINDS,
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
    _VENUE.require_inventories(capacity, bat_sets=bat_sets, shoe_pairs=shoe_pairs)
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(robots, tables, "robots")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "bat_cents": bat_cents,
            "ball_cents": ball_cents,
            "shoe_cents": shoe_cents,
            "robot_cents": robot_cents,
        },
        kind=clean_kind,
        floor=clean_floor,
        tables=tables,
        spectator_seats=spectator_seats,
        air_conditioned=air_conditioned,
        bat_sets=bat_sets,
        shoe_pairs=shoe_pairs,
        balls_available=balls_available,
        robots=robots,
    )


get_hall, list_halls, set_hall_status = _VENUE.venues()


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
    clean_format, clean_purpose, clean_scoring, clean_level, clean_ball = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        scoring=(scoring, SCORING),
        level=(level, venue_common.LEVELS),
        ball_type=(ball_type, BALL_TYPES),
    )
    clean_coach, clean_umpire = _VENUE.optional_names(coach=coach, umpire=umpire)
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_official(clean_purpose, clean_umpire, "umpire", ("tournament",))
    if clean_purpose == "tournament":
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
    _VENUE.require_youngest(youngest_age, 6, code="youngest_too_young")
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    if balls_used < tables_used:
        raise ValidationError(
            "table_tennis_balls_per_table",
            "every table in use needs at least one ball",
        )
    _VENUE.require_used(players, "players", bats=bats_used, shoes=shoes_used)
    _VENUE.require_used(tables_used, "tables", robots=robots_used)
    if robots_used and clean_purpose not in ("practice", "coaching"):
        raise ValidationError(
            "table_tennis_robot_needs_practice",
            "a ball robot feeds practice and coaching, never a match",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_best_of_window(starts_at, ends_at, best_of, 7, BEST_OF_SEVEN_MINIMUM)
    with store.write_transaction(conn):
        hall = _VENUE.fetch_bookable(conn, hall_id, customer_id)
        _VENUE.require_wind(hall, wind_knots, MAX_WIND_KNOTS)
        if tables_used > store.as_int(hall["tables"]):
            raise ValidationError(
                "table_tennis_tables_exceed_hall",
                f"hall {hall['code']} has {hall['tables']} table(s), not {tables_used}",
            )
        _VENUE.require_held(
            hall,
            bats=(bats_used, "bat_sets"),
            shoes=(shoes_used, "shoe_pairs"),
            balls=(balls_used, "balls_available"),
            robots=(robots_used, "robots"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            hall,
            venue_common.BookingShell(hall_id, customer_id, starts_at, ends_at, players),
            tables_used=tables_used,
            format=clean_format,
            purpose=clean_purpose,
            scoring=clean_scoring,
            best_of=best_of,
            level=clean_level,
            coach=clean_coach,
            umpire=clean_umpire,
            youngest_age=youngest_age,
            ball_type=clean_ball,
            wind_knots=wind_knots,
            bats_used=bats_used,
            balls_used=balls_used,
            shoes_used=shoes_used,
            robots_used=robots_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def table_tennis_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="halls",
        venue_by={"kind": HALL_KINDS, "floor": FLOORS},
        flagged={"air_conditioned_halls": "air_conditioned"},
        venue_sums=(
            "tables",
            "spectator_seats",
            "bat_sets",
            "shoe_pairs",
            "balls_available",
            "robots",
        ),
        booking_sums=(
            ("players", "guests"),
            "tables_used",
            "bats_used",
            "balls_used",
            "shoes_used",
            "robots_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "scoring": SCORING,
            "ball_type": BALL_TYPES,
            "level": venue_common.LEVELS,
        },
    )
