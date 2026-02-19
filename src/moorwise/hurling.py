"""Marina hurling pitch bookings.

A pitch is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
five hours. Pitches are marked full, reduced or training and held to the pitch actually
built: a full pitch is the senior rectangle, a reduced pitch the smaller club rectangle,
a training pitch the short rectangle that may carry a single H-shaped goal, and the
surface is grass, hybrid or artificial. A booking declares its format (15-a-side at
least thirty players on a full pitch, 13-a-side at least twenty-six on a full or reduced
pitch, 11-a-side and 7-a-side anywhere the party fits), purpose, division (the women's
game is camogie), level, sliotar type, halves, extra time, sin-bin and penalty-competition
use and the sliotars, hurleys, helmets, bibs and boots it will hire. Coaching and
advanced play name their coach, a match names its referee, a tournament also names a
distinct linesman and umpire, is not beginner play, fields a 15-a-side or 13-a-side game
and needs a scoreboard, goal nets and two dugouts, and the window must hold the game
clock plus breaks. Nobody under six plays, the sliotar is the one sized for the youngest
player (first-touch, quick-touch and smart-touch for the youngest, size-4 through the
youth and camogie game, size-5 for senior hurling), every player wears a helmet, every
competitive player carries a hurley, a sin bin is timed by a named timekeeper, a penalty
competition follows a full twenty minutes of tournament extra time, an unlit pitch
closes at 19:00, and equipment beyond the players or the pitch's inventory is refused
whole. Rates and hire prices are snapshotted at booking; the deposit is held outside the
invoice and settled explicitly. Shared venue mechanics live in ``venue_common``; this
module carries the gates.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

PITCH_KINDS = ("full", "reduced", "training")
SURFACES = ("grass", "hybrid", "artificial")
FORMATS = ("15-a-side", "13-a-side", "11-a-side", "7-a-side")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "camogie", "mixed", "junior")
SLIOTAR_TYPES = ("first-touch", "quick-touch", "smart-touch", "size-4", "size-5")
MAX_PLAYERS, MAX_SPECTATOR_SEATS, MAX_BALLS, MAX_BALLS_USED = 44, 3000, 24, 24
MAX_CHANGING_ROOMS, MAX_DUGOUTS = 8, 4
# Full 130-145 m by 80-90 m, reduced 100-129 m by 65-79 m, training
# 70-99 m by 45-64 m: the lengths and widths never overlap.
LENGTH_CM = {"full": (13000, 14500), "reduced": (10000, 12900), "training": (7000, 9900)}
WIDTH_CM = {"full": (8000, 9000), "reduced": (6500, 7900), "training": (4500, 6400)}
CAPACITY = {"full": (30, 44), "reduced": (22, 36), "training": (14, 28)}
MAX_WIND_KNOTS = 25
MINIMUM_AGE, SENIOR_SLIOTAR_AGE = 6, 16
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=15), timedelta(minutes=25)
MINIMUM_PLAYERS = {"15-a-side": 30, "13-a-side": 26, "11-a-side": 22, "7-a-side": 14}
FORMAT_KINDS = {
    "15-a-side": {"full"},
    "13-a-side": {"full", "reduced"},
    "11-a-side": {"full", "reduced", "training"},
    "7-a-side": {"full", "reduced", "training"},
}
HALF_MINUTES = {
    "15-a-side": {30, 35},
    "13-a-side": {25, 30},
    "11-a-side": {20, 25},
    "7-a-side": {10, 15},
}

_VENUE = venue_bookings.bind_venue(
    "hurling",
    "pitch",
    5,
    venue_table="hurling_pitches",
    label="hurling pitch",
    priced_lines=(
        ("Sliotar hire", "balls_used", "ball_cents"),
        ("Hurley hire", "hurleys_used", "hurley_cents"),
        ("Helmet hire", "helmets_used", "helmet_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Boot hire", "boots_used", "boot_cents"),
    ),
    kinds=PITCH_KINDS,
)


def create_pitch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    surface: str = "grass",
    capacity: int,
    length_cm: int,
    width_cm: int,
    goals: int = 2,
    changing_rooms: int = 0,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    goal_nets: bool = False,
    dugouts: int = 0,
    balls_available: int = 0,
    hurley_sets: int = 0,
    helmet_sets: int = 0,
    bib_sets: int = 0,
    boot_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    hurley_cents: int = 0,
    helmet_cents: int = 0,
    bib_cents: int = 0,
    boot_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", PITCH_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    _VENUE.require_kind_range(clean_kind, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_kind, "length_cm", length_cm, LENGTH_CM)
    _VENUE.require_kind_range(clean_kind, "width_cm", width_cm, WIDTH_CM)
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_kind in {"full", "reduced"} and goals != 2:
        raise ValidationError(
            "invalid_hurling_goals",
            f"a {clean_kind} hurling pitch carries 2 goals, not {goals}",
        )
    _VENUE.require_range(changing_rooms, 0, MAX_CHANGING_ROOMS, "changing_rooms")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(scoreboard=scoreboard, goal_nets=goal_nets)
    _VENUE.require_range(dugouts, 0, MAX_DUGOUTS, "dugouts")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventories(
        capacity,
        hurley_sets=hurley_sets,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
        boot_pairs=boot_pairs,
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=_VENUE.fields(locals(), "ball_cents hurley_cents helmet_cents bib_cents boot_cents"),
        **_VENUE.fields(
            locals(),
            "kind:clean_kind surface:clean_surface length_cm width_cm "
            "goals changing_rooms spectator_seats floodlit scoreboard "
            "goal_nets dugouts balls_available hurley_sets helmet_sets "
            "bib_sets boot_pairs",
        ),
    )


get_pitch, list_pitches, set_pitch_status = _VENUE.venues()


def _sliotar_for(youngest_age: int, division: str, level: str) -> str:
    """The sliotar the youngest declared player (or division) plays with."""
    if youngest_age and youngest_age < 8:
        return "first-touch"
    if youngest_age and youngest_age < 10:
        return "quick-touch"
    if youngest_age and youngest_age < 12:
        return "smart-touch"
    if youngest_age and youngest_age < SENIOR_SLIOTAR_AGE:
        return "size-4"
    if division == "camogie" or level == "beginner":
        return "size-4"
    return "size-5"


def book_pitch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    pitch_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "15-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    linesman: str = "",
    umpire: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    sliotar_type: str = "size-5",
    halves: int = 2,
    half_minutes: int = 30,
    extra_time_minutes: int = 0,
    sin_bin: bool = False,
    penalty_competition: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 6,
    hurleys_used: int = 0,
    helmets_used: int = 0,
    bibs_used: int = 0,
    boots_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_sliotar = (
        validate.require_choices(
            format=(format, FORMATS),
            purpose=(purpose, PURPOSES),
            division=(division, DIVISIONS),
            level=(level, venue_common.LEVELS),
            sliotar_type=(sliotar_type, SLIOTAR_TYPES),
        )
    )
    clean_coach, clean_referee, clean_linesman, clean_umpire, clean_timekeeper = (
        _VENUE.optional_names(
            coach=coach,
            referee=referee,
            linesman=linesman,
            umpire=umpire,
            timekeeper=timekeeper,
        )
    )
    _VENUE.require_flags(sin_bin=sin_bin, penalty_competition=penalty_competition)
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_official(clean_purpose, clean_referee, "referee")
    _VENUE.require_official(clean_purpose, clean_linesman, "linesman", ("tournament",))
    _VENUE.require_official(clean_purpose, clean_umpire, "umpire", ("tournament",))
    _VENUE.require_distinct_officials(clean_linesman, clean_referee, "linesman", "referee")
    _VENUE.require_distinct_officials(clean_umpire, clean_referee, "umpire", "referee")
    _VENUE.require_distinct_officials(clean_umpire, clean_linesman, "umpire", "linesman")
    _VENUE.require_tournament_level(clean_purpose, clean_level, code="tournament_not_beginner")
    if clean_purpose == "tournament" and clean_format not in {"15-a-side", "13-a-side"}:
        raise ValidationError(
            "hurling_tournament_format",
            f"a hurling tournament is 15-a-side or 13-a-side, not {clean_format}",
        )
    if sin_bin and clean_purpose not in {"match", "tournament"}:
        raise ValidationError(
            "hurling_sin_bin_competitive",
            "a sin bin times competitive play; practice has no black card",
        )
    if sin_bin and not clean_timekeeper:
        raise ValidationError(
            "hurling_sin_bin_needs_timekeeper",
            "a sin bin is timed; name the timekeeper",
        )
    _VENUE.require_players(
        players, clean_format, minimum=MINIMUM_PLAYERS[clean_format], maximum=MAX_PLAYERS
    )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_youngest(youngest_age, MINIMUM_AGE, code="player_too_young")
    wanted_sliotar = _sliotar_for(youngest_age, clean_division, clean_level)
    if clean_sliotar != wanted_sliotar:
        raise ValidationError(
            "hurling_wrong_sliotar",
            f"this party plays with a {wanted_sliotar} sliotar, not {clean_sliotar}",
        )
    _VENUE.require_junior_coach(youngest_age, 12, clean_coach)
    _VENUE.require_junior_coach(
        youngest_age, 14, clean_coach, clean_purpose, ("match", "tournament")
    )
    _VENUE.require_range(halves, 1, 4, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_hurling_halves",
            f"a hurling {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 10, 35, "half_minutes")
    if half_minutes not in HALF_MINUTES[clean_format]:
        allowed = ", ".join(str(value) for value in sorted(HALF_MINUTES[clean_format]))
        raise ValidationError(
            "invalid_hurling_half_minutes",
            f"a hurling {clean_format} half is {allowed} minutes, not {half_minutes}",
        )
    if youngest_age and youngest_age < 14 and half_minutes > 25:
        raise ValidationError(
            "hurling_junior_half_too_long",
            f"the youngest player is {youngest_age}; under-14 halves "
            f"run at most 25 minutes, not {half_minutes}",
        )
    if youngest_age and youngest_age < 12 and half_minutes > 20:
        raise ValidationError(
            "hurling_youth_half_too_long",
            f"the youngest player is {youngest_age}; under-12 halves "
            f"run at most 20 minutes, not {half_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 20, "extra_time_minutes")
    if extra_time_minutes not in {0, 10, 20}:
        raise ValidationError(
            "invalid_hurling_extra_time_minutes",
            f"hurling extra time is 0, 10 or 20 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "hurling_extra_time_tournament",
            "extra time settles a tournament game, not a match or practice",
        )
    if penalty_competition and clean_purpose != "tournament":
        raise ValidationError(
            "hurling_penalty_competition_tournament",
            "a penalty competition settles a tournament game, not a match or practice",
        )
    if penalty_competition and extra_time_minutes != 20:
        raise ValidationError(
            "hurling_penalty_competition_needs_extra_time",
            "a penalty competition follows twenty minutes of extra time, "
            f"not {extra_time_minutes}",
        )
    _VENUE.require_range(goals_used, 0, 2, "goals_used")
    if clean_purpose in {"match", "tournament"} and goals_used != 2:
        raise ValidationError(
            "invalid_hurling_goals_used",
            f"a hurling {clean_purpose} uses 2 goals, not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 6:
        raise ValidationError(
            "hurling_competitive_needs_sliotars",
            f"a hurling {clean_purpose} keeps at least 6 sliotars in play, not {balls_used}",
        )
    if clean_purpose == "tournament" and balls_used < 12:
        raise ValidationError(
            "hurling_tournament_needs_sliotars",
            f"a hurling tournament keeps at least 12 sliotars in play, not {balls_used}",
        )
    _VENUE.require_used(
        players,
        "players",
        hurleys=hurleys_used,
        helmets=helmets_used,
        bibs=bibs_used,
        boots=boots_used,
    )
    if helmets_used != players:
        raise ValidationError(
            "hurling_helmets_for_all",
            f"every hurling player wears a helmet: {players} "
            f"players, not {helmets_used} helmets",
        )
    if clean_purpose in {"match", "tournament"} and hurleys_used != players:
        raise ValidationError(
            "hurling_hurleys_for_all",
            f"every competitive player carries a hurley: {players} "
            f"players, not {hurleys_used} hurleys",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        halves * half_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{halves}x{half_minutes}-minute hurling",
    )
    with store.write_transaction(conn):
        pitch = _VENUE.fetch_bookable(conn, pitch_id, customer_id, players, "players")
        if pitch["kind"] not in FORMAT_KINDS[clean_format]:
            raise ValidationError(
                "hurling_format_not_on_pitch",
                f"pitch {pitch['code']} is a {pitch['kind']} pitch; "
                f"{clean_format} is not played on it",
            )
        if goals_used > store.as_int(pitch["goals"]):
            raise ValidationError(
                "hurling_goals_exceed_pitch",
                f"{goals_used} goals for hurling pitch {pitch['code']} " f"with {pitch['goals']}",
            )
        _VENUE.require_fitting(pitch, clean_purpose, "goal_nets")
        _VENUE.require_fitting(pitch, clean_purpose, "scoreboard", ("tournament",))
        if clean_purpose == "tournament" and store.as_int(pitch["dugouts"]) < 2:
            raise ValidationError(
                "hurling_tournament_needs_dugouts",
                f"pitch {pitch['code']} has {pitch['dugouts']} dugouts; " "a tournament needs two",
            )
        _VENUE.require_wind(pitch, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(pitch, starts_at, ends_at)
        _VENUE.require_held(
            pitch,
            balls=(balls_used, "balls_available"),
            hurleys=(hurleys_used, "hurley_sets"),
            helmets=(helmets_used, "helmet_sets"),
            bibs=(bibs_used, "bib_sets"),
            boots=(boots_used, "boot_pairs"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            pitch,
            venue_common.BookingShell(pitch_id, customer_id, starts_at, ends_at, players),
            **_VENUE.fields(
                locals(),
                "format:clean_format purpose:clean_purpose "
                "division:clean_division level:clean_level "
                "coach:clean_coach referee:clean_referee "
                "linesman:clean_linesman umpire:clean_umpire "
                "timekeeper:clean_timekeeper youngest_age "
                "sliotar_type:clean_sliotar halves half_minutes "
                "extra_time_minutes sin_bin penalty_competition goals_used "
                "wind_knots balls_used hurleys_used helmets_used "
                "bibs_used boots_used",
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def hurling_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="pitches",
        venue_by={"kind": PITCH_KINDS, "surface": SURFACES},
        flagged="floodlit scoreboard goal_net_pitches:goal_nets",
        venue_sums=(
            "goals changing_rooms spectator_seats dugouts balls_available "
            "hurley_sets helmet_sets bib_sets boot_pairs"
        ),
        booking_sums="players:guests balls_used hurleys_used helmets_used bibs_used boots_used",
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "sliotar_type": SLIOTAR_TYPES,
        },
    )
