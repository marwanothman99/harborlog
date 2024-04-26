"""Guest and vehicle access passes for the marina gate.

A pass is valid for an inclusive date window of at most 30 days. The
office rules that keep the gate list honest live here: a customer may
hold at most five active passes overlapping any one window, and one
vehicle plate may hold only one active pass at a time.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise import store, validate
from moorwise.errors import ConflictError, ValidationError
from moorwise.registry import get_customer

PASS_KINDS = ("guest", "vehicle")
PASS_STATUSES = ("active", "revoked")
MAX_WINDOW_DAYS = 30
MAX_ACTIVE_PER_CUSTOMER = 5
EXPIRING_SOON_DAYS = 7

_SELECT = (
    "SELECT p.*, c.name AS customer_name FROM access_passes p "
    "JOIN customers c ON c.id = p.customer_id"
)


def _normalise_plate(plate: str, kind: str) -> str:
    """Plates compare equal regardless of case or spacing at the gate."""
    normalised = "".join(plate.split()).upper()
    if kind == "vehicle":
        if not normalised:
            raise ValidationError("plate_required", "a vehicle pass requires a plate")
        if len(normalised) > 16:
            raise ValidationError("plate_too_long", "plate must be at most 16 characters")
        return normalised
    if normalised:
        raise ValidationError("plate_not_allowed_for_guest", "a guest pass must not carry a plate")
    return ""


def issue_pass(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    holder_name: str,
    kind: str,
    plate: str = "",
    valid_from: str,
    valid_to: str,
) -> dict[str, object]:
    clean_holder = validate.require_text(holder_name, "holder_name")
    clean_kind = validate.require_choice(kind, "kind", PASS_KINDS)
    clean_plate = _normalise_plate(plate, clean_kind)
    start = validate.parse_date(valid_from, "valid_from")
    end = validate.parse_date(valid_to, "valid_to")
    if end < start:
        raise ValidationError(
            "invalid_pass_window",
            f"valid_to {end.isoformat()} is before valid_from {start.isoformat()}",
        )
    # The window is inclusive at both ends: a same-day pass is one day.
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise ValidationError(
            "pass_window_too_long",
            f"a pass may cover at most {MAX_WINDOW_DAYS} days " f"(got {(end - start).days + 1})",
        )
    with store.write_transaction(conn):
        # Re-read inside the lock so the counts below cannot race another
        # issue for the same customer or plate.
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        overlapping = store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM access_passes WHERE customer_id = ? "
            "AND status = 'active' AND valid_from <= ? AND valid_to >= ?",
            (customer_id, end.isoformat(), start.isoformat()),
        )
        if overlapping >= MAX_ACTIVE_PER_CUSTOMER:
            raise ConflictError(
                "pass_limit_reached",
                f"customer {customer_id} already holds "
                f"{MAX_ACTIVE_PER_CUSTOMER} active passes overlapping "
                f"{start.isoformat()}..{end.isoformat()}",
            )
        if clean_plate:
            store.require_no_clash(
                conn,
                "SELECT id FROM access_passes WHERE plate = ? "
                "AND status = 'active' AND valid_from <= ? AND valid_to >= ?",
                (clean_plate, end.isoformat(), start.isoformat()),
                "plate_already_passed",
                f"plate {clean_plate} already holds active pass {{clash}} "
                "overlapping this window",
            )
        pass_id = store.insert_row(
            conn,
            "INSERT INTO access_passes (customer_id, holder_name, kind, plate, "
            "valid_from, valid_to, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                customer_id,
                clean_holder,
                clean_kind,
                clean_plate,
                start.isoformat(),
                end.isoformat(),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "issue",
            "access_pass",
            pass_id,
            f"{clean_kind} {clean_plate or clean_holder} "
            f"{start.isoformat()}..{end.isoformat()}",
        )
    return get_pass(conn, pass_id)


def get_pass(conn: sqlite3.Connection, pass_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, f"{_SELECT} WHERE p.id = ?", pass_id, "pass_id", "access_pass")


def list_passes(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    if customer_id:
        validate.require_positive(customer_id, "customer_id")
    store.require_list_options(limit, (status, "status", PASS_STATUSES))
    return store.fetch_all(
        conn,
        f"{_SELECT} WHERE (? = 0 OR p.customer_id = ?) "
        "AND (? = '' OR p.status = ?) ORDER BY p.valid_from, p.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    )


def revoke_pass(conn: sqlite3.Connection, actor: str, pass_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_pass(conn, pass_id)
        store.require_state(
            current, "active", "invalid_pass_transition", "pass", pass_id, "revoked"
        )
        store.set_status(
            conn, actor, "access_passes", pass_id, "revoked", action="revoke", detail=""
        )
    return get_pass(conn, pass_id)


def check_pass(conn: sqlite3.Connection, *, pass_id: int, on_date: str) -> dict[str, object]:
    """Answer the gate question for one pass on one date, with the reason."""
    day = validate.parse_date(on_date, "on_date")
    found = get_pass(conn, pass_id)
    if found["status"] == "revoked":
        valid, reason = False, "revoked"
    elif day.isoformat() < str(found["valid_from"]):
        valid, reason = False, "not_yet_started"
    elif day.isoformat() > str(found["valid_to"]):
        valid, reason = False, "expired"
    else:
        valid, reason = True, "valid"
    return {"pass_id": pass_id, "on_date": day.isoformat(), "valid": valid, "reason": reason}


def passes_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Passes live today by kind, plus those expiring within a week."""
    horizon = (today + timedelta(days=EXPIRING_SOON_DAYS)).isoformat()
    counts = store.grouped_counts(
        conn,
        "SELECT kind, COUNT(*) FROM access_passes WHERE status = 'active' "
        "AND valid_from <= ? AND valid_to >= ? GROUP BY kind",
        PASS_KINDS,
        (today.isoformat(), today.isoformat()),
    )
    expiring = store.fetch_all(
        conn,
        f"{_SELECT} WHERE p.status = 'active' AND p.valid_to >= ? "
        "AND p.valid_to <= ? ORDER BY p.valid_to, p.id",
        (today.isoformat(), horizon),
    )
    return {
        "as_of": today.isoformat(),
        "active_today": {**counts, "total": counts["guest"] + counts["vehicle"]},
        "expiring_within_7_days": expiring,
    }
