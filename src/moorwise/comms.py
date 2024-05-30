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

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer

CHANNELS = ("email", "sms", "phone", "in_person", "letter")
DIRECTIONS = ("inbound", "outbound")
COMM_STATUSES = ("open", "done")

DEFAULT_CHANNEL = "email"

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
    clean_channel = validate.require_choice(channel, "channel", CHANNELS)
    clean_direction = validate.require_choice(direction, "direction", DIRECTIONS)
    clean_subject = validate.require_text(subject, "subject")
    clean_body = validate.require_text(body, "body", max_length=5000) if body.strip() else ""
    if occurred_at:
        occurred = parse_datetime(occurred_at, "occurred_at")
    else:
        occurred = datetime.now(timezone.utc).replace(tzinfo=None)
    follow_up: str | None = None
    if follow_up_on:
        follow_up_day = validate.parse_date(follow_up_on, "follow_up_on")
        if follow_up_day < occurred.date():
            raise ValidationError(
                "follow_up_before_occurred",
                "follow_up_on cannot be before the communication occurred",
            )
        follow_up = follow_up_day.isoformat()
    with store.write_transaction(conn):
        get_customer(conn, validate.require_positive(customer_id, "customer_id"))
        comm_id = store.insert_row(
            conn,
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
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "log", "comm", comm_id, f"{clean_direction}/{clean_channel}")
    return get_comm(conn, comm_id)


def get_comm(conn: sqlite3.Connection, comm_id: int) -> dict[str, object]:
    """One logged communication with the customer's name."""
    return store.fetch_by_id(conn, _SELECT + "WHERE c.id = ?", comm_id, "comm_id", "comm")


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
    store.require_list_options(
        limit,
        (status, "status", COMM_STATUSES),
        (channel, "channel", CHANNELS),
        (direction, "direction", DIRECTIONS),
    )
    if customer_id:
        validate.require_positive(customer_id, "customer_id")
    return store.fetch_all(
        conn,
        _SELECT + "WHERE (? = 0 OR c.customer_id = ?) AND (? = '' OR c.status = ?) "
        "AND (? = '' OR c.channel = ?) AND (? = '' OR c.direction = ?) "
        "ORDER BY c.occurred_at DESC, c.id DESC LIMIT ?",
        (
            customer_id,
            customer_id,
            status,
            status,
            channel,
            channel,
            direction,
            direction,
            limit,
        ),
    )


def mark_done(conn: sqlite3.Connection, actor: str, comm_id: int) -> dict[str, object]:
    """Close an open communication; a done one stays done."""
    with store.write_transaction(conn):
        comm = get_comm(conn, comm_id)
        if comm["status"] != "open":
            raise StateError("comm_already_done", f"comm {comm_id} is already done")
        store.set_status(conn, actor, "comms", comm_id, "done", action="done", detail="")
    return get_comm(conn, comm_id)


def due_follow_ups(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Open follow-ups due on or before ``today``, oldest due first.

    A follow-up due exactly today is due; one already marked done never
    appears, however overdue it was.
    """
    day = _require_day(today, "today")
    return store.fetch_all(
        conn,
        _SELECT + "WHERE c.status = 'open' AND c.follow_up_on IS NOT NULL "
        "AND c.follow_up_on <= ? ORDER BY c.follow_up_on, c.id",
        (day.isoformat(),),
    )


def set_preference(
    conn: sqlite3.Connection,
    actor: str,
    customer_id: int,
    *,
    preferred_channel: str,
    marketing_opt_in: bool,
) -> dict[str, object]:
    """Record a customer's contact preference, replacing any previous one."""
    clean_channel = validate.require_choice(preferred_channel, "preferred_channel", CHANNELS)
    if not isinstance(marketing_opt_in, bool):
        raise ValidationError("invalid_opt_in", "marketing_opt_in must be a boolean")
    with store.write_transaction(conn):
        get_customer(conn, validate.require_positive(customer_id, "customer_id"))
        conn.execute(
            "INSERT INTO comm_preferences "
            "(customer_id, preferred_channel, marketing_opt_in, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(customer_id) DO UPDATE SET "
            "preferred_channel = excluded.preferred_channel, "
            "marketing_opt_in = excluded.marketing_opt_in, "
            "updated_at = excluded.updated_at",
            (customer_id, clean_channel, int(marketing_opt_in), store.utc_now()),
        )
        store.audit(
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
    get_customer(conn, validate.require_positive(customer_id, "customer_id"))
    row = store.fetch_first(
        conn, "SELECT * FROM comm_preferences WHERE customer_id = ?", (customer_id,)
    )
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

    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM comms GROUP BY status", COMM_STATUSES
    )
    follow_ups = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS open_n, "
        "COALESCE(SUM(follow_up_on < ?), 0) AS overdue_n "
        "FROM comms WHERE status = 'open' AND follow_up_on IS NOT NULL",
        (day.isoformat(),),
    )[0]
    preferences = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS recorded, "
        "COALESCE(SUM(marketing_opt_in), 0) AS opted_in FROM comm_preferences",
    )[0]
    return {
        "total": sum(by_status.values()),
        "by_channel": store.grouped_counts(
            conn, "SELECT channel, COUNT(*) FROM comms GROUP BY channel", CHANNELS
        ),
        "by_direction": store.grouped_counts(
            conn, "SELECT direction, COUNT(*) FROM comms GROUP BY direction", DIRECTIONS
        ),
        "by_status": by_status,
        "open_follow_ups": store.as_int(follow_ups["open_n"]),
        "overdue_follow_ups": store.as_int(follow_ups["overdue_n"]),
        "preferences_recorded": store.as_int(preferences["recorded"]),
        "marketing_opt_ins": store.as_int(preferences["opted_in"]),
    }
