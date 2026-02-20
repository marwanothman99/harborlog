"""Marina shinty pitch bookings.

A pitch is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most five hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Pitches are full, training or indoor, and the shape is held
to the pitch actually built: a full shinty pitch runs about
140 metres with a hail (goal) at each end, a training pitch
is a shortened outdoor ground that may carry one hail, and
the indoor first-shinty hall is smaller again, boarded, and
the only pitch that records a ceiling. The length ranges do
not overlap, so a transposed kind is refused rather than
recorded. A booking declares its format -- twelve-a-side
fields at least twenty-four players on the full pitch,
six-a-side at least twelve on a training or indoor pitch,
while skills practice is a smaller party at one or two
hails -- its purpose, division and level, halves and half
length, and the balls, camans, helmets, bibs, boots and
goalkeeper kits it will hire. Coaching and advanced play
name their coach, a match names its referee and a
tournament a distinct goal judge, a competitive game is
played in front of a scoreboard with netted hails, and the
window must hold the game clock plus breaks. Nobody under
seven plays, under-fourteens play shorter halves under a
named coach, every under-eighteen player is helmeted, every
competitive player carries a caman, an unlit outdoor pitch
closes at 19:00, and equipment beyond the players, or
beyond the pitch's inventory, is refused whole rather than
trimmed.

The hourly rate, deposit and per-ball, per-caman,
per-helmet, per-bib, per-boot and per-goalkeeper-kit hire
prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
shinty names, codes, the pitch-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

PITCH_KINDS = ("full", "training", "indoor")
SURFACES = ("grass", "hybrid", "artificial", "synthetic", "sport-court")
FORMATS = ("twelve-a-side", "six-a-side", "skills-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
MAX_SPECTATOR_SEATS = 1000
MAX_CHANGING_ROOMS = 8
MAX_BALLS = 24
MAX_BALLS_USED = 12
MAX_KEEPER_KITS = 4
# A full shinty pitch runs 128..155 m by 64..73 m with a
# hail at each end; a training pitch is shortened, and the
# indoor hall smaller again. The length ranges do not
# overlap, so a transposed kind is refused.
LENGTH_CM = {"full": (12800, 15500), "training": (6000, 9000), "indoor": (3000, 4500)}
WIDTH_CM = {"full": (6400, 7300), "training": (3500, 5000), "indoor": (1800, 2500)}
CAPACITY = {"full": (24, 40), "training": (12, 24), "indoor": (12, 20)}
# A raised ball in a hall needs headroom; an outdoor pitch
# records no ceiling at all.
INDOOR_CEILING_CM = (500, 1200)
# Past this declared wind a raised ball will not fly true.
MAX_WIND_KNOTS = 30
# Nobody under seven plays; under-fourteens play shorter
# halves under a named coach, and every under-eighteen
# player wears a helmet. Zero declares no youngest player.
MINIMUM_AGE = 7
JUNIOR_AGE = 14
HELMET_AGE = 18
# A game window holds the game clock plus breaks and
# warm-up: twenty minutes around a match, thirty around a
# tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"twelve-a-side": 24, "six-a-side": 12, "skills-practice": 1}
HALF_MINUTES = (20, 25, 30, 35, 40, 45)

_VENUE = venue_bookings.bind_venue(
    "shinty",
    "pitch",
    5,
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Caman hire", "camans_used", "caman_cents"),
        ("Helmet hire", "helmets_used", "helmet_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Boot hire", "boots_used", "boot_cents"),
        ("Goalkeeper kit hire", "keeper_kits_used", "keeper_kit_cents"),
    ),
    kinds=PITCH_KINDS,
    venue_table="shinty_pitches",
)


def create_pitch(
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
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    goal_nets: bool = False,
    boards: bool = False,
    balls_available: int = 0,
    caman_sets: int = 0,
    helmet_sets: int = 0,
    bib_sets: int = 0,
    boot_pairs: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    caman_cents: int = 0,
    helmet_cents: int = 0,
    bib_cents: int = 0,
    boot_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_surface = validate.require_choices(
        kind=(kind, PITCH_KINDS), surface=(surface, SURFACES)
    )
    # Grass, hybrid and artificial turf are laid outdoors;
    # synthetic and sport-court are hall floors. A training
    # pitch may be either side of the wall.
    if clean_surface in {"grass", "hybrid", "artificial"} and clean_kind == "indoor":
        raise ValidationError(
            "shinty_turf_needs_outdoor",
            f"a {clean_surface} shinty pitch is an outdoor pitch",
        )
    if clean_surface in {"synthetic", "sport-court"} and clean_kind == "full":
        raise ValidationError(
            "shinty_hall_surface_needs_small_pitch",
            f"a {clean_surface} shinty pitch is a training or indoor pitch",
        )
    _VENUE.require_kind_range(clean_kind, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_kind, "length_cm", length_cm, LENGTH_CM)
    _VENUE.require_kind_range(clean_kind, "width_cm", width_cm, WIDTH_CM)
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_kind != "training" and goals != 2:
        raise ValidationError(
            "invalid_shinty_goals",
            f"a {clean_kind} shinty pitch carries 2 hails, not {goals}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_ranges(
        spectator_seats=(spectator_seats, 0, MAX_SPECTATOR_SEATS),
        changing_rooms=(changing_rooms, 0, MAX_CHANGING_ROOMS),
        balls_available=(balls_available, 0, MAX_BALLS),
        keeper_kits=(keeper_kits, 0, MAX_KEEPER_KITS),
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(scoreboard=scoreboard, goal_nets=goal_nets, boards=boards)
    # Boards keep the ball in play in the hall; an outdoor
    # pitch is bounded by its lines, not by boards.
    if boards and clean_kind != "indoor":
        raise ValidationError(
            "shinty_boards_need_indoor",
            "a boarded shinty pitch is an indoor pitch",
        )
    _VENUE.require_inventories(
        capacity,
        caman_sets=caman_sets,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
        boot_pairs=boot_pairs,
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=_VENUE.fields(
            locals(), "ball_cents caman_cents helmet_cents bib_cents boot_cents keeper_kit_cents"
        ),
        **_VENUE.fields(
            locals(),
            "kind:clean_kind surface:clean_surface length_cm width_cm "
            "ceiling_cm goals spectator_seats changing_rooms floodlit "
            "scoreboard goal_nets boards balls_available caman_sets "
            "helmet_sets bib_sets boot_pairs keeper_kits",
        ),
    )


get_pitch, list_pitches, set_pitch_status = _VENUE.venues()


def book_pitch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    pitch_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "twelve-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    goal_judge: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 45,
    extra_time_minutes: int = 0,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    camans_used: int = 0,
    helmets_used: int = 0,
    bibs_used: int = 0,
    boots_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
    )
    clean_coach, clean_referee, clean_judge = _VENUE.optional_names(
        coach=coach, referee=referee, goal_judge=goal_judge
    )
    if clean_format == "skills-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "shinty_skills_practice_not_competitive",
            f"skills practice is not a {clean_purpose}; " "declare twelve-a-side or six-a-side",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_official(clean_purpose, clean_referee, "referee")
    _VENUE.require_official(clean_purpose, clean_judge, "goal_judge", ("tournament",))
    _VENUE.require_distinct_officials(clean_judge, clean_referee, "goal_judge", "referee")
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_range(halves, 1, 2, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_shinty_halves",
            f"a shinty {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 20, 45, "half_minutes")
    if half_minutes not in HALF_MINUTES:
        raise ValidationError(
            "invalid_shinty_half_minutes",
            f"a shinty half is 20, 25, 30, 35, 40 or 45 minutes, not {half_minutes}",
        )
    # The senior twelve-a-side game plays long halves, the
    # women's game forty, six-a-side and juniors shorter.
    if (
        clean_format == "twelve-a-side"
        and clean_purpose in {"match", "tournament"}
        and half_minutes < 40
    ):
        raise ValidationError(
            "invalid_shinty_half_minutes",
            f"a twelve-a-side {clean_purpose} plays 40 or 45 minute " f"halves, not {half_minutes}",
        )
    if clean_division == "women" and clean_purpose in {"match", "tournament"} and half_minutes > 40:
        raise ValidationError(
            "invalid_shinty_half_minutes",
            f"a women's {clean_purpose} plays at most 40 minute " f"halves, not {half_minutes}",
        )
    if clean_format == "six-a-side" and half_minutes > 30:
        raise ValidationError(
            "invalid_shinty_half_minutes",
            f"a six-a-side half is at most 30 minutes, not {half_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and half_minutes > 25:
        raise ValidationError(
            "invalid_shinty_half_minutes",
            f"under-{JUNIOR_AGE} halves are at most 25 minutes, not {half_minutes}",
        )
    if clean_division == "junior" and half_minutes > 30:
        raise ValidationError(
            "invalid_shinty_half_minutes",
            f"a junior half is at most 30 minutes, not {half_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 20, "extra_time_minutes")
    if extra_time_minutes not in {0, 10, 20}:
        raise ValidationError(
            "invalid_shinty_extra_time_minutes",
            f"shinty extra time is 0, 10 or 20 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "shinty_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if clean_format != "skills-practice" and goals_used != 2:
        raise ValidationError(
            "invalid_shinty_goals_used",
            f"shinty {clean_format} uses 2 hails, not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "shinty_match_needs_balls",
            "a shinty match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    if clean_purpose in {"match", "tournament"} and keeper_kits_used < 2:
        raise ValidationError(
            "shinty_match_needs_keeper_kits",
            "a shinty match or tournament kits both goalkeepers",
        )
    if clean_format == "skills-practice" and keeper_kits_used > 2:
        raise ValidationError(
            "invalid_shinty_keeper_kits_used",
            f"skills practice kits at most 2 goalkeepers, not {keeper_kits_used}",
        )
    _VENUE.require_used(
        players,
        "players",
        camans=camans_used,
        helmets=helmets_used,
        bibs=bibs_used,
        boots=boots_used,
    )
    # Every competitive player carries a caman, and every
    # under-eighteen player wears a helmet.
    if clean_purpose in {"match", "tournament"} and camans_used < players:
        raise ValidationError(
            "shinty_match_needs_camans",
            f"every player in a shinty {clean_purpose} carries a caman: "
            f"{camans_used} for {players} players",
        )
    if 0 < youngest_age < HELMET_AGE and helmets_used < players:
        raise ValidationError(
            "shinty_junior_needs_helmets",
            f"every under-{HELMET_AGE} shinty player wears a helmet: "
            f"{helmets_used} for {players} players",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        halves * half_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{halves}x{half_minutes}-minute shinty",
    )
    with store.write_transaction(conn):
        pitch = _VENUE.fetch_bookable(conn, pitch_id, customer_id, players, "players")
        kind = str(pitch["kind"])
        if clean_format == "twelve-a-side" and kind != "full":
            raise ValidationError(
                "shinty_twelve_needs_full_pitch",
                f"pitch {pitch['code']} is a {kind} pitch; " "twelve-a-side needs the full pitch",
            )
        if clean_format == "six-a-side" and kind == "full":
            raise ValidationError(
                "shinty_six_needs_small_pitch",
                f"pitch {pitch['code']} is the full pitch; "
                "six-a-side is played on a training or indoor pitch",
            )
        if goals_used > store.as_int(pitch["goals"]):
            raise ValidationError(
                "shinty_goals_beyond_pitch",
                f"pitch {pitch['code']} carries {pitch['goals']} hail(s), " f"not {goals_used}",
            )
        _VENUE.require_fitting(pitch, clean_purpose, "scoreboard")
        _VENUE.require_fitting(pitch, clean_purpose, "goal_nets")
        _VENUE.require_wind(pitch, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(pitch, starts_at, ends_at)
        _VENUE.require_held(
            pitch,
            balls=(balls_used, "balls_available"),
            camans=(camans_used, "caman_sets"),
            helmets=(helmets_used, "helmet_sets"),
            bibs=(bibs_used, "bib_sets"),
            boots=(boots_used, "boot_pairs"),
            keeper_kits=(keeper_kits_used, "keeper_kits"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            pitch,
            venue_common.BookingShell(pitch_id, customer_id, starts_at, ends_at, players),
            **_VENUE.fields(
                locals(),
                "format:clean_format purpose:clean_purpose "
                "division:clean_division level:clean_level "
                "coach:clean_coach referee:clean_referee "
                "goal_judge:clean_judge youngest_age halves "
                "half_minutes extra_time_minutes goals_used wind_knots "
                "balls_used camans_used helmets_used bibs_used "
                "boots_used keeper_kits_used",
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def shinty_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="pitches",
        venue_by={"kind": PITCH_KINDS, "surface": SURFACES},
        flagged="floodlit scoreboard goal_nets boards",
        venue_sums="goals spectator_seats changing_rooms balls_available "
        "caman_sets helmet_sets bib_sets boot_pairs keeper_kits",
        booking_sums="players:guests balls_used camans_used helmets_used "
        "bibs_used boots_used keeper_kits_used",
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
        },
    )
