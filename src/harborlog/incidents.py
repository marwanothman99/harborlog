"""Security and safety incidents around the marina.

An incident is reported ``open``, may move to ``investigating``, and is
``resolved`` only with a written resolution; ``closed`` is terminal and
accepts no further notes. Reopening a resolved incident back to
``investigating`` clears ``resolved_at`` so resolution-time reporting
never counts an incident that is live again. A critical incident still
unresolved (open or investigating) more than 24 hours after it was
reported is overdue: the marina office should already have acted.

Timestamps are naive UTC in the strict ``YYYY-MM-DDTHH:MM`` form used by
crew shifts, so text ordering is chronological ordering.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from harborlog import store, validate
from harborlog.crew import parse_datetime
from harborlog.errors import StateError, ValidationError
from harborlog.registry import get_berth, get_vessel

INCIDENT_KINDS = ("theft", "damage", "safety", "pollution", "trespass", "other")
SEVERITIES = ("low", "medium", "high", "critical")
INCIDENT_STATUSES = ("open", "investigating", "resolved", "closed")
UNRESOLVED_STATUSES = ("open", "investigating")

# Closed is terminal; resolved may reopen to investigating, which clears
# resolved_at. Nothing jumps straight from open/investigating to closed:
# an incident is closed only after a resolution has been recorded.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("investigating", "resolved"),
    "investigating": ("open", "resolved"),
    "resolved": ("investigating", "closed"),
    "closed": (),
}

CRITICAL_OVERDUE_AFTER = timedelta(hours=24)
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"

_SELECT = (
    "SELECT i.*, b.code AS berth_code, v.name AS vessel_name "
    "FROM incidents i "
    "LEFT JOIN berths b ON b.id = i.berth_id "
    "LEFT JOIN vessels v ON v.id = i.vessel_id "
)


def _format(moment: datetime) -> str:
    return moment.strftime(_DATETIME_FORMAT)


def _require_now(now: datetime) -> datetime:
    if not isinstance(now, datetime):
        raise ValidationError("invalid_datetime", "now must be a datetime")
    if now.tzinfo is not None:
        raise ValidationError("invalid_datetime", "now must be naive UTC, without a timezone")
    return now


def report_incident(
    conn: sqlite3.Connection,
    actor: str,
    *,
    kind: str,
    severity: str,
    title: str,
    description: str = "",
    berth_id: int = 0,
    vessel_id: int = 0,
    reported_at: str = "",
) -> dict[str, object]:
    """Report an incident; ``reported_at`` defaults to the current minute."""
    clean_kind = validate.require_choice(kind, "kind", INCIDENT_KINDS)
    clean_severity = validate.require_choice(severity, "severity", SEVERITIES)
    clean_title = validate.require_text(title, "title")
    clean_description = (
        validate.require_text(description, "description", max_length=2000)
        if description.strip()
        else ""
    )
    if reported_at:
        reported = _format(parse_datetime(reported_at, "reported_at"))
    else:
        reported = _format(datetime.now(timezone.utc).replace(tzinfo=None))
    with store.write_transaction(conn):
        if berth_id:
            get_berth(conn, validate.require_positive(berth_id, "berth_id"))
        if vessel_id:
            get_vessel(conn, validate.require_positive(vessel_id, "vessel_id"))
        incident_id = store.insert_row(
            conn,
            "INSERT INTO incidents (kind, severity, title, description, "
            "berth_id, vessel_id, reported_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_kind,
                clean_severity,
                clean_title,
                clean_description,
                berth_id or None,
                vessel_id or None,
                reported,
                store.utc_now(),
            ),
        )
        store.audit(
            conn, actor, "report", "incident", incident_id, f"{clean_kind}/{clean_severity}"
        )
    return get_incident(conn, incident_id)


def get_incident(conn: sqlite3.Connection, incident_id: int) -> dict[str, object]:
    """One incident with its berth/vessel names and notes, oldest first."""
    incident = store.fetch_by_id(
        conn, _SELECT + "WHERE i.id = ?", incident_id, "incident_id", "incident"
    )
    incident["notes"] = list_notes(conn, incident_id)
    return incident


def list_incidents(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    severity: str = "",
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Incidents, most severe first, then oldest report first."""
    store.require_list_options(
        limit,
        (status, "status", INCIDENT_STATUSES),
        (severity, "severity", SEVERITIES),
        (kind, "kind", INCIDENT_KINDS),
    )
    clauses: list[str] = []
    params: list[object] = []
    if status:
        clauses.append("i.status = ?")
        params.append(status)
    if severity:
        clauses.append("i.severity = ?")
        params.append(severity)
    if kind:
        clauses.append("i.kind = ?")
        params.append(kind)
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    return store.fetch_all(
        conn,
        _SELECT + where + "ORDER BY CASE i.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
        "WHEN 'medium' THEN 2 ELSE 3 END, i.reported_at, i.id LIMIT ?",
        (*params, limit),
    )


def transition_incident(
    conn: sqlite3.Connection,
    actor: str,
    incident_id: int,
    status: str,
    *,
    resolution: str = "",
    now: datetime | None = None,
) -> dict[str, object]:
    """Move an incident along the state machine.

    Resolving requires a non-blank ``resolution`` and stamps
    ``resolved_at`` (``now``, injectable for tests). Reopening a resolved
    incident clears both, so the record never claims a live incident was
    resolved.
    """
    target = validate.require_choice(status, "status", INCIDENT_STATUSES)
    moment = (
        _require_now(now) if now is not None else datetime.now(timezone.utc).replace(tzinfo=None)
    )
    clean_resolution = resolution.strip()
    if target == "resolved" and not clean_resolution:
        raise ValidationError("resolution_required", "resolving an incident requires a resolution")
    if clean_resolution:
        clean_resolution = validate.require_text(clean_resolution, "resolution", max_length=2000)
    with store.write_transaction(conn):
        incident = get_incident(conn, incident_id)
        current = str(incident["status"])
        if target not in TRANSITIONS[current]:
            raise StateError(
                "invalid_incident_transition",
                f"incident {incident_id} cannot move from {current} to {target}",
            )
        if target == "resolved":
            if _format(moment) < str(incident["reported_at"]):
                raise ValidationError(
                    "resolved_before_reported",
                    "an incident cannot be resolved before it was reported",
                )
            conn.execute(
                "UPDATE incidents SET status = ?, resolution = ?, resolved_at = ? " "WHERE id = ?",
                (target, clean_resolution, _format(moment), incident_id),
            )
        elif current == "resolved" and target == "investigating":
            conn.execute(
                "UPDATE incidents SET status = ?, resolution = NULL, "
                "resolved_at = NULL WHERE id = ?",
                (target, incident_id),
            )
        else:
            store.set_status(
                conn,
                actor,
                "incidents",
                incident_id,
                target,
                action="transition",
                detail=f"{current}->{target}",
            )
            return get_incident(conn, incident_id)
        store.audit(conn, actor, "transition", "incident", incident_id, f"{current}->{target}")
    return get_incident(conn, incident_id)


def add_note(
    conn: sqlite3.Connection, actor: str, incident_id: int, note: str
) -> dict[str, object]:
    """Append a note; a closed incident's record is final."""
    clean_note = validate.require_text(note, "note", max_length=2000)
    with store.write_transaction(conn):
        incident = get_incident(conn, incident_id)
        store.require_state(
            incident,
            ("open", "investigating", "resolved"),
            "incident_closed",
            "incident",
            incident_id,
        )
        note_id = store.insert_row(
            conn,
            "INSERT INTO incident_notes (incident_id, note, created_at) VALUES (?, ?, ?)",
            (incident_id, clean_note, store.utc_now()),
        )
        store.audit(conn, actor, "note", "incident", incident_id, f"note {note_id}")
        row = store.fetch_one(
            conn, "SELECT * FROM incident_notes WHERE id = ?", note_id, "incident_note"
        )
    return row


def list_notes(conn: sqlite3.Connection, incident_id: int) -> list[dict[str, object]]:
    store.fetch_by_id(
        conn, "SELECT id FROM incidents WHERE id = ?", incident_id, "incident_id", "incident"
    )
    return store.fetch_all(
        conn,
        "SELECT * FROM incident_notes WHERE incident_id = ? ORDER BY id",
        (incident_id,),
    )


def open_incidents_by_severity(conn: sqlite3.Connection) -> dict[str, object]:
    """Unresolved (open or investigating) counts per severity, zero-filled."""
    grouped = store.grouped_counts(
        conn,
        "SELECT severity, COUNT(*) FROM incidents "
        "WHERE status IN ('open', 'investigating') GROUP BY severity",
        SEVERITIES,
    )
    counts: dict[str, object] = {**grouped, "total": sum(grouped.values())}
    return counts


def overdue_critical(conn: sqlite3.Connection, now: datetime) -> list[dict[str, object]]:
    """Critical incidents unresolved more than 24 hours after reporting.

    Exactly 24 hours is not yet overdue. Each row gains ``age_hours``.
    """
    moment = _require_now(now)
    cutoff = _format(moment - CRITICAL_OVERDUE_AFTER)
    rows = store.fetch_all(
        conn,
        _SELECT + "WHERE i.severity = 'critical' "
        "AND i.status IN ('open', 'investigating') AND i.reported_at < ? "
        "ORDER BY i.reported_at, i.id",
        (cutoff,),
    )
    overdue: list[dict[str, object]] = []
    for row in rows:
        reported = parse_datetime(str(row["reported_at"]), "reported_at")
        row["age_hours"] = (moment - reported).total_seconds() / 3600
        overdue.append(row)
    return overdue


def incidents_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Counts by status/kind/severity and mean time to resolution.

    ``average_resolution_days`` covers resolved and closed incidents that
    carry a ``resolved_at`` stamp; it is ``None`` when none do, never a
    fabricated zero.
    """
    moment = (
        _require_now(now) if now is not None else datetime.now(timezone.utc).replace(tzinfo=None)
    )

    def counts(column: str, keys: tuple[str, ...]) -> dict[str, int]:
        # Column names come only from the literals below, never from input.
        return store.grouped_counts(
            conn,
            f"SELECT {column}, COUNT(*) FROM incidents GROUP BY {column}",  # noqa: S608
            keys,
        )

    by_status = counts("status", INCIDENT_STATUSES)
    resolved = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS n, "
        "AVG(julianday(resolved_at) - julianday(reported_at)) AS avg_days "
        "FROM incidents WHERE status IN ('resolved', 'closed') "
        "AND resolved_at IS NOT NULL",
    )[0]
    average = resolved["avg_days"]
    return {
        "total": sum(by_status.values()),
        "by_status": by_status,
        "by_kind": counts("kind", INCIDENT_KINDS),
        "by_severity": counts("severity", SEVERITIES),
        "unresolved_by_severity": open_incidents_by_severity(conn),
        "resolved_count": store.as_int(resolved["n"]),
        "average_resolution_days": (float(average) if isinstance(average, int | float) else None),
        "overdue_critical": len(overdue_critical(conn, moment)),
    }
