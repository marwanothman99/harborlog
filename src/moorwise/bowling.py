"""Marina bowling lane bookings.

A lane is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one party ending
at 20:00 and another starting at 20:00 do not clash. Tenpin and
duckpin lanes are distinct games with distinct pinsetters recorded
on the lane; a party of one to six players books a stated number of
games, hires at most one pair of shoes per player, and may ask for
the bumpers up only on a lane actually fitted with them -- a bumper
request on a plain lane is refused whole rather than quietly
dropped.

The hourly rate, deposit and per-pair shoe hire price are
snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never netted
against the bill. The shared venue mechanics live in
``venue_common``; this module carries the bowling names, codes, the
player/game/shoe/bumper gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common, window_common
from moorwise.errors import ValidationError

LANE_KINDS = ("tenpin", "duckpin")
PINSETTERS = ("freefall", "string")
LANE_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
MAX_PLAYERS = 6
MAX_GAMES = 10

_SPEC = venue_common.VenueSpec(
    venue_table="bowling_lanes",
    booking_table="bowling_bookings",
    parent_key="lane_id",
    venue_entity="bowling_lane",
    booking_entity="bowling_booking",
    id_field="lane_id",
    code_alias="lane_code",
    label="bowling lane",
    booking_label="bowling booking",
    duplicate_code="duplicate_bowling_code",
    not_available_code="bowling_lane_not_available",
    occupied_code="bowling_lane_occupied",
    has_future_code="bowling_lane_has_future_bookings",
    invalid_transition_code="invalid_bowling_transition",
    interval_code="invalid_bowling_interval",
    too_long_code="bowling_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Bowling lane",
    not_finished_code="bowling_booking_not_finished",
    deposit_settled_code="bowling_deposit_already_settled",
    forfeit_code="bowling_deposit_forfeit_needs_completed",
    not_completed_code="bowling_booking_not_completed",
    already_invoiced_code="bowling_booking_already_invoiced",
)


def _shoe_lines(conn: sqlite3.Connection, booking: dict[str, object]) -> list[tuple[str, int, int]]:
    del conn  # quantity and unit price ride on the booking row
    shoes = store.as_int(booking["shoes"])
    if not shoes:
        return []
    return [("Shoe hire", shoes, store.as_int(booking["shoe_cents"]))]


_VENUE = venue_bookings.VenueBookings(_SPEC, invoice_extra_lines=_shoe_lines)


def create_lane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    pinsetter: str,
    bumpers: bool,
    hourly_cents: int,
    deposit_cents: int,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", LANE_KINDS)
    clean_pinsetter = validate.require_choice(pinsetter, "pinsetter", PINSETTERS)
    if not isinstance(bumpers, bool):
        raise ValidationError("invalid_bowling_bumpers", "bumpers must be true or false")
    return _VENUE.create(
        conn,
        actor,
        code=code,
        name=name,
        capacity=MAX_PLAYERS,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("kind", clean_kind, "checked"),
            ("pinsetter", clean_pinsetter, "checked"),
            ("bumpers", 1 if bumpers else 0, "checked"),
            ("shoe_cents", shoe_cents, "non_negative"),
        ),
    )


get_lane = _VENUE.get_venue


def list_lanes(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    kind: str = "",
    pinsetter: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (status, "status", LANE_STATUSES),
        (kind, "kind", LANE_KINDS),
        (pinsetter, "pinsetter", PINSETTERS),
    )
    return window_common.list_filtered(
        conn,
        "SELECT * FROM bowling_lanes",
        [("status", status), ("kind", kind), ("pinsetter", pinsetter)],
        "code",
        limit,
    )


set_lane_status = _VENUE.set_venue_status


def book_lane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    lane_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    games: int = 1,
    shoes: int = 0,
    bumpers: bool = False,
) -> dict[str, object]:
    validate.require_int_range(
        players,
        1,
        MAX_PLAYERS,
        "invalid_bowling_players",
        "players must be a whole number",
        f"a bowling lane takes 1..{MAX_PLAYERS} players, not {players}",
    )
    validate.require_int_range(
        games,
        1,
        MAX_GAMES,
        "invalid_bowling_games",
        "games must be a whole number",
        f"a bowling booking is 1..{MAX_GAMES} games, not {games}",
    )
    validate.require_non_negative(shoes, "shoes")
    if shoes > players:
        raise ValidationError(
            "shoes_exceed_players",
            f"{shoes} pairs of shoes for {players} players",
        )
    if not isinstance(bumpers, bool):
        raise ValidationError("invalid_bowling_bumpers", "bumpers must be true or false")
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        lane = venue_common.fetch_bookable(conn, _SPEC, lane_id, customer_id)
        if bumpers and not store.as_int(lane["bumpers"]):
            raise ValidationError(
                "bowling_lane_no_bumpers",
                f"bowling lane {lane['code']} is not fitted with bumpers",
            )
        booking_common.require_window_free(
            conn,
            table=_SPEC.booking_table,
            parent_key=_SPEC.parent_key,
            parent_id=lane_id,
            starts_at=starts_at,
            ends_at=ends_at,
            code=_SPEC.occupied_code,
            message=f"bowling lane {lane['code']} already has booking {{clash}} in that window",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO bowling_bookings (lane_id, customer_id, starts_at, ends_at, "
            "guests, games, shoes, bumpers, shoe_cents, hourly_cents, "
            "deposit_cents, deposit_status, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'held', 'booked', ?)",
            (
                lane_id,
                customer_id,
                starts_at,
                ends_at,
                players,
                games,
                shoes,
                1 if bumpers else 0,
                store.as_int(lane["shoe_cents"]),
                store.as_int(lane["hourly_cents"]),
                store.as_int(lane["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", _SPEC.booking_entity, booking_id, str(lane["code"]))
    return get_booking(conn, booking_id)


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def bowling_report(conn: sqlite3.Connection) -> dict[str, object]:
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS players, "
        "COALESCE(SUM(games), 0) AS games, "
        "COALESCE(SUM(shoes), 0) AS shoes, "
        "COALESCE(SUM(bumpers), 0) AS bumper_bookings "
        "FROM bowling_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "lanes": store.fetch_count(conn, "SELECT COUNT(*) FROM bowling_lanes"),
            "lanes_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM bowling_lanes GROUP BY kind", LANE_KINDS
            ),
            "lanes_by_pinsetter": store.grouped_counts(
                conn,
                "SELECT pinsetter, COUNT(*) FROM bowling_lanes GROUP BY pinsetter",
                PINSETTERS,
            ),
            "bumper_lanes": store.fetch_count(
                conn, "SELECT COUNT(*) FROM bowling_lanes WHERE bumpers = 1"
            ),
            "players": store.as_int(totals["players"]),
            "games": store.as_int(totals["games"]),
            "shoes_hired": store.as_int(totals["shoes"]),
            "bumper_bookings": store.as_int(totals["bumper_bookings"]),
        },
    )
