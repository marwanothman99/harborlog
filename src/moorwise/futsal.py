"""Marina futsal court bookings.

Exclusive half-open windows of at most four hours on indoor
or outdoor international, standard or training courts, held
to the court built: non-overlapping length/width ranges,
two goals on a match court, wood indoors, asphalt and
concrete outdoors, a ceiling only indoors. Bookings declare
format, purpose, division, level, ball size, halves, foul
limit, extra time and hired equipment; coaching names its
coach, a match its referee, a tournament a second referee,
a scoreboard and a foul board, and the window holds the
stopped clock plus breaks. Prices are snapshotted; the
deposit is held outside the invoice and settled explicitly.
"""

from __future__ import annotations

import sqlite3
from datetime import time, timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor")
COURT_SIZES = ("international", "standard", "training")
SURFACES = ("wood", "synthetic", "asphalt", "concrete")
FORMATS = ("5v5", "4v4", "3v3", "shooting")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
BALL_SIZES = ("junior", "standard")
MAX_PLAYERS, MAX_SPECTATOR_SEATS, MAX_BALLS = 24, 500, 24
MAX_BALLS_USED, MAX_GLOVE_PAIRS, MAX_GLOVES_USED = 12, 8, 4
# Non-overlapping size ranges: a transposed size is refused.
COURT_SHAPES = {
    "international": ((14, 24), (3800, 4200), (2000, 2500)),
    "standard": ((10, 20), (3000, 3700), (1600, 1950)),
    "training": ((6, 14), (2000, 2900), (1200, 1550)),
}
# Indoor headroom for a lofted clearance; outdoors, none.
INDOOR_CEILING_CM = (600, 1500)
MAX_WIND_KNOTS = 20
# Age gates: junior ball, coached shorter halves, division.
MINIMUM_AGE, JUNIOR_BALL_AGE = 6, 12
JUNIOR_COACH_AGE, JUNIOR_DIVISION_AGE = 14, 18
# Unlit outdoor courts close at dusk.
UNLIT_CLOSE = time(19, 0)
# Stopped-clock breaks around a match / a tournament.
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=15), timedelta(minutes=25)
MINIMUM_PLAYERS = {"5v5": 10, "4v4": 8, "3v3": 6, "shooting": 1}
GOALS_USED = {"5v5": 2, "4v4": 2, "3v3": 2, "shooting": 1}


_VENUE = venue_bookings.bind_venue(
    "futsal",
    "court",
    4,
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
        ("Goalkeeper glove hire", "gloves_used", "glove_cents"),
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
    court_size: str = "standard",
    surface: str = "synthetic",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    foul_board: bool = False,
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
    # Wood is a hall floor; hard surfaces are laid outdoors.
    if clean_surface == "wood" and clean_kind != "indoor":
        raise ValidationError(
            "futsal_wood_floor_needs_indoor",
            "a wood futsal court is an indoor court",
        )
    if clean_surface in {"asphalt", "concrete"} and clean_kind != "outdoor":
        raise ValidationError(
            "futsal_hard_surface_needs_outdoor",
            f"an {clean_surface} futsal court is an outdoor court",
        )
    capacity_range, length_range, width_range = COURT_SHAPES[clean_size]
    _VENUE.require_range(capacity, *capacity_range, "capacity")
    _VENUE.require_range(length_cm, *length_range, "length_cm")
    _VENUE.require_range(width_cm, *width_range, "width_cm")
    if clean_size == "training":
        _VENUE.require_range(goals, 1, 2, "goals")
    elif goals != 2:
        raise ValidationError(
            "invalid_futsal_goals",
            f"a {clean_size} futsal court carries 2 goals, not {goals}",
        )
    if clean_kind == "indoor":
        _VENUE.require_range(ceiling_cm, *INDOOR_CEILING_CM, "ceiling_cm")
    elif ceiling_cm != 0:
        raise ValidationError(
            "invalid_futsal_ceiling_cm",
            "an outdoor futsal court records no ceiling",
        )
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    if floodlit and clean_kind != "outdoor":
        raise ValidationError(
            "futsal_indoor_not_floodlit",
            "an indoor futsal court carries no floodlights",
        )
    _VENUE.require_flag(scoreboard, "scoreboard")
    _VENUE.require_flag(foul_board, "foul_board")
    if foul_board and not scoreboard:
        raise ValidationError(
            "futsal_foul_board_needs_scoreboard",
            "a foul board is wired to a scoreboard",
        )
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(bib_sets, capacity, "bib_sets", noun="bib sets")
    _VENUE.require_inventory(shoe_pairs, capacity, "shoe_pairs", noun="shoe pairs")
    _VENUE.require_range(glove_pairs, 0, MAX_GLOVE_PAIRS, "glove_pairs")
    _VENUE.require_inventory(glove_pairs, capacity, "glove_pairs", noun="glove pairs")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=(
            "ball_cents",
            "bib_cents",
            "shoe_cents",
            "glove_cents",
        ),
        kind=clean_kind,
        court_size=clean_size,
        surface=clean_surface,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=1 if floodlit else 0,
        scoreboard=1 if scoreboard else 0,
        foul_board=1 if foul_board else 0,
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
            "futsal_court_not_floodlit",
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
    format: str = "5v5",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "standard",
    halves: int = 2,
    half_minutes: int = 20,
    goals_used: int = 2,
    foul_limit: int = 5,
    extra_time_minutes: int = 0,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
    shoes_used: int = 0,
    gloves_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_division = validate.require_choice(division, "division", DIVISIONS)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_ball = validate.require_choice(ball_size, "ball_size", BALL_SIZES)
    clean_coach = _VENUE.optional_name(coach, "coach")
    clean_referee = _VENUE.optional_name(referee, "referee")
    clean_second = _VENUE.optional_name(second_referee, "second_referee")
    if clean_format == "shooting" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "futsal_shooting_not_competitive",
            f"a shooting session is not a {clean_purpose}; declare 5v5, 4v4 or 3v3",
        )
    if clean_purpose == "tournament" and clean_format != "5v5":
        raise ValidationError(
            "futsal_tournament_needs_5v5",
            f"a futsal tournament is 5v5, not {clean_format}",
        )
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "futsal_coaching_needs_coach",
            "a futsal coaching session must name its coach",
        )
    if clean_purpose in {"match", "tournament"} and not clean_referee:
        raise ValidationError(
            "futsal_match_needs_referee",
            f"a futsal {clean_purpose} must name its referee",
        )
    if clean_purpose == "tournament" and not clean_second:
        raise ValidationError(
            "futsal_tournament_needs_second_referee",
            "a futsal tournament must name its second referee",
        )
    if clean_second and clean_second.casefold() == clean_referee.casefold():
        raise ValidationError(
            "futsal_referees_must_differ",
            "the second referee is not the referee",
        )
    if clean_level == "advanced" and not clean_coach:
        raise ValidationError(
            "futsal_advanced_needs_coach",
            "an advanced futsal session must name its coach",
        )
    validate.require_whole_number(
        players, "invalid_futsal_players", "players must be a whole number"
    )
    minimum = MINIMUM_PLAYERS[clean_format]
    if players < minimum or players > MAX_PLAYERS:
        raise ValidationError(
            "invalid_futsal_players",
            f"futsal {clean_format} fields {minimum}..{MAX_PLAYERS} players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if clean_division == "junior" and not (MINIMUM_AGE <= youngest_age < JUNIOR_DIVISION_AGE):
        raise ValidationError(
            "futsal_junior_division_needs_age",
            "the junior division declares a youngest player aged "
            f"{MINIMUM_AGE}..{JUNIOR_DIVISION_AGE - 1}",
        )
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "futsal_player_too_young",
            f"nobody under {MINIMUM_AGE} plays futsal; the youngest " f"player is {youngest_age}",
        )
    if youngest_age and youngest_age < JUNIOR_BALL_AGE and clean_ball != "junior":
        raise ValidationError(
            "futsal_junior_needs_junior_ball",
            f"the youngest player is {youngest_age}; under-{JUNIOR_BALL_AGE} "
            "play uses a junior ball",
        )
    if youngest_age >= JUNIOR_COACH_AGE and clean_ball == "junior":
        raise ValidationError(
            "futsal_senior_needs_standard_ball",
            f"the youngest player is {youngest_age}; play from "
            f"{JUNIOR_COACH_AGE} uses a standard ball",
        )
    if (
        youngest_age
        and youngest_age < JUNIOR_COACH_AGE
        and clean_purpose in {"match", "tournament"}
        and not clean_coach
    ):
        raise ValidationError(
            "futsal_junior_needs_coach",
            f"the youngest player is {youngest_age}; a junior " f"{clean_purpose} names its coach",
        )
    _VENUE.require_range(halves, 1, 4, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_futsal_halves",
            f"a futsal {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 10, 20, "half_minutes")
    if half_minutes not in {10, 15, 20}:
        raise ValidationError(
            "invalid_futsal_half_minutes",
            f"a futsal half is 10, 15 or 20 minutes, not {half_minutes}",
        )
    if clean_purpose in {"match", "tournament"} and half_minutes == 10:
        raise ValidationError(
            "invalid_futsal_half_minutes",
            f"a futsal {clean_purpose} half is 15 or 20 minutes, not 10",
        )
    if youngest_age and youngest_age < JUNIOR_COACH_AGE and half_minutes > 15:
        raise ValidationError(
            "futsal_junior_half_too_long",
            f"the youngest player is {youngest_age}; under-{JUNIOR_COACH_AGE} "
            "halves run at most 15 minutes",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    expected_goals = GOALS_USED[clean_format]
    if goals_used != expected_goals:
        raise ValidationError(
            "invalid_futsal_goals_used",
            f"futsal {clean_format} uses {expected_goals} goal(s), not {goals_used}",
        )
    _VENUE.require_range(foul_limit, 0, 5, "foul_limit")
    if clean_purpose in {"match", "tournament"} and foul_limit != 5:
        raise ValidationError(
            "invalid_futsal_foul_limit",
            f"a futsal {clean_purpose} plays to five accumulated fouls, " f"not {foul_limit}",
        )
    if clean_purpose not in {"match", "tournament"} and foul_limit not in {0, 5}:
        raise ValidationError(
            "invalid_futsal_foul_limit",
            f"a futsal {clean_purpose} declares no foul limit or five, " f"not {foul_limit}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 10, "extra_time_minutes")
    if extra_time_minutes not in {0, 5, 10}:
        raise ValidationError(
            "invalid_futsal_extra_time_minutes",
            f"futsal extra time is 0, 5 or 10 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "futsal_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    _VENUE.require_used(players, "players", bibs=bibs_used, shoes=shoes_used, gloves=gloves_used)
    if gloves_used > MAX_GLOVES_USED:
        raise ValidationError(
            "invalid_futsal_gloves_used",
            f"at most {MAX_GLOVES_USED} goalkeeper glove pairs are hired, " f"not {gloves_used}",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in {"match", "tournament"}:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        breaks = MATCH_BREAKS if clean_purpose == "match" else TOURNAMENT_BREAKS
        needed = timedelta(minutes=halves * half_minutes + extra_time_minutes) + breaks
        if window < needed:
            raise ValidationError(
                "futsal_window_too_short",
                f"a {halves}x{half_minutes}-minute futsal {clean_purpose} "
                f"needs at least {int(needed.total_seconds() // 60)} minutes on court",
            )
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id, players, "players")
        if clean_purpose == "tournament" and court["court_size"] != "international":
            raise ValidationError(
                "futsal_tournament_needs_international_court",
                f"court {court['code']} is a {court['court_size']} court; "
                "a tournament needs the international court",
            )
        if clean_format == "5v5" and court["court_size"] == "training":
            raise ValidationError(
                "futsal_5v5_needs_standard_court",
                f"court {court['code']} is a training court; 5v5 needs "
                "a standard or international court",
            )
        if clean_purpose == "match" and court["court_size"] == "training":
            raise ValidationError(
                "futsal_match_needs_standard_court",
                f"court {court['code']} is a training court; a match needs "
                "a standard or international court",
            )
        if goals_used > store.as_int(court["goals"]):
            raise ValidationError(
                "futsal_goals_exceed_court",
                f"{goals_used} goals for futsal court {court['code']} "
                f"with {court['goals']} goal(s)",
            )
        if clean_purpose in {"match", "tournament"} and not store.as_int(court["scoreboard"]):
            raise ValidationError(
                "futsal_match_needs_scoreboard",
                f"court {court['code']} has no scoreboard for a {clean_purpose}",
            )
        if clean_purpose == "tournament" and not store.as_int(court["foul_board"]):
            raise ValidationError(
                "futsal_tournament_needs_foul_board",
                f"court {court['code']} has no foul board for a tournament",
            )
        if court["kind"] == "indoor" and wind_knots:
            raise ValidationError(
                "futsal_indoor_wind",
                f"court {court['code']} is indoors; it declares no wind",
            )
        if wind_knots > MAX_WIND_KNOTS:
            raise ValidationError(
                "futsal_wind_too_strong",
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
            division=clean_division,
            level=clean_level,
            coach=clean_coach,
            referee=clean_referee,
            second_referee=clean_second,
            youngest_age=youngest_age,
            ball_size=clean_ball,
            halves=halves,
            half_minutes=half_minutes,
            goals_used=goals_used,
            foul_limit=foul_limit,
            extra_time_minutes=extra_time_minutes,
            wind_knots=wind_knots,
            balls_used=balls_used,
            bibs_used=bibs_used,
            shoes_used=shoes_used,
            gloves_used=gloves_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def futsal_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "courts": _VENUE.venue_count(conn),
            "courts_by_kind": _VENUE.venues_by(conn, "kind", COURT_KINDS),
            "courts_by_court_size": _VENUE.venues_by(conn, "court_size", COURT_SIZES),
            "courts_by_surface": _VENUE.venues_by(conn, "surface", SURFACES),
            "floodlit_courts": _VENUE.venues_flagged(conn, "floodlit"),
            "scoreboard_courts": _VENUE.venues_flagged(conn, "scoreboard"),
            "foul_board_courts": _VENUE.venues_flagged(conn, "foul_board"),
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
            "bookings_by_division": _VENUE.bookings_by(conn, "division", DIVISIONS),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", venue_common.LEVELS),
            "bookings_by_ball_size": _VENUE.bookings_by(conn, "ball_size", BALL_SIZES),
        },
    )
