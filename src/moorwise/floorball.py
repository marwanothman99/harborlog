"""Marina floorball rink bookings.

A rink is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Floorball is the indoor stick game played inside low boards
that keep the light plastic ball in play: five court players
and a goalkeeper a side on the full rink, three a side on the
small rink, the goalkeeper playing without a stick in a mask
and padded kit. Rinks are full, small or training, and the
shape is held to the rink actually built: a full rink is about
forty by twenty metres with a goal at each end, a small rink
is cut down for the three-a-side game, a training rink may
carry one goal, parquet is a hall floor laid only on the
bigger rinks, and every rink is indoors under a recorded
ceiling with boards around it. A booking declares its format
-- six-a-side fields at least twelve players on the full rink,
three-a-side at least six on the small rink, skills practice
a smaller party at one goal -- its purpose, division and
level, periods and period length, the ball it will play with,
and the balls, sticks, bibs, goalkeeper kits and eyewear it
will hire. Coaching and advanced play name their coach, a
match names its referee and a tournament a distinct second
referee, a competitive game is played in front of a scoreboard
with penalty benches for the two-minute suspensions, a
tournament may run to extra time and a penalty shootout, and
the window must hold the game clock plus breaks. Nobody under
six plays, juniors wear protective eyewear, under-twelves play
shorter periods under a named coach, and equipment beyond the
players, or beyond the rink's inventory, is refused whole
rather than trimmed: a goalkeeper carries no stick, so sticks
never cover the whole party in a competitive game.

The hourly rate, deposit and per-ball, per-stick, per-bib,
per-goalkeeper-kit and per-eyewear hire prices are snapshotted
at booking time; the deposit is held outside the invoice and
settled explicitly, returned or forfeited, never netted
against the bill. The shared venue mechanics live in
``venue_common``; this module carries the floorball names,
codes, the rink-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

RINK_KINDS = ("full", "small", "training")
SURFACES = ("synthetic", "parquet", "sport-court")
FORMATS = ("six-a-side", "three-a-side", "skills-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
BALL_TYPES = ("standard", "soft")
MAX_SPECTATOR_SEATS = 1000
MAX_BALLS = 36
MAX_BALLS_USED = 12
MAX_KEEPER_KITS = 4
# A full floorball rink runs about 40 m by 20 m inside its
# boards with a goal at each end; the small rink is cut down
# for three-a-side and the training rink further still. The
# length ranges do not overlap, so a transposed size is
# refused rather than recorded.
SHAPES = {
    "full": ((12, 30), (3600, 4400), (1800, 2200), (2, 2)),
    "small": ((6, 18), (2400, 3000), (1200, 1500), (2, 2)),
    "training": ((4, 12), (1600, 2200), (800, 1100), (1, 2)),
}
# A lifted ball and a raised stick need headroom: a rink under
# a 5 m ceiling cannot be played on.
CEILING_CM = (500, 1500)
# The boards stand 50 cm high around the rink; a board set
# below that lets the ball out and above it traps play.
BOARD_HEIGHT_CM = 50
# Nobody under six plays; juniors under eighteen wear
# protective eyewear, under-twelves play shorter periods with
# the soft ball under a named coach, and masters play from
# thirty-five. Zero declares no youngest player.
MINIMUM_AGE = 6
JUNIOR_AGE = 12
EYEWEAR_AGE = 18
MASTERS_AGE = 35
# A game window holds the game clock plus breaks and
# warm-up: twenty minutes around a match, thirty around a
# tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"six-a-side": 12, "three-a-side": 6, "skills-practice": 1}
GOALS_USED = {"six-a-side": 2, "three-a-side": 2, "skills-practice": 1}
PERIOD_MINUTES = (10, 15, 20)
EXTRA_TIME_MINUTES = (0, 5, 10)


_VENUE = venue_bookings.bind_venue(
    "floorball",
    "rink",
    4,
    hire="ball stick bib keeper_kit=Goalkeeper_kit_hire eyewear",
    kinds=RINK_KINDS,
    choices={
        "surface": SURFACES,
        "format": FORMATS,
        "purpose": PURPOSES,
        "division": DIVISIONS,
        "ball_type": BALL_TYPES,
    },
)


def create_rink(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    surface: str = "synthetic",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 800,
    goals: int = 2,
    board_height_cm: int = BOARD_HEIGHT_CM,
    spectator_seats: int = 0,
    scoreboard: bool = False,
    penalty_benches: bool = False,
    balls_available: int = 0,
    stick_sets: int = 0,
    bib_sets: int = 0,
    keeper_kits: int = 0,
    eyewear_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    stick_cents: int = 0,
    bib_cents: int = 0,
    keeper_kit_cents: int = 0,
    eyewear_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_surface = validate.require_choices(
        kind=(kind, RINK_KINDS), surface=(surface, SURFACES)
    )
    # Parquet is a hall floor laid for the bigger rinks; a
    # training rink is synthetic or sport-court tiles.
    if clean_surface == "parquet" and clean_kind == "training":
        raise ValidationError(
            "floorball_parquet_needs_bigger_rink",
            "a parquet floorball rink is a full or small rink, not a training rink",
        )
    capacity_range, length_range, width_range, goal_range = SHAPES[clean_kind]
    _VENUE.require_range(capacity, *capacity_range, "capacity")
    _VENUE.require_range(length_cm, *length_range, "length_cm")
    _VENUE.require_range(width_cm, *width_range, "width_cm")
    _VENUE.require_range(goals, *goal_range, "goals")
    _VENUE.require_ceiling("indoor", ceiling_cm, *CEILING_CM)
    _VENUE.require_range(board_height_cm, BOARD_HEIGHT_CM, BOARD_HEIGHT_CM, "board_height_cm")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flags(scoreboard=scoreboard, penalty_benches=penalty_benches)
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_range(keeper_kits, 0, MAX_KEEPER_KITS, "keeper_kits")
    _VENUE.require_inventories(
        capacity, stick_sets=stick_sets, bib_sets=bib_sets, eyewear_sets=eyewear_sets
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind surface:clean_surface length_cm width_cm "
        "ceiling_cm goals board_height_cm spectator_seats scoreboard "
        "penalty_benches balls_available stick_sets bib_sets keeper_kits "
        "eyewear_sets",
    )


get_rink, list_rinks, set_rink_status = _VENUE.venues()


def book_rink(
    conn: sqlite3.Connection,
    actor: str,
    *,
    rink_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "six-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_type: str = "standard",
    periods: int = 3,
    period_minutes: int = 20,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    goals_used: int = 2,
    balls_used: int = 1,
    sticks_used: int = 0,
    bibs_used: int = 0,
    keeper_kits_used: int = 0,
    eyewear_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_ball = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
        ball_type=(ball_type, BALL_TYPES),
    )
    clean_coach, clean_referee, clean_second = _VENUE.optional_names(
        coach=coach, referee=referee, second_referee=second_referee
    )
    if clean_format == "skills-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "floorball_skills_practice_not_competitive",
            f"skills practice is not a {clean_purpose}; " "declare six-a-side or three-a-side",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose, referee=clean_referee, second_referee=(clean_second, ("tournament",))
    )
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    if clean_division == "masters" and 0 < youngest_age < MASTERS_AGE:
        raise ValidationError(
            "floorball_masters_division_age",
            f"the masters division is played from {MASTERS_AGE}; "
            f"the youngest player is {youngest_age}",
        )
    if 0 < youngest_age < JUNIOR_AGE and clean_ball != "soft":
        raise ValidationError(
            "floorball_junior_ball_type",
            f"juniors under {JUNIOR_AGE} play with the soft ball, not {clean_ball}",
        )
    if youngest_age >= JUNIOR_AGE and clean_ball != "standard":
        raise ValidationError(
            "floorball_adult_ball_type",
            f"players from {JUNIOR_AGE} play with the standard ball, not {clean_ball}",
        )
    if youngest_age == 0 and clean_purpose in {"match", "tournament"} and clean_ball != "standard":
        raise ValidationError(
            "floorball_adult_ball_type",
            "a competitive game with no youngest player declared "
            f"plays with the standard ball, not {clean_ball}",
        )
    _VENUE.require_range(periods, 1, 3, "periods")
    if clean_purpose in {"match", "tournament"} and periods != 3:
        raise ValidationError(
            "invalid_floorball_periods",
            f"a floorball {clean_purpose} is three periods, not {periods}",
        )
    _VENUE.require_range(period_minutes, 10, 20, "period_minutes")
    if period_minutes not in PERIOD_MINUTES:
        raise ValidationError(
            "invalid_floorball_period_minutes",
            f"a floorball period is 10, 15 or 20 minutes, not {period_minutes}",
        )
    # The six-a-side game plays senior periods; the small
    # game and under-twelves play shorter ones.
    if (
        clean_format == "six-a-side"
        and clean_purpose in {"match", "tournament"}
        and not 0 < youngest_age < JUNIOR_AGE
        and period_minutes != 20
    ):
        raise ValidationError(
            "invalid_floorball_period_minutes",
            f"a six-a-side period is 20 minutes, not {period_minutes}",
        )
    if clean_format == "three-a-side" and period_minutes > 15:
        raise ValidationError(
            "invalid_floorball_period_minutes",
            f"a three-a-side period is 10 or 15 minutes, not {period_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and period_minutes > 15:
        raise ValidationError(
            "invalid_floorball_period_minutes",
            f"under-{JUNIOR_AGE} periods are at most 15 minutes, not {period_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 10, "extra_time_minutes")
    if extra_time_minutes not in EXTRA_TIME_MINUTES:
        raise ValidationError(
            "invalid_floorball_extra_time_minutes",
            f"floorball extra time is 0, 5 or 10 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "floorball_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_flags(penalty_shootout=penalty_shootout)
    if penalty_shootout and clean_purpose != "tournament":
        raise ValidationError(
            "floorball_shootout_needs_tournament",
            f"a penalty shootout settles a tournament, not a {clean_purpose}",
        )
    if penalty_shootout and not extra_time_minutes:
        raise ValidationError(
            "floorball_shootout_needs_extra_time",
            "a penalty shootout follows extra time, not regulation alone",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if goals_used != GOALS_USED[clean_format]:
        raise ValidationError(
            "invalid_floorball_goals_used",
            f"floorball {clean_format} uses {GOALS_USED[clean_format]} "
            f"goal(s), not {goals_used}",
        )
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "floorball_match_needs_balls",
            "a floorball match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    if clean_purpose in {"match", "tournament"} and keeper_kits_used < 2:
        raise ValidationError(
            "floorball_match_needs_goalkeepers",
            "a floorball match or tournament kits both goalkeepers",
        )
    if clean_format == "skills-practice" and keeper_kits_used > 2:
        raise ValidationError(
            "floorball_skills_goalkeeper_kits",
            "skills practice at one goal kits at most 2 goalkeepers",
        )
    _VENUE.require_used(
        players, "players", sticks=sticks_used, bibs=bibs_used, eyewear=eyewear_used
    )
    # The goalkeeper plays without a stick, so a competitive
    # party never hires a stick for every player.
    if clean_purpose in {"match", "tournament"} and sticks_used > players - 2:
        raise ValidationError(
            "floorball_goalkeepers_carry_no_stick",
            "both goalkeepers play without a stick; sticks cover "
            f"at most {players - 2} of {players} players",
        )
    if 0 < youngest_age < EYEWEAR_AGE and eyewear_used < players:
        raise ValidationError(
            "floorball_junior_eyewear",
            f"every player under {EYEWEAR_AGE} wears protective eyewear",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        periods * period_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{periods}x{period_minutes}-minute floorball",
    )
    with store.write_transaction(conn):
        rink = _VENUE.fetch_bookable(conn, rink_id, customer_id, players, "players")
        if clean_format == "six-a-side" and rink["kind"] != "full":
            raise ValidationError(
                "floorball_format_needs_full_rink",
                f"rink {rink['code']} is a {rink['kind']} rink; " "six-a-side needs the full rink",
            )
        if clean_format == "three-a-side" and rink["kind"] != "small":
            raise ValidationError(
                "floorball_format_needs_small_rink",
                f"rink {rink['code']} is a {rink['kind']} rink; "
                "three-a-side is played on the small rink",
            )
        _VENUE.require_fitting(rink, clean_purpose, "scoreboard")
        _VENUE.require_fitting(rink, clean_purpose, "penalty_benches")
        _VENUE.require_held(
            rink,
            balls=(balls_used, "balls_available"),
            sticks=(sticks_used, "stick_sets"),
            bibs=(bibs_used, "bib_sets"),
            keeper_kits=(keeper_kits_used, "keeper_kits"),
            eyewear=(eyewear_used, "eyewear_sets"),
        )
        return _VENUE.book_from(
            locals(),
            rink,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee second_referee:clean_second youngest_age "
            "ball_type:clean_ball periods period_minutes extra_time_minutes "
            "penalty_shootout goals_used balls_used sticks_used bibs_used "
            "keeper_kits_used eyewear_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def floorball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="rinks",
        venue_by="kind surface",
        flagged="scoreboard penalty_benches",
        venue_sums="goals spectator_seats balls_available stick_sets bib_sets "
        "keeper_kits eyewear_sets",
        booking_sums="players:guests balls_used sticks_used bibs_used "
        "keeper_kits_used eyewear_used",
        booking_by="format purpose division level ball_type",
    )
