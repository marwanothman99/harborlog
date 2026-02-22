"""Marina Australian rules football oval bookings.

An oval is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
five hours. Ovals are marked full, reduced or training and held to the oval actually
built: a full oval is the senior ellipse, a reduced oval the smaller club ellipse, a
training oval the short ellipse that may carry a single set of goal and behind posts,
and the surface is grass, hybrid or artificial. A booking declares its format
(18-a-side at least thirty-six players on a full oval, 16-a-side at least thirty-two on
a full or reduced oval, 12-a-side and 9-a-side anywhere the party fits), purpose,
division, level, contact, restart, ball size, quarters, extra time, send-off and
mercy-rule use and the balls, bibs, mouthguards, boots and headgear it will hire.
Coaching and advanced play name their coach, a match names its field umpire, a
tournament also names distinct boundary and goal umpires, is not beginner play, fields
an 18-a-side or 16-a-side game and needs a scoreboard and siren, and the window must
hold the game clock plus breaks. Nobody under six plays, juniors use the ball sized for
them and the women's game the size-4 ball, every competitive player wears a
mouthguard, full contact starts at fourteen and is never beginner or 9-a-side play, a
send-off is timed by a named timekeeper, a mercy rule belongs to junior play, an unlit
oval closes at 19:00, and equipment beyond the players or the oval's inventory is
refused whole. Rates and hire prices are snapshotted at booking; the deposit is held
outside the invoice and settled explicitly. Shared venue mechanics live in
``venue_common``; this module carries the gates.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

OVAL_KINDS = ("full", "reduced", "training")
SURFACES = ("grass", "hybrid", "artificial")
FORMATS = ("18-a-side", "16-a-side", "12-a-side", "9-a-side")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
CONTACTS = ("full-contact", "modified", "non-contact")
RESTARTS = ("centre-bounce", "throw-up", "ball-up")
BALL_SIZES = ("size-2", "size-3", "size-4", "size-5")
MAX_PLAYERS, MAX_SPECTATOR_SEATS, MAX_BALLS, MAX_BALLS_USED = 48, 5000, 24, 12
MAX_CHANGING_ROOMS, MAX_INTERCHANGE_BENCHES = 8, 2
# Full 135-185 m by 110-155 m, reduced 110-134 m by 85-109 m, training
# 80-109 m by 60-84 m: the lengths and widths never overlap.
LENGTH_CM = {"full": (13500, 18500), "reduced": (11000, 13400), "training": (8000, 10900)}
WIDTH_CM = {"full": (11000, 15500), "reduced": (8500, 10900), "training": (6000, 8400)}
CAPACITY = {"full": (36, 48), "reduced": (28, 40), "training": (18, 30)}
MAX_WIND_KNOTS = 30
MINIMUM_AGE, YOUTH_BALL_AGE, JUNIOR_BALL_AGE, SENIOR_BALL_AGE = 6, 9, 12, 16
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=20), timedelta(minutes=30)
MINIMUM_PLAYERS = {"18-a-side": 36, "16-a-side": 32, "12-a-side": 24, "9-a-side": 18}
FORMAT_KINDS = {
    "18-a-side": {"full"},
    "16-a-side": {"full", "reduced"},
    "12-a-side": {"full", "reduced", "training"},
    "9-a-side": {"full", "reduced", "training"},
}
QUARTER_MINUTES = {
    "18-a-side": {18, 20},
    "16-a-side": {15, 18},
    "12-a-side": {12, 15},
    "9-a-side": {10, 12},
}

_VENUE = venue_bookings.bind_venue(
    "australian_football",
    "oval",
    5,
    venue_table="australian_football_ovals",
    label="australian football oval",
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Mouthguard hire", "mouthguards_used", "mouthguard_cents"),
        ("Boot hire", "boots_used", "boot_cents"),
        ("Headgear hire", "headgear_used", "headgear_cents"),
    ),
    kinds=OVAL_KINDS,
)


def create_oval(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    surface: str = "grass",
    capacity: int,
    length_cm: int,
    width_cm: int,
    post_sets: int = 2,
    changing_rooms: int = 0,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    padded_posts: bool = False,
    siren: bool = False,
    interchange_benches: int = 0,
    balls_available: int = 0,
    bib_sets: int = 0,
    mouthguards: int = 0,
    boot_pairs: int = 0,
    headgear_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    bib_cents: int = 0,
    mouthguard_cents: int = 0,
    boot_cents: int = 0,
    headgear_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", OVAL_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    _VENUE.require_kind_range(clean_kind, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_kind, "length_cm", length_cm, LENGTH_CM)
    _VENUE.require_kind_range(clean_kind, "width_cm", width_cm, WIDTH_CM)
    _VENUE.require_range(post_sets, 1, 2, "post_sets")
    if clean_kind in {"full", "reduced"} and post_sets != 2:
        raise ValidationError(
            "invalid_australian_football_post_sets",
            f"a {clean_kind} australian football oval carries 2 post sets, not {post_sets}",
        )
    _VENUE.require_range(changing_rooms, 0, MAX_CHANGING_ROOMS, "changing_rooms")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(scoreboard=scoreboard, padded_posts=padded_posts, siren=siren)
    _VENUE.require_range(interchange_benches, 0, MAX_INTERCHANGE_BENCHES, "interchange_benches")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventories(
        capacity,
        bib_sets=bib_sets,
        mouthguards=mouthguards,
        boot_pairs=boot_pairs,
        headgear_sets=headgear_sets,
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=_VENUE.fields(
            locals(), "ball_cents bib_cents mouthguard_cents boot_cents headgear_cents"
        ),
        **_VENUE.fields(
            locals(),
            "kind:clean_kind surface:clean_surface length_cm width_cm "
            "post_sets changing_rooms spectator_seats floodlit scoreboard "
            "padded_posts siren interchange_benches balls_available bib_sets "
            "mouthguards boot_pairs headgear_sets",
        ),
    )


get_oval, list_ovals, set_oval_status = _VENUE.venues()


def book_oval(
    conn: sqlite3.Connection,
    actor: str,
    *,
    oval_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "18-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    field_umpire: str = "",
    boundary_umpire: str = "",
    goal_umpire: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    contact: str = "modified",
    restart: str = "centre-bounce",
    ball_size: str = "size-5",
    quarters: int = 4,
    quarter_minutes: int = 20,
    extra_time_minutes: int = 0,
    send_off: bool = False,
    mercy_rule_points: int = 0,
    post_sets_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
    mouthguards_used: int = 0,
    boots_used: int = 0,
    headgear_used: int = 0,
) -> dict[str, object]:
    (
        clean_format,
        clean_purpose,
        clean_division,
        clean_level,
        clean_contact,
        clean_restart,
        clean_ball,
    ) = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
        contact=(contact, CONTACTS),
        restart=(restart, RESTARTS),
        ball_size=(ball_size, BALL_SIZES),
    )
    (
        clean_coach,
        clean_field_umpire,
        clean_boundary_umpire,
        clean_goal_umpire,
        clean_timekeeper,
    ) = _VENUE.optional_names(
        coach=coach,
        field_umpire=field_umpire,
        boundary_umpire=boundary_umpire,
        goal_umpire=goal_umpire,
        timekeeper=timekeeper,
    )
    _VENUE.require_flags(send_off=send_off)
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_official(clean_purpose, clean_field_umpire, "field_umpire")
    _VENUE.require_official(
        clean_purpose, clean_boundary_umpire, "boundary_umpire", ("tournament",)
    )
    _VENUE.require_official(clean_purpose, clean_goal_umpire, "goal_umpire", ("tournament",))
    _VENUE.require_distinct_officials(
        clean_boundary_umpire, clean_field_umpire, "boundary_umpire", "field_umpire"
    )
    _VENUE.require_distinct_officials(
        clean_goal_umpire, clean_field_umpire, "goal_umpire", "field_umpire"
    )
    _VENUE.require_distinct_officials(
        clean_goal_umpire, clean_boundary_umpire, "goal_umpire", "boundary_umpire"
    )
    _VENUE.require_tournament_level(clean_purpose, clean_level, code="tournament_not_beginner")
    if clean_purpose == "tournament" and clean_format not in {"18-a-side", "16-a-side"}:
        raise ValidationError(
            "australian_football_tournament_format",
            f"an australian football tournament is 18-a-side or 16-a-side, not {clean_format}",
        )
    if clean_contact == "full-contact" and clean_format == "9-a-side":
        raise ValidationError(
            "australian_football_nine_a_side_contact",
            "9-a-side australian football is modified or non-contact play",
        )
    if clean_contact == "full-contact" and clean_level == "beginner":
        raise ValidationError(
            "australian_football_beginner_no_full_contact",
            "beginners play modified or non-contact australian football",
        )
    if clean_restart == "centre-bounce" and clean_purpose not in {"match", "tournament"}:
        raise ValidationError(
            "australian_football_centre_bounce_competitive",
            "a centre bounce restarts competitive play; practice throws the ball up",
        )
    if send_off and clean_purpose not in {"match", "tournament"}:
        raise ValidationError(
            "australian_football_send_off_competitive",
            "a send-off times competitive play; practice has no send-off",
        )
    if send_off and not clean_timekeeper:
        raise ValidationError(
            "australian_football_send_off_needs_timekeeper",
            "a send-off is timed; name the timekeeper",
        )
    _VENUE.require_players(
        players, clean_format, minimum=MINIMUM_PLAYERS[clean_format], maximum=MAX_PLAYERS
    )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_youngest(youngest_age, MINIMUM_AGE, code="player_too_young")
    if clean_contact == "full-contact" and youngest_age and youngest_age < 14:
        raise ValidationError(
            "australian_football_full_contact_age",
            f"the youngest player is {youngest_age}; full contact starts at fourteen",
        )
    if youngest_age and youngest_age < YOUTH_BALL_AGE and clean_ball != "size-2":
        raise ValidationError(
            "australian_football_youth_needs_size_2_ball",
            f"the youngest player is {youngest_age}; under-{YOUTH_BALL_AGE} "
            "play uses a size-2 ball",
        )
    if youngest_age and YOUTH_BALL_AGE <= youngest_age < JUNIOR_BALL_AGE and clean_ball != "size-3":
        raise ValidationError(
            "australian_football_junior_needs_size_3_ball",
            f"the youngest player is {youngest_age}; play under "
            f"{JUNIOR_BALL_AGE} uses a size-3 ball",
        )
    if (
        youngest_age
        and JUNIOR_BALL_AGE <= youngest_age < SENIOR_BALL_AGE
        and clean_ball != "size-4"
    ):
        raise ValidationError(
            "australian_football_youth_needs_size_4_ball",
            f"the youngest player is {youngest_age}; play under "
            f"{SENIOR_BALL_AGE} uses a size-4 ball",
        )
    if clean_division == "women" and clean_ball != "size-4":
        raise ValidationError(
            "australian_football_women_needs_size_4_ball",
            "the women's game uses a size-4 ball",
        )
    if clean_division != "women" and youngest_age >= SENIOR_BALL_AGE and clean_ball != "size-5":
        raise ValidationError(
            "australian_football_senior_needs_size_5_ball",
            f"the youngest player is {youngest_age}; play from "
            f"{SENIOR_BALL_AGE} uses a size-5 ball",
        )
    _VENUE.require_junior_coach(
        youngest_age, 12, clean_coach, clean_purpose, ("match", "tournament")
    )
    _VENUE.require_range(quarters, 1, 4, "quarters")
    if clean_purpose in {"match", "tournament"} and quarters != 4:
        raise ValidationError(
            "invalid_australian_football_quarters",
            f"an australian football {clean_purpose} is four quarters, not {quarters}",
        )
    _VENUE.require_range(quarter_minutes, 10, 20, "quarter_minutes")
    if quarter_minutes not in QUARTER_MINUTES[clean_format]:
        allowed = ", ".join(str(value) for value in sorted(QUARTER_MINUTES[clean_format]))
        raise ValidationError(
            "invalid_australian_football_quarter_minutes",
            f"an australian football {clean_format} quarter is {allowed} minutes, "
            f"not {quarter_minutes}",
        )
    if youngest_age and youngest_age < 14 and quarter_minutes > 15:
        raise ValidationError(
            "australian_football_junior_quarter_too_long",
            f"the youngest player is {youngest_age}; under-14 quarters "
            f"run at most 15 minutes, not {quarter_minutes}",
        )
    if youngest_age and youngest_age < 12 and quarter_minutes > 12:
        raise ValidationError(
            "australian_football_youth_quarter_too_long",
            f"the youngest player is {youngest_age}; under-12 quarters "
            f"run at most 12 minutes, not {quarter_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 10, "extra_time_minutes")
    if extra_time_minutes not in {0, 5, 10}:
        raise ValidationError(
            "invalid_australian_football_extra_time_minutes",
            f"australian football extra time is 0, 5 or 10 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "australian_football_extra_time_tournament",
            "extra time settles a tournament game, not a match or practice",
        )
    _VENUE.require_range(mercy_rule_points, 0, 120, "mercy_rule_points")
    if mercy_rule_points not in {0, 60, 90, 120}:
        raise ValidationError(
            "invalid_australian_football_mercy_rule_points",
            f"an australian football mercy rule is 0, 60, 90 or 120 points, "
            f"not {mercy_rule_points}",
        )
    if mercy_rule_points and clean_division != "junior":
        raise ValidationError(
            "australian_football_mercy_rule_junior",
            "a mercy rule belongs to junior australian football",
        )
    if mercy_rule_points and clean_purpose not in {"match", "tournament"}:
        raise ValidationError(
            "australian_football_mercy_rule_competitive",
            "a mercy rule ends a competitive junior game, not practice",
        )
    _VENUE.require_range(post_sets_used, 0, 2, "post_sets_used")
    if clean_purpose in {"match", "tournament"} and post_sets_used != 2:
        raise ValidationError(
            "invalid_australian_football_post_sets_used",
            f"an australian football {clean_purpose} uses 2 post sets, not {post_sets_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    _VENUE.require_used(
        players,
        "players",
        bibs=bibs_used,
        mouthguards=mouthguards_used,
        boots=boots_used,
        headgear=headgear_used,
    )
    if clean_purpose in {"match", "tournament"} and mouthguards_used != players:
        raise ValidationError(
            "australian_football_mouthguards_for_all",
            f"every competitive player wears a mouthguard: {players} "
            f"players, not {mouthguards_used} mouthguards",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        quarters * quarter_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{quarters}x{quarter_minutes}-minute australian football",
    )
    with store.write_transaction(conn):
        oval = _VENUE.fetch_bookable(conn, oval_id, customer_id, players, "players")
        if oval["kind"] not in FORMAT_KINDS[clean_format]:
            raise ValidationError(
                "australian_football_format_not_on_oval",
                f"oval {oval['code']} is a {oval['kind']} oval; "
                f"{clean_format} is not played on it",
            )
        if clean_restart == "centre-bounce" and oval["kind"] == "training":
            raise ValidationError(
                "australian_football_centre_bounce_oval",
                "a centre bounce needs a full or reduced oval; " "training ovals throw the ball up",
            )
        if post_sets_used > store.as_int(oval["post_sets"]):
            raise ValidationError(
                "australian_football_post_sets_exceed_oval",
                f"{post_sets_used} post sets for australian football oval "
                f"{oval['code']} with {oval['post_sets']}",
            )
        _VENUE.require_fitting(oval, clean_purpose, "padded_posts")
        _VENUE.require_fitting(oval, clean_purpose, "scoreboard", ("tournament",))
        _VENUE.require_fitting(oval, clean_purpose, "siren", ("tournament",))
        _VENUE.require_wind(oval, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(oval, starts_at, ends_at)
        _VENUE.require_held(
            oval,
            balls=(balls_used, "balls_available"),
            bibs=(bibs_used, "bib_sets"),
            mouthguards=(mouthguards_used, "mouthguards"),
            boots=(boots_used, "boot_pairs"),
            headgear=(headgear_used, "headgear_sets"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            oval,
            venue_common.BookingShell(oval_id, customer_id, starts_at, ends_at, players),
            **_VENUE.fields(
                locals(),
                "format:clean_format purpose:clean_purpose "
                "division:clean_division level:clean_level "
                "coach:clean_coach field_umpire:clean_field_umpire "
                "boundary_umpire:clean_boundary_umpire "
                "goal_umpire:clean_goal_umpire timekeeper:clean_timekeeper "
                "youngest_age contact:clean_contact restart:clean_restart "
                "ball_size:clean_ball quarters quarter_minutes "
                "extra_time_minutes send_off mercy_rule_points post_sets_used "
                "wind_knots balls_used bibs_used mouthguards_used boots_used "
                "headgear_used",
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def australian_football_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="ovals",
        venue_by={"kind": OVAL_KINDS, "surface": SURFACES},
        flagged="floodlit scoreboard padded_post_ovals:padded_posts siren_ovals:siren",
        venue_sums=(
            "post_sets changing_rooms spectator_seats interchange_benches "
            "balls_available bib_sets mouthguards boot_pairs headgear_sets"
        ),
        booking_sums=(
            "players:guests balls_used bibs_used mouthguards_used boots_used headgear_used"
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "contact": CONTACTS,
            "restart": RESTARTS,
            "ball_size": BALL_SIZES,
        },
    )
