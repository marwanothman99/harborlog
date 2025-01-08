"""Laundry room: washers, dryers, and per-cycle billing.

A cycle occupies its machine for the half-open window
``[started_at, ends_at)``, where ``ends_at`` is the start plus the
machine's cycle length and the price is snapshotted at start, so
repricing a machine never rewrites a cycle already run. Only a
``running`` cycle holds the machine: completing one manually (the load
finished early) or cancelling it frees the machine at once, and a cycle
starting the minute another ends never clashes.

Cycles finish two ways: ``complete_due_cycles`` sweeps every running
cycle whose window has ended, and ``complete_cycle`` records a manual
finish at any time. Billing is batched per customer: every done,
uninvoiced cycle goes onto one draft invoice, grouped by machine, and
is linked to it so no cycle is ever billed twice."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import hire_common, store, validate
from moorwise.billing import create_invoice
from moorwise.errors import StateError
from moorwise.registry import get_customer

MACHINE_KINDS = ("washer", "dryer")
MACHINE_STATUSES = ("available", "maintenance", "retired")
CYCLE_STATUSES = ("running", "done", "cancelled")
_SPEC = hire_common.FleetSpec(
    "machines",
    "machine",
    "laundry_cycles",
    "laundry_cycle",
    "machine_id",
    start_column="started_at",
)
_CYCLE_SELECT = (
    "SELECT cy.*, m.code AS machine_code, m.kind AS machine_kind, "
    "c.name AS customer_name FROM laundry_cycles cy "
    "JOIN machines m ON m.id = cy.machine_id "
    "JOIN customers c ON c.id = cy.customer_id "
)


def create_machine(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    kind: str,
    price_cents: int,
    cycle_minutes: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_choice(kind, "kind", MACHINE_KINDS)
    validate.require_non_negative(price_cents, "price_cents")
    validate.require_positive(cycle_minutes, "cycle_minutes")
    machine_id = hire_common.create_item(
        conn,
        actor,
        _SPEC,
        code=clean_code,
        columns=("kind", "price_cents", "cycle_minutes"),
        values=(kind, price_cents, cycle_minutes),
        audit_detail=clean_code,
    )
    return get_machine(conn, machine_id)


def get_machine(conn: sqlite3.Connection, machine_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, machine_id, "machine_id")


def list_machines(
    conn: sqlite3.Connection, *, status: str = "", kind: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return hire_common.list_items(
        conn,
        _SPEC,
        limit=limit,
        filters=(("status", status, MACHINE_STATUSES), ("kind", kind, MACHINE_KINDS)),
    )


def set_machine_status(
    conn: sqlite3.Connection,
    actor: str,
    machine_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    """Move a machine in/out of service, guarding a cycle still running."""

    def guard(conn: sqlite3.Connection, _machine: dict[str, object]) -> None:
        if status != "available":
            hire_common.require_no_active(
                conn,
                "SELECT COUNT(*) FROM laundry_cycles WHERE machine_id = ? "
                "AND status = 'running' AND ends_at > ?",
                (machine_id, hire_common.stamp(hire_common.now_minute(now))),
                "machine_has_running_cycle",
                f"machine {machine_id} has {{active}} running cycle(s)",
            )

    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        machine_id,
        "machine_id",
        status,
        choices=MACHINE_STATUSES,
        guard=guard,
    )
    return get_machine(conn, machine_id)


def start_cycle(
    conn: sqlite3.Connection,
    actor: str,
    *,
    machine_id: int,
    customer_id: int,
    started_at: str = "",
) -> dict[str, object]:
    """Start a cycle; ``started_at`` defaults to the current UTC minute."""
    start = hire_common.moment(started_at, "started_at")
    with store.write_transaction(conn):
        machine = get_machine(conn, machine_id)
        hire_common.require_active_customer(conn, customer_id)
        store.require_state(
            machine, "available", "machine_not_available", "machine", machine["code"]
        )
        end = start + timedelta(minutes=store.as_int(machine["cycle_minutes"]))
        store.require_no_clash(
            conn,
            "SELECT id FROM laundry_cycles WHERE machine_id = ? "
            "AND status = 'running' AND started_at < ? AND ? < ends_at",
            (machine_id, hire_common.stamp(end), hire_common.stamp(start)),
            "machine_occupied",
            f"machine {machine['code']} is already running cycle {{clash}}",
        )
        cycle_id = store.insert_row(
            conn,
            "INSERT INTO laundry_cycles (machine_id, customer_id, started_at, "
            "ends_at, status, price_cents, invoiced_invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, 'running', ?, NULL, ?)",
            (
                machine_id,
                customer_id,
                hire_common.stamp(start),
                hire_common.stamp(end),
                store.as_int(machine["price_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "start",
            "laundry_cycle",
            cycle_id,
            f"machine {machine['code']} {hire_common.stamp(start)}..{hire_common.stamp(end)}",
        )
    return get_cycle(conn, cycle_id)


def get_cycle(conn: sqlite3.Connection, cycle_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _CYCLE_SELECT + "WHERE cy.id = ?", cycle_id, "cycle_id", "laundry_cycle"
    )


def list_cycles(
    conn: sqlite3.Connection,
    *,
    machine_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return hire_common.list_hires(
        conn,
        _SPEC,
        _CYCLE_SELECT,
        alias="cy",
        order_column="started_at",
        item_id=machine_id,
        customer_id=customer_id,
        status=status,
        statuses=CYCLE_STATUSES,
        limit=limit,
    )


def _transition(
    conn: sqlite3.Connection, actor: str, cycle_id: int, target: str, action: str, detail: str = ""
) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_cycle(conn, cycle_id)
        store.require_state(
            current, "running", "invalid_cycle_transition", "laundry_cycle", cycle_id, target
        )
        hire_common.set_record_status(conn, actor, _SPEC, cycle_id, target, action, detail)
    return get_cycle(conn, cycle_id)


def complete_cycle(conn: sqlite3.Connection, actor: str, cycle_id: int) -> dict[str, object]:
    """Record a manual finish; the machine is free from this moment."""
    return _transition(conn, actor, cycle_id, "done", "complete", "manual")


def cancel_cycle(conn: sqlite3.Connection, actor: str, cycle_id: int) -> dict[str, object]:
    """Cancel a running cycle; it frees the machine and is never billed."""
    return _transition(conn, actor, cycle_id, "cancelled", "cancel")


def complete_due_cycles(
    conn: sqlite3.Connection, actor: str, now: datetime | None = None
) -> list[dict[str, object]]:
    """Finish every running cycle whose window has ended, oldest first."""
    stamp = hire_common.stamp(hire_common.now_minute(now))
    with store.write_transaction(conn):
        due = store.fetch_all(
            conn,
            "SELECT id FROM laundry_cycles WHERE status = 'running' "
            "AND ends_at <= ? ORDER BY ends_at, id",
            (stamp,),
        )
        for row in due:
            hire_common.set_record_status(
                conn, actor, _SPEC, store.as_int(row["id"]), "done", "complete", "due"
            )
    return [get_cycle(conn, store.as_int(row["id"])) for row in due]


def invoice_cycles(
    conn: sqlite3.Connection, actor: str, *, customer_id: int, due_date: str
) -> dict[str, object]:
    """Bill every done, uninvoiced cycle of one customer on one invoice."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        get_customer(conn, customer_id)
        cycles = store.fetch_all(
            conn,
            "SELECT cy.id, cy.price_cents, m.code AS machine_code, "
            "m.kind AS machine_kind FROM laundry_cycles cy "
            "JOIN machines m ON m.id = cy.machine_id "
            "WHERE cy.customer_id = ? AND cy.status = 'done' "
            "AND cy.invoiced_invoice_id IS NULL ORDER BY cy.started_at, cy.id",
            (customer_id,),
        )
        if not cycles:
            raise StateError(
                "no_laundry_cycles_to_invoice",
                f"customer {customer_id} has no done, uninvoiced laundry cycles",
            )
        total = sum(store.as_int(cycle["price_cents"]) for cycle in cycles)
        if total == 0:
            raise StateError(
                "no_laundry_charge",
                f"customer {customer_id} laundry cycles are all free; "
                "there is nothing to invoice",
            )
        grouped: dict[tuple[str, str, int], int] = {}
        for cycle in cycles:
            price = store.as_int(cycle["price_cents"])
            if price == 0:
                continue
            key = (str(cycle["machine_code"]), str(cycle["machine_kind"]), price)
            grouped[key] = grouped.get(key, 0) + 1
        invoice = create_invoice(
            conn,
            actor,
            customer_id=customer_id,
            due_date=due_date,
            lines=[
                (f"laundry {code} ({kind})", quantity, price)
                for (code, kind, price), quantity in sorted(grouped.items())
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        for cycle in cycles:
            cycle_id = store.as_int(cycle["id"])
            conn.execute(
                "UPDATE laundry_cycles SET invoiced_invoice_id = ? WHERE id = ?",
                (invoice_id, cycle_id),
            )
            store.audit(conn, actor, "invoice", "laundry_cycle", cycle_id)
    invoice["cycle_ids"] = [store.as_int(cycle["id"]) for cycle in cycles]
    invoice["cycles_invoiced"] = len(cycles)
    return invoice


def laundry_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation now, unbilled cycles, and revenue."""
    stamp = hire_common.stamp(hire_common.now_minute(now))
    rentable = hire_common.rentable_count(conn, _SPEC)
    in_use = store.fetch_count(
        conn,
        "SELECT COUNT(DISTINCT machine_id) FROM laundry_cycles "
        "WHERE status = 'running' AND started_at <= ? AND ? < ends_at",
        (stamp, stamp),
    )
    unbilled = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS cycles, COALESCE(SUM(price_cents), 0) AS cents "
        "FROM laundry_cycles WHERE status = 'done' AND invoiced_invoice_id IS NULL",
    )[0]
    # Revenue sums invoice lines once per invoice, not once per cycle:
    # a batch invoice links many cycles to the same lines.
    revenue = store.fetch_all(
        conn,
        "SELECT (SELECT COUNT(*) FROM laundry_cycles "
        "WHERE invoiced_invoice_id IS NOT NULL) AS invoiced, "
        "COALESCE((SELECT SUM(quantity * unit_cents) FROM invoice_lines "
        "WHERE invoice_id IN (SELECT DISTINCT invoiced_invoice_id "
        "FROM laundry_cycles WHERE invoiced_invoice_id IS NOT NULL)), 0) AS cents",
    )[0]
    return {
        "as_of": stamp,
        "machines_by_status": hire_common.status_counts(conn, "machines", MACHINE_STATUSES),
        "machines_by_kind": store.grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM machines GROUP BY kind", MACHINE_KINDS
        ),
        "cycles_by_status": hire_common.status_counts(conn, "laundry_cycles", CYCLE_STATUSES),
        "rentable_machines": rentable,
        "machines_in_use_now": in_use,
        "utilisation_basis_points": hire_common.utilisation_basis_points(in_use, rentable),
        "unbilled_cycles": store.as_int(unbilled["cycles"]),
        "unbilled_cents": store.as_int(unbilled["cents"]),
        "invoiced_cycles": store.as_int(revenue["invoiced"]),
        "invoiced_revenue_cents": store.as_int(revenue["cents"]),
    }
