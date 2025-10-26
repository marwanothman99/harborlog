"""Marina volleyball court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one match
ending at 18:00 and another starting at 18:00 do not clash.
Courts are indoor, beach or outdoor, and the kind is held to
the court actually built: an indoor court has a ceiling high
enough for a jump serve and a sprung-wood or synthetic floor,
a beach court is sand with no ceiling and no shoe hire (beach
volleyball is played barefoot), and an outdoor court is
acrylic. Floodlights belong outdoors; an unlit beach or
outdoor court closes at dusk. Every court carries a fixed net
height, and a booking's division -- men, women, mixed or
junior -- must be the division that net is set for, so a
women's match is never booked onto a men's net by mistake.

A booking declares its format -- pairs is exactly four
players, triples six, fours eight and sixes twelve -- its
purpose, rally scoring and best-of. Pairs is the beach game
and sixes is not played on sand; beach sets are rally-21
while indoor and outdoor sets are rally-25 or rally-15, and a
best-of-five is a sixes match given at least ninety minutes.
Coaching and tournaments name their coach, advanced play
names its coach, nobody under eight plays, juniors under
fourteen play under a named coach, and the junior division
declares a youngest player under eighteen. Outdoors the wind
is declared and play stops above the limit, while an indoor
booking declaring wind is a data error. Balls, knee pads and
shoes beyond the players, or beyond the court's inventory,
are refused whole rather than trimmed.

The hourly rate, deposit and per-ball, per-knee-pad and
per-shoe hire prices are snapshotted at booking time; the
deposit is held outside the invoice and settled explicitly,
returned or forfeited, never netted against the bill. The
shared venue mechanics live in ``venue_common``; this module
carries the volleyball names, codes, the court-shape and
booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import time, timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS = ("indoor", "beach", "outdoor")
SURFACES = ("sprung-wood", "synthetic", "sand", "acrylic")
# Each surface is built for exactly one kind of court: hall
# floors indoors, sand on the beach, acrylic outdoors.
SURFACE_KINDS = {
    "sprung-wood": "indoor",
    "synthetic": "indoor",
    "sand": "beach",
    "acrylic": "outdoor",
}
FORMATS = ("pairs", "triples", "fours", "sixes")
FORMAT_PLAYERS = {"pairs": 4, "triples": 6, "fours": 8, "sixes": 12}
PURPOSES = ("match", "practice", "coaching", "tournament")
SCORING = ("rally-25", "rally-21", "rally-15")
DIVISIONS = ("men", "women", "mixed", "junior")
# The net each division plays over, in centimetres: a court
# carries one fixed height and only takes its own division.
NET_HEIGHTS_CM = {"men": 243, "women": 224, "mixed": 235, "junior": 210}
LEVELS = venue_common.LEVELS
COURT_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_PLAYERS = 12
MAX_SPECTATOR_SEATS = 500
MAX_BALLS = 12
# A jump serve needs headroom: an indoor court under a 7 m
# ceiling cannot be played on, and no hall here is taller
# than 15 m. A beach or outdoor court records no ceiling.
INDOOR_CEILING_CM = (700, 1500)
# Past this declared wind a served ball will not fly true.
MAX_WIND_KNOTS = 20
# A best-of-five sixes match needs ninety minutes on court;
# booking one into an hour slot is a scheduling error.
BEST_OF_FIVE_MINIMUM = timedelta(minutes=90)
# An unlit beach or outdoor court is unusable after dusk.
UNLIT_CLOSE = time(19, 0)
# Nobody under eight plays, and juniors under fourteen play
# under a named coach.
MINIMUM_AGE = 8
SUPERVISED_AGE = 14

_SPEC = venue_bookings.venue_spec("volleyball", "court", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Knee pad hire", "knee_pads_used", "knee_pad_cents"),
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
    net_height_cm: int = 243,
    ceiling_cm: int = 0,
    spectator_seats: int = 0,
    floodlit: bool = False,
    balls_available: int = 0,
    knee_pads: int = 0,
    shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    knee_pad_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", COURT_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    if SURFACE_KINDS[clean_surface] != clean_kind:
        raise ValidationError(
            "volleyball_surface_needs_kind",
            f"a {clean_surface} volleyball court is a {SURFACE_KINDS[clean_surface]} court",
        )
    _VENUE.require_range(net_height_cm, 210, 243, "net_height_cm")
    if net_height_cm not in NET_HEIGHTS_CM.values():
        raise ValidationError(
            "invalid_volleyball_net_height_cm",
            "a volleyball net is set for a division: 210, 224, 235 or 243 cm",
        )
    if clean_kind == "indoor":
        low, high = INDOOR_CEILING_CM
        _VENUE.require_range(ceiling_cm, low, high, "ceiling_cm")
    elif ceiling_cm != 0:
        raise ValidationError(
            "invalid_volleyball_ceiling_cm",
            f"a {clean_kind} volleyball court records no ceiling",
        )
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    if floodlit and clean_kind == "indoor":
        raise ValidationError(
            "volleyball_indoor_not_floodlit",
            "an indoor volleyball court carries no floodlights",
        )
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(knee_pads, MAX_PLAYERS, "knee_pads")
    _VENUE.require_inventory(shoe_pairs, MAX_PLAYERS, "shoe_pairs")
    if clean_kind == "beach" and shoe_pairs:
        raise ValidationError(
            "volleyball_beach_no_shoes",
            "beach volleyball is played barefoot; a beach court lends no shoes",
        )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, MAX_PLAYERS, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("surface", clean_surface, "checked"),
            ("net_height_cm", net_height_cm, "checked"),
            ("ceiling_cm", ceiling_cm, "checked"),
            ("spectator_seats", spectator_seats, "checked"),
            ("floodlit", 1 if floodlit else 0, "checked"),
            ("balls_available", balls_available, "checked"),
            ("knee_pads", knee_pads, "checked"),
            ("shoe_pairs", shoe_pairs, "checked"),
            ("ball_cents", ball_cents, "non_negative"),
            ("knee_pad_cents", knee_pad_cents, "non_negative"),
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
            "volleyball_court_not_floodlit",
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
    scoring: str = "rally-25",
    best_of: int = 3,
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    youngest_age: int = 0,
    wind_knots: int = 0,
    balls_used: int = 1,
    knee_pads_used: int = 0,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_scoring = validate.require_choice(scoring, "scoring", SCORING)
    clean_division = validate.require_choice(division, "division", DIVISIONS)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_coach = validate.require_optional_name(coach, "invalid_volleyball_coach", "coach")
    if clean_purpose in ("coaching", "tournament") and not clean_coach:
        raise ValidationError(
            f"volleyball_{clean_purpose}_needs_coach",
            f"a volleyball {clean_purpose} session must name its coach",
        )
    _VENUE.require_advanced_instructor("volleyball", clean_coach, needed=clean_level == "advanced")
    if clean_purpose == "tournament" and clean_level == "beginner":
        raise ValidationError(
            "volleyball_beginner_tournament",
            "a volleyball tournament is not beginner play",
        )
    _VENUE.require_range(best_of, 3, 5, "best_of")
    if best_of == 4:
        raise ValidationError(
            "invalid_volleyball_best_of", "a volleyball match is best of 3 or 5, not 4"
        )
    if best_of == 5 and clean_format != "sixes":
        raise ValidationError(
            "volleyball_best_of_five_needs_sixes",
            "a best-of-five volleyball match is a sixes match",
        )
    validate.require_whole_number(
        players, "invalid_volleyball_players", "players must be a whole number"
    )
    expected = FORMAT_PLAYERS[clean_format]
    if players != expected:
        raise ValidationError(
            "invalid_volleyball_players",
            f"volleyball {clean_format} is exactly {expected} players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if 0 < youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "volleyball_too_young", f"nobody under {MINIMUM_AGE} plays volleyball here"
        )
    if 0 < youngest_age < SUPERVISED_AGE and not clean_coach:
        raise ValidationError(
            "volleyball_junior_needs_coach",
            f"juniors under {SUPERVISED_AGE} play under a named coach",
        )
    if clean_division == "junior" and not 0 < youngest_age < 18:
        raise ValidationError(
            "volleyball_junior_division_age",
            "the junior division declares a youngest player under eighteen",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    venue_common.require_used("volleyball", "players", knee_pads_used, players, "knee_pads")
    venue_common.require_used("volleyball", "players", shoes_used, players, "shoes")
    _VENUE.parse_booking_window(starts_at, ends_at)
    if best_of == 5:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < BEST_OF_FIVE_MINIMUM:
            raise ValidationError(
                "volleyball_best_of_five_too_short",
                "a best-of-five volleyball match needs at least 90 minutes on court",
            )
    with store.write_transaction(conn):
        court = venue_common.fetch_bookable(conn, _SPEC, court_id, customer_id)
        if clean_format == "pairs" and court["kind"] != "beach":
            raise ValidationError(
                "volleyball_pairs_needs_beach",
                f"court {court['code']} is {court['kind']}; pairs is the beach game",
            )
        if clean_format == "sixes" and court["kind"] == "beach":
            raise ValidationError(
                "volleyball_sixes_not_beach",
                f"court {court['code']} is sand; sixes is not played on the beach",
            )
        if court["kind"] == "beach" and clean_scoring != "rally-21":
            raise ValidationError(
                "volleyball_beach_scoring",
                f"court {court['code']} is sand; beach sets are rally-21",
            )
        if court["kind"] != "beach" and clean_scoring == "rally-21":
            raise ValidationError(
                "volleyball_court_scoring",
                f"court {court['code']} is {court['kind']}; its sets are rally-25 or rally-15",
            )
        if store.as_int(court["net_height_cm"]) != NET_HEIGHTS_CM[clean_division]:
            raise ValidationError(
                "volleyball_net_height_mismatch",
                f"court {court['code']} carries a {court['net_height_cm']} cm net; "
                f"the {clean_division} division plays over {NET_HEIGHTS_CM[clean_division]} cm",
            )
        if court["kind"] == "indoor" and wind_knots:
            raise ValidationError(
                "volleyball_indoor_wind",
                f"court {court['code']} is indoors; it declares no wind",
            )
        if wind_knots > MAX_WIND_KNOTS:
            raise ValidationError(
                "volleyball_wind_too_strong",
                f"{wind_knots} knots of wind is over the {MAX_WIND_KNOTS}-knot limit",
            )
        _require_daylight(court, starts_at, ends_at)
        _VENUE.require_held(
            court,
            ("balls", "balls", balls_used, "balls_available"),
            ("knee_pads", "knee pads", knee_pads_used, "knee_pads"),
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
                ("scoring", clean_scoring),
                ("best_of", best_of),
                ("division", clean_division),
                ("level", clean_level),
                ("coach", clean_coach),
                ("youngest_age", youngest_age),
                ("wind_knots", wind_knots),
                ("balls_used", balls_used),
                ("knee_pads_used", knee_pads_used),
                ("shoes_used", shoes_used),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def volleyball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "courts": _VENUE.venue_count(conn),
            "courts_by_kind": _VENUE.venues_by(conn, "kind", COURT_KINDS),
            "courts_by_surface": _VENUE.venues_by(conn, "surface", SURFACES),
            "floodlit_courts": _VENUE.venues_flagged(conn, "floodlit"),
            **_VENUE.venue_sums(
                conn,
                ("spectator_seats", "spectator_seats"),
                ("balls_available", "balls_available"),
                ("knee_pads", "knee_pads"),
                ("shoe_pairs", "shoe_pairs"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("players", "guests"),
                ("balls_used", "balls_used"),
                ("knee_pads_used", "knee_pads_used"),
                ("shoes_used", "shoes_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_scoring": _VENUE.bookings_by(conn, "scoring", SCORING),
            "bookings_by_division": _VENUE.bookings_by(conn, "division", DIVISIONS),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
        },
    )
