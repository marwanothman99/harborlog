"""Marina squash court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most two hours, so one match ending
at 18:00 and another starting at 18:00 do not clash. Courts are
singles or doubles, and the kind is held to the court actually
built: a singles court is narrow, a doubles court is wide, and
the ranges do not overlap, so a transposed kind is refused rather
than recorded. A booking declares its format -- singles is
exactly two players, doubles exactly four, and doubles needs the
wide court -- its purpose, scoring and best-of, and the rackets,
balls and protective eyewear it will use. Coaching names its
coach, a best-of-five is not squeezed into under an hour, and
when the youngest player is a junior every player wears eye
protection; equipment beyond the players, or beyond the court's
inventory, is refused whole rather than trimmed.

The hourly rate, deposit and per-racket, per-ball and per-eyewear
hire prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
squash names, codes, the court-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS = ("singles", "doubles")
BACK_WALLS = ("glass", "plaster")
FLOORS = ("maple", "synthetic")
FORMATS = ("singles", "doubles")
PURPOSES = ("match", "practice", "coaching")
SCORING = ("par-11", "english-9")
COURT_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=2)
MAX_PLAYERS = 4
MAX_SPECTATOR_SEATS = 100
MAX_BALLS = 12
# A singles court is 6.4 m wide, a doubles court 7.6 m or more.
# The ranges do not overlap, so a transposed kind cannot pass as
# a wide singles court or a narrow doubles court.
SINGLES_WIDTH_CM = (600, 680)
DOUBLES_WIDTH_CM = (760, 850)
# Juniors play in protective eyewear, all of them: one junior on
# court puts the whole party in glasses.
JUNIOR_AGE = 19
# A best-of-five needs an hour on court; booking one into a
# half-hour slot is a scheduling error, not a short match.
BEST_OF_FIVE_MINIMUM = timedelta(minutes=60)

_SPEC = venue_bookings.venue_spec("squash", "court", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Racket hire", "rackets_used", "racket_cents"),
        ("Balls", "balls_used", "ball_cents"),
        ("Eyewear hire", "eyewear_used", "eyewear_cents"),
    ),
    venue_filters=(("kind", COURT_KINDS),),
)


def _require_inventory(value: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        MAX_PLAYERS,
        f"invalid_squash_{field}",
        f"{field} must be a whole number",
        f"a squash court takes 0..{MAX_PLAYERS} {field}, not {value}",
    )


def create_court(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    width_cm: int,
    back_wall: str = "plaster",
    floor: str = "maple",
    spectator_seats: int = 0,
    air_conditioned: bool = False,
    racket_sets: int = 0,
    eyewear_sets: int = 0,
    balls_available: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    racket_cents: int = 0,
    ball_cents: int = 0,
    eyewear_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", COURT_KINDS)
    clean_back_wall = validate.require_choice(back_wall, "back_wall", BACK_WALLS)
    clean_floor = validate.require_choice(floor, "floor", FLOORS)
    low, high = SINGLES_WIDTH_CM if clean_kind == "singles" else DOUBLES_WIDTH_CM
    validate.require_int_range(
        width_cm,
        low,
        high,
        "invalid_squash_width_cm",
        "width_cm must be a whole number",
        f"a {clean_kind} squash court is {low}..{high} cm wide, not {width_cm}",
    )
    validate.require_int_range(
        spectator_seats,
        0,
        MAX_SPECTATOR_SEATS,
        "invalid_squash_spectator_seats",
        "spectator_seats must be a whole number",
        f"a squash court takes 0..{MAX_SPECTATOR_SEATS} spectator seats, " f"not {spectator_seats}",
    )
    # A glass back wall is built for spectators; one with nowhere
    # to sit is a data error, not a show court.
    if clean_back_wall == "glass" and not spectator_seats:
        raise ValidationError(
            "squash_glass_court_needs_seats",
            "a glass-backed squash court carries spectator seats",
        )
    if not isinstance(air_conditioned, bool):
        raise ValidationError(
            "invalid_squash_air_conditioned", "air_conditioned must be true or false"
        )
    _require_inventory(racket_sets, "racket_sets")
    _require_inventory(eyewear_sets, "eyewear_sets")
    validate.require_int_range(
        balls_available,
        0,
        MAX_BALLS,
        "invalid_squash_balls_available",
        "balls_available must be a whole number",
        f"a squash court stocks 0..{MAX_BALLS} balls, not {balls_available}",
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, MAX_PLAYERS, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("width_cm", width_cm, "checked"),
            ("back_wall", clean_back_wall, "checked"),
            ("floor", clean_floor, "checked"),
            ("spectator_seats", spectator_seats, "checked"),
            ("air_conditioned", 1 if air_conditioned else 0, "checked"),
            ("racket_sets", racket_sets, "checked"),
            ("eyewear_sets", eyewear_sets, "checked"),
            ("balls_available", balls_available, "checked"),
            ("racket_cents", racket_cents, "non_negative"),
            ("ball_cents", ball_cents, "non_negative"),
            ("eyewear_cents", eyewear_cents, "non_negative"),
        ),
    )


get_court, list_courts, set_court_status = _VENUE.venue_methods()


def book_court(
    conn: sqlite3.Connection,
    actor: str,
    *,
    court_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "singles",
    purpose: str = "match",
    scoring: str = "par-11",
    best_of: int = 5,
    coach: str = "",
    youngest_age: int = 0,
    rackets_used: int = 0,
    balls_used: int = 1,
    eyewear_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_scoring = validate.require_choice(scoring, "scoring", SCORING)
    clean_coach = validate.require_optional_name(coach, "invalid_squash_coach", "coach")
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "squash_coaching_needs_coach", "a squash coaching session must name its coach"
        )
    validate.require_int_range(
        best_of,
        3,
        5,
        "invalid_squash_best_of",
        "best_of must be a whole number",
        f"a squash match is best of 3 or 5, not {best_of}",
    )
    if best_of == 4:
        raise ValidationError("invalid_squash_best_of", "a squash match is best of 3 or 5, not 4")
    validate.require_whole_number(
        players, "invalid_squash_players", "players must be a whole number"
    )
    expected = 2 if clean_format == "singles" else MAX_PLAYERS
    if players != expected:
        raise ValidationError(
            "invalid_squash_players",
            f"squash {clean_format} is exactly {expected} players, not {players}",
        )
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_squash_youngest_age",
        "youngest_age must be a whole number",
        f"youngest_age is 0..120, not {youngest_age}",
    )
    validate.require_int_range(
        balls_used,
        1,
        MAX_BALLS,
        "invalid_squash_balls_used",
        "balls_used must be a whole number",
        f"a squash booking uses 1..{MAX_BALLS} balls, not {balls_used}",
    )
    venue_common.require_used("squash", "players", rackets_used, players, "rackets")
    venue_common.require_used("squash", "players", eyewear_used, players, "eyewear")
    if youngest_age and youngest_age < JUNIOR_AGE and eyewear_used != players:
        raise ValidationError(
            "squash_junior_needs_eyewear",
            f"the youngest player is {youngest_age}; with a junior on court "
            f"all {players} players wear protective eyewear",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    if best_of == 5:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < BEST_OF_FIVE_MINIMUM:
            raise ValidationError(
                "squash_best_of_five_too_short",
                "a best-of-five squash match needs at least 60 minutes on court",
            )
    with store.write_transaction(conn):
        court = venue_common.fetch_bookable(conn, _SPEC, court_id, customer_id)
        if clean_format == "doubles" and court["kind"] != "doubles":
            raise ValidationError(
                "squash_doubles_needs_doubles_court",
                f"court {court['code']} is a singles court; doubles needs the wide court",
            )
        for field, value, held in (
            ("rackets", rackets_used, "racket_sets"),
            ("eyewear", eyewear_used, "eyewear_sets"),
            ("balls", balls_used, "balls_available"),
        ):
            if value > store.as_int(court[held]):
                raise ValidationError(
                    f"squash_{field}_exceed_court",
                    f"{value} {field} for squash court {court['code']} "
                    f"with {court[held]} {field}",
                )
        return _VENUE.insert_booking(
            conn,
            actor,
            court,
            venue_common.BookingShell(court_id, customer_id, starts_at, ends_at, players),
            extra=(
                ("format", clean_format),
                ("purpose", clean_purpose),
                ("scoring", clean_scoring),
                ("best_of", best_of),
                ("coach", clean_coach),
                ("youngest_age", youngest_age),
                ("rackets_used", rackets_used),
                ("balls_used", balls_used),
                ("eyewear_used", eyewear_used),
                ("racket_cents", store.as_int(court["racket_cents"])),
                ("ball_cents", store.as_int(court["ball_cents"])),
                ("eyewear_cents", store.as_int(court["eyewear_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def squash_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "courts": _VENUE.venue_count(conn),
            "courts_by_kind": _VENUE.venues_by(conn, "kind", COURT_KINDS),
            "courts_by_back_wall": _VENUE.venues_by(conn, "back_wall", BACK_WALLS),
            "air_conditioned_courts": _VENUE.venues_flagged(conn, "air_conditioned"),
            **_VENUE.venue_sums(
                conn,
                ("spectator_seats", "spectator_seats"),
                ("racket_sets", "racket_sets"),
                ("eyewear_sets", "eyewear_sets"),
                ("balls_available", "balls_available"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("players", "guests"),
                ("rackets_used", "rackets_used"),
                ("balls_used", "balls_used"),
                ("eyewear_used", "eyewear_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_scoring": _VENUE.bookings_by(conn, "scoring", SCORING),
        },
    )
