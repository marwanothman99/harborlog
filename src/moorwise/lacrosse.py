"""Marina lacrosse field bookings.

A field is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Fields are outdoor, indoor or box, and the kind is held to
the field actually built: an outdoor field is a full-length
grass or turf pitch with no ceiling, an indoor field is a
shorter turf or sport-court hall under a ceiling, and a box
is the boarded rink-sized surface played on sport court or
concrete. Floodlights belong outdoors; an unlit outdoor
field closes at dusk, while indoor and box fields declare
no wind.

A booking declares its format -- tens is exactly twenty
players, sevens fourteen, and sixes and box twelve each --
its purpose, division and contact level. Tens is the outdoor
game, box is played only in the box, and sixes and sevens
are not box games. Full contact is the men's game and is
never played by under-fourteens; coaching names its coach, a
match or tournament names its referee, a tournament also
names its coach, is not beginner play, and needs a
scoreboard and shot clock. Nobody under six plays and
juniors under twelve play under a named coach. A match or
tournament is four quarters of ten, twelve or fifteen
minutes with room for the breaks, uses both goals, and
every player carries a stick; full-contact players all wear
helmets. Equipment beyond the players, or beyond the
field's inventory, is refused whole rather than trimmed.

The hourly rate, deposit and per-ball, per-stick,
per-helmet, per-glove and per-goalie-set hire prices are
snapshotted at booking time; the deposit is held outside
the invoice and settled explicitly, returned or forfeited,
never netted against the bill. The shared venue mechanics
live in ``venue_common``; this module carries the lacrosse
names, codes, the field-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

FIELD_KINDS = ("outdoor", "indoor", "box")
SURFACES = ("grass", "turf", "sport-court", "concrete")
# Each surface is built for the kinds of field it can carry:
# grass outdoors, turf outdoors or in a hall, sport court in
# a hall or the box, and concrete only in the box.
SURFACE_KINDS = {
    "grass": ("outdoor",),
    "turf": ("outdoor", "indoor"),
    "sport-court": ("indoor", "box"),
    "concrete": ("box",),
}
# The field each kind is built as: capacity, length and width
# ranges do not overlap between kinds, so a box can never be
# recorded as an outdoor field by mistake.
KIND_SHAPES = {
    "outdoor": ((20, 30), (9000, 11000), (5500, 6000)),
    "indoor": ((12, 24), (6000, 8000), (3000, 4000)),
    "box": ((12, 20), (5500, 6100), (2400, 2600)),
}
FORMATS = ("tens", "sevens", "sixes", "box")
FORMAT_PLAYERS = {"tens": 20, "sevens": 14, "sixes": 12, "box": 12}
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
CONTACTS = ("full", "limited", "no-contact")
MAX_PLAYERS = 30
MAX_SPECTATOR_SEATS = 1000
MAX_BALLS = 24
# A thrown ball and a raised stick need headroom: a hall or
# box under a 6 m ceiling cannot be played in, and no hall
# here is taller than 15 m. An outdoor field has no ceiling.
INDOOR_CEILING_CM = (600, 1500)
# Past this declared wind a pass will not fly true outdoors.
MAX_WIND_KNOTS = 25
# Nobody under six plays, juniors under twelve play under a
# named coach, and full contact starts at fourteen.
MINIMUM_AGE = 6
SUPERVISED_AGE = 12
FULL_CONTACT_AGE = 14

_VENUE = venue_bookings.bind_venue(
    "lacrosse",
    "field",
    4,
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Stick hire", "sticks_used", "stick_cents"),
        ("Helmet hire", "helmets_used", "helmet_cents"),
        ("Glove hire", "gloves_used", "glove_cents"),
        ("Goalie set hire", "goalie_sets_used", "goalie_cents"),
    ),
    kinds=FIELD_KINDS,
)


def create_field(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "outdoor",
    surface: str = "turf",
    capacity: int = 24,
    length_cm: int = 10000,
    width_cm: int = 5500,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    shot_clock: bool = False,
    boards: bool = False,
    balls_available: int = 0,
    stick_sets: int = 0,
    helmet_sets: int = 0,
    glove_pairs: int = 0,
    goalie_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    stick_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    goalie_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", FIELD_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    if clean_kind not in SURFACE_KINDS[clean_surface]:
        raise ValidationError(
            "lacrosse_surface_needs_kind",
            f"a {clean_surface} lacrosse field is not a {clean_kind} field",
        )
    (cap_low, cap_high), (len_low, len_high), (wid_low, wid_high) = KIND_SHAPES[clean_kind]
    _VENUE.require_range(capacity, cap_low, cap_high, "capacity")
    _VENUE.require_range(length_cm, len_low, len_high, "length_cm")
    _VENUE.require_range(width_cm, wid_low, wid_high, "width_cm")
    if clean_kind == "outdoor":
        _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    else:
        _VENUE.require_range(ceiling_cm, *INDOOR_CEILING_CM, "ceiling_cm")
    _VENUE.require_range(goals, 1, 2, "goals")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    if floodlit and clean_kind != "outdoor":
        raise ValidationError(
            "lacrosse_indoor_not_floodlit",
            f"a {clean_kind} lacrosse field carries no floodlights",
        )
    _VENUE.require_flag(scoreboard, "scoreboard")
    _VENUE.require_flag(shot_clock, "shot_clock")
    if shot_clock and not scoreboard:
        raise ValidationError(
            "lacrosse_shot_clock_needs_scoreboard",
            "a lacrosse shot clock needs a scoreboard to run from",
        )
    _VENUE.require_flag(boards, "boards")
    if clean_kind == "box" and not boards:
        raise ValidationError(
            "lacrosse_box_needs_boards", "a lacrosse box is played off its boards"
        )
    if clean_kind != "box" and boards:
        raise ValidationError(
            "lacrosse_boards_only_box", f"a {clean_kind} lacrosse field has no boards"
        )
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(stick_sets, capacity, "stick_sets")
    _VENUE.require_inventory(helmet_sets, capacity, "helmet_sets")
    _VENUE.require_inventory(glove_pairs, capacity, "glove_pairs")
    _VENUE.require_range(goalie_sets, 0, 2, "goalie_sets")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "ball_cents": ball_cents,
            "stick_cents": stick_cents,
            "helmet_cents": helmet_cents,
            "glove_cents": glove_cents,
            "goalie_cents": goalie_cents,
        },
        kind=clean_kind,
        surface=clean_surface,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=1 if floodlit else 0,
        scoreboard=1 if scoreboard else 0,
        shot_clock=1 if shot_clock else 0,
        boards=1 if boards else 0,
        balls_available=balls_available,
        stick_sets=stick_sets,
        helmet_sets=helmet_sets,
        glove_pairs=glove_pairs,
        goalie_sets=goalie_sets,
    )


get_field, list_fields, set_field_status = _VENUE.venues()


def book_field(
    conn: sqlite3.Connection,
    actor: str,
    *,
    field_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "tens",
    purpose: str = "match",
    division: str = "men",
    contact: str = "full",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    youngest_age: int = 0,
    periods: int = 4,
    period_minutes: int = 12,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    sticks_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    goalie_sets_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_division = validate.require_choice(division, "division", DIVISIONS)
    clean_contact = validate.require_choice(contact, "contact", CONTACTS)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_coach = _VENUE.optional_name(coach, "coach")
    clean_referee = _VENUE.optional_name(referee, "referee")
    competitive = clean_purpose in ("match", "tournament")
    if clean_purpose in ("coaching", "tournament") and not clean_coach:
        raise ValidationError(
            f"lacrosse_{clean_purpose}_needs_coach",
            f"a lacrosse {clean_purpose} session must name its coach",
        )
    if competitive and not clean_referee:
        raise ValidationError(
            f"lacrosse_{clean_purpose}_needs_referee",
            f"a lacrosse {clean_purpose} must name its referee",
        )
    _VENUE.require_advanced_instructor("lacrosse", clean_coach, needed=clean_level == "advanced")
    if clean_purpose == "tournament" and clean_level == "beginner":
        raise ValidationError(
            "lacrosse_beginner_tournament", "a lacrosse tournament is not beginner play"
        )
    if clean_purpose == "tournament" and clean_format not in ("tens", "box"):
        raise ValidationError(
            "lacrosse_tournament_format",
            "a lacrosse tournament is tens or box, not a short format",
        )
    if clean_contact == "full" and clean_division != "men":
        raise ValidationError(
            "lacrosse_full_contact_division",
            f"full-contact lacrosse is the men's game, not the {clean_division} division",
        )
    validate.require_whole_number(
        players, "invalid_lacrosse_players", "players must be a whole number"
    )
    expected = FORMAT_PLAYERS[clean_format]
    if players != expected:
        raise ValidationError(
            "invalid_lacrosse_players",
            f"lacrosse {clean_format} is exactly {expected} players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if 0 < youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "lacrosse_too_young", f"nobody under {MINIMUM_AGE} plays lacrosse here"
        )
    if 0 < youngest_age < SUPERVISED_AGE and not clean_coach:
        raise ValidationError(
            "lacrosse_junior_needs_coach",
            f"juniors under {SUPERVISED_AGE} play under a named coach",
        )
    if clean_division == "junior" and not 0 < youngest_age < 18:
        raise ValidationError(
            "lacrosse_junior_division_age",
            "the junior division declares a youngest player under eighteen",
        )
    if clean_contact == "full" and 0 < youngest_age < FULL_CONTACT_AGE:
        raise ValidationError(
            "lacrosse_full_contact_age",
            f"full-contact lacrosse starts at {FULL_CONTACT_AGE}",
        )
    _VENUE.require_range(periods, 1, 4, "periods")
    _VENUE.require_range(period_minutes, 8, 15, "period_minutes")
    if period_minutes not in (8, 10, 12, 15):
        raise ValidationError(
            "invalid_lacrosse_period_minutes",
            "a lacrosse period is 8, 10, 12 or 15 minutes",
        )
    if competitive and periods != 4:
        raise ValidationError(
            "lacrosse_competitive_periods", "a lacrosse match or tournament is four quarters"
        )
    if competitive and period_minutes == 8:
        raise ValidationError(
            "lacrosse_competitive_period_minutes",
            "a lacrosse match or tournament plays quarters of 10, 12 or 15 minutes",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if competitive and goals_used != 2:
        raise ValidationError(
            "lacrosse_competitive_goals", "a lacrosse match or tournament uses both goals"
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    _VENUE.require_used(
        players, "players", sticks=sticks_used, helmets=helmets_used, gloves=gloves_used
    )
    _VENUE.require_range(goalie_sets_used, 0, 2, "goalie_sets_used")
    if clean_contact == "full" and helmets_used != players:
        raise ValidationError(
            "lacrosse_full_contact_helmets",
            "every full-contact lacrosse player wears a helmet",
        )
    if competitive and sticks_used != players:
        raise ValidationError(
            "lacrosse_competitive_sticks", "every player in a lacrosse match carries a stick"
        )
    if clean_purpose == "match" and goalie_sets_used < 1:
        raise ValidationError(
            "lacrosse_match_needs_goalie", "a lacrosse match fields at least one goalie"
        )
    if clean_purpose == "tournament" and goalie_sets_used != 2:
        raise ValidationError(
            "lacrosse_tournament_goalies", "a lacrosse tournament fields both goalies"
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
    needed = timedelta(minutes=periods * period_minutes + (20 if competitive else 0))
    if window < needed:
        raise ValidationError(
            "lacrosse_window_too_short",
            "the booking window does not hold the periods and their breaks",
        )
    with store.write_transaction(conn):
        field = _VENUE.fetch_bookable(conn, field_id, customer_id)
        if clean_format == "tens" and field["kind"] != "outdoor":
            raise ValidationError(
                "lacrosse_tens_needs_outdoor",
                f"field {field['code']} is {field['kind']}; tens is the outdoor game",
            )
        if clean_format == "box" and field["kind"] != "box":
            raise ValidationError(
                "lacrosse_box_needs_box",
                f"field {field['code']} is {field['kind']}; box is played in the box",
            )
        if clean_format in ("sevens", "sixes") and field["kind"] == "box":
            raise ValidationError(
                "lacrosse_short_format_not_box",
                f"field {field['code']} is a box; {clean_format} is not a box game",
            )
        if goals_used > store.as_int(field["goals"]):
            raise ValidationError(
                "lacrosse_goals_exceed_field",
                f"{goals_used} goals for lacrosse field {field['code']} "
                f"with {field['goals']} goals",
            )
        if competitive and not store.as_int(field["scoreboard"]):
            raise ValidationError(
                "lacrosse_match_needs_scoreboard",
                f"field {field['code']} has no scoreboard for a {clean_purpose}",
            )
        if clean_purpose == "tournament" and not store.as_int(field["shot_clock"]):
            raise ValidationError(
                "lacrosse_tournament_needs_shot_clock",
                f"field {field['code']} has no shot clock for a tournament",
            )
        if field["kind"] == "outdoor":
            _VENUE.require_wind(field, wind_knots, MAX_WIND_KNOTS)
            _VENUE.require_daylight(field, starts_at, ends_at)
        elif wind_knots:
            raise ValidationError(
                "lacrosse_indoor_wind",
                f"field {field['code']} is {field['kind']}; it declares no wind",
            )
        _VENUE.require_held(
            field,
            balls=(balls_used, "balls_available"),
            sticks=(sticks_used, "stick_sets"),
            helmets=(helmets_used, "helmet_sets"),
            gloves=(gloves_used, "glove_pairs"),
            goalie_sets=(goalie_sets_used, "goalie_sets", "goalie sets"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            field,
            venue_common.BookingShell(field_id, customer_id, starts_at, ends_at, players),
            format=clean_format,
            purpose=clean_purpose,
            division=clean_division,
            contact=clean_contact,
            level=clean_level,
            coach=clean_coach,
            referee=clean_referee,
            youngest_age=youngest_age,
            periods=periods,
            period_minutes=period_minutes,
            goals_used=goals_used,
            wind_knots=wind_knots,
            balls_used=balls_used,
            sticks_used=sticks_used,
            helmets_used=helmets_used,
            gloves_used=gloves_used,
            goalie_sets_used=goalie_sets_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def lacrosse_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="fields",
        venue_by={"kind": FIELD_KINDS, "surface": SURFACES},
        flagged={
            "floodlit_fields": "floodlit",
            "scoreboard_fields": "scoreboard",
            "shot_clock_fields": "shot_clock",
            "boarded_fields": "boards",
        },
        venue_sums=(
            "goals",
            "spectator_seats",
            "balls_available",
            "stick_sets",
            "helmet_sets",
            "glove_pairs",
            "goalie_sets",
        ),
        booking_sums=(
            ("players", "guests"),
            "balls_used",
            "sticks_used",
            "helmets_used",
            "gloves_used",
            "goalie_sets_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "contact": CONTACTS,
            "level": venue_common.LEVELS,
        },
    )
