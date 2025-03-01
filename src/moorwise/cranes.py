"""Harbour crane lifts: scheduled lifts of vessels by rated cranes.

A crane is registered with a rated capacity in whole tonnes and a
price snapshot basis (a base fee plus a per-tonne rate, both integer
cents). A lift books one crane for a half-open time slot
``[starts_at, starts_at + duration)`` to lift one vessel for its
owner. The declared vessel weight in kilograms must fit the crane:
a load above the rated capacity is refused whole, never split or
clamped, and the load factor is reported in floored basis points so
a lift at 99.99% of capacity never reads as a full 100%. Two live
lifts (scheduled or in progress) may not overlap on the same crane,
and a vessel may not be lifted twice at once; touching slots are
allowed and cancelling or completing frees the slot. The price is
frozen at booking as ``base + ceil(weight_kg / 1000) * per_tonne``
so repricing a crane never rewrites an accepted lift. A lift moves
scheduled -> in_progress -> completed (or scheduled -> cancelled; a
vessel already hanging from the hook cannot be cancelled), and only
a completed lift can be invoiced, exactly once, with the base fee
and the billed tonnes as separate lines. A zero-price lift has
nothing to invoice and is refused rather than billed at zero.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import jobs_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError

CRANE_STATUSES = ("available", "maintenance", "retired")
LIFT_STATUSES = ("scheduled", "in_progress", "completed", "cancelled")
MAX_DURATION_MINUTES = 12 * 60

_CRANE_SELECT = "SELECT * FROM cranes"
_LIFT_SELECT = (
    "SELECT l.*, c.code AS crane_code, c.name AS crane_name, "
    "c.capacity_tonnes AS crane_capacity_tonnes, "
    "v.name AS vessel_name, v.registration AS vessel_registration, "
    "cu.name AS customer_name FROM crane_lifts l "
    "JOIN cranes c ON c.id = l.crane_id "
    "JOIN vessels v ON v.id = l.vessel_id "
    "JOIN customers cu ON cu.id = l.customer_id"
)


def _billed_tonnes(weight_kg: int) -> int:
    return -(-weight_kg // 1000)


def _with_lift_figures(lift: dict[str, object]) -> dict[str, object]:
    weight = store.as_int(lift["vessel_weight_kg"])
    capacity_kg = store.as_int(lift["crane_capacity_tonnes"]) * 1000
    lift["billed_tonnes"] = _billed_tonnes(weight)
    lift["load_basis_points"] = weight * 10000 // capacity_kg
    lift["quote_cents"] = store.as_int(lift["base_fee_cents"]) + (
        _billed_tonnes(weight) * store.as_int(lift["per_tonne_cents"])
    )
    return lift


def add_crane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity_tonnes: int,
    base_fee_cents: int,
    per_tonne_cents: int,
) -> dict[str, object]:
    """Register a crane; codes are normalised and unique."""
    clean_code = validate.require_code(code, "code").upper()
    clean_name = validate.require_text(name, "name")
    validate.require_positive(capacity_tonnes, "capacity_tonnes")
    jobs_common.require_cents(base_fee_cents, "base_fee_cents")
    jobs_common.require_cents(per_tonne_cents, "per_tonne_cents")
    with store.write_transaction(conn):
        store.require_no_clash(
            conn,
            "SELECT id FROM cranes WHERE code = ?",
            (clean_code,),
            "duplicate_crane_code",
            f"crane code {clean_code} already exists",
        )
        crane_id = store.insert_row(
            conn,
            "INSERT INTO cranes (code, name, capacity_tonnes, base_fee_cents, "
            "per_tonne_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_name,
                capacity_tonnes,
                base_fee_cents,
                per_tonne_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "add",
            "crane",
            crane_id,
            f"{clean_code} {clean_name}, capacity {capacity_tonnes}t",
        )
    return get_crane(conn, crane_id)


def get_crane(conn: sqlite3.Connection, crane_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _CRANE_SELECT + " WHERE id = ?", crane_id, "crane_id", "crane")


def list_cranes(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CRANE_STATUSES))
    return store.fetch_all(
        conn,
        _CRANE_SELECT + " WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_crane_status(
    conn: sqlite3.Connection,
    actor: str,
    crane_id: int,
    status: str,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """Take a crane out of service only when no live lift needs it."""
    validate.require_choice(status, "status", CRANE_STATUSES)
    moment = now or datetime.now().replace(second=0, microsecond=0)
    with store.write_transaction(conn):
        crane = get_crane(conn, crane_id)
        if status != "available":
            # A crane with a vessel booked on the hook cannot vanish
            # into maintenance: the guard re-reads inside the write
            # transaction so a racing booking cannot slip past it.
            store.require_no_clash(
                conn,
                "SELECT id FROM crane_lifts WHERE crane_id = ? "
                "AND status IN ('scheduled', 'in_progress') AND ends_at > ?",
                (crane_id, moment.strftime("%Y-%m-%dT%H:%M")),
                "crane_has_live_lifts",
                f"crane {crane['code']} still has live lift {{clash}}",
            )
        conn.execute("UPDATE cranes SET status = ? WHERE id = ?", (status, crane_id))
        store.audit(conn, actor, "status", "crane", crane_id, status)
    return get_crane(conn, crane_id)


def book_lift(
    conn: sqlite3.Connection,
    actor: str,
    *,
    crane_id: int,
    vessel_id: int,
    customer_id: int,
    vessel_weight_kg: int,
    starts_at: str,
    duration_minutes: int,
) -> dict[str, object]:
    """Book a lift slot; the returned row carries the frozen quote."""
    validate.require_positive(vessel_weight_kg, "vessel_weight_kg")
    validate.require_positive(duration_minutes, "duration_minutes")
    if duration_minutes > MAX_DURATION_MINUTES:
        raise ValidationError(
            "lift_too_long",
            f"duration_minutes must be at most {MAX_DURATION_MINUTES}, got {duration_minutes}",
        )
    start = parse_datetime(starts_at, "starts_at")
    end = start + timedelta(minutes=duration_minutes)
    start_text = start.strftime("%Y-%m-%dT%H:%M")
    end_text = end.strftime("%Y-%m-%dT%H:%M")
    with store.write_transaction(conn):
        crane = get_crane(conn, crane_id)
        store.require_state(crane, "available", "crane_not_available", "crane", crane_id)
        vessel = jobs_common.require_owned_vessel(
            conn, vessel_id, customer_id, customer_first=True, mismatch_error=StateError
        )
        capacity_kg = store.as_int(crane["capacity_tonnes"]) * 1000
        if vessel_weight_kg > capacity_kg:
            raise StateError(
                "vessel_too_heavy_for_crane",
                f"vessel {vessel_id} weighs {vessel_weight_kg}kg but crane "
                f"{crane['code']} is rated {crane['capacity_tonnes']}t "
                f"({capacity_kg}kg)",
            )
        # Half-open overlap: a lift ending at 10:00 and the next
        # starting at 10:00 share the hook without clashing. Both
        # probes run inside the write transaction.
        store.require_no_clash(
            conn,
            "SELECT id FROM crane_lifts WHERE crane_id = ? "
            "AND status IN ('scheduled', 'in_progress') "
            "AND starts_at < ? AND ? < ends_at",
            (crane_id, end_text, start_text),
            "crane_slot_taken",
            f"crane {crane['code']} already has lift {{clash}} in that slot",
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM crane_lifts WHERE vessel_id = ? "
            "AND status IN ('scheduled', 'in_progress') "
            "AND starts_at < ? AND ? < ends_at",
            (vessel_id, end_text, start_text),
            "vessel_already_booked_lift",
            f"vessel {vessel_id} already has lift {{clash}} in that slot",
        )
        lift_id = store.insert_row(
            conn,
            "INSERT INTO crane_lifts (crane_id, vessel_id, customer_id, "
            "vessel_weight_kg, starts_at, ends_at, duration_minutes, status, "
            "base_fee_cents, per_tonne_cents, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, NULL, ?)",
            (
                crane_id,
                vessel_id,
                customer_id,
                vessel_weight_kg,
                start_text,
                end_text,
                duration_minutes,
                store.as_int(crane["base_fee_cents"]),
                store.as_int(crane["per_tonne_cents"]),
                store.utc_now(),
            ),
        )
        quote = store.as_int(crane["base_fee_cents"]) + (
            _billed_tonnes(vessel_weight_kg) * store.as_int(crane["per_tonne_cents"])
        )
        store.audit(
            conn,
            actor,
            "book",
            "crane_lift",
            lift_id,
            f"{crane['code']} lifting {vessel['name']} ({vessel_weight_kg}kg) "
            f"{start_text}..{end_text}, quote {quote} cents",
        )
    return get_lift(conn, lift_id)


def get_lift(conn: sqlite3.Connection, lift_id: int) -> dict[str, object]:
    found = jobs_common.get_record(conn, _LIFT_SELECT, lift_id, "lift_id", "crane_lift", alias="l")
    return _with_lift_figures(found)


def list_lifts(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    crane_id: int = 0,
    customer_id: int = 0,
    vessel_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", LIFT_STATUSES))
    for value, field in (
        (crane_id, "crane_id"),
        (customer_id, "customer_id"),
        (vessel_id, "vessel_id"),
    ):
        if value:
            validate.require_positive(value, field)
    rows = jobs_common.list_filtered(
        conn,
        _LIFT_SELECT,
        [
            ("l.status", status),
            ("l.crane_id", crane_id),
            ("l.customer_id", customer_id),
            ("l.vessel_id", vessel_id),
        ],
        "l.starts_at, l.id",
        limit,
    )
    return [_with_lift_figures(row) for row in rows]


def lift_quote(conn: sqlite3.Connection, lift_id: int) -> dict[str, object]:
    """The frozen quote for a lift: base fee plus billed tonnes."""
    lift = get_lift(conn, lift_id)
    return {
        "lift_id": store.as_int(lift["id"]),
        "crane_code": str(lift["crane_code"]),
        "vessel_weight_kg": store.as_int(lift["vessel_weight_kg"]),
        "billed_tonnes": store.as_int(lift["billed_tonnes"]),
        "load_basis_points": store.as_int(lift["load_basis_points"]),
        "base_fee_cents": store.as_int(lift["base_fee_cents"]),
        "per_tonne_cents": store.as_int(lift["per_tonne_cents"]),
        "quote_cents": store.as_int(lift["quote_cents"]),
    }


def start_lift(conn: sqlite3.Connection, actor: str, lift_id: int) -> dict[str, object]:
    """Take a scheduled lift onto the hook."""
    return jobs_common.transition(
        conn,
        actor,
        "crane_lifts",
        "crane_lift",
        lift_id,
        get_lift,
        "scheduled",
        "in_progress",
        "start",
        code="invalid_crane_lift_transition",
        detail="in_progress",
    )


def complete_lift(conn: sqlite3.Connection, actor: str, lift_id: int) -> dict[str, object]:
    """Set the vessel down; only then can the lift be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "crane_lifts",
        "crane_lift",
        lift_id,
        get_lift,
        "in_progress",
        "completed",
        "complete",
        code="invalid_crane_lift_transition",
        detail="completed",
    )


def cancel_lift(conn: sqlite3.Connection, actor: str, lift_id: int) -> dict[str, object]:
    """Cancel a scheduled lift; a vessel on the hook cannot cancel."""
    return jobs_common.transition(
        conn,
        actor,
        "crane_lifts",
        "crane_lift",
        lift_id,
        get_lift,
        "scheduled",
        "cancelled",
        "cancel",
        code="invalid_crane_lift_transition",
        detail="cancelled",
    )


def invoice_lift(
    conn: sqlite3.Connection, actor: str, lift_id: int, *, due_date: str
) -> dict[str, object]:
    """Invoice a completed lift once, base fee and tonnes apart."""
    with jobs_common.invoicing(
        conn, "crane_lift", lift_id, get_lift, due_date, "completed", "crane_lift_not_completed"
    ) as lift:
        jobs_common.require_charge(
            store.as_int(lift["quote_cents"]),
            "no_crane_lift_charge",
            f"crane_lift {lift_id} was priced at zero; there is nothing to invoice",
        )
        lines: list[tuple[str, int, int]] = []
        if store.as_int(lift["base_fee_cents"]):
            lines.append(
                (
                    f"Crane lift base fee: {lift['crane_code']} lifting "
                    f"{lift['vessel_name']} ({lift['vessel_registration']}) "
                    f"on {lift['starts_at']}",
                    1,
                    store.as_int(lift["base_fee_cents"]),
                )
            )
        if store.as_int(lift["per_tonne_cents"]):
            lines.append(
                (
                    f"Crane lift weight: {lift['billed_tonnes']}t billed "
                    f"({lift['vessel_weight_kg']}kg) by {lift['crane_code']}",
                    store.as_int(lift["billed_tonnes"]),
                    store.as_int(lift["per_tonne_cents"]),
                )
            )
        invoice = jobs_common.link_invoice(
            conn,
            actor,
            "crane_lifts",
            "crane_lift",
            lift_id,
            store.as_int(lift["customer_id"]),
            due_date,
            lines,
            audit_detail=lambda invoice_id: f"invoice {invoice_id} for {lift['quote_cents']} cents",
        )
    return invoice


def overdue_lifts(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, object]]:
    """Scheduled lifts whose slot has already ended, oldest first."""
    moment = now or datetime.now().replace(second=0, microsecond=0)
    if not isinstance(moment, datetime):
        raise ValidationError("invalid_datetime", "now must be a datetime")
    rows = store.fetch_all(
        conn,
        _LIFT_SELECT + " WHERE l.status = 'scheduled' AND l.ends_at < ? "
        "ORDER BY l.starts_at, l.id",
        (moment.strftime("%Y-%m-%dT%H:%M"),),
    )
    return [_with_lift_figures(row) for row in rows]


def crane_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Cranes and lifts by status, lifted weight, pipeline, revenue."""
    by_crane = store.fetch_all(
        conn,
        "SELECT c.code, c.capacity_tonnes, c.status, COUNT(l.id) AS lifts, "
        "COALESCE(SUM(CASE WHEN l.status = 'completed' "
        "THEN l.vessel_weight_kg END), 0) AS lifted_kg, "
        "COALESCE(SUM(CASE WHEN l.status IN ('scheduled', 'in_progress') "
        "THEN l.base_fee_cents + ((l.vessel_weight_kg + 999) / 1000) "
        "* l.per_tonne_cents END), 0) AS pipeline_quote_cents "
        "FROM cranes c LEFT JOIN crane_lifts l ON l.crane_id = c.id "
        "GROUP BY c.id ORDER BY c.code",
        (),
    )
    return {
        "cranes_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM cranes GROUP BY status", CRANE_STATUSES
        ),
        "lifts_by_status": jobs_common.status_counts(conn, "crane_lifts", LIFT_STATUSES),
        "lifted_kg": jobs_common.aggregate(
            conn,
            "crane_lifts",
            "COALESCE(SUM(vessel_weight_kg), 0)",
            "WHERE status = 'completed'",
        ),
        "pipeline_quote_cents": jobs_common.aggregate(
            conn,
            "crane_lifts",
            "COALESCE(SUM(base_fee_cents + ((vessel_weight_kg + 999) / 1000) "
            "* per_tonne_cents), 0)",
            "WHERE status IN ('scheduled', 'in_progress')",
        ),
        "invoiced_lifts": jobs_common.invoiced_count(conn, "crane_lifts"),
        "invoiced_revenue_cents": jobs_common.invoiced_revenue(conn, "crane_lifts"),
        "by_crane": by_crane,
    }
