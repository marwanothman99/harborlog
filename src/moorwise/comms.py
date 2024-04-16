"""Customer communications log and contact preferences.

This records conversations the marina office has already had -- an email
sent, a call taken, a letter posted. Nothing here sends anything: there
is no mail or SMS integration, and pretending otherwise would make the
log lie about what the customer actually received.

A logged communication starts ``open`` and stays open until someone marks
it ``done``; an optional ``follow_up_on`` date is what makes it appear in
``due_follow_ups``. A follow-up cannot predate the conversation itself.

Contact preferences are opt-in by construction: a customer with no
preference row is reported explicitly as the default (email, marketing
opted out), never silently treated as having consented.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone

from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer
from moorwise.store import audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import parse_date, require_choice, require_positive, require_text

CHANNELS = ("email", "sms", "phone", "in_person", "letter")
DIRECTIONS = ("inbound", "outbound")
COMM_STATUSES = ("open", "done")

DEFAULT_CHANNEL = "email"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS comms (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    channel TEXT NOT NULL CHECK (channel IN
        ('email', 'sms', 'phone', 'in_person', 'letter')),
    direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    subject TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    occurred_at TEXT NOT NULL,
    follow_up_on TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'done')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comm_preferences (
    customer_id INTEGER PRIMARY KEY REFERENCES customers(id),
    preferred_channel TEXT NOT NULL DEFAULT 'email'
        CHECK (preferred_channel IN
            ('email', 'sms', 'phone', 'in_person', 'letter')),
    marketing_opt_in INTEGER NOT NULL DEFAULT 0
        CHECK (marketing_opt_in IN (0, 1)),
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS comms_customer_occurred
    ON comms (customer_id, occurred_at);
CREATE INDEX IF NOT EXISTS comms_status_follow_up
    ON comms (status, follow_up_on);
"""

_SELECT = (
    "SELECT c.*, cu.name AS customer_name FROM comms c "
    "JOIN customers cu ON cu.id = c.customer_id "
)

_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _require_day(value: date, field: str) -> date:
    # datetime is a date subclass; a timestamp where a day is meant would
    # silently compare against the wrong boundary.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValidationError("invalid_date", f"{field} must be a date")
    return value


def log_comm(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    channel: str,
    direction: str,
    subject: str,
    body: str = "",
    occurred_at: str = "",
    follow_up_on: str = "",
) -> dict[str, object]:
    """Log one conversation; ``occurred_at`` defaults to the current minute."""
    clean_channel = require_choice(channel, "channel", CHANNELS)
    clean_direction = require_choice(direction, "direction", DIRECTIONS)
    clean_subject = require_text(subject, "subject")
    clean_body = require_text(body, "body", max_length=5000) if body.strip() else ""
    if occurred_at:
        occurred = parse_datetime(occurred_at, "occurred_at")
    else:
        occurred = datetime.now(timezone.utc).replace(tzinfo=None)
    follow_up: str | None = None
    if follow_up_on:
        follow_up_day = parse_date(follow_up_on, "follow_up_on")
        if follow_up_day < occurred.date():
            raise ValidationError(
                "follow_up_before_occurred",
                "follow_up_on cannot be before the communication occurred",
            )
        follow_up = follow_up_day.isoformat()
    with write_transaction(conn):
        get_customer(conn, require_positive(customer_id, "customer_id"))
        cur = conn.execute(
            "INSERT INTO comms (customer_id, channel, direction, subject, body, "
            "occurred_at, follow_up_on, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                customer_id,
                clean_channel,
                clean_direction,
                clean_subject,
                clean_body,
                occurred.strftime(_DATETIME_FORMAT),
                follow_up,
                utc_now(),
            ),
        )
        comm_id = int(cur.lastrowid or 0)
        audit(conn, actor, "log", "comm", comm_id, f"{clean_direction}/{clean_channel}")
    return get_comm(conn, comm_id)


def get_comm(conn: sqlite3.Connection, comm_id: int) -> dict[str, object]:
    """One logged communication with the customer's name."""
    return fetch_one(conn, _SELECT + "WHERE c.id = ?", require_positive(comm_id, "comm_id"), "comm")


def list_comms(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    channel: str = "",
    direction: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Communications, most recent first, optionally filtered."""
    require_positive(limit, "limit")
    clauses: list[str] = []
    params: list[object] = []
    if customer_id:
        clauses.append("c.customer_id = ?")
        params.append(require_positive(customer_id, "customer_id"))
    if status:
        clauses.append("c.status = ?")
        params.append(require_choice(status, "status", COMM_STATUSES))
    if channel:
        clauses.append("c.channel = ?")
        params.append(require_choice(channel, "channel", CHANNELS))
    if direction:
        clauses.append("c.direction = ?")
        params.append(require_choice(direction, "direction", DIRECTIONS))
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    rows = conn.execute(
        _SELECT + where + "ORDER BY c.occurred_at DESC, c.id DESC LIMIT ?",
        (*params, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def mark_done(conn: sqlite3.Connection, actor: str, comm_id: int) -> dict[str, object]:
    """Close an open communication; a done one stays done."""
    with write_transaction(conn):
        comm = get_comm(conn, comm_id)
        if comm["status"] != "open":
            raise StateError("comm_already_done", f"comm {comm_id} is already done")
        conn.execute("UPDATE comms SET status = 'done' WHERE id = ?", (comm_id,))
        audit(conn, actor, "done", "comm", comm_id)
    return get_comm(conn, comm_id)


def due_follow_ups(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Open follow-ups due on or before ``today``, oldest due first.

    A follow-up due exactly today is due; one already marked done never
    appears, however overdue it was.
    """
    day = _require_day(today, "today")
    rows = conn.execute(
        _SELECT + "WHERE c.status = 'open' AND c.follow_up_on IS NOT NULL "
        "AND c.follow_up_on <= ? ORDER BY c.follow_up_on, c.id",
        (day.isoformat(),),
    ).fetchall()
    return rows_to_dicts(rows)


def set_preference(
    conn: sqlite3.Connection,
    actor: str,
    customer_id: int,
    *,
    preferred_channel: str,
    marketing_opt_in: bool,
) -> dict[str, object]:
    """Record a customer's contact preference, replacing any previous one."""
    clean_channel = require_choice(preferred_channel, "preferred_channel", CHANNELS)
    if not isinstance(marketing_opt_in, bool):
        raise ValidationError("invalid_opt_in", "marketing_opt_in must be a boolean")
    with write_transaction(conn):
        get_customer(conn, require_positive(customer_id, "customer_id"))
        conn.execute(
            "INSERT INTO comm_preferences "
            "(customer_id, preferred_channel, marketing_opt_in, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(customer_id) DO UPDATE SET "
            "preferred_channel = excluded.preferred_channel, "
            "marketing_opt_in = excluded.marketing_opt_in, "
            "updated_at = excluded.updated_at",
            (customer_id, clean_channel, int(marketing_opt_in), utc_now()),
        )
        audit(
            conn,
            actor,
            "set_preference",
            "comm_preference",
            customer_id,
            f"{clean_channel}/{'opted_in' if marketing_opt_in else 'opted_out'}",
        )
    return get_preference(conn, customer_id)


def get_preference(conn: sqlite3.Connection, customer_id: int) -> dict[str, object]:
    """A customer's preference, or the explicit default when none is recorded.

    The default is email with marketing opted out, flagged ``is_default``
    so callers never mistake absence of a row for consent.
    """
    get_customer(conn, require_positive(customer_id, "customer_id"))
    row = conn.execute(
        "SELECT * FROM comm_preferences WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    if row is None:
        return {
            "customer_id": customer_id,
            "preferred_channel": DEFAULT_CHANNEL,
            "marketing_opt_in": False,
            "updated_at": None,
            "is_default": True,
        }
    preference = dict(row)
    preference["marketing_opt_in"] = bool(preference["marketing_opt_in"])
    preference["is_default"] = False
    return preference


def comms_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Counts by channel/direction/status and follow-up pressure.

    ``overdue_follow_ups`` counts open follow-ups due strictly before
    ``today`` (due today is due, not overdue); ``open_follow_ups`` counts
    every open communication carrying a follow-up date, future ones
    included.
    """
    day = _require_day(today, "today") if today is not None else date.today()

    def counts(column: str, keys: tuple[str, ...]) -> dict[str, int]:
        # Column names come only from the literals below, never from input.
        result = {key: 0 for key in keys}
        for row in conn.execute(
            f"SELECT {column} AS k, COUNT(*) AS n FROM comms GROUP BY {column}"  # noqa: S608
        ):
            result[str(row["k"])] = int(row["n"])
        return result

    by_status = counts("status", COMM_STATUSES)
    follow_ups = conn.execute(
        "SELECT COUNT(*) AS open_n, "
        "COALESCE(SUM(follow_up_on < ?), 0) AS overdue_n "
        "FROM comms WHERE status = 'open' AND follow_up_on IS NOT NULL",
        (day.isoformat(),),
    ).fetchone()
    preferences = conn.execute(
        "SELECT COUNT(*) AS recorded, "
        "COALESCE(SUM(marketing_opt_in), 0) AS opted_in FROM comm_preferences"
    ).fetchone()
    return {
        "total": sum(by_status.values()),
        "by_channel": counts("channel", CHANNELS),
        "by_direction": counts("direction", DIRECTIONS),
        "by_status": by_status,
        "open_follow_ups": int(follow_ups["open_n"]),
        "overdue_follow_ups": int(follow_ups["overdue_n"]),
        "preferences_recorded": int(preferences["recorded"]),
        "marketing_opt_ins": int(preferences["opted_in"]),
    }
