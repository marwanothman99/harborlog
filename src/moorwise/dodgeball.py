"""Marina dodgeball court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one match
ending at 18:00 and another starting at 18:00 do not clash.
Courts are indoor or outdoor, and the kind is held to the
court actually built: an indoor court has a ceiling and a
sprung-wood or synthetic floor, an outdoor court records no
ceiling and is acrylic or asphalt. Floodlights belong
outdoors; an unlit outdoor court closes at dusk.

A booking declares its format -- trios is exactly six
players, quartets eight, sixes twelve and eights sixteen --
its purpose, ball type and best-of. Sixes is the standard
game and the only format a tournament fields; a best-of-seven
needs at least an hour on court. Foam is the junior and
beginner ball: nobody under fourteen, and no beginner, plays
with a rubber or cloth ball, and a rubber ball outdoors is
refused because it skids on a wet hard court. Coaching and
tournaments name their coach, a tournament also names its
referee and is not beginner play, advanced play names its
coach, nobody under six plays and juniors under twelve play
under a named coach. A match or tournament puts at least
three balls in play, and sixes or eights at least five, the
standard opening set. Outdoors the wind is declared and play
stops above the limit, while an indoor booking declaring
wind is a data error. Balls, knee pads, bibs and shoes beyond
the players, or beyond the court's inventory, are refused
whole rather than trimmed.

The hourly rate, deposit and per-ball, per-knee-pad, per-bib
and per-shoe hire prices are snapshotted at booking time; the
deposit is held outside the invoice and settled explicitly,
returned or forfeited, never netted against the bill. The
shared venue mechanics live in ``venue_common``; this module
carries the dodgeball names, codes, the court-shape and
booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import time, timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor")
SURFACES = ("sprung-wood", "synthetic", "acrylic", "asphalt")
# Each surface is built for exactly one kind of court: hall
# floors indoors, hard courts outdoors.
SURFACE_KINDS = {
    "sprung-wood": "indoor",
    "synthetic": "indoor",
    "acrylic": "outdoor",
    "asphalt": "outdoor",
}
FORMATS = ("trios", "quartets", "sixes", "eights")
FORMAT_PLAYERS = {"trios": 6, "quartets": 8, "sixes": 12, "eights": 16}
PURPOSES = ("match", "practice", "coaching", "tournament")
BALL_TYPES = ("foam", "cloth", "rubber")
MAX_PLAYERS = 16
MAX_SPECTATOR_SEATS = 300
MAX_BALLS = 10
# Throws need headroom but no net: an indoor court under a
# 5 m ceiling cramps play, and no hall here is taller than
# 12 m. An outdoor court records no ceiling.
INDOOR_CEILING_CM = (500, 1200)
# Past this declared wind a thrown foam ball will not fly true.
MAX_WIND_KNOTS = 15
# A best-of-seven needs an hour on court; booking one into a
# half-hour slot is a scheduling error.
BEST_OF_SEVEN_MINIMUM = timedelta(minutes=60)
# An unlit outdoor court is unusable after dusk.
UNLIT_CLOSE = time(19, 0)
# Nobody under six plays, juniors under twelve play under a
# named coach, and nobody under fourteen takes a hard ball.
MINIMUM_AGE = 6
SUPERVISED_AGE = 12
HARD_BALL_AGE = 14

_VENUE = venue_bookings.bind_venue(
    "dodgeball",
    "court",
    3,
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Knee pad hire", "knee_pads_used", "knee_pad_cents"),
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
    surface: str = "synthetic",
    ceiling_cm: int = 0,
    spectator_seats: int = 0,
    floodlit: bool = False,
    balls_available: int = 0,
    knee_pads: int = 0,
    bib_sets: int = 0,
    shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    knee_pad_cents: int = 0,
    bib_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", COURT_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    if SURFACE_KINDS[clean_surface] != clean_kind:
        raise ValidationError(
            "dodgeball_surface_needs_kind",
            f"a {clean_surface} dodgeball court is an {SURFACE_KINDS[clean_surface]} court",
        )
    if clean_kind == "indoor":
        low, high = INDOOR_CEILING_CM
        _VENUE.require_range(ceiling_cm, low, high, "ceiling_cm")
    elif ceiling_cm != 0:
        raise ValidationError(
            "invalid_dodgeball_ceiling_cm",
            "an outdoor dodgeball court records no ceiling",
        )
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    if floodlit and clean_kind == "indoor":
        raise ValidationError(
            "dodgeball_indoor_not_floodlit",
            "an indoor dodgeball court carries no floodlights",
        )
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(knee_pads, MAX_PLAYERS, "knee_pads")
    _VENUE.require_inventory(bib_sets, MAX_PLAYERS, "bib_sets")
    _VENUE.require_inventory(shoe_pairs, MAX_PLAYERS, "shoe_pairs")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, MAX_PLAYERS, hourly_cents, deposit_cents),
        prices=(
            "ball_cents",
            "knee_pad_cents",
            "bib_cents",
            "shoe_cents",
        ),
        kind=clean_kind,
        surface=clean_surface,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        floodlit=1 if floodlit else 0,
        balls_available=balls_available,
        knee_pads=knee_pads,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        ball_cents=ball_cents,
        knee_pad_cents=knee_pad_cents,
        bib_cents=bib_cents,
        shoe_cents=shoe_cents,
    )


get_court, list_courts, set_court_status = _VENUE.venues()


def _require_daylight(court: dict[str, object], starts_at: str, ends_at: str) -> None:
    if court["kind"] == "indoor" or store.as_int(court["floodlit"]):
        return
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end.date() != start.date() or end.time() > UNLIT_CLOSE:
        raise ValidationError(
            "dodgeball_court_not_floodlit",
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
    format: str = "sixes",
    purpose: str = "match",
    ball_type: str = "foam",
    best_of: int = 5,
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    youngest_age: int = 0,
    wind_knots: int = 0,
    balls_used: int = 5,
    knee_pads_used: int = 0,
    bibs_used: int = 0,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_ball = validate.require_choice(ball_type, "ball_type", BALL_TYPES)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_coach = _VENUE.optional_name(coach, "coach")
    clean_referee = _VENUE.optional_name(referee, "referee")
    if clean_purpose in ("coaching", "tournament") and not clean_coach:
        raise ValidationError(
            f"dodgeball_{clean_purpose}_needs_coach",
            f"a dodgeball {clean_purpose} session must name its coach",
        )
    if clean_purpose == "tournament" and not clean_referee:
        raise ValidationError(
            "dodgeball_tournament_needs_referee",
            "a dodgeball tournament must name its referee",
        )
    _VENUE.require_advanced_instructor("dodgeball", clean_coach, needed=clean_level == "advanced")
    if clean_purpose == "tournament" and clean_level == "beginner":
        raise ValidationError(
            "dodgeball_beginner_tournament",
            "a dodgeball tournament is not beginner play",
        )
    if clean_purpose == "tournament" and clean_format != "sixes":
        raise ValidationError(
            "dodgeball_tournament_needs_sixes",
            "a dodgeball tournament fields sixes, the standard game",
        )
    _VENUE.require_range(best_of, 3, 7, "best_of")
    if best_of in (4, 6):
        raise ValidationError("invalid_dodgeball_best_of", "a dodgeball match is best of 3, 5 or 7")
    validate.require_whole_number(
        players, "invalid_dodgeball_players", "players must be a whole number"
    )
    expected = FORMAT_PLAYERS[clean_format]
    if players != expected:
        raise ValidationError(
            "invalid_dodgeball_players",
            f"dodgeball {clean_format} is exactly {expected} players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if 0 < youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "dodgeball_too_young", f"nobody under {MINIMUM_AGE} plays dodgeball here"
        )
    if 0 < youngest_age < SUPERVISED_AGE and not clean_coach:
        raise ValidationError(
            "dodgeball_junior_needs_coach",
            f"juniors under {SUPERVISED_AGE} play under a named coach",
        )
    if clean_ball != "foam" and 0 < youngest_age < HARD_BALL_AGE:
        raise ValidationError(
            "dodgeball_junior_needs_foam",
            f"nobody under {HARD_BALL_AGE} plays with a {clean_ball} ball; juniors use foam",
        )
    if clean_ball != "foam" and clean_level == "beginner":
        raise ValidationError(
            "dodgeball_beginner_needs_foam",
            f"beginners learn with a foam ball, not a {clean_ball} one",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    if clean_purpose in ("match", "tournament") and balls_used < 3:
        raise ValidationError(
            "dodgeball_match_needs_balls",
            "a dodgeball match puts at least three balls in play",
        )
    if clean_format in ("sixes", "eights") and balls_used < 5:
        raise ValidationError(
            "dodgeball_sixes_needs_balls",
            f"dodgeball {clean_format} opens with at least five balls in play",
        )
    _VENUE.require_used(
        players, "players", knee_pads=knee_pads_used, bibs=bibs_used, shoes=shoes_used
    )
    _VENUE.parse_booking_window(starts_at, ends_at)
    if best_of == 7:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < BEST_OF_SEVEN_MINIMUM:
            raise ValidationError(
                "dodgeball_best_of_seven_too_short",
                "a best-of-seven dodgeball match needs at least 60 minutes on court",
            )
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id)
        if clean_ball == "rubber" and court["kind"] == "outdoor":
            raise ValidationError(
                "dodgeball_rubber_not_outdoor",
                f"court {court['code']} is outdoors; a rubber ball skids on a wet hard court",
            )
        if court["kind"] == "indoor" and wind_knots:
            raise ValidationError(
                "dodgeball_indoor_wind",
                f"court {court['code']} is indoors; it declares no wind",
            )
        if wind_knots > MAX_WIND_KNOTS:
            raise ValidationError(
                "dodgeball_wind_too_strong",
                f"{wind_knots} knots of wind is over the {MAX_WIND_KNOTS}-knot limit",
            )
        _require_daylight(court, starts_at, ends_at)
        _VENUE.require_held(
            court,
            balls=(balls_used, "balls_available"),
            knee_pads=(knee_pads_used, "knee_pads"),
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
            ball_type=clean_ball,
            best_of=best_of,
            level=clean_level,
            coach=clean_coach,
            referee=clean_referee,
            youngest_age=youngest_age,
            wind_knots=wind_knots,
            balls_used=balls_used,
            knee_pads_used=knee_pads_used,
            bibs_used=bibs_used,
            shoes_used=shoes_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def dodgeball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "courts": _VENUE.venue_count(conn),
            "courts_by_kind": _VENUE.venues_by(conn, "kind", COURT_KINDS),
            "courts_by_surface": _VENUE.venues_by(conn, "surface", SURFACES),
            "floodlit_courts": _VENUE.venues_flagged(conn, "floodlit"),
            **_VENUE.venue_sums(
                conn,
                spectator_seats="spectator_seats",
                balls_available="balls_available",
                knee_pads="knee_pads",
                bib_sets="bib_sets",
                shoe_pairs="shoe_pairs",
            ),
            **_VENUE.booking_sums(
                conn,
                players="guests",
                balls_used="balls_used",
                knee_pads_used="knee_pads_used",
                bibs_used="bibs_used",
                shoes_used="shoes_used",
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_ball_type": _VENUE.bookings_by(conn, "ball_type", BALL_TYPES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", venue_common.LEVELS),
        },
    )
