"""Storm preparation: forecast events and per-vessel readiness actions.

A storm event moves watch -> warning -> passed (warning may drop back
to watch if the forecast weakens; either may be cancelled). While an
event is live, each vessel carries preparation actions -- haul out,
secure lines, remove canvas, relocate -- at priorities 1 (most urgent)
to 5. ``generate_actions`` seeds the standard action for every active
vessel: haul out at priority 1 for category 3+ storms, secure lines at
priority 2 below that. The ``UNIQUE(event_id, vessel_id, action)``
constraint makes generation idempotent, so re-running it after new
vessels arrive only adds the missing rows. Readiness is the share of
actions done, in basis points; skipped actions count in the total but
never as done, so skipping work cannot inflate readiness.
"""

from __future__ import annotations

import sqlite3

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_vessel
from moorwise.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from moorwise.validate import parse_date, require_choice, require_positive, require_text

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS storm_events (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    forecast_landfall TEXT NOT NULL,
    category INTEGER NOT NULL CHECK (category BETWEEN 0 AND 5),
    status TEXT NOT NULL DEFAULT 'watch'
        CHECK (status IN ('watch', 'warning', 'passed', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS storm_actions (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES storm_events(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    action TEXT NOT NULL CHECK (action IN
        ('haul_out', 'secure_lines', 'remove_canvas', 'relocate')),
    priority INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 5),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'done', 'skipped')),
    completed_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (event_id, vessel_id, action)
);
CREATE INDEX IF NOT EXISTS storm_actions_event_status
    ON storm_actions (event_id, status, priority);
"""

EVENT_STATUSES = ("watch", "warning", "passed", "cancelled")
ACTIONS = ("haul_out", "secure_lines", "remove_canvas", "relocate")
ACTION_STATUSES = ("pending", "done", "skipped")
PRIORITIES = (1, 2, 3, 4, 5)

# Forward through the forecast lifecycle, with warning -> watch for a
# weakening storm. Passed and cancelled are terminal.
_EVENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "watch": ("warning", "passed", "cancelled"),
    "warning": ("watch", "passed", "cancelled"),
    "passed": (),
    "cancelled": (),
}

_EVENT_QUERY = "SELECT * FROM storm_events WHERE id = ?"
_ACTION_QUERY = (
    "SELECT a.*, v.name AS vessel_name, v.registration AS vessel_registration, "
    "e.name AS event_name "
    "FROM storm_actions a "
    "JOIN vessels v ON v.id = a.vessel_id "
    "JOIN storm_events e ON e.id = a.event_id "
    "WHERE a.id = ?"
)


def _require_category(category: int) -> int:
    if isinstance(category, bool) or not isinstance(category, int):
        raise ValidationError("invalid_category", "category must be an integer 0..5")
    if not 0 <= category <= 5:
        raise ValidationError("invalid_category", "category must be between 0 and 5")
    return category


def _require_priority(priority: int) -> int:
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise ValidationError("invalid_priority", "priority must be an integer 1..5")
    if priority not in PRIORITIES:
        raise ValidationError("invalid_priority", "priority must be between 1 and 5")
    return priority


def _require_live_event(event: dict[str, object]) -> None:
    if event["status"] in ("passed", "cancelled"):
        raise StateError(
            "storm_event_closed",
            f"storm event {event['id']} is {event['status']}; " "preparation actions are closed",
        )


def create_event(
    conn: sqlite3.Connection,
    actor: str,
    *,
    name: str,
    forecast_landfall: str,
    category: int,
) -> dict[str, object]:
    clean_name = require_text(name, "name")
    landfall = parse_date(forecast_landfall, "forecast_landfall")
    clean_category = _require_category(category)
    with write_transaction(conn):
        cur = conn.execute(
            "INSERT INTO storm_events "
            "(name, forecast_landfall, category, status, created_at) "
            "VALUES (?, ?, ?, 'watch', ?)",
            (clean_name, landfall.isoformat(), clean_category, utc_now()),
        )
        event_id = as_int(cur.lastrowid)
        audit(conn, actor, "create", "storm_event", event_id, clean_name)
        return get_event(conn, event_id)


def get_event(conn: sqlite3.Connection, event_id: int) -> dict[str, object]:
    return fetch_one(conn, _EVENT_QUERY, event_id, "storm_event")


def list_events(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", EVENT_STATUSES)
    rows = conn.execute(
        "SELECT * FROM storm_events WHERE (? = '' OR status = ?) "
        "ORDER BY forecast_landfall, id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_event(
    conn: sqlite3.Connection, actor: str, event_id: int, status: str
) -> dict[str, object]:
    require_choice(status, "status", EVENT_STATUSES)
    with write_transaction(conn):
        event = get_event(conn, event_id)
        current = str(event["status"])
        if status not in _EVENT_TRANSITIONS[current]:
            raise StateError(
                "invalid_storm_event_transition",
                f"storm event {event_id} cannot move from {current} to {status}",
            )
        conn.execute("UPDATE storm_events SET status = ? WHERE id = ?", (status, event_id))
        audit(conn, actor, "status", "storm_event", event_id, status)
        return get_event(conn, event_id)


def add_action(
    conn: sqlite3.Connection,
    actor: str,
    *,
    event_id: int,
    vessel_id: int,
    action: str,
    priority: int,
) -> dict[str, object]:
    clean_action = require_choice(action, "action", ACTIONS)
    clean_priority = _require_priority(priority)
    with write_transaction(conn):
        event = get_event(conn, event_id)
        _require_live_event(event)
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError(
                "vessel_not_active",
                f"vessel {vessel_id} is {vessel['status']}; " "storm actions need an active vessel",
            )
        duplicate = conn.execute(
            "SELECT 1 FROM storm_actions " "WHERE event_id = ? AND vessel_id = ? AND action = ?",
            (event_id, vessel_id, clean_action),
        ).fetchone()
        if duplicate is not None:
            raise ConflictError(
                "duplicate_storm_action",
                f"vessel {vessel_id} already has a {clean_action} action "
                f"for storm event {event_id}",
            )
        cur = conn.execute(
            "INSERT INTO storm_actions "
            "(event_id, vessel_id, action, priority, status, completed_at, created_at) "
            "VALUES (?, ?, ?, ?, 'pending', NULL, ?)",
            (event_id, vessel_id, clean_action, clean_priority, utc_now()),
        )
        action_id = as_int(cur.lastrowid)
        audit(conn, actor, "add", "storm_action", action_id, clean_action)
        return get_action(conn, action_id)


def get_action(conn: sqlite3.Connection, action_id: int) -> dict[str, object]:
    return fetch_one(conn, _ACTION_QUERY, action_id, "storm_action")


def list_actions(
    conn: sqlite3.Connection,
    *,
    event_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", ACTION_STATUSES)
    rows = conn.execute(
        "SELECT a.*, v.name AS vessel_name, v.registration AS vessel_registration, "
        "e.name AS event_name "
        "FROM storm_actions a "
        "JOIN vessels v ON v.id = a.vessel_id "
        "JOIN storm_events e ON e.id = a.event_id "
        "WHERE (? = 0 OR a.event_id = ?) AND (? = '' OR a.status = ?) "
        "ORDER BY a.priority, a.id LIMIT ?",
        (event_id, event_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def _settle_action(
    conn: sqlite3.Connection, actor: str, action_id: int, status: str
) -> dict[str, object]:
    with write_transaction(conn):
        action = get_action(conn, action_id)
        if action["status"] != "pending":
            raise StateError(
                "invalid_storm_action_transition",
                f"storm action {action_id} is {action['status']}; "
                f"only a pending action can become {status}",
            )
        completed_at = utc_now() if status == "done" else None
        conn.execute(
            "UPDATE storm_actions SET status = ?, completed_at = ? WHERE id = ?",
            (status, completed_at, action_id),
        )
        audit(conn, actor, status, "storm_action", action_id, str(action["action"]))
        return get_action(conn, action_id)


def complete_action(conn: sqlite3.Connection, actor: str, action_id: int) -> dict[str, object]:
    return _settle_action(conn, actor, action_id, "done")


def skip_action(conn: sqlite3.Connection, actor: str, action_id: int) -> dict[str, object]:
    return _settle_action(conn, actor, action_id, "skipped")


def generate_actions(conn: sqlite3.Connection, actor: str, event_id: int) -> dict[str, object]:
    """Seed the standard action for every active vessel, idempotently.

    Category 3+ storms haul every vessel out at priority 1; weaker
    storms secure lines at priority 2. Vessels that already carry that
    action for the event are left untouched, so a rerun creates only
    rows for vessels added since the last run.
    """
    with write_transaction(conn):
        event = get_event(conn, event_id)
        _require_live_event(event)
        category = as_int(event["category"])
        action, priority = ("haul_out", 1) if category >= 3 else ("secure_lines", 2)
        cur = conn.execute(
            "INSERT INTO storm_actions "
            "(event_id, vessel_id, action, priority, status, completed_at, created_at) "
            "SELECT ?, v.id, ?, ?, 'pending', NULL, ? FROM vessels v "
            "WHERE v.status = 'active' AND NOT EXISTS ("
            "SELECT 1 FROM storm_actions a WHERE a.event_id = ? "
            "AND a.vessel_id = v.id AND a.action = ?)",
            (event_id, action, priority, utc_now(), event_id, action),
        )
        created = cur.rowcount
        total = as_int(
            conn.execute(
                "SELECT COUNT(*) FROM storm_actions WHERE event_id = ? AND action = ?",
                (event_id, action),
            ).fetchone()[0]
        )
        audit(
            conn,
            actor,
            "generate",
            "storm_event",
            event_id,
            f"{action} priority {priority}: {created} created",
        )
        return {
            "event_id": event_id,
            "category": category,
            "action": action,
            "priority": priority,
            "created": created,
            "total": total,
        }


def storm_readiness(conn: sqlite3.Connection, event_id: int) -> dict[str, object]:
    """Done share in basis points plus pending work by priority.

    An event with no actions is vacuously ready (10000 bp): there is
    no preparation outstanding. Skipped actions stay in the total, so
    they lower readiness instead of disappearing from it.
    """
    get_event(conn, event_id)
    row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "COALESCE(SUM(status = 'done'), 0) AS done, "
        "COALESCE(SUM(status = 'skipped'), 0) AS skipped, "
        "COALESCE(SUM(status = 'pending'), 0) AS pending "
        "FROM storm_actions WHERE event_id = ?",
        (event_id,),
    ).fetchone()
    total = as_int(row["total"])
    done = as_int(row["done"])
    pending_rows = conn.execute(
        "SELECT priority, COUNT(*) AS pending FROM storm_actions "
        "WHERE event_id = ? AND status = 'pending' GROUP BY priority",
        (event_id,),
    ).fetchall()
    pending_by_priority = {str(priority): 0 for priority in PRIORITIES}
    for pending_row in pending_rows:
        pending_by_priority[str(as_int(pending_row["priority"]))] = as_int(pending_row["pending"])
    return {
        "event_id": event_id,
        "total_actions": total,
        "done_actions": done,
        "skipped_actions": as_int(row["skipped"]),
        "pending_actions": as_int(row["pending"]),
        "readiness_basis_points": done * 10000 // total if total else 10000,
        "pending_by_priority": pending_by_priority,
    }


def storm_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Every event with its readiness, soonest landfall first."""
    events: list[dict[str, object]] = []
    live_events = 0
    pending_actions = 0
    for event in list_events(conn):
        readiness = storm_readiness(conn, as_int(event["id"]))
        events.append({**event, "readiness": readiness})
        if event["status"] in ("watch", "warning"):
            live_events += 1
            pending_actions += as_int(readiness["pending_actions"])
    return {
        "events": events,
        "live_events": live_events,
        "pending_actions": pending_actions,
    }
