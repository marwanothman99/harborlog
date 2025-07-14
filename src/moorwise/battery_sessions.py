"""Charging sessions in battery lockers: booking, lifecycle, invoicing.

Split from battery_lockers for size; locker definitions, pricing and
quotes live there, and readings and the report live in
battery_locker_reports.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate, window_common
from moorwise.battery_lockers import (
    CONNECTORS,
    MAX_SESSION_MINUTES,
    SESSION_STATUSES,
    ceil_div,
    get_locker,
    normalise_serial,
    quote_session,
    validate_battery,
)
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer


def book_session(
    conn: sqlite3.Connection,
    actor: str,
    *,
    locker_id: int,
    customer_id: int,
    battery_serial: str,
    connector: str,
    battery_wh: int,
    start_percent: int,
    target_percent: int,
    starts_at: str,
    ends_at: str,
) -> dict[str, object]:
    serial = normalise_serial(battery_serial)
    validate.require_choice(connector, "connector", CONNECTORS)
    validate_battery(battery_wh, start_percent, target_percent)
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError("invalid_interval", "ends_at must be after starts_at")
    window_minutes = int((end - start).total_seconds()) // 60
    if window_minutes > MAX_SESSION_MINUTES:
        raise ValidationError(
            "battery_session_too_long", "a charging session may run at most 24 hours"
        )
    with store.write_transaction(conn):
        locker = get_locker(conn, locker_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(
            locker, "available", "battery_locker_not_available", "battery locker", locker["code"]
        )
        if connector != locker["connector"]:
            raise ValidationError(
                "battery_connector_mismatch",
                f"battery connector {connector} does not match locker "
                f"{locker['code']} connector {locker['connector']}",
            )
        if battery_wh > store.as_int(locker["max_battery_wh"]):
            raise ValidationError(
                "battery_too_large",
                f"battery {battery_wh} Wh exceeds locker {locker['code']} "
                f"limit {locker['max_battery_wh']} Wh",
            )
        quote = quote_session(
            conn,
            locker_id=locker_id,
            connector=connector,
            battery_wh=battery_wh,
            start_percent=start_percent,
            target_percent=target_percent,
        )
        required = store.as_int(quote["required_minutes"])
        if required > window_minutes:
            raise ValidationError(
                "battery_window_too_short",
                f"charging needs {required} minutes at {locker['max_watts']} W "
                f"but the window is {window_minutes} minutes",
            )
        window_common.require_no_overlap(
            conn,
            table="battery_sessions",
            parent_key="locker_id",
            parent_id=locker_id,
            starts_at=start.strftime("%Y-%m-%dT%H:%M"),
            ends_at=end.strftime("%Y-%m-%dT%H:%M"),
            statuses=("booked", "charging"),
            code="battery_locker_occupied",
            message=f"battery locker {locker['code']} is already booked in that window",
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM battery_sessions WHERE battery_serial = ? "
            "AND status IN ('booked', 'charging') AND starts_at < ? AND ? < ends_at LIMIT 1",
            (serial, end.strftime("%Y-%m-%dT%H:%M"), start.strftime("%Y-%m-%dT%H:%M")),
            "battery_already_charging",
            f"battery {serial} already has a live session in that window",
        )
        session_id = store.insert_row(
            conn,
            "INSERT INTO battery_sessions (locker_id, customer_id, battery_serial, "
            "connector, battery_wh, start_percent, target_percent, estimated_wh, "
            "starts_at, ends_at, status, session_cents, energy_cents_per_kwh, "
            "deposit_cents, deposit_status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?, 'held', ?)",
            (
                locker_id,
                customer_id,
                serial,
                connector,
                battery_wh,
                start_percent,
                target_percent,
                store.as_int(quote["estimated_wh"]),
                start.strftime("%Y-%m-%dT%H:%M"),
                end.strftime("%Y-%m-%dT%H:%M"),
                store.as_int(locker["session_cents"]),
                store.as_int(locker["energy_cents_per_kwh"]),
                store.as_int(locker["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "battery_session",
            session_id,
            f"locker {locker['code']} battery {serial} {starts_at}..{ends_at}",
        )
    return get_session(conn, session_id)


SESSION_SELECT = (
    "SELECT s.*, l.code AS locker_code, c.name AS customer_name "
    "FROM battery_sessions s "
    "JOIN battery_lockers l ON l.id = s.locker_id "
    "JOIN customers c ON c.id = s.customer_id "
)


def get_session(conn: sqlite3.Connection, session_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, SESSION_SELECT + "WHERE s.id = ?", session_id, "session_id", "battery_session"
    )


def list_sessions(
    conn: sqlite3.Connection,
    *,
    locker_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SESSION_STATUSES))
    return store.fetch_all(
        conn,
        SESSION_SELECT + "WHERE (? = 0 OR s.locker_id = ?) AND (? = 0 OR s.customer_id = ?) "
        "AND (? = '' OR s.status = ?) ORDER BY s.starts_at, s.id LIMIT ?",
        (locker_id, locker_id, customer_id, customer_id, status, status, limit),
    )


def start_session(conn: sqlite3.Connection, actor: str, session_id: int) -> dict[str, object]:
    return window_common.transition_record(
        conn,
        actor,
        table="battery_sessions",
        record_id=session_id,
        get=get_session,
        allowed="booked",
        target="charging",
        action="start",
        code="invalid_battery_session_transition",
        label="battery session",
    )


def cancel_session(conn: sqlite3.Connection, actor: str, session_id: int) -> dict[str, object]:
    return window_common.transition_record(
        conn,
        actor,
        table="battery_sessions",
        record_id=session_id,
        get=get_session,
        allowed="booked",
        target="cancelled",
        action="cancel",
        code="invalid_battery_session_transition",
        label="battery session",
    )


def complete_session(
    conn: sqlite3.Connection,
    actor: str,
    session_id: int,
    *,
    actual_wh: int,
    final_percent: int,
) -> dict[str, object]:
    validate.require_non_negative(actual_wh, "actual_wh")
    validate.require_int_range(
        final_percent,
        0,
        100,
        "invalid_charge_percent",
        "final_percent must be a whole percentage",
        "final_percent must be between 0 and 100",
    )
    with store.write_transaction(conn):
        session = get_session(conn, session_id)
        store.require_state(
            session,
            "charging",
            "invalid_battery_session_transition",
            "battery session",
            session_id,
            "completed",
        )
        if actual_wh > store.as_int(session["battery_wh"]):
            raise ValidationError(
                "battery_energy_exceeds_capacity",
                f"delivered {actual_wh} Wh exceeds battery capacity " f"{session['battery_wh']} Wh",
            )
        if final_percent < store.as_int(session["start_percent"]):
            raise ValidationError(
                "battery_charge_went_backwards",
                f"final_percent {final_percent} is below start_percent "
                f"{session['start_percent']}",
            )
        energy_cents = ceil_div(actual_wh * store.as_int(session["energy_cents_per_kwh"]), 1000)
        total_cents = store.as_int(session["session_cents"]) + energy_cents
        conn.execute(
            "UPDATE battery_sessions SET status = 'completed', actual_wh = ?, "
            "final_percent = ?, energy_cents = ?, total_cents = ? WHERE id = ?",
            (actual_wh, final_percent, energy_cents, total_cents, session_id),
        )
        store.audit(
            conn,
            actor,
            "complete",
            "battery_session",
            session_id,
            f"{actual_wh} Wh to {final_percent}% total {total_cents} cents",
        )
    return get_session(conn, session_id)


def _settle_deposit(
    conn: sqlite3.Connection, actor: str, session_id: int, target: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        session = get_session(conn, session_id)
        if session["deposit_status"] != "held":
            raise StateError(
                "battery_deposit_settled",
                f"battery session {session_id} deposit is already {session['deposit_status']}",
            )
        if target == "forfeited" and session["status"] != "completed":
            raise StateError(
                "battery_deposit_not_forfeitable",
                f"battery session {session_id} is {session['status']}; "
                "only a completed session can forfeit its deposit",
            )
        if target == "returned" and session["status"] not in ("completed", "cancelled"):
            raise StateError(
                "battery_deposit_not_returnable",
                f"battery session {session_id} is {session['status']}; "
                "complete or cancel it before returning the deposit",
            )
        conn.execute(
            "UPDATE battery_sessions SET deposit_status = ? WHERE id = ?", (target, session_id)
        )
        store.audit(
            conn,
            actor,
            f"deposit_{target}",
            "battery_session",
            session_id,
            f"{session['deposit_cents']} cents",
        )
    return get_session(conn, session_id)


def return_deposit(conn: sqlite3.Connection, actor: str, session_id: int) -> dict[str, object]:
    return _settle_deposit(conn, actor, session_id, "returned")


def forfeit_deposit(conn: sqlite3.Connection, actor: str, session_id: int) -> dict[str, object]:
    return _settle_deposit(conn, actor, session_id, "forfeited")


def invoice_session(
    conn: sqlite3.Connection, actor: str, *, session_id: int, due_date: str
) -> dict[str, object]:
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        session = get_session(conn, session_id)
        store.require_state(
            session, "completed", "battery_session_not_completed", "battery session", session_id
        )
        store.require_not_invoiced(
            session, "battery_session_already_invoiced", "battery session", session_id
        )
        total = store.as_int(session["total_cents"])
        if total == 0:
            raise StateError(
                "no_battery_charge",
                f"battery session {session_id} has a zero total; nothing to invoice",
            )
        lines: list[tuple[str, int, int]] = []
        if store.as_int(session["session_cents"]):
            lines.append(
                (
                    f"battery locker {session['locker_code']} session",
                    1,
                    store.as_int(session["session_cents"]),
                )
            )
        if store.as_int(session["energy_cents"]):
            lines.append(
                (
                    f"charging energy {session['actual_wh']} Wh at "
                    f"{session['energy_cents_per_kwh']} cents/kWh",
                    1,
                    store.as_int(session["energy_cents"]),
                )
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(session["customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        store.mark_invoiced(
            conn, actor, "battery_sessions", session_id, store.as_int(invoice["id"])
        )
    return invoice
