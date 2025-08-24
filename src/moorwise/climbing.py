"""Marina climbing wall bookings.

A wall is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one session
ending at 09:00 and another starting at 09:00 do not clash. Walls
are boulder, top-rope, lead or mixed, and the kind is held to the
wall actually built: a boulder wall is low and carries no auto
belays, a roped wall is tall and carries at least one, so a
transposed kind is refused rather than recorded. A booking
declares its climbers, discipline and level, and the routes, auto
belays, harnesses and shoes it will use: the discipline must be
one the wall is built for, a roped discipline puts every climber
in a harness, bouldering uses none, and equipment beyond the
climbers -- or beyond the wall's inventory -- is refused whole
rather than trimmed. A beginner lead session must name its
instructor, and nobody under five climbs.

The hourly rate, deposit and per-harness and per-shoe hire prices
are snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never
netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the climbing names, codes,
the wall-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

WALL_KINDS = ("boulder", "top-rope", "lead", "mixed")
DISCIPLINES = ("boulder", "top-rope", "lead")
LEVELS = ("beginner", "intermediate", "advanced", "all-levels")
WALL_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
MAX_ROUTES = 100
# Bouldering walls top out where a fall onto mats stays safe;
# roped walls start where a rope earns its keep. The ranges do
# not overlap, so a transposed kind cannot pass as a tall boulder
# wall or a short lead wall.
BOULDER_HEIGHT_CM = (250, 500)
ROPED_HEIGHT_CM = (600, 2000)
MINIMUM_AGE = 5

_SPEC = venue_bookings.venue_spec("climbing", "wall", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Harness hire", "harnesses_used", "harness_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
    ),
    venue_filters=(("kind", WALL_KINDS),),
)


def _require_inventory(value: int, capacity: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        capacity,
        f"invalid_climbing_{field}",
        f"{field} must be a whole number",
        f"a climbing wall of capacity {capacity} takes 0..{capacity} {field}, not {value}",
    )


def create_wall(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    height_cm: int,
    routes: int,
    auto_belays: int = 0,
    harness_sets: int = 0,
    shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    harness_cents: int = 0,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", WALL_KINDS)
    validate.require_positive(capacity, "capacity")
    low, high = BOULDER_HEIGHT_CM if clean_kind == "boulder" else ROPED_HEIGHT_CM
    validate.require_int_range(
        height_cm,
        low,
        high,
        "invalid_climbing_height_cm",
        "height_cm must be a whole number",
        f"a {clean_kind} climbing wall is {low}..{high} cm tall, not {height_cm}",
    )
    validate.require_int_range(
        routes,
        1,
        MAX_ROUTES,
        "invalid_climbing_routes",
        "routes must be a whole number",
        f"a climbing wall carries 1..{MAX_ROUTES} routes, not {routes}",
    )
    validate.require_int_range(
        auto_belays,
        0,
        routes,
        "invalid_climbing_auto_belays",
        "auto_belays must be a whole number",
        f"a climbing wall of {routes} routes takes 0..{routes} auto belays, not {auto_belays}",
    )
    if clean_kind == "boulder" and auto_belays:
        raise ValidationError(
            "climbing_boulder_wall_has_auto_belays",
            "a boulder climbing wall carries no auto belays",
        )
    if clean_kind != "boulder" and not auto_belays:
        raise ValidationError(
            "climbing_roped_wall_needs_auto_belays",
            f"a {clean_kind} climbing wall carries at least one auto belay",
        )
    _require_inventory(harness_sets, capacity, "harness_sets")
    _require_inventory(shoe_pairs, capacity, "shoe_pairs")
    return _VENUE.create(
        conn,
        actor,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("kind", clean_kind, "checked"),
            ("height_cm", height_cm, "checked"),
            ("routes", routes, "checked"),
            ("auto_belays", auto_belays, "checked"),
            ("harness_sets", harness_sets, "checked"),
            ("shoe_pairs", shoe_pairs, "checked"),
            ("harness_cents", harness_cents, "non_negative"),
            ("shoe_cents", shoe_cents, "non_negative"),
        ),
    )


get_wall, list_walls, set_wall_status = _VENUE.venue_methods()


def _require_used(value: int, climbers: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        climbers,
        f"invalid_climbing_{field}_used",
        f"{field}_used must be a whole number",
        f"{climbers} climbers use at most {climbers} {field}, not {value}",
    )


def book_wall(
    conn: sqlite3.Connection,
    actor: str,
    *,
    wall_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    climbers: int,
    discipline: str = "boulder",
    level: str = "all-levels",
    instructor: str = "",
    youngest_age: int = 0,
    routes_used: int = 1,
    auto_belays_used: int = 0,
    harnesses_used: int = 0,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_discipline = validate.require_choice(discipline, "discipline", DISCIPLINES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_instructor = instructor.strip() if isinstance(instructor, str) else instructor
    if not isinstance(clean_instructor, str) or len(clean_instructor) > 120:
        raise ValidationError(
            "invalid_climbing_instructor", "instructor must be a name of at most 120 characters"
        )
    if clean_discipline == "lead" and clean_level == "beginner" and not clean_instructor:
        raise ValidationError(
            "climbing_beginner_lead_needs_instructor",
            "a beginner lead climbing session must name its instructor",
        )
    validate.require_positive(climbers, "climbers")
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_climbing_youngest_age",
        "youngest_age must be a whole number",
        f"youngest_age is 0..120, not {youngest_age}",
    )
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "climbing_youngest_too_young",
            f"the youngest climber is {youngest_age}; nobody under {MINIMUM_AGE} climbs",
        )
    validate.require_int_range(
        routes_used,
        1,
        MAX_ROUTES,
        "invalid_climbing_routes_used",
        "routes_used must be a whole number",
        f"a climbing session uses 1..{MAX_ROUTES} routes, not {routes_used}",
    )
    _require_used(auto_belays_used, climbers, "auto_belays")
    _require_used(harnesses_used, climbers, "harnesses")
    _require_used(shoes_used, climbers, "shoes")
    if clean_discipline == "boulder" and (auto_belays_used or harnesses_used):
        raise ValidationError(
            "climbing_boulder_uses_no_ropes",
            "a bouldering session uses no auto belays or harnesses",
        )
    if clean_discipline != "boulder" and harnesses_used != climbers:
        raise ValidationError(
            "climbing_roped_needs_each_harness",
            f"a {clean_discipline} session puts each of its {climbers} climbers in a harness",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        wall = venue_common.fetch_bookable(conn, _SPEC, wall_id, customer_id)
        booking_common.require_guests_fit(
            climbers,
            wall["capacity"],
            f"{climbers} climbers exceed climbing wall capacity {wall['capacity']}",
        )
        if wall["kind"] != "mixed" and wall["kind"] != clean_discipline:
            raise ValidationError(
                "climbing_discipline_not_on_wall",
                f"a {wall['kind']} climbing wall does not offer {clean_discipline} sessions",
            )
        for field, value, held in (
            ("routes", routes_used, "routes"),
            ("auto_belays", auto_belays_used, "auto_belays"),
            ("harnesses", harnesses_used, "harness_sets"),
            ("shoes", shoes_used, "shoe_pairs"),
        ):
            if value > store.as_int(wall[held]):
                raise ValidationError(
                    f"climbing_{field}_exceed_wall",
                    f"{value} {field} for climbing wall {wall['code']} "
                    f"with {wall[held]} {field}",
                )
        return _VENUE.insert_booking(
            conn,
            actor,
            wall,
            venue_id=wall_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=climbers,
            extra=(
                ("discipline", clean_discipline),
                ("level", clean_level),
                ("instructor", clean_instructor),
                ("youngest_age", youngest_age),
                ("routes_used", routes_used),
                ("auto_belays_used", auto_belays_used),
                ("harnesses_used", harnesses_used),
                ("shoes_used", shoes_used),
                ("harness_cents", store.as_int(wall["harness_cents"])),
                ("shoe_cents", store.as_int(wall["shoe_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def climbing_report(conn: sqlite3.Connection) -> dict[str, object]:
    walls = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(routes), 0) AS routes, "
        "COALESCE(SUM(auto_belays), 0) AS auto_belays, "
        "COALESCE(SUM(harness_sets), 0) AS harness_sets, "
        "COALESCE(SUM(shoe_pairs), 0) AS shoe_pairs FROM climbing_walls",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS climbers, "
        "COALESCE(SUM(routes_used), 0) AS routes_used, "
        "COALESCE(SUM(auto_belays_used), 0) AS auto_belays_used, "
        "COALESCE(SUM(harnesses_used), 0) AS harnesses_used, "
        "COALESCE(SUM(shoes_used), 0) AS shoes_used "
        "FROM climbing_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "walls": store.fetch_count(conn, "SELECT COUNT(*) FROM climbing_walls"),
            "walls_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM climbing_walls GROUP BY kind", WALL_KINDS
            ),
            "routes": store.as_int(walls["routes"]),
            "auto_belays": store.as_int(walls["auto_belays"]),
            "harness_sets": store.as_int(walls["harness_sets"]),
            "shoe_pairs": store.as_int(walls["shoe_pairs"]),
            "climbers": store.as_int(totals["climbers"]),
            "routes_used": store.as_int(totals["routes_used"]),
            "auto_belays_used": store.as_int(totals["auto_belays_used"]),
            "harnesses_used": store.as_int(totals["harnesses_used"]),
            "shoes_used": store.as_int(totals["shoes_used"]),
            "bookings_by_discipline": store.grouped_counts(
                conn,
                "SELECT discipline, COUNT(*) FROM climbing_bookings "
                "WHERE status != 'cancelled' GROUP BY discipline",
                DISCIPLINES,
            ),
            "bookings_by_level": store.grouped_counts(
                conn,
                "SELECT level, COUNT(*) FROM climbing_bookings "
                "WHERE status != 'cancelled' GROUP BY level",
                LEVELS,
            ),
        },
    )
