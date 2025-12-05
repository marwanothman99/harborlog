"""Marina handball court bookings.

A court is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most four
hours. Courts are indoor, beach or outdoor and full, beach or half size, held to the court
actually built: a full court is longest with two goals, a beach court is the shorter sand
rectangle, a half court carries one goal, wood is a hall floor, and only an indoor court
records a ceiling or allows resin. A booking declares its format (7v7 at least fourteen
players on the full court, 6v6 at least twelve, beach 4v4 at least eight on sand, goalkeeper
practice a smaller party at one goal), purpose, level, ball size, periods, defensive system
and the balls, bibs, shoes and goalkeeper gloves it will hire. Coaching and advanced play
name their coach, a tournament names its referee and timekeeper and is not beginner play, a
match needs a scoreboard and a tournament a suspension clock too, and the window must hold
the game clock plus breaks. Nobody under six plays, juniors use the ball sized for them,
resin only where the hall allows it, an unlit beach or outdoor court closes at 19:00, and
equipment beyond the players or the court's inventory is refused whole. Rates and hire
prices are snapshotted at booking; the deposit is held outside the invoice and settled
explicitly. Shared venue mechanics live in ``venue_common``; this module carries the gates.
"""

from __future__ import annotations

import sqlite3
from datetime import time, timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS, COURT_SIZES = ("indoor", "beach", "outdoor"), ("full", "beach", "half")
SURFACES = ("wood", "synthetic", "sand", "asphalt")
FORMATS = ("7v7", "6v6", "beach-4v4", "goalkeeper-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
BALL_SIZES = ("size-0", "size-1", "size-2", "size-3")
DEFENSES = ("6-0", "5-1", "3-2-1", "man-to-man", "none")
MAX_PLAYERS, MAX_SPECTATOR_SEATS, MAX_BALLS, MAX_BALLS_USED = 30, 500, 24, 12
# Full 38-42 m, beach 25-29 m, half 19-22 m: non-overlapping ranges.
LENGTH_CM = {"full": (3800, 4200), "beach": (2500, 2900), "half": (1900, 2200)}
CAPACITY = {"full": (14, 30), "beach": (8, 16), "half": (8, 20)}
GOALS = {"full": 2, "beach": 2, "half": 1}
# Indoor headroom 7-15 m; a beach or outdoor court records none.
INDOOR_CEILING_CM = (700, 1500)
MAX_WIND_KNOTS = 20
MINIMUM_AGE, JUNIOR_AGE, SENIOR_BALL_AGE = 6, 12, 16
# Unlit beach/outdoor courts close at dusk, 19:00.
UNLIT_CLOSE = time(19, 0)
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=15), timedelta(minutes=25)
MINIMUM_PLAYERS = {"7v7": 14, "6v6": 12, "beach-4v4": 8, "goalkeeper-practice": 2}
# 6v6 trains at one goal or plays at two; the rest are fixed.
GOALS_USED = {"7v7": 2, "beach-4v4": 2, "goalkeeper-practice": 1}


_VENUE = venue_bookings.bind_venue(
    "handball",
    "court",
    4,
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
        ("Glove hire", "gloves_used", "glove_cents"),
    ),
    kinds=COURT_KINDS,
)


def create_court(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    court_size: str = "full",
    surface: str = "synthetic",
    capacity: int,
    length_cm: int,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    suspension_clock: bool = False,
    resin_allowed: bool = False,
    balls_available: int = 0,
    bib_sets: int = 0,
    shoe_pairs: int = 0,
    glove_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    bib_cents: int = 0,
    shoe_cents: int = 0,
    glove_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", COURT_KINDS)
    clean_size = validate.require_choice(court_size, "court_size", COURT_SIZES)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    if (clean_kind == "beach") != (clean_size == "beach"):
        raise ValidationError(
            "handball_beach_size_mismatch",
            "a beach handball court is beach size, and a beach-size " "court is a beach court",
        )
    if clean_surface == "wood" and clean_kind != "indoor":
        raise ValidationError(
            "handball_wood_floor_needs_indoor",
            "a wood handball court is an indoor court",
        )
    if clean_surface == "sand" and clean_kind != "beach":
        raise ValidationError(
            "handball_sand_needs_beach",
            "a sand handball court is a beach court",
        )
    if clean_kind == "beach" and clean_surface != "sand":
        raise ValidationError(
            "handball_beach_needs_sand",
            "a beach handball court is played on sand",
        )
    if clean_surface == "asphalt" and clean_kind != "outdoor":
        raise ValidationError(
            "handball_asphalt_needs_outdoor",
            "an asphalt handball court is an outdoor court",
        )
    low, high = CAPACITY[clean_size]
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = LENGTH_CM[clean_size]
    _VENUE.require_range(length_cm, low, high, "length_cm")
    expected_goals = GOALS[clean_size]
    if goals != expected_goals:
        raise ValidationError(
            "invalid_handball_goals",
            f"a {clean_size} handball court carries " f"{expected_goals} goal(s), not {goals}",
        )
    if clean_kind == "indoor":
        low, high = INDOOR_CEILING_CM
        _VENUE.require_range(ceiling_cm, low, high, "ceiling_cm")
    elif ceiling_cm != 0:
        raise ValidationError(
            "invalid_handball_ceiling_cm",
            "a beach or outdoor handball court records no ceiling",
        )
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    if floodlit and clean_kind == "indoor":
        raise ValidationError(
            "handball_indoor_not_floodlit",
            "an indoor handball court carries no floodlights",
        )
    _VENUE.require_flag(scoreboard, "scoreboard")
    _VENUE.require_flag(suspension_clock, "suspension_clock")
    if suspension_clock and not scoreboard:
        raise ValidationError(
            "handball_suspension_clock_needs_scoreboard",
            "a suspension clock is wired to a scoreboard",
        )
    _VENUE.require_flag(resin_allowed, "resin_allowed")
    if resin_allowed and clean_kind != "indoor":
        raise ValidationError(
            "handball_resin_needs_indoor",
            "resin is allowed only on an indoor handball court",
        )
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(bib_sets, capacity, "bib_sets", noun="bib sets")
    _VENUE.require_inventory(shoe_pairs, capacity, "shoe_pairs", noun="shoe pairs")
    if clean_kind == "beach" and shoe_pairs:
        raise ValidationError(
            "handball_beach_no_shoes",
            "a beach handball court lends no shoes; the game is barefoot",
        )
    _VENUE.require_inventory(glove_pairs, capacity, "glove_pairs", noun="glove pairs")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=("ball_cents", "bib_cents", "shoe_cents", "glove_cents"),
        kind=clean_kind,
        court_size=clean_size,
        surface=clean_surface,
        length_cm=length_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=1 if floodlit else 0,
        scoreboard=1 if scoreboard else 0,
        suspension_clock=1 if suspension_clock else 0,
        resin_allowed=1 if resin_allowed else 0,
        balls_available=balls_available,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        glove_pairs=glove_pairs,
        ball_cents=ball_cents,
        bib_cents=bib_cents,
        shoe_cents=shoe_cents,
        glove_cents=glove_cents,
    )


get_court, list_courts, set_court_status = _VENUE.venues()


def _require_daylight(court: dict[str, object], starts_at: str, ends_at: str) -> None:
    if court["kind"] == "indoor" or store.as_int(court["floodlit"]):
        return
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end.date() != start.date() or end.time() > UNLIT_CLOSE:
        raise ValidationError(
            "handball_court_not_floodlit",
            f"court {court['code']} has no floodlights and closes at "
            f"{UNLIT_CLOSE.strftime('%H:%M')}",
        )


def book_court(
    conn: sqlite3.Connection,
    actor: str,
    *,
    court_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "7v7",
    purpose: str = "match",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-3",
    periods: int = 2,
    period_minutes: int = 30,
    goals_used: int = 2,
    defense: str = "6-0",
    resin_used: bool = False,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
    shoes_used: int = 0,
    gloves_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_ball = validate.require_choice(ball_size, "ball_size", BALL_SIZES)
    clean_defense = validate.require_choice(defense, "defense", DEFENSES)
    clean_coach = _VENUE.optional_name(coach, "coach")
    clean_referee = _VENUE.optional_name(referee, "referee")
    clean_timekeeper = _VENUE.optional_name(timekeeper, "timekeeper")
    _VENUE.require_flag(resin_used, "resin_used")
    if clean_format == "goalkeeper-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "handball_goalkeeper_practice_not_competitive",
            f"goalkeeper practice is not a {clean_purpose}; declare 7v7 or 6v6",
        )
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "handball_coaching_needs_coach",
            "a handball coaching session must name its coach",
        )
    if clean_purpose == "tournament" and not clean_referee:
        raise ValidationError(
            "handball_tournament_needs_referee",
            "a handball tournament must name its referee",
        )
    if clean_purpose == "tournament" and not clean_timekeeper:
        raise ValidationError(
            "handball_tournament_needs_timekeeper",
            "a handball tournament must name its timekeeper",
        )
    if clean_purpose == "tournament" and clean_level == "beginner":
        raise ValidationError(
            "handball_tournament_not_beginner",
            "a handball tournament is not beginner play",
        )
    if clean_level == "advanced" and not clean_coach:
        raise ValidationError(
            "handball_advanced_needs_coach",
            "an advanced handball session must name its coach",
        )
    if clean_defense == "3-2-1" and not clean_coach:
        raise ValidationError(
            "handball_defense_needs_coach",
            "a 3-2-1 defense is coached; name the coach",
        )
    if clean_format == "goalkeeper-practice" and clean_defense != "none":
        raise ValidationError(
            "handball_goalkeeper_practice_no_defense",
            "goalkeeper practice declares no defensive system",
        )
    if clean_format == "beach-4v4" and clean_defense not in {"man-to-man", "none"}:
        raise ValidationError(
            "handball_beach_defense",
            "beach handball defends man-to-man or declares no system",
        )
    validate.require_whole_number(
        players, "invalid_handball_players", "players must be a whole number"
    )
    minimum = MINIMUM_PLAYERS[clean_format]
    if players < minimum or players > MAX_PLAYERS:
        raise ValidationError(
            "invalid_handball_players",
            f"handball {clean_format} fields {minimum}..{MAX_PLAYERS} " f"players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "handball_player_too_young",
            f"nobody under {MINIMUM_AGE} plays handball; the youngest " f"player is {youngest_age}",
        )
    if youngest_age and youngest_age < JUNIOR_AGE:
        if clean_ball not in {"size-0", "size-1"}:
            raise ValidationError(
                "handball_junior_needs_small_ball",
                f"the youngest player is {youngest_age}; under-{JUNIOR_AGE} "
                "play uses a size-0 or size-1 ball",
            )
        if clean_purpose in {"match", "tournament"} and not clean_coach:
            raise ValidationError(
                "handball_junior_needs_coach",
                f"the youngest player is {youngest_age}; a junior "
                f"{clean_purpose} names its coach",
            )
    elif youngest_age and youngest_age < SENIOR_BALL_AGE and clean_ball == "size-3":
        raise ValidationError(
            "handball_youth_not_size_3_ball",
            f"the youngest player is {youngest_age}; under-{SENIOR_BALL_AGE} "
            "play does not use the size-3 ball",
        )
    _VENUE.require_range(periods, 1, 4, "periods")
    if clean_purpose in {"match", "tournament"} and periods != 2:
        raise ValidationError(
            "invalid_handball_periods",
            f"a handball {clean_purpose} is two periods, not {periods}",
        )
    _VENUE.require_range(period_minutes, 10, 30, "period_minutes")
    if period_minutes not in {10, 15, 20, 25, 30}:
        raise ValidationError(
            "invalid_handball_period_minutes",
            f"a handball period is 10, 15, 20, 25 or 30 minutes, not {period_minutes}",
        )
    if clean_format == "beach-4v4" and period_minutes != 10:
        raise ValidationError(
            "invalid_handball_period_minutes",
            f"a beach handball period is 10 minutes, not {period_minutes}",
        )
    if clean_format != "beach-4v4" and period_minutes == 10:
        raise ValidationError(
            "invalid_handball_period_minutes",
            "a ten-minute period is the beach game; declare beach-4v4",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    expected_goals = GOALS_USED.get(clean_format)
    if expected_goals is not None and goals_used != expected_goals:
        raise ValidationError(
            "invalid_handball_goals_used",
            f"handball {clean_format} uses {expected_goals} goal(s), " f"not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    _VENUE.require_used(players, "players", bibs=bibs_used, shoes=shoes_used, gloves=gloves_used)
    if clean_format != "goalkeeper-practice" and gloves_used > 2:
        raise ValidationError(
            "invalid_handball_gloves_used",
            f"a handball game fields two goalkeepers, not {gloves_used} glove pairs",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in {"match", "tournament"}:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        breaks = MATCH_BREAKS if clean_purpose == "match" else TOURNAMENT_BREAKS
        needed = timedelta(minutes=periods * period_minutes) + breaks
        if window < needed:
            raise ValidationError(
                "handball_window_too_short",
                f"a {periods}x{period_minutes}-minute handball "
                f"{clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on court",
            )
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id, players, "players")
        if clean_format == "beach-4v4" and court["kind"] != "beach":
            raise ValidationError(
                "handball_beach_format_needs_beach_court",
                f"court {court['code']} is not a beach court; beach-4v4 " "is played on sand",
            )
        if clean_format in {"7v7", "6v6"} and court["kind"] == "beach":
            raise ValidationError(
                "handball_format_not_on_beach",
                f"court {court['code']} is a beach court; {clean_format} " "is not the beach game",
            )
        if clean_format == "7v7" and court["court_size"] != "full":
            raise ValidationError(
                "handball_7v7_needs_full_court",
                f"court {court['code']} is not a full court; 7v7 needs the full court",
            )
        if goals_used > store.as_int(court["goals"]):
            raise ValidationError(
                "handball_goals_exceed_court",
                f"{goals_used} goals for handball court {court['code']} "
                f"with {court['goals']} goals",
            )
        if clean_purpose in {"match", "tournament"} and not store.as_int(court["scoreboard"]):
            raise ValidationError(
                "handball_match_needs_scoreboard",
                f"court {court['code']} has no scoreboard for a {clean_purpose}",
            )
        if clean_purpose == "tournament" and not store.as_int(court["suspension_clock"]):
            raise ValidationError(
                "handball_tournament_needs_suspension_clock",
                f"court {court['code']} has no suspension clock for a tournament",
            )
        if resin_used and not store.as_int(court["resin_allowed"]):
            raise ValidationError(
                "handball_resin_not_allowed",
                f"court {court['code']} does not allow resin",
            )
        if court["kind"] == "indoor" and wind_knots:
            raise ValidationError(
                "handball_indoor_wind",
                f"court {court['code']} is indoors; it declares no wind",
            )
        if wind_knots > MAX_WIND_KNOTS:
            raise ValidationError(
                "handball_wind_too_strong",
                f"{wind_knots} knots of wind is over the {MAX_WIND_KNOTS}-knot limit",
            )
        _require_daylight(court, starts_at, ends_at)
        _VENUE.require_held(
            court,
            balls=(balls_used, "balls_available"),
            bibs=(bibs_used, "bib_sets"),
            shoes=(shoes_used, "shoe_pairs"),
            gloves=(gloves_used, "glove_pairs"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            court,
            venue_common.BookingShell(court_id, customer_id, starts_at, ends_at, players),
            format=clean_format,
            purpose=clean_purpose,
            level=clean_level,
            coach=clean_coach,
            referee=clean_referee,
            timekeeper=clean_timekeeper,
            youngest_age=youngest_age,
            ball_size=clean_ball,
            periods=periods,
            period_minutes=period_minutes,
            goals_used=goals_used,
            defense=clean_defense,
            resin_used=1 if resin_used else 0,
            wind_knots=wind_knots,
            balls_used=balls_used,
            bibs_used=bibs_used,
            shoes_used=shoes_used,
            gloves_used=gloves_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def handball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "courts": _VENUE.venue_count(conn),
            "courts_by_kind": _VENUE.venues_by(conn, "kind", COURT_KINDS),
            "courts_by_court_size": _VENUE.venues_by(conn, "court_size", COURT_SIZES),
            "courts_by_surface": _VENUE.venues_by(conn, "surface", SURFACES),
            "floodlit_courts": _VENUE.venues_flagged(conn, "floodlit"),
            "scoreboard_courts": _VENUE.venues_flagged(conn, "scoreboard"),
            "suspension_clock_courts": _VENUE.venues_flagged(conn, "suspension_clock"),
            "resin_allowed_courts": _VENUE.venues_flagged(conn, "resin_allowed"),
            **_VENUE.venue_sums(
                conn,
                goals="goals",
                spectator_seats="spectator_seats",
                balls_available="balls_available",
                bib_sets="bib_sets",
                shoe_pairs="shoe_pairs",
                glove_pairs="glove_pairs",
            ),
            **_VENUE.booking_sums(
                conn,
                players="guests",
                balls_used="balls_used",
                bibs_used="bibs_used",
                shoes_used="shoes_used",
                gloves_used="gloves_used",
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", venue_common.LEVELS),
            "bookings_by_ball_size": _VENUE.bookings_by(conn, "ball_size", BALL_SIZES),
            "bookings_by_defense": _VENUE.bookings_by(conn, "defense", DEFENSES),
        },
    )
