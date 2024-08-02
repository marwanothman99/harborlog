"""Tide tables: high and low water events, ranges, and the next tide.

Events are the turning points of the tide -- one row per high or low
water, heights in centimetres above chart datum. The table is kept
physically coherent on the way in: high and low water must alternate
in time, and a high must stand above its neighbouring lows (and a low
below its neighbouring highs), so a mistyped kind or height is refused
instead of quietly corrupting every range computed from the table.

Nothing is interpolated or predicted. A day with fewer than two events
has no range, and ``next_tide`` past the end of the table returns
``None`` rather than extrapolating a tide nobody recorded.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, ValidationError

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tide_events (
    id INTEGER PRIMARY KEY,
    event_at TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('high', 'low')),
    height_cm INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tide_events_kind_time
    ON tide_events (kind, event_at);
"""

KINDS = ("high", "low")
# The largest tidal ranges on earth are under 17 metres; 30 metres of
# height either way is generous headroom that still catches a height
# typed in millimetres or metres by mistake.
_MAX_HEIGHT_CM = 3000
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _require_height(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", "height_cm must be an integer")
    if not -_MAX_HEIGHT_CM <= value <= _MAX_HEIGHT_CM:
        raise ValidationError(
            "invalid_height",
            f"height_cm must be between {-_MAX_HEIGHT_CM} and {_MAX_HEIGHT_CM}",
        )
    return value


def _require_day(value: date, field: str) -> date:
    # datetime is a date subclass; a timestamp where a day is meant would
    # silently compare against the wrong boundary.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValidationError("invalid_date", f"{field} must be a date")
    return value


def _check_neighbour(
    neighbour: sqlite3.Row | None, kind: str, height: int, stamp: str, side: str
) -> None:
    """Refuse an event that breaks alternation or height order on one side."""
    if neighbour is None:
        return
    neighbour_at = str(neighbour["event_at"])
    neighbour_kind = str(neighbour["kind"])
    neighbour_height = store.as_int(neighbour["height_cm"])
    if neighbour_kind == kind:
        raise ConflictError(
            "tide_not_alternating",
            f"{kind} water at {stamp} would follow {kind} water at "
            f"{neighbour_at} with no turning point between"
            if side == "before"
            else f"{kind} water at {stamp} would precede {kind} water at "
            f"{neighbour_at} with no turning point between",
        )
    if kind == "high" and height <= neighbour_height:
        raise ConflictError(
            "height_out_of_order",
            f"high water of {height}cm at {stamp} does not stand above "
            f"the neighbouring low of {neighbour_height}cm at {neighbour_at}",
        )
    if kind == "low" and height >= neighbour_height:
        raise ConflictError(
            "height_out_of_order",
            f"low water of {height}cm at {stamp} does not fall below "
            f"the neighbouring high of {neighbour_height}cm at {neighbour_at}",
        )


def record_event(
    conn: sqlite3.Connection,
    actor: str,
    *,
    event_at: str,
    kind: str,
    height_cm: int,
) -> dict[str, object]:
    """Record one turning point, keeping the table alternating.

    Events may be backfilled out of order; the neighbours on both sides
    in time must be the opposite kind, with the high standing above
    both lows. All checks are re-read inside the write transaction.
    """
    moment = parse_datetime(event_at, "event_at")
    checked_kind = validate.require_choice(kind, "kind", KINDS)
    height = _require_height(height_cm)
    stamp = moment.strftime(_DATETIME_FORMAT)
    with store.write_transaction(conn):
        duplicate = store.fetch_first(
            conn, "SELECT id FROM tide_events WHERE event_at = ?", (stamp,)
        )
        if duplicate is not None:
            raise ConflictError("duplicate_tide_event", f"a tide event already exists at {stamp}")
        previous = store.fetch_first(
            conn,
            "SELECT event_at, kind, height_cm FROM tide_events "
            "WHERE event_at < ? ORDER BY event_at DESC LIMIT 1",
            (stamp,),
        )
        following = store.fetch_first(
            conn,
            "SELECT event_at, kind, height_cm FROM tide_events "
            "WHERE event_at > ? ORDER BY event_at ASC LIMIT 1",
            (stamp,),
        )
        _check_neighbour(previous, checked_kind, height, stamp, "before")
        _check_neighbour(following, checked_kind, height, stamp, "after")
        event_id = store.insert_row(
            conn,
            "INSERT INTO tide_events (event_at, kind, height_cm, created_at) "
            "VALUES (?, ?, ?, ?)",
            (stamp, checked_kind, height, store.utc_now()),
        )
        store.audit(
            conn, actor, "record", "tide_event", event_id, f"{stamp} {checked_kind} {height}cm"
        )
    return get_event(conn, event_id)


def get_event(conn: sqlite3.Connection, event_id: int) -> dict[str, object]:
    """One tide event by id."""
    return store.fetch_by_id(
        conn, "SELECT * FROM tide_events WHERE id = ?", event_id, "event_id", "tide_event"
    )


def list_events(
    conn: sqlite3.Connection,
    *,
    from_at: str = "",
    to_at: str = "",
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Events oldest first, optionally bounded inclusively and by kind."""
    store.require_list_options(limit, (kind, "kind", KINDS))
    start = parse_datetime(from_at, "from_at") if from_at else None
    end = parse_datetime(to_at, "to_at") if to_at else None
    if start is not None and end is not None and end < start:
        raise ValidationError("invalid_interval", "to_at cannot be before from_at")
    start_stamp = start.strftime(_DATETIME_FORMAT) if start else ""
    end_stamp = end.strftime(_DATETIME_FORMAT) if end else ""
    return store.fetch_all(
        conn,
        "SELECT * FROM tide_events "
        "WHERE (? = '' OR event_at >= ?) AND (? = '' OR event_at <= ?) "
        "AND (? = '' OR kind = ?) ORDER BY event_at, id LIMIT ?",
        (start_stamp, start_stamp, end_stamp, end_stamp, kind, kind, limit),
    )


def next_tide(conn: sqlite3.Connection, after: datetime) -> dict[str, object] | None:
    """The first turning point strictly after ``after``, or ``None``.

    An event exactly at ``after`` is the tide happening now, not the
    next one, so it is skipped. ``minutes_until`` is exact whole
    minutes from ``after``; sub-minute parts of ``after`` are floored,
    matching the minute resolution the table is stored at.
    """
    if not isinstance(after, datetime):
        raise ValidationError("invalid_datetime", "after must be a datetime")
    stamp = after.strftime(_DATETIME_FORMAT)
    row = store.fetch_first(
        conn,
        "SELECT * FROM tide_events WHERE event_at > ? ORDER BY event_at, id LIMIT 1",
        (stamp,),
    )
    if row is None:
        return None
    event = dict(row)
    event_at = datetime.strptime(str(event["event_at"]), _DATETIME_FORMAT)
    event["minutes_until"] = (
        int((event_at - after.replace(second=0, microsecond=0)).total_seconds()) // 60
    )
    return event


def tidal_range(conn: sqlite3.Connection, day: date) -> dict[str, object]:
    """One day's tidal range: highest minus lowest recorded height.

    A range needs at least two turning points in the day; with fewer,
    ``range_cm`` is ``None`` rather than a fabricated zero. Extremes
    are reported whenever at least one event exists.
    """
    checked = _require_day(day, "day")
    rows = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS event_count, "
        "SUM(kind = 'high') AS high_count, SUM(kind = 'low') AS low_count, "
        "MIN(height_cm) AS min_height_cm, MAX(height_cm) AS max_height_cm "
        "FROM tide_events WHERE substr(event_at, 1, 10) = ?",
        (checked.isoformat(),),
    )
    # An aggregate without GROUP BY always returns exactly one row.
    summary = rows[0]
    count = store.as_int(summary["event_count"])
    range_cm: int | None = None
    if count >= 2:
        range_cm = store.as_int(summary["max_height_cm"]) - store.as_int(summary["min_height_cm"])
    return {
        "date": checked.isoformat(),
        "event_count": count,
        "high_count": store.as_int(summary["high_count"]) if count else 0,
        "low_count": store.as_int(summary["low_count"]) if count else 0,
        "min_height_cm": summary["min_height_cm"],
        "max_height_cm": summary["max_height_cm"],
        "range_cm": range_cm,
    }


def tides_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Table size and the average daily range over days that have one.

    The average is in tenths of a centimetre, rounded half up with
    exact integer arithmetic; days with fewer than two events are
    excluded from both the sum and the divisor, and with no such day
    the average is ``None``.
    """
    totals = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS event_count, MIN(event_at) AS first_event_at, "
        "MAX(event_at) AS last_event_at FROM tide_events",
    )[0]
    by_kind = store.grouped_counts(
        conn, "SELECT kind, COUNT(*) FROM tide_events GROUP BY kind", KINDS
    )
    daily = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS days_counted, SUM(day_range) AS range_sum, "
        "MIN(day_range) AS min_range_cm, MAX(day_range) AS max_range_cm FROM ("
        "SELECT MAX(height_cm) - MIN(height_cm) AS day_range FROM tide_events "
        "GROUP BY substr(event_at, 1, 10) HAVING COUNT(*) >= 2)",
    )[0]
    days_counted = store.as_int(daily["days_counted"])
    average_x10: int | None = None
    if days_counted:
        range_sum = store.as_int(daily["range_sum"])
        average_x10 = (range_sum * 10 * 2 + days_counted) // (2 * days_counted)
    return {
        "event_count": totals["event_count"],
        "by_kind": by_kind,
        "first_event_at": totals["first_event_at"],
        "last_event_at": totals["last_event_at"],
        "days_counted": days_counted,
        "average_range_cm_x10": average_x10,
        "min_range_cm": daily["min_range_cm"],
        "max_range_cm": daily["max_range_cm"],
    }
