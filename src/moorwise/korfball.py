"""Marina korfball court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Korfball is a mixed-gender game -- four women and four men
a side in the full game, split between attack and defence
zones -- so the divisions are mixed, junior and masters
rather than men's and women's. Courts are indoor, outdoor
or beach and full- or half-court, and the shape is held to
the court actually built: a full court is about forty by
twenty metres with a korf at each end, a half court is cut
at the centre line with one korf, maple is a hall floor,
sand is the beach, and only an indoor court records a
ceiling. The korf sits at the senior 350 cm or the junior
300 or 250 cm, never a height between them. A booking
declares its format -- eight-a-side fields at least sixteen
players on the full court, four-a-side at least eight on a
half or beach court, mono-korfball at least eight at one
korf on a half court, shooting practice a smaller party at
one korf -- its purpose, division and level, halves and
half length, the ball size, the shot clock it will play to,
and the balls, position bibs and shoes it will hire.
Coaching and advanced play name their coach, a match names
its referee and a tournament a distinct second referee, a
competitive game is played in front of a scoreboard with
padded posts, a tournament plays to the 25-second shot
clock, and the window must hold the game clock plus
breaks. Nobody under six plays, under-twelves use the
size-4 ball over shorter halves under a named coach at a
lowered korf, beach korfball is played barefoot, an unlit
outdoor or beach court closes at 19:00, and equipment
beyond the players, or beyond the court's inventory, is
refused whole rather than trimmed.

The hourly rate, deposit and per-ball, per-bib and per-shoe
hire prices are snapshotted at booking time; the deposit is
held outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
korfball names, codes, the court-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor", "beach")
COURT_SIZES = ("full", "half")
SURFACES = ("maple", "synthetic", "artificial-grass", "acrylic", "sand")
FORMATS = ("eight-a-side", "four-a-side", "mono-korfball", "shooting-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("mixed", "junior", "masters")
BALL_SIZES = ("size-4", "size-5")
MAX_SPECTATOR_SEATS = 500
MAX_BALLS = 24
MAX_BALLS_USED = 12
# A full korfball court runs about 40 m by 20 m with a korf
# at each end; a half court keeps the width and is cut at
# the centre line, with one korf. The length ranges do not
# overlap, so a transposed size is refused rather than
# recorded.
FULL_LENGTH_CM = (3800, 4000)
HALF_LENGTH_CM = (1800, 2100)
WIDTH_CM = (1800, 2100)
FULL_CAPACITY = (16, 32)
HALF_CAPACITY = (8, 20)
# A shot at a 350 cm korf needs headroom: an indoor court
# under a 7 m ceiling cannot be played on. An outdoor or
# beach court records no ceiling at all.
INDOOR_CEILING_CM = (700, 1500)
# The korf is the senior 350 cm or the junior 300 or 250 cm;
# there is no korf height between them.
KORF_HEIGHTS_CM = (250, 300, 350)
# Past this declared wind an outdoor shot at a 3.5 m korf
# will not fly true.
MAX_WIND_KNOTS = 20
# Nobody under six plays; under-nines shoot at the 250 cm
# korf, under-twelves at 300 cm with the size-4 ball over
# shorter halves under a named coach, and from twelve the
# size-5 ball is used at the senior korf. Zero declares no
# youngest player.
MINIMUM_AGE = 6
LOWEST_KORF_AGE = 9
JUNIOR_AGE = 12
MASTERS_AGE = 35
# A game window holds the game clock plus breaks and
# warm-up: twenty minutes around a match, thirty around a
# tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {
    "eight-a-side": 16,
    "four-a-side": 8,
    "mono-korfball": 8,
    "shooting-practice": 1,
}
KORFS_USED = {
    "eight-a-side": 2,
    "four-a-side": 1,
    "mono-korfball": 1,
    "shooting-practice": 1,
}
HALF_MINUTES = (15, 20, 25, 30)
SHOT_CLOCK_SECONDS = (0, 25)


_VENUE = venue_bookings.bind_venue(
    "korfball",
    "court",
    4,
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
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
    width_cm: int,
    ceiling_cm: int = 0,
    korfs: int = 2,
    korf_height_cm: int = 350,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    shot_clock: bool = False,
    post_padding: bool = False,
    balls_available: int = 0,
    bib_sets: int = 0,
    shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    bib_cents: int = 0,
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
            "korfball_maple_floor_needs_indoor",
            "a maple korfball court is an indoor court",
        )
    if clean_surface in {"artificial-grass", "acrylic"} and clean_kind != "outdoor":
        raise ValidationError(
            "korfball_hard_surface_needs_outdoor",
            f"an {clean_surface} korfball court is an outdoor court",
        )
    if clean_kind == "beach" and clean_surface != "sand":
        raise ValidationError(
            "korfball_beach_needs_sand",
            f"a beach korfball court is sand, not {clean_surface}",
        )
    if clean_surface == "sand" and clean_kind != "beach":
        raise ValidationError(
            "korfball_sand_needs_beach",
            "a sand korfball court is a beach court",
        )
    if clean_kind == "beach" and clean_size != "half":
        raise ValidationError(
            "korfball_beach_is_half_court",
            "a beach korfball court is a half court",
        )
    low, high = FULL_CAPACITY if clean_size == "full" else HALF_CAPACITY
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = FULL_LENGTH_CM if clean_size == "full" else HALF_LENGTH_CM
    _VENUE.require_range(length_cm, low, high, "length_cm")
    _VENUE.require_range(width_cm, *WIDTH_CM, "width_cm")
    expected_korfs = 2 if clean_size == "full" else 1
    if korfs != expected_korfs:
        raise ValidationError(
            "invalid_korfball_korfs",
            f"a {clean_size}-court korfball court carries "
            f"{expected_korfs} korf(s), not {korfs}",
        )
    _VENUE.require_range(korf_height_cm, 250, 350, "korf_height_cm")
    if korf_height_cm not in KORF_HEIGHTS_CM:
        raise ValidationError(
            "invalid_korfball_korf_height_cm",
            f"a korfball korf sits at 250, 300 or 350 cm, not {korf_height_cm}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    if floodlit and clean_kind == "beach":
        raise ValidationError(
            "korfball_beach_not_floodlit",
            "a beach korfball court carries no floodlights",
        )
    _VENUE.require_flags(scoreboard=scoreboard, shot_clock=shot_clock, post_padding=post_padding)
    if shot_clock and not scoreboard:
        raise ValidationError(
            "korfball_shot_clock_needs_scoreboard",
            "a korfball shot clock is read off a scoreboard",
        )
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventories(capacity, bib_sets=bib_sets, shoe_pairs=shoe_pairs)
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=_VENUE.fields(locals(), "ball_cents bib_cents shoe_cents"),
        **_VENUE.fields(
            locals(),
            "kind:clean_kind court_size:clean_size "
            "surface:clean_surface length_cm width_cm ceiling_cm "
            "korfs korf_height_cm spectator_seats floodlit "
            "scoreboard shot_clock post_padding balls_available "
            "bib_sets shoe_pairs",
        ),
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
    format: str = "eight-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    halves: int = 2,
    half_minutes: int = 25,
    extra_time_minutes: int = 0,
    korfs_used: int = 2,
    shot_clock_seconds: int = 0,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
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
    if clean_format == "shooting-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "korfball_shooting_practice_not_competitive",
            f"shooting practice is not a {clean_purpose}; "
            "declare eight-a-side, four-a-side or mono-korfball",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_official(clean_purpose, clean_referee, "referee")
    _VENUE.require_official(clean_purpose, clean_second, "second_referee", ("tournament",))
    _VENUE.require_distinct_officials(clean_second, clean_referee, "second_referee", "referee")
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    if clean_division == "masters" and 0 < youngest_age < MASTERS_AGE:
        raise ValidationError(
            "korfball_masters_division_age",
            f"the masters division is played from {MASTERS_AGE}; "
            f"the youngest player is {youngest_age}",
        )
    if 0 < youngest_age < JUNIOR_AGE and clean_ball != "size-4":
        raise ValidationError(
            "korfball_junior_ball_size",
            f"juniors under {JUNIOR_AGE} play with the size-4 ball, not {clean_ball}",
        )
    if youngest_age >= JUNIOR_AGE and clean_ball != "size-5":
        raise ValidationError(
            "korfball_adult_ball_size",
            f"players from {JUNIOR_AGE} play with the size-5 ball, not {clean_ball}",
        )
    if youngest_age == 0 and clean_purpose in {"match", "tournament"} and clean_ball != "size-5":
        raise ValidationError(
            "korfball_adult_ball_size",
            "a competitive game with no youngest player declared "
            f"plays with the size-5 ball, not {clean_ball}",
        )
    _VENUE.require_range(halves, 1, 2, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_korfball_halves",
            f"a korfball {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 15, 30, "half_minutes")
    if half_minutes not in HALF_MINUTES:
        raise ValidationError(
            "invalid_korfball_half_minutes",
            f"a korfball half is 15, 20, 25 or 30 minutes, not {half_minutes}",
        )
    # The eight-a-side game plays senior halves; the short
    # formats play shorter ones, and under-twelves shorter
    # still than the senior twenty-five.
    if clean_format == "eight-a-side" and half_minutes < 25:
        raise ValidationError(
            "invalid_korfball_half_minutes",
            f"an eight-a-side half is 25 or 30 minutes, not {half_minutes}",
        )
    if clean_format in {"four-a-side", "mono-korfball"} and half_minutes > 20:
        raise ValidationError(
            "invalid_korfball_half_minutes",
            f"a {clean_format} half is 15 or 20 minutes, not {half_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and half_minutes > 20:
        raise ValidationError(
            "invalid_korfball_half_minutes",
            f"under-{JUNIOR_AGE} halves are at most 20 minutes, not {half_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 5, "extra_time_minutes")
    if extra_time_minutes not in {0, 5}:
        raise ValidationError(
            "invalid_korfball_extra_time_minutes",
            f"korfball extra time is 0 or 5 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "korfball_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_range(korfs_used, 1, 2, "korfs_used")
    if korfs_used != KORFS_USED[clean_format]:
        raise ValidationError(
            "invalid_korfball_korfs_used",
            f"korfball {clean_format} uses {KORFS_USED[clean_format]} "
            f"korf(s), not {korfs_used}",
        )
    _VENUE.require_range(shot_clock_seconds, 0, 25, "shot_clock_seconds")
    if shot_clock_seconds not in SHOT_CLOCK_SECONDS:
        raise ValidationError(
            "invalid_korfball_shot_clock_seconds",
            f"a korfball shot clock is 0 or 25 seconds, not {shot_clock_seconds}",
        )
    if clean_purpose == "tournament" and shot_clock_seconds != 25:
        raise ValidationError(
            "korfball_tournament_needs_shot_clock",
            "a korfball tournament plays to the 25-second shot clock",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "korfball_match_needs_balls",
            "a korfball match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_used(players, "players", bibs=bibs_used, shoes=shoes_used)
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        halves * half_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{halves}x{half_minutes}-minute korfball",
    )
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id, players, "players")
        if clean_format == "eight-a-side" and court["court_size"] != "full":
            raise ValidationError(
                "korfball_format_needs_full_court",
                f"court {court['code']} is a half court; eight-a-side needs the full court",
            )
        if clean_format in {"four-a-side", "mono-korfball"} and court["court_size"] != "half":
            raise ValidationError(
                "korfball_format_needs_half_court",
                f"court {court['code']} is a full court; {clean_format} "
                "is played on the half court",
            )
        if clean_format == "mono-korfball" and court["kind"] == "beach":
            raise ValidationError(
                "korfball_mono_not_on_beach",
                f"court {court['code']} is a beach court; mono-korfball "
                "is played on a hard half court, four-a-side on the sand",
            )
        # Under-nines shoot at the lowest korf and
        # under-twelves at the middle one; a competitive game
        # for anyone older, or with no youngest declared, is
        # played at the senior korf.
        height = store.as_int(court["korf_height_cm"])
        if 0 < youngest_age < LOWEST_KORF_AGE and height != 250:
            raise ValidationError(
                "korfball_junior_needs_lowest_korf",
                f"the youngest player is {youngest_age}; under-{LOWEST_KORF_AGE} "
                f"play shoots at a 250 cm korf, not {height} cm",
            )
        if LOWEST_KORF_AGE <= youngest_age < JUNIOR_AGE and height != 300:
            raise ValidationError(
                "korfball_junior_needs_lowered_korf",
                f"the youngest player is {youngest_age}; under-{JUNIOR_AGE} "
                f"play shoots at a 300 cm korf, not {height} cm",
            )
        if (
            clean_purpose in {"match", "tournament"}
            and not 0 < youngest_age < JUNIOR_AGE
            and height != 350
        ):
            raise ValidationError(
                "korfball_match_needs_senior_korf",
                f"a competitive korfball game is played at a 350 cm korf, not {height} cm",
            )
        _VENUE.require_fitting(court, clean_purpose, "scoreboard")
        _VENUE.require_fitting(court, clean_purpose, "post_padding")
        if shot_clock_seconds and not store.as_int(court["shot_clock"]):
            raise ValidationError(
                "korfball_shot_clock_not_fitted",
                f"court {court['code']} has no shot clock to play to",
            )
        if court["kind"] == "beach" and shoes_used:
            raise ValidationError(
                "korfball_beach_barefoot",
                f"court {court['code']} is a beach court; beach korfball "
                "is played barefoot, not in hired shoes",
            )
        _VENUE.require_wind(court, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(court, starts_at, ends_at)
        _VENUE.require_held(
            court,
            balls=(balls_used, "balls_available"),
            bibs=(bibs_used, "bib_sets"),
            shoes=(shoes_used, "shoe_pairs"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            court,
            venue_common.BookingShell(court_id, customer_id, starts_at, ends_at, players),
            **_VENUE.fields(
                locals(),
                "format:clean_format purpose:clean_purpose "
                "division:clean_division level:clean_level "
                "coach:clean_coach referee:clean_referee "
                "second_referee:clean_second youngest_age "
                "ball_size:clean_ball halves half_minutes "
                "extra_time_minutes korfs_used shot_clock_seconds "
                "wind_knots balls_used bibs_used shoes_used",
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def korfball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="courts",
        venue_by={"kind": COURT_KINDS, "court_size": COURT_SIZES, "surface": SURFACES},
        flagged="floodlit scoreboard shot_clock post_padding",
        venue_sums="korfs spectator_seats balls_available bib_sets shoe_pairs",
        booking_sums="players:guests balls_used bibs_used shoes_used",
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "ball_size": BALL_SIZES,
        },
    )
