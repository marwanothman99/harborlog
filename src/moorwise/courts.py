"""Marina tennis and padel court bookings.

A court is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one party ending
at 18:00 and another starting at 18:00 do not clash. Tennis is
singles or doubles (two to four players); padel is doubles only, so
a padel booking is exactly four players, never quietly rounded up
or down. Surfaces are kind-checked: a padel court is artificial
turf, while tennis may be hard, clay, grass or artificial. An
unlit court closes at 19:00 -- a booking running past that needs a
floodlit court and is refused whole rather than truncated.

The hourly rate, deposit and the per-racket / per-tube-of-balls
hire prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or forfeited,
never netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the court names, codes, the
player/surface/floodlight gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, time, timedelta

from moorwise import booking_common, store, validate, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

COURT_KINDS = ("tennis", "padel")
SURFACES = ("hard", "clay", "grass", "artificial")
COURT_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_PLAYERS = 4
MAX_BALL_TUBES = 4
# An unlit court is unusable after dusk; 19:00 is the marina's
# fixed close for courts without floodlights, all year round.
UNLIT_CLOSE = time(19, 0)
# Surfaces each kind is actually built with. Padel is artificial
# turf inside glass walls; recording one as grass is a data error.
_KIND_SURFACES = {
    "tennis": SURFACES,
    "padel": ("artificial",),
}

_SPEC = venue_common.VenueSpec(
    venue_table="courts",
    booking_table="court_bookings",
    parent_key="court_id",
    venue_entity="court",
    booking_entity="court_booking",
    id_field="court_id",
    code_alias="court_code",
    label="court",
    booking_label="court booking",
    duplicate_code="duplicate_court_code",
    not_available_code="court_not_available",
    occupied_code="court_occupied",
    has_future_code="court_has_future_bookings",
    invalid_transition_code="invalid_court_transition",
    interval_code="invalid_court_interval",
    too_long_code="court_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Court",
    not_finished_code="court_booking_not_finished",
    deposit_settled_code="court_deposit_already_settled",
    forfeit_code="court_deposit_forfeit_needs_completed",
    not_completed_code="court_booking_not_completed",
    already_invoiced_code="court_booking_already_invoiced",
)


def _require_surface(kind: str, surface: str) -> str:
    clean = validate.require_choice(surface, "surface", SURFACES)
    if clean not in _KIND_SURFACES[kind]:
        raise ValidationError(
            "invalid_court_surface",
            f"a {kind} court is not built with a {clean} surface",
        )
    return clean


def create_court(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    surface: str,
    floodlit: bool,
    hourly_cents: int,
    deposit_cents: int,
    racket_cents: int = 0,
    ball_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", COURT_KINDS)
    clean_surface = _require_surface(clean_kind, surface)
    if not isinstance(floodlit, bool):
        raise ValidationError("invalid_court_floodlit", "floodlit must be true or false")
    return venue_common.create_venue(
        conn,
        actor,
        _SPEC,
        code=code,
        name=name,
        capacity=MAX_PLAYERS,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("kind", clean_kind, "checked"),
            ("surface", clean_surface, "checked"),
            ("floodlit", 1 if floodlit else 0, "checked"),
            ("racket_cents", racket_cents, "non_negative"),
            ("ball_cents", ball_cents, "non_negative"),
        ),
    )


def get_court(conn: sqlite3.Connection, court_id: int) -> dict[str, object]:
    return venue_common.get_venue(conn, _SPEC, court_id)


def list_courts(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    kind: str = "",
    surface: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (status, "status", COURT_STATUSES),
        (kind, "kind", COURT_KINDS),
        (surface, "surface", SURFACES),
    )
    return store.fetch_all(
        conn,
        "SELECT * FROM courts WHERE (? = '' OR status = ?) "
        "AND (? = '' OR kind = ?) AND (? = '' OR surface = ?) "
        "ORDER BY code LIMIT ?",
        (status, status, kind, kind, surface, surface, limit),
    )


def set_court_status(
    conn: sqlite3.Connection,
    actor: str,
    court_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    return venue_common.set_venue_status(conn, actor, _SPEC, court_id, status, now)


def _require_players(kind: str, players: int) -> None:
    if isinstance(players, bool) or not isinstance(players, int):
        raise ValidationError("invalid_court_players", "players must be a whole number")
    if kind == "padel" and players != MAX_PLAYERS:
        raise ValidationError(
            "invalid_court_players",
            f"padel is doubles only: exactly {MAX_PLAYERS} players, not {players}",
        )
    if not 2 <= players <= MAX_PLAYERS:
        raise ValidationError(
            "invalid_court_players",
            f"tennis is singles or doubles: 2..{MAX_PLAYERS} players, not {players}",
        )


def _require_daylight(court: dict[str, object], starts_at: str, ends_at: str) -> None:
    if store.as_int(court["floodlit"]):
        return
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end.date() != start.date() or end.time() > UNLIT_CLOSE:
        raise ValidationError(
            "court_not_floodlit",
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
    rackets: int = 0,
    ball_tubes: int = 0,
) -> dict[str, object]:
    validate.require_non_negative(rackets, "rackets")
    validate.require_non_negative(ball_tubes, "ball_tubes")
    if ball_tubes > MAX_BALL_TUBES:
        raise ValidationError(
            "too_many_ball_tubes",
            f"at most {MAX_BALL_TUBES} tubes of balls per booking, not {ball_tubes}",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        court = venue_common.fetch_bookable(conn, _SPEC, court_id, customer_id)
        _require_players(str(court["kind"]), players)
        if rackets > players:
            raise ValidationError(
                "rackets_exceed_players",
                f"{rackets} rackets for {players} players",
            )
        _require_daylight(court, starts_at, ends_at)
        booking_common.require_window_free(
            conn,
            table=_SPEC.booking_table,
            parent_key=_SPEC.parent_key,
            parent_id=court_id,
            starts_at=starts_at,
            ends_at=ends_at,
            code=_SPEC.occupied_code,
            message=f"court {court['code']} already has booking {{clash}} in that window",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO court_bookings (court_id, customer_id, starts_at, ends_at, "
            "guests, rackets, ball_tubes, racket_cents, ball_cents, hourly_cents, "
            "deposit_cents, deposit_status, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'held', 'booked', ?)",
            (
                court_id,
                customer_id,
                starts_at,
                ends_at,
                players,
                rackets,
                ball_tubes,
                store.as_int(court["racket_cents"]),
                store.as_int(court["ball_cents"]),
                store.as_int(court["hourly_cents"]),
                store.as_int(court["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", _SPEC.booking_entity, booking_id, str(court["code"]))
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return venue_common.get_booking_row(conn, _SPEC, booking_id)


def list_bookings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return venue_common.list_booking_rows(conn, _SPEC, status=status, limit=limit)


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    return venue_common.transition_booking(conn, actor, _SPEC, booking_id, target, get_booking)


def settle_deposit(
    conn: sqlite3.Connection, actor: str, booking_id: int, outcome: str
) -> dict[str, object]:
    """Return or forfeit a held deposit once the booking is finished.

    A cancelled booking's deposit can only be returned; forfeiting
    is for damage left by a party that actually played. Double
    settlement is refused, never silently repeated.
    """
    return venue_common.settle_deposit(conn, actor, _SPEC, booking_id, outcome, get_booking)


def _equipment_lines(
    conn: sqlite3.Connection, booking: dict[str, object]
) -> list[tuple[str, int, int]]:
    del conn  # quantities and unit prices ride on the booking row
    lines: list[tuple[str, int, int]] = []
    rackets = store.as_int(booking["rackets"])
    if rackets:
        lines.append(("Racket hire", rackets, store.as_int(booking["racket_cents"])))
    ball_tubes = store.as_int(booking["ball_tubes"])
    if ball_tubes:
        lines.append(("Balls (tube)", ball_tubes, store.as_int(booking["ball_cents"])))
    return lines


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour plus equipment hire, once."""
    return venue_common.invoice_hourly(
        conn, actor, _SPEC, booking_id, due_date, get_booking, extra_lines=_equipment_lines
    )


def court_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = venue_common.booking_counts(conn, _SPEC)
    held, forfeited = venue_common.deposit_totals(conn, _SPEC)
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS players, "
        "COALESCE(SUM(rackets), 0) AS rackets, "
        "COALESCE(SUM(ball_tubes), 0) AS ball_tubes "
        "FROM court_bookings WHERE status != 'cancelled'",
    )[0]
    return {
        "courts": store.fetch_count(conn, "SELECT COUNT(*) FROM courts"),
        "courts_by_kind": store.grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM courts GROUP BY kind", COURT_KINDS
        ),
        "courts_by_surface": store.grouped_counts(
            conn, "SELECT surface, COUNT(*) FROM courts GROUP BY surface", SURFACES
        ),
        "floodlit_courts": store.fetch_count(
            conn, "SELECT COUNT(*) FROM courts WHERE floodlit = 1"
        ),
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "players": store.as_int(totals["players"]),
        "rackets_hired": store.as_int(totals["rackets"]),
        "ball_tubes_hired": store.as_int(totals["ball_tubes"]),
        "deposits_held_cents": held,
        "deposits_forfeited_cents": forfeited,
        "revenue_by_month": venue_common.revenue_by_month(conn, _SPEC),
    }
