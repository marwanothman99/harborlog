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

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

LANE_KINDS = ("tenpin", "duckpin")
PINSETTERS = ("freefall", "string")
MAX_PLAYERS = 6
MAX_GAMES = 10


_VENUE = venue_bookings.bind_venue(
    "bowling",
    "lane",
    3,
    priced_lines=(("Shoe hire", "shoes", "shoe_cents"),),
    kinds=LANE_KINDS,
    extra_filters=(("pinsetter", PINSETTERS),),
)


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
    _VENUE.require_flag(bumpers, "bumpers")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, MAX_PLAYERS, hourly_cents, deposit_cents),
        prices=("shoe_cents",),
        kind=clean_kind,
        pinsetter=clean_pinsetter,
        bumpers=1 if bumpers else 0,
        shoe_cents=shoe_cents,
    )


get_lane, list_lanes, set_lane_status = _VENUE.venues()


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
    _VENUE.require_range(players, 1, MAX_PLAYERS, "players")
    _VENUE.require_range(games, 1, MAX_GAMES, "games")
    validate.require_non_negative(shoes, "shoes")
    if shoes > players:
        raise ValidationError(
            "shoes_exceed_players",
            f"{shoes} pairs of shoes for {players} players",
        )
    _VENUE.require_flag(bumpers, "bumpers")
    _VENUE.parse_booking_window(starts_at, ends_at)
    with store.write_transaction(conn):
        lane = _VENUE.fetch_bookable(conn, lane_id, customer_id)
        if bumpers and not store.as_int(lane["bumpers"]):
            raise ValidationError(
                "bowling_lane_no_bumpers",
                f"bowling lane {lane['code']} is not fitted with bumpers",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            lane,
            venue_common.BookingShell(lane_id, customer_id, starts_at, ends_at, players),
            games=games,
            shoes=shoes,
            bumpers=1 if bumpers else 0,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def bowling_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "lanes": _VENUE.venue_count(conn),
            "lanes_by_kind": _VENUE.venues_by(conn, "kind", LANE_KINDS),
            "lanes_by_pinsetter": _VENUE.venues_by(conn, "pinsetter", PINSETTERS),
            "bumper_lanes": _VENUE.venues_flagged(conn, "bumpers"),
            **_VENUE.booking_sums(
                conn,
                players="guests",
                games="games",
                shoes_hired="shoes",
                bumper_bookings="bumpers",
            ),
        },
    )
