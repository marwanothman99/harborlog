"""Marina basketball court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Courts are indoor or outdoor and full- or half-court, and the
shape is held to the court actually built: a full court is
longer and carries two hoops, a half court is shorter and
carries one, maple is a hall floor, asphalt and concrete are
outdoor surfaces, and only an indoor court records a ceiling.
A booking declares its format -- 3x3 fields at least six
players on one hoop, 5v5 at least ten on two hoops and needs
the full court, a shootaround is any smaller party -- its
purpose and level, the ball size, periods and period length,
and the balls, bibs and shoes it will hire. Coaching and
advanced play name their coach, a tournament names its
referee, a match is played in front of a scoreboard and a
tournament under a shot clock as well, and the window must
hold the game clock plus breaks. Nobody under five plays,
juniors use the ball sized for them, an unlit outdoor court
closes at 19:00, and equipment beyond the players, or beyond
the court's inventory, is refused whole rather than trimmed.

The hourly rate, deposit and per-ball, per-bib and per-shoe
hire prices are snapshotted at booking time; the deposit is
held outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
basketball names, codes, the court-shape and booking gates
and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import time, timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor")
COURT_SIZES = ("full", "half")
SURFACES = ("maple", "synthetic", "asphalt", "concrete")
FORMATS = ("3x3", "5v5", "shootaround")
PURPOSES = ("match", "practice", "coaching", "tournament")
LEVELS = venue_common.LEVELS
BALL_SIZES = ("youth", "women", "men")
COURT_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_PLAYERS = 30
MAX_SPECTATOR_SEATS = 500
MAX_BALLS = 24
MAX_BALLS_USED = 12
# A full court runs 24-30 m with a hoop at each end; a half
# court is the same width cut at the halfway line, 12-16 m
# with one hoop. The length ranges do not overlap, so a
# transposed size is refused rather than recorded.
FULL_LENGTH_CM = (2400, 3000)
HALF_LENGTH_CM = (1200, 1600)
FULL_CAPACITY = (10, 30)
HALF_CAPACITY = (6, 20)
# A jump shot needs headroom: an indoor court under a 7 m
# ceiling cannot be played on. An outdoor court records no
# ceiling at all.
INDOOR_CEILING_CM = (700, 1500)
# Past this declared wind an outdoor shot will not fly true.
MAX_WIND_KNOTS = 20
# Nobody under five plays; under-twelves use a youth ball and
# play matches under a named coach, and under-fourteens do not
# use the men's ball.
MINIMUM_AGE = 5
JUNIOR_AGE = 12
YOUTH_BALL_AGE = 14
# An unlit outdoor court is unusable after dusk; 19:00 is the
# marina's closing time for one.
UNLIT_CLOSE = time(19, 0)
# A game window holds the game clock plus breaks and warm-up:
# twenty minutes around a match, thirty around a tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"3x3": 6, "5v5": 10, "shootaround": 1}
HOOPS_USED = {"3x3": 1, "5v5": 2}

_SPEC = venue_bookings.venue_spec("basketball", "court", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
    ),
    venue_filters=(("kind", COURT_KINDS),),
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
    hoops: int = 2,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    shot_clock: bool = False,
    balls_available: int = 0,
    bib_sets: int = 0,
    shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    bib_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", COURT_KINDS)
    clean_size = validate.require_choice(court_size, "court_size", COURT_SIZES)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    # Maple is a hall floor; asphalt and concrete are laid
    # outdoors. Synthetic plays either side of the wall.
    if clean_surface == "maple" and clean_kind != "indoor":
        raise ValidationError(
            "basketball_maple_floor_needs_indoor",
            "a maple basketball court is an indoor court",
        )
    if clean_surface in {"asphalt", "concrete"} and clean_kind != "outdoor":
        raise ValidationError(
            "basketball_hard_surface_needs_outdoor",
            f"an {clean_surface} basketball court is an outdoor court",
        )
    low, high = FULL_CAPACITY if clean_size == "full" else HALF_CAPACITY
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = FULL_LENGTH_CM if clean_size == "full" else HALF_LENGTH_CM
    _VENUE.require_range(length_cm, low, high, "length_cm")
    expected_hoops = 2 if clean_size == "full" else 1
    if hoops != expected_hoops:
        raise ValidationError(
            "invalid_basketball_hoops",
            f"a {clean_size}-court basketball court carries "
            f"{expected_hoops} hoop(s), not {hoops}",
        )
    if clean_kind == "indoor":
        low, high = INDOOR_CEILING_CM
        _VENUE.require_range(ceiling_cm, low, high, "ceiling_cm")
    elif ceiling_cm != 0:
        raise ValidationError(
            "invalid_basketball_ceiling_cm",
            "an outdoor basketball court records no ceiling",
        )
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    if floodlit and clean_kind != "outdoor":
        raise ValidationError(
            "basketball_indoor_not_floodlit",
            "an indoor basketball court carries no floodlights",
        )
    _VENUE.require_flag(scoreboard, "scoreboard")
    _VENUE.require_flag(shot_clock, "shot_clock")
    if shot_clock and not scoreboard:
        raise ValidationError(
            "basketball_shot_clock_needs_scoreboard",
            "a shot clock is wired to a scoreboard",
        )
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(bib_sets, capacity, "bib_sets", noun="bib sets")
    _VENUE.require_inventory(shoe_pairs, capacity, "shoe_pairs", noun="shoe pairs")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("court_size", clean_size, "checked"),
            ("surface", clean_surface, "checked"),
            ("length_cm", length_cm, "checked"),
            ("ceiling_cm", ceiling_cm, "checked"),
            ("hoops", hoops, "checked"),
            ("spectator_seats", spectator_seats, "checked"),
            ("floodlit", 1 if floodlit else 0, "checked"),
            ("scoreboard", 1 if scoreboard else 0, "checked"),
            ("shot_clock", 1 if shot_clock else 0, "checked"),
            ("balls_available", balls_available, "checked"),
            ("bib_sets", bib_sets, "checked"),
            ("shoe_pairs", shoe_pairs, "checked"),
            ("ball_cents", ball_cents, "non_negative"),
            ("bib_cents", bib_cents, "non_negative"),
            ("shoe_cents", shoe_cents, "non_negative"),
        ),
    )


get_court, list_courts, set_court_status = _VENUE.venue_methods()


def _require_daylight(court: dict[str, object], starts_at: str, ends_at: str) -> None:
    if court["kind"] == "indoor" or store.as_int(court["floodlit"]):
        return
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end.date() != start.date() or end.time() > UNLIT_CLOSE:
        raise ValidationError(
            "basketball_court_not_floodlit",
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
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "men",
    periods: int = 4,
    period_minutes: int = 10,
    hoops_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_ball = validate.require_choice(ball_size, "ball_size", BALL_SIZES)
    clean_coach = validate.require_optional_name(coach, "invalid_basketball_coach", "coach")
    clean_referee = validate.require_optional_name(referee, "invalid_basketball_referee", "referee")
    if clean_format == "shootaround" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "basketball_shootaround_not_competitive",
            f"a shootaround is not a {clean_purpose}; declare 3x3 or 5v5",
        )
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "basketball_coaching_needs_coach",
            "a basketball coaching session must name its coach",
        )
    if clean_purpose == "tournament" and not clean_referee:
        raise ValidationError(
            "basketball_tournament_needs_referee",
            "a basketball tournament must name its referee",
        )
    if clean_level == "advanced" and not clean_coach:
        raise ValidationError(
            "basketball_advanced_needs_coach",
            "an advanced basketball session must name its coach",
        )
    validate.require_whole_number(
        players, "invalid_basketball_players", "players must be a whole number"
    )
    minimum = MINIMUM_PLAYERS[clean_format]
    if players < minimum or players > MAX_PLAYERS:
        raise ValidationError(
            "invalid_basketball_players",
            f"basketball {clean_format} fields {minimum}..{MAX_PLAYERS} " f"players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "basketball_player_too_young",
            f"nobody under {MINIMUM_AGE} plays basketball; the youngest "
            f"player is {youngest_age}",
        )
    if youngest_age and youngest_age < JUNIOR_AGE:
        if clean_ball != "youth":
            raise ValidationError(
                "basketball_junior_needs_youth_ball",
                f"the youngest player is {youngest_age}; under-{JUNIOR_AGE} "
                "play uses a youth ball",
            )
        if clean_purpose in {"match", "tournament"} and not clean_coach:
            raise ValidationError(
                "basketball_junior_needs_coach",
                f"the youngest player is {youngest_age}; a junior "
                f"{clean_purpose} names its coach",
            )
    elif youngest_age and youngest_age < YOUTH_BALL_AGE and clean_ball == "men":
        raise ValidationError(
            "basketball_youth_not_men_ball",
            f"the youngest player is {youngest_age}; under-{YOUTH_BALL_AGE} "
            "play does not use the men's ball",
        )
    _VENUE.require_range(periods, 1, 4, "periods")
    if clean_purpose in {"match", "tournament"} and periods != 4:
        raise ValidationError(
            "invalid_basketball_periods",
            f"a basketball {clean_purpose} is four periods, not {periods}",
        )
    _VENUE.require_range(period_minutes, 8, 12, "period_minutes")
    if period_minutes not in {8, 10, 12}:
        raise ValidationError(
            "invalid_basketball_period_minutes",
            f"a basketball period is 8, 10 or 12 minutes, not {period_minutes}",
        )
    _VENUE.require_range(hoops_used, 1, 2, "hoops_used")
    expected_hoops = HOOPS_USED.get(clean_format)
    if expected_hoops is not None and hoops_used != expected_hoops:
        raise ValidationError(
            "invalid_basketball_hoops_used",
            f"basketball {clean_format} uses {expected_hoops} hoop(s), " f"not {hoops_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    venue_common.require_used("basketball", "players", bibs_used, players, "bibs")
    venue_common.require_used("basketball", "players", shoes_used, players, "shoes")
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in {"match", "tournament"}:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        breaks = MATCH_BREAKS if clean_purpose == "match" else TOURNAMENT_BREAKS
        needed = timedelta(minutes=periods * period_minutes) + breaks
        if window < needed:
            raise ValidationError(
                "basketball_window_too_short",
                f"a {periods}x{period_minutes}-minute basketball "
                f"{clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on court",
            )
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id, players, "players")
        if clean_format == "5v5" and court["court_size"] != "full":
            raise ValidationError(
                "basketball_5v5_needs_full_court",
                f"court {court['code']} is a half court; 5v5 needs the full court",
            )
        if hoops_used > store.as_int(court["hoops"]):
            raise ValidationError(
                "basketball_hoops_exceed_court",
                f"{hoops_used} hoops for basketball court {court['code']} "
                f"with {court['hoops']} hoops",
            )
        if clean_purpose in {"match", "tournament"} and not store.as_int(court["scoreboard"]):
            raise ValidationError(
                "basketball_match_needs_scoreboard",
                f"court {court['code']} has no scoreboard for a {clean_purpose}",
            )
        if clean_purpose == "tournament" and not store.as_int(court["shot_clock"]):
            raise ValidationError(
                "basketball_tournament_needs_shot_clock",
                f"court {court['code']} has no shot clock for a tournament",
            )
        if court["kind"] == "indoor" and wind_knots:
            raise ValidationError(
                "basketball_indoor_wind",
                f"court {court['code']} is indoors; it declares no wind",
            )
        if wind_knots > MAX_WIND_KNOTS:
            raise ValidationError(
                "basketball_wind_too_strong",
                f"{wind_knots} knots of wind is over the {MAX_WIND_KNOTS}-knot limit",
            )
        _require_daylight(court, starts_at, ends_at)
        _VENUE.require_held(
            court,
            ("balls", "balls", balls_used, "balls_available"),
            ("bibs", "bibs", bibs_used, "bib_sets"),
            ("shoes", "shoes", shoes_used, "shoe_pairs"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            court,
            venue_common.BookingShell(court_id, customer_id, starts_at, ends_at, players),
            extra=(
                ("format", clean_format),
                ("purpose", clean_purpose),
                ("level", clean_level),
                ("coach", clean_coach),
                ("referee", clean_referee),
                ("youngest_age", youngest_age),
                ("ball_size", clean_ball),
                ("periods", periods),
                ("period_minutes", period_minutes),
                ("hoops_used", hoops_used),
                ("wind_knots", wind_knots),
                ("balls_used", balls_used),
                ("bibs_used", bibs_used),
                ("shoes_used", shoes_used),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def basketball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "courts": _VENUE.venue_count(conn),
            "courts_by_kind": _VENUE.venues_by(conn, "kind", COURT_KINDS),
            "courts_by_court_size": _VENUE.venues_by(conn, "court_size", COURT_SIZES),
            "courts_by_surface": _VENUE.venues_by(conn, "surface", SURFACES),
            "floodlit_courts": _VENUE.venues_flagged(conn, "floodlit"),
            "scoreboard_courts": _VENUE.venues_flagged(conn, "scoreboard"),
            "shot_clock_courts": _VENUE.venues_flagged(conn, "shot_clock"),
            **_VENUE.venue_sums(
                conn,
                ("hoops", "hoops"),
                ("spectator_seats", "spectator_seats"),
                ("balls_available", "balls_available"),
                ("bib_sets", "bib_sets"),
                ("shoe_pairs", "shoe_pairs"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("players", "guests"),
                ("balls_used", "balls_used"),
                ("bibs_used", "bibs_used"),
                ("shoes_used", "shoes_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
            "bookings_by_ball_size": _VENUE.bookings_by(conn, "ball_size", BALL_SIZES),
        },
    )
