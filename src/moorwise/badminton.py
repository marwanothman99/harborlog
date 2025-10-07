"""Marina badminton court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one match
ending at 18:00 and another starting at 18:00 do not clash.
Courts are indoor or outdoor, and the kind is held to the court
actually built: an indoor court has a ceiling high enough for a
clear and may be air-conditioned, while an outdoor court has no
ceiling and no air conditioning to record. A booking declares
its format -- singles is exactly two players, doubles and mixed
doubles exactly four -- its purpose, rally scoring and best-of,
the shuttle it will use and the rackets, shoes and shuttles it
will hire. Feather shuttles fly indoors only; outdoors the wind
is declared and play stops above the limit, while an indoor
booking declaring wind is a data error. Coaching names its
coach, a best-of-five is not squeezed into under an hour, and
equipment beyond the players, or beyond the court's inventory,
is refused whole rather than trimmed.

The hourly rate, deposit and per-racket, per-shuttle and
per-shoe hire prices are snapshotted at booking time; the
deposit is held outside the invoice and settled explicitly,
returned or forfeited, never netted against the bill. The
shared venue mechanics live in ``venue_common``; this module
carries the badminton names, codes, the court-shape and booking
gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "outdoor")
SURFACES = ("sprung-wood", "synthetic", "acrylic")
FORMATS = ("singles", "doubles", "mixed-doubles")
PURPOSES = ("match", "practice", "coaching")
SCORING = ("rally-21", "rally-15")
SHUTTLE_TYPES = ("feather", "nylon")
COURT_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
MAX_PLAYERS = 4
MAX_SPECTATOR_SEATS = 200
MAX_SHUTTLES = 24
# A badminton clear needs headroom: an indoor court under a
# 7.6 m ceiling cannot be played on, and no hall here is taller
# than 15 m. An outdoor court records no ceiling at all.
INDOOR_CEILING_CM = (760, 1500)
# Feather shuttles and outdoor wind do not mix, and past this
# declared wind even a nylon shuttle will not fly true.
MAX_WIND_KNOTS = 15
# A best-of-five needs an hour on court; booking one into a
# half-hour slot is a scheduling error, not a short match.
BEST_OF_FIVE_MINIMUM = timedelta(minutes=60)

_SPEC = venue_bookings.venue_spec("badminton", "court", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Racket hire", "rackets_used", "racket_cents"),
        ("Shuttles", "shuttles_used", "shuttle_cents"),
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
    surface: str = "synthetic",
    ceiling_cm: int = 0,
    spectator_seats: int = 0,
    air_conditioned: bool = False,
    racket_sets: int = 0,
    shoe_pairs: int = 0,
    shuttles_available: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    racket_cents: int = 0,
    shuttle_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", COURT_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    # Sprung wood is a hall floor; outdoors it would rot.
    if clean_surface == "sprung-wood" and clean_kind != "indoor":
        raise ValidationError(
            "badminton_wood_floor_needs_indoor",
            "a sprung-wood badminton court is an indoor court",
        )
    if clean_kind == "indoor":
        low, high = INDOOR_CEILING_CM
        validate.require_int_range(
            ceiling_cm,
            low,
            high,
            "invalid_badminton_ceiling_cm",
            "ceiling_cm must be a whole number",
            f"an indoor badminton court has a {low}..{high} cm ceiling, not {ceiling_cm}",
        )
    elif ceiling_cm != 0:
        raise ValidationError(
            "invalid_badminton_ceiling_cm",
            "an outdoor badminton court records no ceiling",
        )
    validate.require_int_range(
        spectator_seats,
        0,
        MAX_SPECTATOR_SEATS,
        "invalid_badminton_spectator_seats",
        "spectator_seats must be a whole number",
        f"a badminton court takes 0..{MAX_SPECTATOR_SEATS} spectator seats, "
        f"not {spectator_seats}",
    )
    if not isinstance(air_conditioned, bool):
        raise ValidationError(
            "invalid_badminton_air_conditioned", "air_conditioned must be true or false"
        )
    if air_conditioned and clean_kind != "indoor":
        raise ValidationError(
            "badminton_air_conditioning_needs_indoor",
            "only an indoor badminton court is air-conditioned",
        )
    venue_common.require_inventory(_SPEC, racket_sets, MAX_PLAYERS, "racket_sets")
    venue_common.require_inventory(_SPEC, shoe_pairs, MAX_PLAYERS, "shoe_pairs")
    validate.require_int_range(
        shuttles_available,
        0,
        MAX_SHUTTLES,
        "invalid_badminton_shuttles_available",
        "shuttles_available must be a whole number",
        f"a badminton court stocks 0..{MAX_SHUTTLES} shuttles, not {shuttles_available}",
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, MAX_PLAYERS, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("surface", clean_surface, "checked"),
            ("ceiling_cm", ceiling_cm, "checked"),
            ("spectator_seats", spectator_seats, "checked"),
            ("air_conditioned", 1 if air_conditioned else 0, "checked"),
            ("racket_sets", racket_sets, "checked"),
            ("shoe_pairs", shoe_pairs, "checked"),
            ("shuttles_available", shuttles_available, "checked"),
            ("racket_cents", racket_cents, "non_negative"),
            ("shuttle_cents", shuttle_cents, "non_negative"),
            ("shoe_cents", shoe_cents, "non_negative"),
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
    scoring: str = "rally-21",
    best_of: int = 3,
    coach: str = "",
    shuttle_type: str = "nylon",
    wind_knots: int = 0,
    rackets_used: int = 0,
    shuttles_used: int = 1,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_scoring = validate.require_choice(scoring, "scoring", SCORING)
    clean_shuttle = validate.require_choice(shuttle_type, "shuttle_type", SHUTTLE_TYPES)
    clean_coach = validate.require_optional_name(coach, "invalid_badminton_coach", "coach")
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "badminton_coaching_needs_coach", "a badminton coaching session must name its coach"
        )
    validate.require_int_range(
        best_of,
        3,
        5,
        "invalid_badminton_best_of",
        "best_of must be a whole number",
        f"a badminton match is best of 3 or 5, not {best_of}",
    )
    if best_of == 4:
        raise ValidationError(
            "invalid_badminton_best_of", "a badminton match is best of 3 or 5, not 4"
        )
    validate.require_whole_number(
        players, "invalid_badminton_players", "players must be a whole number"
    )
    expected = 2 if clean_format == "singles" else MAX_PLAYERS
    if players != expected:
        raise ValidationError(
            "invalid_badminton_players",
            f"badminton {clean_format} is exactly {expected} players, not {players}",
        )
    validate.require_int_range(
        wind_knots,
        0,
        60,
        "invalid_badminton_wind_knots",
        "wind_knots must be a whole number",
        f"wind_knots is 0..60, not {wind_knots}",
    )
    validate.require_int_range(
        shuttles_used,
        1,
        MAX_SHUTTLES,
        "invalid_badminton_shuttles_used",
        "shuttles_used must be a whole number",
        f"a badminton booking uses 1..{MAX_SHUTTLES} shuttles, not {shuttles_used}",
    )
    venue_common.require_used("badminton", "players", rackets_used, players, "rackets")
    venue_common.require_used("badminton", "players", shoes_used, players, "shoes")
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    if best_of == 5:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < BEST_OF_FIVE_MINIMUM:
            raise ValidationError(
                "badminton_best_of_five_too_short",
                "a best-of-five badminton match needs at least 60 minutes on court",
            )
    with store.write_transaction(conn):
        court = venue_common.fetch_bookable(conn, _SPEC, court_id, customer_id)
        if court["kind"] == "indoor" and wind_knots:
            raise ValidationError(
                "badminton_indoor_wind",
                f"court {court['code']} is indoors; it declares no wind",
            )
        if court["kind"] == "outdoor" and clean_shuttle == "feather":
            raise ValidationError(
                "badminton_feather_needs_indoor",
                f"court {court['code']} is outdoors; feather shuttles fly indoors only",
            )
        if wind_knots > MAX_WIND_KNOTS:
            raise ValidationError(
                "badminton_wind_too_strong",
                f"{wind_knots} knots of wind is over the {MAX_WIND_KNOTS}-knot limit",
            )
        venue_common.require_held(
            _SPEC,
            court,
            ("rackets", "rackets", rackets_used, "racket_sets"),
            ("shoes", "shoes", shoes_used, "shoe_pairs"),
            ("shuttles", "shuttles", shuttles_used, "shuttles_available"),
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
                ("shuttle_type", clean_shuttle),
                ("wind_knots", wind_knots),
                ("rackets_used", rackets_used),
                ("shuttles_used", shuttles_used),
                ("shoes_used", shoes_used),
                ("racket_cents", store.as_int(court["racket_cents"])),
                ("shuttle_cents", store.as_int(court["shuttle_cents"])),
                ("shoe_cents", store.as_int(court["shoe_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def badminton_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "courts": _VENUE.venue_count(conn),
            "courts_by_kind": _VENUE.venues_by(conn, "kind", COURT_KINDS),
            "courts_by_surface": _VENUE.venues_by(conn, "surface", SURFACES),
            "air_conditioned_courts": _VENUE.venues_flagged(conn, "air_conditioned"),
            **_VENUE.venue_sums(
                conn,
                ("spectator_seats", "spectator_seats"),
                ("racket_sets", "racket_sets"),
                ("shoe_pairs", "shoe_pairs"),
                ("shuttles_available", "shuttles_available"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("players", "guests"),
                ("rackets_used", "rackets_used"),
                ("shuttles_used", "shuttles_used"),
                ("shoes_used", "shoes_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_scoring": _VENUE.bookings_by(conn, "scoring", SCORING),
            "bookings_by_shuttle_type": _VENUE.bookings_by(conn, "shuttle_type", SHUTTLE_TYPES),
        },
    )
