"""Marina pickleball court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one match
ending at 18:00 and another starting at 18:00 do not clash.
Courts are indoor or outdoor, and the kind is held to the court
actually built: an indoor court sits under a ceiling on a hall
surface with no floodlights to record, while an outdoor court
has no ceiling, a hard surface and floodlights only if fitted.
A booking declares its format -- singles is exactly two
players, doubles and mixed doubles exactly four -- its purpose,
rally scoring and best-of, the ball it will use and the
paddles, balls and shoes it will hire. Indoor balls stay
indoors and outdoor balls outdoors; outdoors the wind is
declared and play stops above the limit, an unlit court closes
at dusk, and an indoor booking declaring wind is a data error.
Coaching names its coach, a tournament names its referee and
is not beginner play, and equipment beyond the players, or
beyond the court's inventory, is refused whole rather than
trimmed.

The hourly rate, deposit and per-paddle, per-ball and per-shoe
hire prices are snapshotted at booking time; the deposit is
held outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
pickleball names, codes, the court-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor")
SURFACES = ("synthetic", "acrylic", "concrete")
NET_TYPES = ("portable", "permanent")
FORMATS = ("singles", "doubles", "mixed-doubles")
PURPOSES = ("match", "practice", "coaching", "tournament")
SCORING = ("rally-11", "rally-15", "rally-21")
BALL_TYPES = ("indoor", "outdoor")
MAX_PLAYERS = 4
MAX_SPECTATOR_SEATS = 200
MAX_BALLS = 24
# A pickleball lob needs headroom, but far less than badminton:
# an indoor court under a 5 m ceiling cramps the game, and no
# hall here is taller than 12 m. Outdoors there is no ceiling.
INDOOR_CEILING_CM = (500, 1200)
# A perforated plastic ball is light: past this declared wind
# it will not fly true, indoors there is no wind to declare,
# and an unlit outdoor court closes at dusk.
MAX_WIND_KNOTS = 15
# Nobody under six plays here, and juniors under twelve play
# under a named coach; zero declares no youngest player.
MINIMUM_AGE = 6
SUPERVISED_AGE = 12
# A best-of-five of rally-11 games needs an hour and a half on
# court; squeezing one into a shorter slot is a scheduling
# error, not a short match.
BEST_OF_FIVE_MINIMUM = timedelta(minutes=90)


_VENUE = venue_bookings.bind_venue(
    "pickleball",
    "court",
    3,
    priced_lines=(
        ("Paddle hire", "paddles_used", "paddle_cents"),
        ("Balls", "balls_used", "ball_cents"),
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
    surface: str = "acrylic",
    ceiling_cm: int = 0,
    spectator_seats: int = 0,
    floodlit: bool = False,
    net_type: str = "portable",
    paddle_sets: int = 0,
    shoe_pairs: int = 0,
    balls_available: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    paddle_cents: int = 0,
    ball_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_surface, clean_net = validate.require_choices(
        kind=(kind, COURT_KINDS), surface=(surface, SURFACES), net_type=(net_type, NET_TYPES)
    )
    # Concrete is an outdoor slab; indoors the hall floor is
    # synthetic or acrylic, and a synthetic mat outdoors would
    # lift in the harbour wind.
    if clean_kind == "indoor" and clean_surface == "concrete":
        raise ValidationError(
            "pickleball_concrete_needs_outdoor",
            "a concrete pickleball court is an outdoor court",
        )
    if clean_kind == "outdoor" and clean_surface == "synthetic":
        raise ValidationError(
            "pickleball_synthetic_needs_indoor",
            "a synthetic pickleball court is an indoor court",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    if floodlit and clean_kind != "outdoor":
        raise ValidationError(
            "pickleball_floodlights_need_outdoor",
            "only an outdoor pickleball court is floodlit",
        )
    _VENUE.require_inventories(MAX_PLAYERS, paddle_sets=paddle_sets, shoe_pairs=shoe_pairs)
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, MAX_PLAYERS, hourly_cents, deposit_cents),
        prices={"paddle_cents": paddle_cents, "ball_cents": ball_cents, "shoe_cents": shoe_cents},
        kind=clean_kind,
        surface=clean_surface,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        net_type=clean_net,
        paddle_sets=paddle_sets,
        shoe_pairs=shoe_pairs,
        balls_available=balls_available,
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
    format: str = "doubles",
    purpose: str = "match",
    scoring: str = "rally-11",
    best_of: int = 3,
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    youngest_age: int = 0,
    ball_type: str = "indoor",
    wind_knots: int = 0,
    paddles_used: int = 0,
    balls_used: int = 1,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_scoring, clean_level, clean_ball = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        scoring=(scoring, SCORING),
        level=(level, venue_common.LEVELS),
        ball_type=(ball_type, BALL_TYPES),
    )
    clean_coach, clean_referee = _VENUE.optional_names(coach=coach, referee=referee)
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_instructor("pickleball", clean_coach, needed=clean_level == "advanced")
    _VENUE.require_official(clean_purpose, clean_referee, "referee", ("tournament",))
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_range(best_of, 1, 5, "best_of")
    if best_of not in (1, 3, 5):
        raise ValidationError(
            "invalid_pickleball_best_of",
            f"a pickleball match is best of 1, 3 or 5, not {best_of}",
        )
    # The house formats: a single game is played to 15 or 21,
    # a series is rally-11 games; mixing them is a data error.
    if best_of == 1 and clean_scoring == "rally-11":
        raise ValidationError(
            "pickleball_single_game_scoring",
            "a single pickleball game is rally-15 or rally-21, not rally-11",
        )
    if best_of > 1 and clean_scoring != "rally-11":
        raise ValidationError(
            "pickleball_series_scoring",
            f"a best-of-{best_of} pickleball series is rally-11, not {clean_scoring}",
        )
    _VENUE.require_players(
        players, clean_format, exact=2 if clean_format == "singles" else MAX_PLAYERS
    )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    _VENUE.require_youngest(youngest_age, MINIMUM_AGE)
    _VENUE.require_junior_coach(youngest_age, SUPERVISED_AGE, clean_coach)
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    _VENUE.require_used(players, "players", paddles=paddles_used, shoes=shoes_used)
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_best_of_window(starts_at, ends_at, best_of, 5, BEST_OF_FIVE_MINIMUM)
    with store.write_transaction(conn):
        court = _VENUE.fetch_bookable(conn, court_id, customer_id)
        if clean_ball != court["kind"]:
            raise ValidationError(
                "pickleball_ball_type_mismatch",
                f"court {court['code']} is {court['kind']}; it plays "
                f"{court['kind']} balls, not {clean_ball}",
            )
        _VENUE.require_wind(court, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(court, starts_at, ends_at)
        _VENUE.require_held(
            court,
            paddles=(paddles_used, "paddle_sets"),
            shoes=(shoes_used, "shoe_pairs"),
            balls=(balls_used, "balls_available"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            court,
            venue_common.BookingShell(court_id, customer_id, starts_at, ends_at, players),
            format=clean_format,
            purpose=clean_purpose,
            scoring=clean_scoring,
            best_of=best_of,
            level=clean_level,
            coach=clean_coach,
            referee=clean_referee,
            youngest_age=youngest_age,
            ball_type=clean_ball,
            wind_knots=wind_knots,
            paddles_used=paddles_used,
            balls_used=balls_used,
            shoes_used=shoes_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def pickleball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="courts",
        venue_by={"kind": COURT_KINDS, "surface": SURFACES, "net_type": NET_TYPES},
        flagged={"floodlit_courts": "floodlit"},
        venue_sums=("spectator_seats", "paddle_sets", "shoe_pairs", "balls_available"),
        booking_sums=(("players", "guests"), "paddles_used", "balls_used", "shoes_used"),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "scoring": SCORING,
            "level": venue_common.LEVELS,
            "ball_type": BALL_TYPES,
        },
    )
