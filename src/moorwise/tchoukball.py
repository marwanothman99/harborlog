"""Marina tchoukball court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Tchoukball is a non-contact rebound game: a side scores by
throwing the ball at a rebound frame so that it bounces
back and lands inside the court, outside the semicircular
forbidden zone in front of the frame, and the defence may
not intercept or obstruct. Courts are indoor, outdoor or
beach and full- or reduced-court, and the shape is held to
the court actually built: a full court is about forty by
twenty metres with a frame at each end, a reduced court is
shorter and narrower and may carry one frame for practice,
maple is a hall floor, sand is the beach, and only an
indoor court records a ceiling. The forbidden zone is the
senior 300 cm radius or the junior 250 or 200 cm, never a
radius between them. A booking declares its format --
seven-a-side fields at least fourteen players on the full
court, five-a-side at least ten on a reduced or beach
court, frame practice a smaller party at one frame -- its
purpose, division and level, periods and period length,
the ball size, the pass limit it will play to, and the
balls, bibs, knee pads and shoes it will hire. Coaching
and advanced play name their coach, a match names its
referee and a tournament a distinct second referee, a
competitive game is played in front of a scoreboard over
landing mats at both frames, a competitive game allows at
most the three passes of the laws, and the window must
hold the game clock plus breaks. Nobody under six plays,
under-nines use the smallest ball at the smallest
forbidden zone, under-twelves a smaller ball over shorter
periods under a named coach at a reduced zone, beach
tchoukball is played barefoot, an unlit outdoor or beach
court closes at 19:00, and equipment beyond the players,
or beyond the court's inventory, is refused whole rather
than trimmed.

The hourly rate, deposit and per-ball, per-bib,
per-knee-pad and per-shoe hire prices are snapshotted at
booking time; the deposit is held outside the invoice and
settled explicitly, returned or forfeited, never netted
against the bill. The shared venue mechanics live in
``venue_common``; this module carries the tchoukball
names, codes, the court-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor", "beach")
COURT_SIZES = ("full", "reduced")
SURFACES = ("maple", "synthetic", "artificial-grass", "acrylic", "sand")
FORMATS = ("seven-a-side", "five-a-side", "frame-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("mixed", "junior", "masters")
BALL_SIZES = ("size-0", "size-1", "size-2")
MAX_SPECTATOR_SEATS = 500
MAX_BALLS = 24
MAX_BALLS_USED = 12
# A full tchoukball court runs about 40 m by 20 m with a
# rebound frame at each end; a reduced court is shorter
# and narrower. The length ranges do not overlap, so a
# transposed size is refused rather than recorded.
FULL_LENGTH_CM = (3800, 4200)
REDUCED_LENGTH_CM = (2400, 3400)
FULL_WIDTH_CM = (1800, 2200)
REDUCED_WIDTH_CM = (1400, 1800)
FULL_CAPACITY = (14, 28)
REDUCED_CAPACITY = (10, 20)
# A rebound off a frame climbs: an indoor court under a
# 6 m ceiling cannot be played on. An outdoor or beach
# court records no ceiling at all.
INDOOR_CEILING_CM = (600, 1500)
# The forbidden zone is the senior 300 cm semicircle or
# the junior 250 or 200 cm; there is no radius between.
FORBIDDEN_ZONE_CM = (200, 250, 300)
# Past this declared wind a thrown ball will not rebound
# true off the frame.
MAX_WIND_KNOTS = 20
# Nobody under six plays; under-nines throw the size-0
# ball at the 200 cm zone, under-twelves the size-1 ball
# over shorter periods under a named coach at the 250 cm
# zone, and from twelve the size-2 ball is used at the
# senior zone. Zero declares no youngest player.
MINIMUM_AGE = 6
SMALLEST_ZONE_AGE = 9
JUNIOR_AGE = 12
MASTERS_AGE = 35
# A game window holds the game clock plus breaks and
# warm-up: twenty minutes around a match, thirty around a
# tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"seven-a-side": 14, "five-a-side": 10, "frame-practice": 1}
FRAMES_USED = {"seven-a-side": 2, "five-a-side": 2, "frame-practice": 1}
PERIOD_MINUTES = (10, 12, 15)
# The laws allow a side at most three passes before the
# shot at the frame; practice may declare fewer.
MAX_PASSES = 3


_VENUE = venue_bookings.bind_venue(
    "tchoukball",
    "court",
    4,
    hire="ball bib knee_pad shoe",
    kinds=COURT_KINDS,
    choices={
        "court_size": COURT_SIZES,
        "surface": SURFACES,
        "format": FORMATS,
        "purpose": PURPOSES,
        "division": DIVISIONS,
        "ball_size": BALL_SIZES,
    },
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
    width_cm: int,
    ceiling_cm: int = 0,
    rebound_frames: int = 2,
    forbidden_zone_cm: int = 300,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    landing_mats: bool = False,
    balls_available: int = 0,
    bib_sets: int = 0,
    knee_pads: int = 0,
    shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    bib_cents: int = 0,
    knee_pad_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = validate.require_choices(
        kind=(kind, COURT_KINDS), court_size=(court_size, COURT_SIZES), surface=(surface, SURFACES)
    )
    # Maple is a hall floor, artificial grass and acrylic are
    # laid outdoors, and sand is the beach. Synthetic plays
    # either side of the wall, never on the beach.
    if clean_surface == "maple" and clean_kind != "indoor":
        raise ValidationError(
            "tchoukball_maple_floor_needs_indoor",
            "a maple tchoukball court is an indoor court",
        )
    if clean_surface in {"artificial-grass", "acrylic"} and clean_kind != "outdoor":
        raise ValidationError(
            "tchoukball_hard_surface_needs_outdoor",
            f"an {clean_surface} tchoukball court is an outdoor court",
        )
    if clean_kind == "beach" and clean_surface != "sand":
        raise ValidationError(
            "tchoukball_beach_needs_sand",
            f"a beach tchoukball court is sand, not {clean_surface}",
        )
    if clean_surface == "sand" and clean_kind != "beach":
        raise ValidationError(
            "tchoukball_sand_needs_beach",
            "a sand tchoukball court is a beach court",
        )
    if clean_kind == "beach" and clean_size != "reduced":
        raise ValidationError(
            "tchoukball_beach_is_reduced_court",
            "a beach tchoukball court is a reduced court",
        )
    low, high = FULL_CAPACITY if clean_size == "full" else REDUCED_CAPACITY
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = FULL_LENGTH_CM if clean_size == "full" else REDUCED_LENGTH_CM
    _VENUE.require_range(length_cm, low, high, "length_cm")
    low, high = FULL_WIDTH_CM if clean_size == "full" else REDUCED_WIDTH_CM
    _VENUE.require_range(width_cm, low, high, "width_cm")
    _VENUE.require_range(rebound_frames, 1, 2, "rebound_frames")
    if clean_size == "full" and rebound_frames != 2:
        raise ValidationError(
            "invalid_tchoukball_rebound_frames",
            f"a full tchoukball court carries 2 rebound frames, not {rebound_frames}",
        )
    _VENUE.require_range(forbidden_zone_cm, 200, 300, "forbidden_zone_cm")
    if forbidden_zone_cm not in FORBIDDEN_ZONE_CM:
        raise ValidationError(
            "invalid_tchoukball_forbidden_zone_cm",
            f"a tchoukball forbidden zone is 200, 250 or 300 cm, not {forbidden_zone_cm}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    if floodlit and clean_kind == "beach":
        raise ValidationError(
            "tchoukball_beach_not_floodlit",
            "a beach tchoukball court carries no floodlights",
        )
    _VENUE.require_flags(scoreboard=scoreboard, landing_mats=landing_mats)
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventories(
        capacity, bib_sets=bib_sets, knee_pads=knee_pads, shoe_pairs=shoe_pairs
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind court_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm rebound_frames forbidden_zone_cm "
        "spectator_seats floodlit scoreboard landing_mats "
        "balls_available bib_sets knee_pads shoe_pairs",
    )


get_court, list_courts, set_court_status = _VENUE.venues()


def book_court(
    conn: sqlite3.Connection,
    actor: str,
    *,
    court_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "seven-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-2",
    periods: int = 3,
    period_minutes: int = 15,
    extra_time_minutes: int = 0,
    frames_used: int = 2,
    max_passes: int = 3,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
    knee_pads_used: int = 0,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_ball = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
        ball_size=(ball_size, BALL_SIZES),
    )
    clean_coach, clean_referee, clean_second = _VENUE.optional_names(
        coach=coach, referee=referee, second_referee=second_referee
    )
    if clean_format == "frame-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "tchoukball_frame_practice_not_competitive",
            f"frame practice is not a {clean_purpose}; declare seven-a-side or five-a-side",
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
            "tchoukball_masters_division_age",
            f"the masters division is played from {MASTERS_AGE}; "
            f"the youngest player is {youngest_age}",
        )
    if 0 < youngest_age < SMALLEST_ZONE_AGE and clean_ball != "size-0":
        raise ValidationError(
            "tchoukball_junior_ball_size",
            f"juniors under {SMALLEST_ZONE_AGE} play with the size-0 ball, not {clean_ball}",
        )
    if SMALLEST_ZONE_AGE <= youngest_age < JUNIOR_AGE and clean_ball != "size-1":
        raise ValidationError(
            "tchoukball_junior_ball_size",
            f"juniors under {JUNIOR_AGE} play with the size-1 ball, not {clean_ball}",
        )
    if youngest_age >= JUNIOR_AGE and clean_ball != "size-2":
        raise ValidationError(
            "tchoukball_adult_ball_size",
            f"players from {JUNIOR_AGE} play with the size-2 ball, not {clean_ball}",
        )
    if youngest_age == 0 and clean_purpose in {"match", "tournament"} and clean_ball != "size-2":
        raise ValidationError(
            "tchoukball_adult_ball_size",
            "a competitive game with no youngest player declared "
            f"plays with the size-2 ball, not {clean_ball}",
        )
    _VENUE.require_range(periods, 1, 3, "periods")
    if clean_purpose in {"match", "tournament"} and periods != 3:
        raise ValidationError(
            "invalid_tchoukball_periods",
            f"a tchoukball {clean_purpose} is three periods, not {periods}",
        )
    _VENUE.require_range(period_minutes, 10, 15, "period_minutes")
    if period_minutes not in PERIOD_MINUTES:
        raise ValidationError(
            "invalid_tchoukball_period_minutes",
            f"a tchoukball period is 10, 12 or 15 minutes, not {period_minutes}",
        )
    # The seven-a-side game plays senior periods; the
    # five-a-side game and juniors play shorter ones.
    if (
        clean_format == "seven-a-side"
        and clean_purpose in {"match", "tournament"}
        and period_minutes != 15
    ):
        raise ValidationError(
            "invalid_tchoukball_period_minutes",
            f"a seven-a-side {clean_purpose} plays 15 minute periods, not {period_minutes}",
        )
    if clean_format == "five-a-side" and period_minutes > 12:
        raise ValidationError(
            "invalid_tchoukball_period_minutes",
            f"a five-a-side period is 10 or 12 minutes, not {period_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and period_minutes > 12:
        raise ValidationError(
            "invalid_tchoukball_period_minutes",
            f"under-{JUNIOR_AGE} periods are at most 12 minutes, not {period_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 5, "extra_time_minutes")
    if extra_time_minutes not in {0, 5}:
        raise ValidationError(
            "invalid_tchoukball_extra_time_minutes",
            f"tchoukball extra time is 0 or 5 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "tchoukball_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_range(frames_used, 1, 2, "frames_used")
    if frames_used != FRAMES_USED[clean_format]:
        raise ValidationError(
            "invalid_tchoukball_frames_used",
            f"tchoukball {clean_format} uses {FRAMES_USED[clean_format]} "
            f"frame(s), not {frames_used}",
        )
    _VENUE.require_range(max_passes, 1, MAX_PASSES, "max_passes")
    if clean_purpose in {"match", "tournament"} and max_passes != MAX_PASSES:
        raise ValidationError(
            "tchoukball_competitive_pass_limit",
            f"a tchoukball {clean_purpose} allows {MAX_PASSES} passes "
            f"before the shot, not {max_passes}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "tchoukball_match_needs_balls",
            "a tchoukball match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_used(
        players, "players", bibs=bibs_used, knee_pads=knee_pads_used, shoes=shoes_used
    )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        periods * period_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{periods}x{period_minutes}-minute tchoukball",
    )
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id, players, "players")
        if clean_format == "seven-a-side" and court["court_size"] != "full":
            raise ValidationError(
                "tchoukball_format_needs_full_court",
                f"court {court['code']} is a reduced court; seven-a-side needs the full court",
            )
        if clean_format == "five-a-side" and court["court_size"] != "reduced":
            raise ValidationError(
                "tchoukball_format_needs_reduced_court",
                f"court {court['code']} is a full court; five-a-side "
                "is played on the reduced court",
            )
        if frames_used > store.as_int(court["rebound_frames"]):
            raise ValidationError(
                "tchoukball_frames_beyond_court",
                f"court {court['code']} carries {court['rebound_frames']} rebound "
                f"frame(s), not {frames_used}",
            )
        # Under-nines shoot over the smallest forbidden zone
        # and under-twelves over the middle one; a competitive
        # game for anyone older, or with no youngest declared,
        # is played over the senior zone.
        zone = store.as_int(court["forbidden_zone_cm"])
        if 0 < youngest_age < SMALLEST_ZONE_AGE and zone != 200:
            raise ValidationError(
                "tchoukball_junior_needs_smallest_zone",
                f"the youngest player is {youngest_age}; under-{SMALLEST_ZONE_AGE} "
                f"play shoots over a 200 cm forbidden zone, not {zone} cm",
            )
        if SMALLEST_ZONE_AGE <= youngest_age < JUNIOR_AGE and zone != 250:
            raise ValidationError(
                "tchoukball_junior_needs_reduced_zone",
                f"the youngest player is {youngest_age}; under-{JUNIOR_AGE} "
                f"play shoots over a 250 cm forbidden zone, not {zone} cm",
            )
        if (
            clean_purpose in {"match", "tournament"}
            and not 0 < youngest_age < JUNIOR_AGE
            and zone != 300
        ):
            raise ValidationError(
                "tchoukball_match_needs_senior_zone",
                f"a competitive tchoukball game is played over a 300 cm "
                f"forbidden zone, not {zone} cm",
            )
        _VENUE.require_fitting(court, clean_purpose, "scoreboard")
        _VENUE.require_fitting(court, clean_purpose, "landing_mats")
        if court["kind"] == "beach" and shoes_used:
            raise ValidationError(
                "tchoukball_beach_barefoot",
                f"court {court['code']} is a beach court; beach tchoukball "
                "is played barefoot, not in hired shoes",
            )
        _VENUE.require_wind(court, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(court, starts_at, ends_at)
        _VENUE.require_held(
            court,
            balls=(balls_used, "balls_available"),
            bibs=(bibs_used, "bib_sets"),
            knee_pads=(knee_pads_used, "knee_pads"),
            shoes=(shoes_used, "shoe_pairs"),
        )
        return _VENUE.book_from(
            locals(),
            court,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee second_referee:clean_second youngest_age "
            "ball_size:clean_ball periods period_minutes extra_time_minutes "
            "frames_used max_passes wind_knots balls_used bibs_used "
            "knee_pads_used shoes_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def tchoukball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="courts",
        venue_by="kind court_size surface",
        flagged="floodlit scoreboard landing_mats",
        venue_sums="rebound_frames spectator_seats balls_available "
        "bib_sets knee_pads shoe_pairs",
        booking_sums="players:guests balls_used bibs_used knee_pads_used shoes_used",
        booking_by="format purpose division level ball_size",
    )
