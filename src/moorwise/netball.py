"""Marina netball court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Courts are indoor or outdoor and full- or half-court, and the
shape is held to the court actually built: a full court is
about thirty metres with a goal post at each end, a half
court is cut at the centre line with one post, maple is a
hall floor, acrylic and asphalt are outdoor surfaces, and
only an indoor court records a ceiling. The ring sits at
the senior 305 cm or the modified junior 260 cm, never a
height between them. A booking declares its format --
seven-a-side fields at least fourteen players, Fast5 at
least ten, both on the full court with two posts, while
shooting practice is a smaller party at one post -- its
purpose, division and level, quarters and quarter length,
the ball size, and the balls, position bibs and shoes it
will hire. Coaching and advanced play name their coach, a
match names its umpire and a tournament a distinct second
umpire (netball is officiated from both sidelines), a
competitive game is played in front of a scoreboard with
padded posts, and the window must hold the game clock plus
breaks. Nobody under seven plays, under-twelves use the
size-4 ball over shorter quarters under a named coach,
under-elevens shoot at the lowered ring, an unlit outdoor
court closes at 19:00, and equipment beyond the players,
or beyond the court's inventory, is refused whole rather
than trimmed.

The hourly rate, deposit and per-ball, per-bib and per-shoe
hire prices are snapshotted at booking time; the deposit is
held outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
netball names, codes, the court-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor")
COURT_SIZES = ("full", "half")
SURFACES = ("maple", "synthetic", "acrylic", "asphalt")
FORMATS = ("seven-a-side", "fast5", "shooting-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("women", "men", "mixed", "junior")
BALL_SIZES = ("size-4", "size-5")
MAX_SPECTATOR_SEATS = 500
MAX_BALLS = 24
MAX_BALLS_USED = 12
# A full netball court runs about 30.5 m by 15.25 m with a
# post at each end; a half court keeps the width and is cut
# at the centre line, with one post. The length ranges do
# not overlap, so a transposed size is refused rather than
# recorded.
FULL_LENGTH_CM = (2900, 3100)
HALF_LENGTH_CM = (1400, 1600)
WIDTH_CM = (1400, 1600)
FULL_CAPACITY = (14, 28)
HALF_CAPACITY = (8, 20)
# A shot at a 305 cm ring needs headroom: an indoor court
# under a 7 m ceiling cannot be played on. An outdoor court
# records no ceiling at all.
INDOOR_CEILING_CM = (700, 1500)
# The ring is the senior 305 cm or the modified junior
# 260 cm; there is no ring height between them.
RING_HEIGHTS_CM = (260, 305)
# Past this declared wind an outdoor shot will not fly true.
MAX_WIND_KNOTS = 20
# Nobody under seven plays; under-elevens shoot at the
# lowered ring, under-twelves use the size-4 ball over
# shorter quarters under a named coach, and from twelve the
# size-5 ball is used. Zero declares no youngest player.
MINIMUM_AGE = 7
LOWERED_RING_AGE = 11
JUNIOR_AGE = 12
# A game window holds the game clock plus breaks and
# warm-up: twenty minutes around a match, thirty around a
# tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"seven-a-side": 14, "fast5": 10, "shooting-practice": 1}
POSTS_USED = {"seven-a-side": 2, "fast5": 2, "shooting-practice": 1}
QUARTER_MINUTES = (6, 10, 12, 15)


_VENUE = venue_bookings.bind_venue(
    "netball",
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
    goal_posts: int = 2,
    ring_height_cm: int = 305,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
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
    # Maple is a hall floor; acrylic and asphalt are laid
    # outdoors. Synthetic plays either side of the wall.
    if clean_surface == "maple" and clean_kind != "indoor":
        raise ValidationError(
            "netball_maple_floor_needs_indoor",
            "a maple netball court is an indoor court",
        )
    if clean_surface in {"acrylic", "asphalt"} and clean_kind != "outdoor":
        raise ValidationError(
            "netball_hard_surface_needs_outdoor",
            f"an {clean_surface} netball court is an outdoor court",
        )
    low, high = FULL_CAPACITY if clean_size == "full" else HALF_CAPACITY
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = FULL_LENGTH_CM if clean_size == "full" else HALF_LENGTH_CM
    _VENUE.require_range(length_cm, low, high, "length_cm")
    _VENUE.require_range(width_cm, *WIDTH_CM, "width_cm")
    expected_posts = 2 if clean_size == "full" else 1
    if goal_posts != expected_posts:
        raise ValidationError(
            "invalid_netball_goal_posts",
            f"a {clean_size}-court netball court carries "
            f"{expected_posts} goal post(s), not {goal_posts}",
        )
    _VENUE.require_range(ring_height_cm, 260, 305, "ring_height_cm")
    if ring_height_cm not in RING_HEIGHTS_CM:
        raise ValidationError(
            "invalid_netball_ring_height_cm",
            f"a netball ring sits at 260 or 305 cm, not {ring_height_cm}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(scoreboard=scoreboard, post_padding=post_padding)
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventories(capacity, bib_sets=bib_sets, shoe_pairs=shoe_pairs)
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={"ball_cents": ball_cents, "bib_cents": bib_cents, "shoe_cents": shoe_cents},
        kind=clean_kind,
        court_size=clean_size,
        surface=clean_surface,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goal_posts=goal_posts,
        ring_height_cm=ring_height_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        post_padding=post_padding,
        balls_available=balls_available,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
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
    division: str = "women",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "",
    second_umpire: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    quarters: int = 4,
    quarter_minutes: int = 15,
    extra_time_minutes: int = 0,
    goals_used: int = 2,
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
    clean_coach, clean_umpire, clean_second = _VENUE.optional_names(
        coach=coach, umpire=umpire, second_umpire=second_umpire
    )
    if clean_format == "shooting-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "netball_shooting_practice_not_competitive",
            f"shooting practice is not a {clean_purpose}; declare seven-a-side or fast5",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_official(clean_purpose, clean_umpire, "umpire")
    _VENUE.require_official(clean_purpose, clean_second, "second_umpire", ("tournament",))
    _VENUE.require_distinct_officials(clean_second, clean_umpire, "second_umpire", "umpire")
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    _VENUE.require_youngest(youngest_age, MINIMUM_AGE)
    _VENUE.require_junior_coach(youngest_age, JUNIOR_AGE, clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    if 0 < youngest_age < JUNIOR_AGE and clean_ball != "size-4":
        raise ValidationError(
            "netball_junior_ball_size",
            f"juniors under {JUNIOR_AGE} play with the size-4 ball, not {clean_ball}",
        )
    if youngest_age >= JUNIOR_AGE and clean_ball != "size-5":
        raise ValidationError(
            "netball_adult_ball_size",
            f"players from {JUNIOR_AGE} play with the size-5 ball, not {clean_ball}",
        )
    if youngest_age == 0 and clean_purpose in {"match", "tournament"} and clean_ball != "size-5":
        raise ValidationError(
            "netball_adult_ball_size",
            "a competitive game with no youngest player declared "
            f"plays with the size-5 ball, not {clean_ball}",
        )
    _VENUE.require_range(quarters, 1, 4, "quarters")
    if clean_purpose in {"match", "tournament"} and quarters != 4:
        raise ValidationError(
            "invalid_netball_quarters",
            f"a netball {clean_purpose} is four quarters, not {quarters}",
        )
    _VENUE.require_range(quarter_minutes, 6, 15, "quarter_minutes")
    if quarter_minutes not in QUARTER_MINUTES:
        raise ValidationError(
            "invalid_netball_quarter_minutes",
            f"a netball quarter is 6, 10, 12 or 15 minutes, not {quarter_minutes}",
        )
    # Fast5 quarters are six minutes; the seven-a-side game
    # never plays them, and under-twelves play shorter
    # quarters than the senior fifteen.
    if clean_format == "fast5" and quarter_minutes != 6:
        raise ValidationError(
            "invalid_netball_quarter_minutes",
            f"a fast5 quarter is 6 minutes, not {quarter_minutes}",
        )
    if clean_format == "seven-a-side" and quarter_minutes == 6:
        raise ValidationError(
            "invalid_netball_quarter_minutes",
            "a seven-a-side quarter is 10, 12 or 15 minutes, not 6",
        )
    if 0 < youngest_age < JUNIOR_AGE and quarter_minutes > 12:
        raise ValidationError(
            "invalid_netball_quarter_minutes",
            f"under-{JUNIOR_AGE} quarters are at most 12 minutes, not {quarter_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 5, "extra_time_minutes")
    if extra_time_minutes not in {0, 5}:
        raise ValidationError(
            "invalid_netball_extra_time_minutes",
            f"netball extra time is 0 or 5 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "netball_extra_time_needs_tournament",
            "extra time is played in a tournament, not a " f"{clean_purpose}",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if goals_used != POSTS_USED[clean_format]:
        raise ValidationError(
            "invalid_netball_goals_used",
            f"netball {clean_format} uses {POSTS_USED[clean_format]} "
            f"goal post(s), not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "netball_match_needs_balls",
            "a netball match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_used(players, "players", bibs=bibs_used, shoes=shoes_used)
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        quarters * quarter_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{quarters}x{quarter_minutes}-minute netball",
    )
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id, players, "players")
        if clean_format != "shooting-practice" and court["court_size"] != "full":
            raise ValidationError(
                "netball_format_needs_full_court",
                f"court {court['code']} is a half court; {clean_format} " "needs the full court",
            )
        # Under-elevens shoot at the lowered ring; a
        # competitive game for anyone older, or with no
        # youngest declared, is played at the senior ring.
        ring = store.as_int(court["ring_height_cm"])
        if 0 < youngest_age < LOWERED_RING_AGE and ring != 260:
            raise ValidationError(
                "netball_junior_needs_lowered_ring",
                f"the youngest player is {youngest_age}; under-{LOWERED_RING_AGE} "
                f"play shoots at a 260 cm ring, not {ring} cm",
            )
        if (
            clean_purpose in {"match", "tournament"}
            and not 0 < youngest_age < LOWERED_RING_AGE
            and ring != 305
        ):
            raise ValidationError(
                "netball_match_needs_senior_ring",
                f"a competitive netball game is played at a 305 cm ring, not {ring} cm",
            )
        _VENUE.require_fitting(court, clean_purpose, "scoreboard")
        _VENUE.require_fitting(court, clean_purpose, "post_padding")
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
            format=clean_format,
            purpose=clean_purpose,
            division=clean_division,
            level=clean_level,
            coach=clean_coach,
            umpire=clean_umpire,
            second_umpire=clean_second,
            youngest_age=youngest_age,
            ball_size=clean_ball,
            quarters=quarters,
            quarter_minutes=quarter_minutes,
            extra_time_minutes=extra_time_minutes,
            goals_used=goals_used,
            wind_knots=wind_knots,
            balls_used=balls_used,
            bibs_used=bibs_used,
            shoes_used=shoes_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def netball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="courts",
        venue_by={"kind": COURT_KINDS, "court_size": COURT_SIZES, "surface": SURFACES},
        flagged={
            "floodlit_courts": "floodlit",
            "scoreboard_courts": "scoreboard",
            "post_padding_courts": "post_padding",
        },
        venue_sums=("goal_posts", "spectator_seats", "balls_available", "bib_sets", "shoe_pairs"),
        booking_sums=(("players", "guests"), "balls_used", "bibs_used", "shoes_used"),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "ball_size": BALL_SIZES,
        },
    )
