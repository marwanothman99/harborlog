"""Marina field hockey pitch bookings.

A pitch is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
four hours. Pitches are outdoor or indoor and full, half or training size, held to the
pitch actually built: a full pitch is the long two-goal rectangle, a half pitch keeps the
full width at half the length, a training pitch is smaller still, water-based and hybrid
turfs live outdoors, only an indoor pitch records a ceiling, and a watering system serves
only a turf that is watered. A booking declares its format (11v11 at least twenty-two
players on the full pitch, 7v7 at least fourteen, 5v5 at least ten, goalkeeper practice
a smaller party at one goal), purpose, division, level, quarters and the balls, sticks,
shin guards, bibs and goalkeeper kits it will hire. Coaching and advanced play name their
coach, a tournament names its two umpires and is not beginner play, a match needs a
scoreboard and a tournament a video umpire too, a water-based pitch is watered before a
match, and the window must hold the game clock plus breaks. Nobody under six plays, an
unlit outdoor pitch closes at 19:00, and equipment beyond the players or the pitch's
inventory is refused whole. Rates and hire prices are snapshotted at booking; the deposit
is held outside the invoice and settled explicitly. Shared venue mechanics live in
``venue_common``; this module carries the gates.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

PITCH_KINDS, PITCH_SIZES = ("outdoor", "indoor"), ("full", "half", "training")
SURFACES = ("water-based", "sand-dressed", "hybrid", "synthetic")
FORMATS = ("11v11", "7v7", "5v5", "goalkeeper-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
MAX_PLAYERS, MAX_SPECTATOR_SEATS, MAX_BALLS, MAX_BALLS_USED = 40, 1000, 36, 18
MAX_DUGOUTS, MAX_KEEPER_KITS = 4, 4
# Full 85-92 m, half 45-47 m, training 25-44 m: non-overlapping lengths.
LENGTH_CM = {"full": (8500, 9200), "half": (4500, 4700), "training": (2500, 4400)}
WIDTH_CM = {"full": (5000, 5600), "half": (4800, 5600), "training": (1800, 4700)}
CAPACITY = {"full": (22, 40), "half": (14, 28), "training": (10, 24)}
# Indoor headroom 5-12 m; an outdoor pitch records none.
INDOOR_CEILING_CM = (500, 1200)
MAX_WIND_KNOTS = 25
MINIMUM_AGE, JUNIOR_AGE, MASTERS_AGE = 6, 12, 35
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=15), timedelta(minutes=25)
MINIMUM_PLAYERS = {"11v11": 22, "7v7": 14, "5v5": 10, "goalkeeper-practice": 2}
GOALS_USED = {"11v11": 2, "7v7": 2, "goalkeeper-practice": 1}
WATERED_SURFACES = {"water-based", "hybrid"}


_VENUE = venue_bookings.bind_venue(
    "field_hockey",
    "pitch",
    4,
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Stick hire", "sticks_used", "stick_cents"),
        ("Shin guard hire", "shin_guards_used", "shin_guard_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Goalkeeper kit hire", "keeper_kits_used", "keeper_kit_cents"),
    ),
    kinds=PITCH_KINDS,
    venue_table="field_hockey_pitches",
    label="field hockey pitch",
)


def create_pitch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "outdoor",
    pitch_size: str = "full",
    surface: str = "water-based",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    video_umpire: bool = False,
    watering_system: bool = False,
    dugouts: int = 0,
    balls_available: int = 0,
    stick_sets: int = 0,
    shin_guard_sets: int = 0,
    bib_sets: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    stick_cents: int = 0,
    shin_guard_cents: int = 0,
    bib_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", PITCH_KINDS)
    clean_size = validate.require_choice(pitch_size, "pitch_size", PITCH_SIZES)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    if clean_kind == "indoor" and clean_size != "training":
        raise ValidationError(
            "field_hockey_indoor_needs_training_pitch",
            "an indoor field hockey pitch is a training-size court",
        )
    if clean_kind == "indoor" and clean_surface != "synthetic":
        raise ValidationError(
            "field_hockey_indoor_needs_synthetic",
            "an indoor field hockey pitch is synthetic",
        )
    low, high = CAPACITY[clean_size]
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = LENGTH_CM[clean_size]
    _VENUE.require_range(length_cm, low, high, "length_cm")
    low, high = WIDTH_CM[clean_size]
    _VENUE.require_range(width_cm, low, high, "width_cm")
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_size in {"full", "half"} and goals != 2:
        raise ValidationError(
            "invalid_field_hockey_goals",
            f"a {clean_size} field hockey pitch carries two goals, not {goals}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flag(scoreboard, "scoreboard")
    _VENUE.require_flag(video_umpire, "video_umpire")
    if video_umpire and not scoreboard:
        raise ValidationError(
            "field_hockey_video_umpire_needs_scoreboard",
            "a video umpire system is wired to a scoreboard",
        )
    _VENUE.require_flag(watering_system, "watering_system")
    if watering_system and clean_surface not in WATERED_SURFACES:
        raise ValidationError(
            "field_hockey_watering_needs_watered_turf",
            f"a {clean_surface} pitch is not watered; watering serves "
            "water-based and hybrid turf",
        )
    _VENUE.require_range(dugouts, 0, MAX_DUGOUTS, "dugouts")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(stick_sets, capacity, "stick_sets", noun="stick sets")
    _VENUE.require_inventory(shin_guard_sets, capacity, "shin_guard_sets", noun="shin guard sets")
    _VENUE.require_inventory(bib_sets, capacity, "bib_sets", noun="bib sets")
    _VENUE.require_range(keeper_kits, 0, MAX_KEEPER_KITS, "keeper_kits")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "ball_cents": ball_cents,
            "stick_cents": stick_cents,
            "shin_guard_cents": shin_guard_cents,
            "bib_cents": bib_cents,
            "keeper_kit_cents": keeper_kit_cents,
        },
        kind=clean_kind,
        pitch_size=clean_size,
        surface=clean_surface,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=1 if floodlit else 0,
        scoreboard=1 if scoreboard else 0,
        video_umpire=1 if video_umpire else 0,
        watering_system=1 if watering_system else 0,
        dugouts=dugouts,
        balls_available=balls_available,
        stick_sets=stick_sets,
        shin_guard_sets=shin_guard_sets,
        bib_sets=bib_sets,
        keeper_kits=keeper_kits,
    )


get_pitch, list_pitches, set_pitch_status = _VENUE.venues()


def book_pitch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    pitch_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "11v11",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "",
    second_umpire: str = "",
    youngest_age: int = 0,
    quarters: int = 4,
    quarter_minutes: int = 15,
    goals_used: int = 2,
    extra_time_minutes: int = 0,
    pitch_watered: bool = False,
    wind_knots: int = 0,
    balls_used: int = 1,
    sticks_used: int = 0,
    shin_guards_used: int = 0,
    bibs_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_division = validate.require_choice(division, "division", DIVISIONS)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_coach = _VENUE.optional_name(coach, "coach")
    clean_umpire = _VENUE.optional_name(umpire, "umpire")
    clean_second = _VENUE.optional_name(second_umpire, "second_umpire")
    _VENUE.require_flag(pitch_watered, "pitch_watered")
    if clean_format == "goalkeeper-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "field_hockey_goalkeeper_practice_not_competitive",
            f"goalkeeper practice is not a {clean_purpose}; declare 11v11 or 7v7",
        )
    if clean_purpose == "tournament" and clean_format != "11v11":
        raise ValidationError(
            "field_hockey_tournament_needs_11v11",
            "a field hockey tournament is 11v11",
        )
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "field_hockey_coaching_needs_coach",
            "a field hockey coaching session must name its coach",
        )
    if clean_purpose in {"match", "tournament"} and not clean_umpire:
        raise ValidationError(
            "field_hockey_match_needs_umpire",
            f"a field hockey {clean_purpose} must name its umpire",
        )
    if clean_purpose == "tournament" and not clean_second:
        raise ValidationError(
            "field_hockey_tournament_needs_second_umpire",
            "a field hockey tournament must name its second umpire",
        )
    if clean_second and clean_second == clean_umpire:
        raise ValidationError(
            "field_hockey_umpires_must_differ",
            "the two umpires are two people, not one name twice",
        )
    if clean_purpose == "tournament" and clean_level == "beginner":
        raise ValidationError(
            "field_hockey_tournament_not_beginner",
            "a field hockey tournament is not beginner play",
        )
    if clean_level == "advanced" and not clean_coach:
        raise ValidationError(
            "field_hockey_advanced_needs_coach",
            "an advanced field hockey session must name its coach",
        )
    validate.require_whole_number(
        players, "invalid_field_hockey_players", "players must be a whole number"
    )
    minimum = MINIMUM_PLAYERS[clean_format]
    if players < minimum or players > MAX_PLAYERS:
        raise ValidationError(
            "invalid_field_hockey_players",
            f"field hockey {clean_format} fields {minimum}..{MAX_PLAYERS} "
            f"players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "field_hockey_player_too_young",
            f"nobody under {MINIMUM_AGE} plays field hockey; the youngest "
            f"player is {youngest_age}",
        )
    if clean_division == "junior" and not MINIMUM_AGE <= youngest_age < 18:
        raise ValidationError(
            "field_hockey_junior_needs_youngest_age",
            "a junior division declares a youngest player aged 6..17",
        )
    if clean_division == "masters" and youngest_age and youngest_age < MASTERS_AGE:
        raise ValidationError(
            "field_hockey_masters_needs_35",
            f"a masters division's youngest player is {youngest_age}; "
            f"masters hockey starts at {MASTERS_AGE}",
        )
    if (
        youngest_age
        and youngest_age < JUNIOR_AGE
        and clean_purpose in {"match", "tournament"}
        and not clean_coach
    ):
        raise ValidationError(
            "field_hockey_junior_needs_coach",
            f"the youngest player is {youngest_age}; a junior " f"{clean_purpose} names its coach",
        )
    _VENUE.require_range(quarters, 1, 4, "quarters")
    if clean_purpose in {"match", "tournament"} and quarters != 4:
        raise ValidationError(
            "invalid_field_hockey_quarters",
            f"a field hockey {clean_purpose} is four quarters, not {quarters}",
        )
    _VENUE.require_range(quarter_minutes, 10, 15, "quarter_minutes")
    if quarter_minutes not in {10, 12, 15}:
        raise ValidationError(
            "invalid_field_hockey_quarter_minutes",
            f"a field hockey quarter is 10, 12 or 15 minutes, not {quarter_minutes}",
        )
    if (
        clean_purpose in {"match", "tournament"}
        and clean_format == "11v11"
        and quarter_minutes != 15
    ):
        raise ValidationError(
            "invalid_field_hockey_quarter_minutes",
            f"an 11v11 {clean_purpose} plays 15-minute quarters, not {quarter_minutes}",
        )
    if youngest_age and youngest_age < JUNIOR_AGE and quarter_minutes > 12:
        raise ValidationError(
            "invalid_field_hockey_quarter_minutes",
            f"the youngest player is {youngest_age}; under-{JUNIOR_AGE} "
            "quarters run at most 12 minutes",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    expected_goals = GOALS_USED.get(clean_format)
    if expected_goals is not None and goals_used != expected_goals:
        raise ValidationError(
            "invalid_field_hockey_goals_used",
            f"field hockey {clean_format} uses {expected_goals} goal(s), " f"not {goals_used}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 10, "extra_time_minutes")
    if extra_time_minutes not in {0, 5, 10}:
        raise ValidationError(
            "invalid_field_hockey_extra_time",
            f"extra time is 0, 5 or 10 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "field_hockey_extra_time_needs_tournament",
            "extra time is played in a tournament, not a " f"{clean_purpose}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    _VENUE.require_used(
        players,
        "players",
        sticks=sticks_used,
        shin_guards=shin_guards_used,
        bibs=bibs_used,
        keeper_kits=keeper_kits_used,
    )
    if clean_format != "goalkeeper-practice" and keeper_kits_used > 2:
        raise ValidationError(
            "invalid_field_hockey_keeper_kits_used",
            f"a field hockey game fields two goalkeepers, not {keeper_kits_used} kits",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in {"match", "tournament"}:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        breaks = MATCH_BREAKS if clean_purpose == "match" else TOURNAMENT_BREAKS
        needed = timedelta(minutes=quarters * quarter_minutes + extra_time_minutes) + breaks
        if window < needed:
            raise ValidationError(
                "field_hockey_window_too_short",
                f"a {quarters}x{quarter_minutes}-minute field hockey "
                f"{clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on pitch",
            )
    with store.write_transaction(conn):
        pitch = _VENUE.fetch_bookable(conn, pitch_id, customer_id, players, "players")
        if clean_format == "11v11" and pitch["pitch_size"] != "full":
            raise ValidationError(
                "field_hockey_11v11_needs_full_pitch",
                f"pitch {pitch['code']} is not a full pitch; 11v11 needs the full pitch",
            )
        if clean_format == "7v7" and pitch["pitch_size"] == "training":
            raise ValidationError(
                "field_hockey_7v7_needs_half_pitch",
                f"pitch {pitch['code']} is a training pitch; 7v7 needs " "at least a half pitch",
            )
        if goals_used > store.as_int(pitch["goals"]):
            raise ValidationError(
                "field_hockey_goals_exceed_pitch",
                f"{goals_used} goals for field hockey pitch {pitch['code']} "
                f"with {pitch['goals']} goals",
            )
        if clean_purpose in {"match", "tournament"} and not store.as_int(pitch["scoreboard"]):
            raise ValidationError(
                "field_hockey_match_needs_scoreboard",
                f"pitch {pitch['code']} has no scoreboard for a {clean_purpose}",
            )
        if clean_purpose == "tournament" and not store.as_int(pitch["video_umpire"]):
            raise ValidationError(
                "field_hockey_tournament_needs_video_umpire",
                f"pitch {pitch['code']} has no video umpire for a tournament",
            )
        if pitch_watered and not store.as_int(pitch["watering_system"]):
            raise ValidationError(
                "field_hockey_pitch_not_watered",
                f"pitch {pitch['code']} has no watering system to water it with",
            )
        if (
            clean_purpose in {"match", "tournament"}
            and pitch["surface"] == "water-based"
            and not pitch_watered
        ):
            raise ValidationError(
                "field_hockey_water_based_needs_watering",
                f"pitch {pitch['code']} is water-based; a {clean_purpose} "
                "is played on a watered pitch",
            )
        _VENUE.require_wind(pitch, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(pitch, starts_at, ends_at)
        _VENUE.require_held(
            pitch,
            balls=(balls_used, "balls_available"),
            sticks=(sticks_used, "stick_sets"),
            shin_guards=(shin_guards_used, "shin_guard_sets"),
            bibs=(bibs_used, "bib_sets"),
            keeper_kits=(keeper_kits_used, "keeper_kits"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            pitch,
            venue_common.BookingShell(pitch_id, customer_id, starts_at, ends_at, players),
            format=clean_format,
            purpose=clean_purpose,
            division=clean_division,
            level=clean_level,
            coach=clean_coach,
            umpire=clean_umpire,
            second_umpire=clean_second,
            youngest_age=youngest_age,
            quarters=quarters,
            quarter_minutes=quarter_minutes,
            goals_used=goals_used,
            extra_time_minutes=extra_time_minutes,
            pitch_watered=1 if pitch_watered else 0,
            wind_knots=wind_knots,
            balls_used=balls_used,
            sticks_used=sticks_used,
            shin_guards_used=shin_guards_used,
            bibs_used=bibs_used,
            keeper_kits_used=keeper_kits_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def field_hockey_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="pitches",
        venue_by={"kind": PITCH_KINDS, "pitch_size": PITCH_SIZES, "surface": SURFACES},
        flagged={
            "floodlit_pitches": "floodlit",
            "scoreboard_pitches": "scoreboard",
            "video_umpire_pitches": "video_umpire",
            "watering_system_pitches": "watering_system",
        },
        venue_sums=(
            "goals",
            "spectator_seats",
            "dugouts",
            "balls_available",
            "stick_sets",
            "shin_guard_sets",
            "bib_sets",
            "keeper_kits",
        ),
        booking_sums=(
            ("players", "guests"),
            "balls_used",
            "sticks_used",
            "shin_guards_used",
            "bibs_used",
            "keeper_kits_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
        },
    )
