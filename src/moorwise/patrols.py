"""Dock patrols: routes, checkpoint checks, and completion reporting.

A route states how many distinct checkpoints a patrol must record. A
patrol cannot be completed with a partial set of checks, and extra
distinct checkpoints are refused rather than inflating the count: the
record should prove the route was walked, not merely that boxes were
ticked. One staff member may have only one patrol in progress, enforced
both in the write transaction and by a partial unique index.

Times are naive ``YYYY-MM-DDTHH:MM`` datetimes, matching shifts and the
weather log. Durations are whole minutes because that is the precision
recorded; a patrol finished in its starting minute lasts zero minutes.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from moorwise import crew, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError

PATROL_STATUSES = ("in_progress", "completed", "abandoned")
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS patrol_routes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    checkpoints_count INTEGER NOT NULL CHECK (checkpoints_count > 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS patrols (
    id INTEGER PRIMARY KEY,
    route_id INTEGER NOT NULL REFERENCES patrol_routes(id),
    staff_id INTEGER NOT NULL REFERENCES staff(id),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress', 'completed', 'abandoned')),
    created_at TEXT NOT NULL,
    CHECK ((status = 'in_progress') = (ended_at IS NULL)),
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE TABLE IF NOT EXISTS patrol_checks (
    id INTEGER PRIMARY KEY,
    patrol_id INTEGER NOT NULL REFERENCES patrols(id),
    checkpoint TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (patrol_id, checkpoint)
);
CREATE UNIQUE INDEX IF NOT EXISTS patrols_one_in_progress_per_staff
    ON patrols (staff_id) WHERE status = 'in_progress';
CREATE INDEX IF NOT EXISTS patrols_route_status
    ON patrols (route_id, status, started_at);
CREATE INDEX IF NOT EXISTS patrols_staff_status
    ON patrols (staff_id, status, started_at);
CREATE INDEX IF NOT EXISTS patrol_checks_patrol_time
    ON patrol_checks (patrol_id, checked_at, id);
"""

_PATROL_SELECT = (
    "SELECT p.*, r.code AS route_code, r.name AS route_name, "
    "r.checkpoints_count AS checkpoints_count, s.name AS staff_name, "
    "(SELECT COUNT(*) FROM patrol_checks c WHERE c.patrol_id = p.id) "
    "AS checks_completed "
    "FROM patrols p "
    "JOIN patrol_routes r ON r.id = p.route_id "
    "JOIN staff s ON s.id = p.staff_id "
)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)


def _stamp(value: str, field: str) -> datetime:
    return crew.parse_datetime(value, field) if value else _now()


def _format(value: datetime) -> str:
    return value.strftime(_DATETIME_FORMAT)


def _with_duration(patrol: dict[str, object]) -> dict[str, object]:
    ended_at = patrol["ended_at"]
    if ended_at is None:
        patrol["duration_minutes"] = None
    else:
        started = crew.parse_datetime(str(patrol["started_at"]), "started_at")
        ended = crew.parse_datetime(str(ended_at), "ended_at")
        patrol["duration_minutes"] = int((ended - started).total_seconds()) // 60
    return patrol


def create_route(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    checkpoints_count: int,
) -> dict[str, object]:
    """Create a patrol route with a fixed number of checkpoints."""
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    if isinstance(checkpoints_count, bool) or not isinstance(checkpoints_count, int):
        raise ValidationError("invalid_integer", "checkpoints_count must be an integer")
    validate.require_positive(checkpoints_count, "checkpoints_count")
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn, "SELECT id FROM patrol_routes WHERE code = ?", (clean_code,)
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_patrol_route_code",
                f"patrol route code {clean_code} already exists",
            )
        route_id = store.insert_row(
            conn,
            "INSERT INTO patrol_routes (code, name, checkpoints_count, created_at) "
            "VALUES (?, ?, ?, ?)",
            (clean_code, clean_name, checkpoints_count, store.utc_now()),
        )
        store.audit(conn, actor, "create", "patrol_route", route_id, clean_code)
    return get_route(conn, route_id)


def get_route(conn: sqlite3.Connection, route_id: int) -> dict[str, object]:
    """One patrol route by id."""
    return store.fetch_by_id(
        conn,
        "SELECT * FROM patrol_routes WHERE id = ?",
        route_id,
        "route_id",
        "patrol_route",
    )


def list_routes(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    """Patrol routes ordered by code."""
    store.require_list_options(limit)
    return store.fetch_all(conn, "SELECT * FROM patrol_routes ORDER BY code, id LIMIT ?", (limit,))


def start_patrol(
    conn: sqlite3.Connection,
    actor: str,
    *,
    route_id: int,
    staff_id: int,
    started_at: str = "",
) -> dict[str, object]:
    """Start a patrol for an active staff member with none in progress."""
    started = _stamp(started_at, "started_at")
    with store.write_transaction(conn):
        route = get_route(conn, route_id)
        member = crew.get_staff(conn, staff_id)
        store.require_state(member, "active", "staff_inactive", "staff", staff_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM patrols WHERE staff_id = ? AND status = 'in_progress'",
            (staff_id,),
            "patrol_already_in_progress",
            f"staff {staff_id} already has patrol {{clash}} in progress",
        )
        patrol_id = store.insert_row(
            conn,
            "INSERT INTO patrols (route_id, staff_id, started_at, status, created_at) "
            "VALUES (?, ?, ?, 'in_progress', ?)",
            (route_id, staff_id, _format(started), store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "start",
            "patrol",
            patrol_id,
            f"route {route['code']} staff {staff_id}",
        )
    return get_patrol(conn, patrol_id)


def get_patrol(conn: sqlite3.Connection, patrol_id: int) -> dict[str, object]:
    """One patrol with route, staff, check count, and duration."""
    patrol = store.fetch_by_id(
        conn,
        _PATROL_SELECT + "WHERE p.id = ?",
        patrol_id,
        "patrol_id",
        "patrol",
    )
    return _with_duration(patrol)


def list_patrols(
    conn: sqlite3.Connection,
    *,
    route_id: int = 0,
    staff_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Patrols newest first, optionally filtered by route, staff, or status."""
    store.require_list_options(limit, (status, "status", PATROL_STATUSES))
    patrols = store.fetch_all(
        conn,
        _PATROL_SELECT + "WHERE (? = 0 OR p.route_id = ?) AND (? = 0 OR p.staff_id = ?) "
        "AND (? = '' OR p.status = ?) ORDER BY p.started_at DESC, p.id DESC LIMIT ?",
        (route_id, route_id, staff_id, staff_id, status, status, limit),
    )
    return [_with_duration(patrol) for patrol in patrols]


def check_checkpoint(
    conn: sqlite3.Connection,
    actor: str,
    patrol_id: int,
    *,
    checkpoint: str,
    checked_at: str = "",
    note: str = "",
) -> dict[str, object]:
    """Record one distinct checkpoint on an in-progress patrol."""
    clean_checkpoint = validate.require_text(checkpoint, "checkpoint", max_length=100)
    clean_note = validate.require_text(note, "note", max_length=1000) if note.strip() else ""
    checked = _stamp(checked_at, "checked_at")
    with store.write_transaction(conn):
        patrol = get_patrol(conn, patrol_id)
        store.require_state(patrol, "in_progress", "patrol_not_in_progress", "patrol", patrol_id)
        started = crew.parse_datetime(str(patrol["started_at"]), "started_at")
        if checked < started:
            raise ValidationError(
                "check_before_patrol_start",
                f"checked_at {_format(checked)} is before patrol start " f"{patrol['started_at']}",
            )
        duplicate = store.fetch_first(
            conn,
            "SELECT id FROM patrol_checks WHERE patrol_id = ? AND checkpoint = ?",
            (patrol_id, clean_checkpoint),
        )
        if duplicate is not None:
            raise ConflictError(
                "duplicate_patrol_check",
                f"checkpoint {clean_checkpoint} was already checked on patrol {patrol_id}",
            )
        completed = store.as_int(patrol["checks_completed"])
        required = store.as_int(patrol["checkpoints_count"])
        if completed >= required:
            raise StateError(
                "patrol_checkpoints_complete",
                f"patrol {patrol_id} already has all {required} checkpoints",
            )
        check_id = store.insert_row(
            conn,
            "INSERT INTO patrol_checks (patrol_id, checkpoint, checked_at, note, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (
                patrol_id,
                clean_checkpoint,
                _format(checked),
                clean_note,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "check", "patrol", patrol_id, clean_checkpoint)
    return store.fetch_by_id(
        conn,
        "SELECT * FROM patrol_checks WHERE id = ?",
        check_id,
        "check_id",
        "patrol_check",
    )


def list_checks(conn: sqlite3.Connection, patrol_id: int) -> list[dict[str, object]]:
    """Checkpoint checks for one patrol, oldest first."""
    get_patrol(conn, patrol_id)
    return store.fetch_all(
        conn,
        "SELECT * FROM patrol_checks WHERE patrol_id = ? " "ORDER BY checked_at, id",
        (patrol_id,),
    )


def _finish_patrol(
    conn: sqlite3.Connection,
    actor: str,
    patrol_id: int,
    *,
    status: str,
    ended_at: str,
    reason: str = "",
) -> dict[str, object]:
    ended = _stamp(ended_at, "ended_at")
    clean_reason = (
        validate.require_text(reason, "reason", max_length=1000) if reason.strip() else ""
    )
    with store.write_transaction(conn):
        patrol = get_patrol(conn, patrol_id)
        store.require_state(patrol, "in_progress", "patrol_not_in_progress", "patrol", patrol_id)
        started = crew.parse_datetime(str(patrol["started_at"]), "started_at")
        if ended < started:
            raise ValidationError(
                "patrol_end_before_start",
                f"ended_at {_format(ended)} is before patrol start {patrol['started_at']}",
            )
        last_check = store.fetch_first(
            conn,
            "SELECT MAX(checked_at) FROM patrol_checks WHERE patrol_id = ?",
            (patrol_id,),
        )
        if last_check is not None and last_check[0] is not None:
            latest = crew.parse_datetime(str(last_check[0]), "checked_at")
            if ended < latest:
                raise ValidationError(
                    "patrol_end_before_last_check",
                    f"ended_at {_format(ended)} is before the last checkpoint " f"{last_check[0]}",
                )
        if status == "completed":
            completed = store.as_int(patrol["checks_completed"])
            required = store.as_int(patrol["checkpoints_count"])
            if completed < required:
                raise StateError(
                    "patrol_incomplete",
                    f"patrol {patrol_id} has {completed} of {required} " "checkpoints checked",
                )
        conn.execute(
            "UPDATE patrols SET status = ?, ended_at = ? WHERE id = ?",
            (status, _format(ended), patrol_id),
        )
        action = "complete" if status == "completed" else "abandon"
        store.audit(conn, actor, action, "patrol", patrol_id, clean_reason)
    return get_patrol(conn, patrol_id)


def complete_patrol(
    conn: sqlite3.Connection,
    actor: str,
    patrol_id: int,
    *,
    ended_at: str = "",
) -> dict[str, object]:
    """Complete a patrol once every route checkpoint has been checked."""
    return _finish_patrol(conn, actor, patrol_id, status="completed", ended_at=ended_at)


def abandon_patrol(
    conn: sqlite3.Connection,
    actor: str,
    patrol_id: int,
    *,
    ended_at: str = "",
    reason: str = "",
) -> dict[str, object]:
    """Abandon an in-progress patrol, freeing the staff member."""
    return _finish_patrol(
        conn,
        actor,
        patrol_id,
        status="abandoned",
        ended_at=ended_at,
        reason=reason,
    )


def _rate_basis_points(numerator: int, denominator: int) -> int | None:
    """Floored completion rate, or None when nothing has finished."""
    if denominator == 0:
        return None
    return numerator * 10000 // denominator


def patrols_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Patrol totals, completion rate, durations, and per-route counts.

    The completion rate counts only finished patrols: completed divided
    by completed plus abandoned. Patrols still in progress neither help
    nor hurt the rate, and with no finished patrols it is ``None``
    rather than a fabricated zero.
    """
    by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM patrols GROUP BY status",
        PATROL_STATUSES,
    )
    finished = by_status["completed"] + by_status["abandoned"]
    duration = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS completed_count, "
        "COALESCE(SUM(CAST(ROUND((julianday(ended_at) - julianday(started_at)) "
        "* 1440) AS INTEGER)), 0) AS total_minutes "
        "FROM patrols WHERE status = 'completed'",
    )[0]
    completed_count = store.as_int(duration["completed_count"])
    total_minutes = store.as_int(duration["total_minutes"])
    # Tenths of a minute, half up, so the average stays an exact integer.
    average_x10 = (
        (total_minutes * 20 + completed_count) // (2 * completed_count) if completed_count else None
    )
    routes = store.fetch_all(
        conn,
        "SELECT r.id AS route_id, r.code AS route_code, r.name AS route_name, "
        "r.checkpoints_count AS checkpoints_count, COUNT(p.id) AS patrols, "
        "COALESCE(SUM(p.status = 'in_progress'), 0) AS in_progress, "
        "COALESCE(SUM(p.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(p.status = 'abandoned'), 0) AS abandoned "
        "FROM patrol_routes r LEFT JOIN patrols p ON p.route_id = r.id "
        "GROUP BY r.id ORDER BY r.code, r.id",
    )
    for route in routes:
        route_finished = store.as_int(route["completed"]) + store.as_int(route["abandoned"])
        route["completion_rate_basis_points"] = _rate_basis_points(
            store.as_int(route["completed"]), route_finished
        )
    return {
        "total_patrols": sum(by_status.values()),
        "by_status": by_status,
        "finished_patrols": finished,
        "completion_rate_basis_points": _rate_basis_points(by_status["completed"], finished),
        "checks_recorded": store.fetch_count(conn, "SELECT COUNT(*) FROM patrol_checks"),
        "completed_duration_minutes": total_minutes,
        "average_completed_duration_minutes_x10": average_x10,
        "by_route": routes,
    }
