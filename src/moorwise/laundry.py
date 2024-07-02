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
is linked to it so no cycle is ever billed twice.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS machines (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('washer', 'dryer')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    cycle_minutes INTEGER NOT NULL CHECK (cycle_minutes > 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS laundry_cycles (
    id INTEGER PRIMARY KEY,
    machine_id INTEGER NOT NULL REFERENCES machines(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    started_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_at > started_at)
);
CREATE INDEX IF NOT EXISTS laundry_cycles_machine_window
    ON laundry_cycles (machine_id, status, started_at, ends_at);
CREATE INDEX IF NOT EXISTS laundry_cycles_customer_status
    ON laundry_cycles (customer_id, status, invoiced_invoice_id);
"""

MACHINE_KINDS = ("washer", "dryer")
MACHINE_STATUSES = ("available", "maintenance", "retired")
CYCLE_STATUSES = ("running", "done", "cancelled")
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _stamp(moment: datetime) -> str:
    return moment.strftime(_DATETIME_FORMAT)


def _now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now(timezone.utc).replace(tzinfo=None)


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
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM machines WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_machine_code",
                f"code {clean_code} already exists in machines",
            )
        machine_id = store.insert_row(
            conn,
            "INSERT INTO machines (code, kind, price_cents, cycle_minutes, "
            "status, created_at) VALUES (?, ?, ?, ?, 'available', ?)",
            (clean_code, kind, price_cents, cycle_minutes, store.utc_now()),
        )
        store.audit(conn, actor, "create", "machine", machine_id, clean_code)
    return get_machine(conn, machine_id)


def get_machine(conn: sqlite3.Connection, machine_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM machines WHERE id = ?",
        machine_id,
        "machine_id",
        "machine",
    )


def list_machines(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (status, "status", MACHINE_STATUSES),
        (kind, "kind", MACHINE_KINDS),
    )
    return store.fetch_all(
        conn,
        "SELECT * FROM machines WHERE (? = '' OR status = ?) "
        "AND (? = '' OR kind = ?) ORDER BY code LIMIT ?",
        (status, status, kind, kind, limit),
    )


def set_machine_status(
    conn: sqlite3.Connection,
    actor: str,
    machine_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    """Move a machine in/out of service, guarding a cycle still running.

    Taking a machine out of service (maintenance/retired) is refused
    while a running cycle still ends after ``now``; a cycle ending
    exactly now does not block, matching the half-open window.
    """
    validate.require_choice(status, "status", MACHINE_STATUSES)
    with store.write_transaction(conn):
        get_machine(conn, machine_id)
        if status != "available":
            active = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM laundry_cycles WHERE machine_id = ? "
                "AND status = 'running' AND ends_at > ?",
                (machine_id, _stamp(_now(now))),
            )
            if active:
                raise StateError(
                    "machine_has_running_cycle",
                    f"machine {machine_id} has {active} running cycle(s)",
                )
        conn.execute("UPDATE machines SET status = ? WHERE id = ?", (status, machine_id))
        store.audit(conn, actor, "status", "machine", machine_id, status)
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
    start = (
        parse_datetime(started_at, "started_at")
        if started_at
        else datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)
    )
    with store.write_transaction(conn):
        machine = get_machine(conn, machine_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(
            machine,
            "available",
            "machine_not_available",
            "machine",
            machine["code"],
        )
        end = start + timedelta(minutes=store.as_int(machine["cycle_minutes"]))
        store.require_no_clash(
            conn,
            "SELECT id FROM laundry_cycles WHERE machine_id = ? "
            "AND status = 'running' AND started_at < ? AND ? < ends_at",
            (machine_id, _stamp(end), _stamp(start)),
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
                _stamp(start),
                _stamp(end),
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
            f"machine {machine['code']} {_stamp(start)}..{_stamp(end)}",
        )
    return get_cycle(conn, cycle_id)


_CYCLE_SELECT = (
    "SELECT cy.*, m.code AS machine_code, m.kind AS machine_kind, "
    "c.name AS customer_name FROM laundry_cycles cy "
    "JOIN machines m ON m.id = cy.machine_id "
    "JOIN customers c ON c.id = cy.customer_id "
)


def get_cycle(conn: sqlite3.Connection, cycle_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        _CYCLE_SELECT + "WHERE cy.id = ?",
        cycle_id,
        "cycle_id",
        "laundry_cycle",
    )


def list_cycles(
    conn: sqlite3.Connection,
    *,
    machine_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CYCLE_STATUSES))
    return store.fetch_all(
        conn,
        _CYCLE_SELECT + "WHERE (? = 0 OR cy.machine_id = ?) AND (? = 0 OR cy.customer_id = ?) "
        "AND (? = '' OR cy.status = ?) ORDER BY cy.started_at, cy.id LIMIT ?",
        (
            machine_id,
            machine_id,
            customer_id,
            customer_id,
            status,
            status,
            limit,
        ),
    )


def _set_cycle_status(
    conn: sqlite3.Connection,
    actor: str,
    cycle_id: int,
    status: str,
    action: str,
    detail: str = "",
) -> None:
    conn.execute("UPDATE laundry_cycles SET status = ? WHERE id = ?", (status, cycle_id))
    store.audit(conn, actor, action, "laundry_cycle", cycle_id, detail)


def complete_cycle(conn: sqlite3.Connection, actor: str, cycle_id: int) -> dict[str, object]:
    """Record a manual finish; the machine is free from this moment."""
    with store.write_transaction(conn):
        current = get_cycle(conn, cycle_id)
        store.require_state(
            current,
            "running",
            "invalid_cycle_transition",
            "laundry_cycle",
            cycle_id,
            "done",
        )
        _set_cycle_status(conn, actor, cycle_id, "done", "complete", "manual")
    return get_cycle(conn, cycle_id)


def complete_due_cycles(
    conn: sqlite3.Connection, actor: str, now: datetime | None = None
) -> list[dict[str, object]]:
    """Finish every running cycle whose window has ended, oldest first.

    A cycle ending exactly at ``now`` is due: its half-open window no
    longer covers the current minute.
    """
    stamp = _stamp(_now(now))
    with store.write_transaction(conn):
        due = store.fetch_all(
            conn,
            "SELECT id FROM laundry_cycles WHERE status = 'running' "
            "AND ends_at <= ? ORDER BY ends_at, id",
            (stamp,),
        )
        for row in due:
            _set_cycle_status(conn, actor, store.as_int(row["id"]), "done", "complete", "due")
    return [get_cycle(conn, store.as_int(row["id"])) for row in due]


def cancel_cycle(conn: sqlite3.Connection, actor: str, cycle_id: int) -> dict[str, object]:
    """Cancel a running cycle; it frees the machine and is never billed."""
    with store.write_transaction(conn):
        current = get_cycle(conn, cycle_id)
        store.require_state(
            current,
            "running",
            "invalid_cycle_transition",
            "laundry_cycle",
            cycle_id,
            "cancelled",
        )
        _set_cycle_status(conn, actor, cycle_id, "cancelled", "cancel")
    return get_cycle(conn, cycle_id)


def invoice_cycles(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    due_date: str,
) -> dict[str, object]:
    """Bill every done, uninvoiced cycle of one customer on one invoice.

    Lines group cycles by machine at their snapshotted price. Free
    cycles ride along and are marked invoiced with the rest; a batch
    worth nothing at all is refused whole rather than raising a zero
    invoice, and running or cancelled cycles are never billed.
    """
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
    """Fleet counts, utilisation now, unbilled cycles, and revenue.

    Utilisation is the share of rentable (non-retired) machines with a
    running cycle covering ``now``, floored to basis points; it is
    ``None`` when there is no rentable machine rather than a fabricated
    rate.
    """
    stamp = _stamp(_now(now))
    machines_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM machines GROUP BY status",
        MACHINE_STATUSES,
    )
    machines_by_kind = store.grouped_counts(
        conn,
        "SELECT kind, COUNT(*) FROM machines GROUP BY kind",
        MACHINE_KINDS,
    )
    cycles_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM laundry_cycles GROUP BY status",
        CYCLE_STATUSES,
    )
    rentable = store.fetch_count(conn, "SELECT COUNT(*) FROM machines WHERE status != 'retired'")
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
        "machines_by_status": machines_by_status,
        "machines_by_kind": machines_by_kind,
        "cycles_by_status": cycles_by_status,
        "rentable_machines": rentable,
        "machines_in_use_now": in_use,
        "utilisation_basis_points": (in_use * 10000 // rentable if rentable else None),
        "unbilled_cycles": store.as_int(unbilled["cycles"]),
        "unbilled_cents": store.as_int(unbilled["cents"]),
        "invoiced_cycles": store.as_int(revenue["invoiced"]),
        "invoiced_revenue_cents": store.as_int(revenue["cents"]),
    }
