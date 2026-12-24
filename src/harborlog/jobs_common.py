"""Shared mechanics for the vessel job modules.

The job modules (antifouling, engines, diving, ...) each own their
domain rules -- pricing, clash checks, invoice line wording, report
shape -- but they all book work against a vessel owned by the billed
customer, move jobs through guarded status transitions, invoice a
finished job exactly once through its ``invoice_id`` link, list
overdue work, and aggregate counts and invoiced revenue. Those
mechanics live here once so a fix to, say, the ownership check or
the invoice-once guard lands everywhere at the same time.

Table names are interpolated into SQL, so they are restricted to
the closed set of job tables below rather than trusted from callers,
mirroring the allowlists in :mod:`harborlog.store`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date

from harborlog import billing, store, validate
from harborlog.errors import ConflictError, EnvironmentProblem, StateError
from harborlog.registry import get_customer, get_vessel
from harborlog.window_common import get_record, list_filtered

__all__ = [
    "JobTransitions",
    "aggregate",
    "breakdown_totals",
    "get_record",
    "invoice_totals",
    "invoiced_count",
    "invoiced_revenue",
    "invoicing",
    "kind_breakdown",
    "link_invoice",
    "list_filtered",
    "overdue_count",
    "overdue_records",
    "require_active_customer",
    "require_cents",
    "require_charge",
    "require_customer_and_optional_vessel",
    "require_owned_vessel",
    "require_today",
    "status_counts",
    "transition",
    "update_status",
]

_JOB_TABLES = {
    "antifouling_jobs",
    "carpentry_jobs",
    "crane_lifts",
    "dive_jobs",
    "dues_charges",
    "electronics_jobs",
    "engine_jobs",
    "pilot_jobs",
    "plumbing_jobs",
    "rigging_jobs",
    "sail_jobs",
    "salvage_cases",
    "tow_jobs",
    "transport_jobs",
    "upholstery_jobs",
    "valeting_jobs",
    "helipad_bookings",
    "outboard_jobs",
    "pressure_jobs",
    "solar_cleaning_jobs",
}

Record = dict[str, object]
Getter = Callable[[sqlite3.Connection, int], Record]


def _require_table(table: str) -> str:
    if table not in _JOB_TABLES:
        raise EnvironmentProblem("unknown_table", f"no job writer for {table}")
    return table


# The day and cents guards live in ``validate``; re-exported here
# because the job families reach them through this module.
require_today = validate.require_today
require_cents = validate.require_cents


def require_active_customer(conn: sqlite3.Connection, customer_id: int) -> Record:
    customer = get_customer(conn, customer_id)
    store.require_active_customer(customer, customer_id)
    return customer


def require_owned_vessel(
    conn: sqlite3.Connection,
    vessel_id: int,
    customer_id: int,
    *,
    customer_first: bool = False,
    mismatch_error: type[ConflictError] | type[StateError] = ConflictError,
) -> Record:
    """An active vessel owned by an active customer, or refuse.

    Booking against a vessel the billed customer does not own would
    land the invoice on the wrong account if ownership later moved,
    so the agreement is checked inside the caller's write
    transaction. ``customer_first`` preserves which not-found or
    not-active error a module has always raised first.
    """

    def vessel() -> Record:
        found = get_vessel(conn, vessel_id)
        store.require_state(found, "active", "vessel_not_active", "vessel", vessel_id)
        return found

    if customer_first:
        require_active_customer(conn, customer_id)
        found = vessel()
    else:
        found = vessel()
        require_active_customer(conn, customer_id)
    if store.as_int(found["customer_id"]) != customer_id:
        raise mismatch_error(
            "vessel_customer_mismatch",
            f"vessel {vessel_id} belongs to customer {found['customer_id']}, "
            f"not customer {customer_id}",
        )
    return found


def require_customer_and_optional_vessel(
    conn: sqlite3.Connection, customer_id: int, vessel_id: int
) -> None:
    """An active customer, and a named vessel that belongs to them.

    Bench jobs (sail, upholstery) may arrive without a vessel; when
    one is named it need not be active, but it must be the
    customer's, or billing and reporting land on the wrong owner.
    """
    require_active_customer(conn, customer_id)
    if vessel_id:
        vessel = get_vessel(conn, vessel_id)
        if store.as_int(vessel["customer_id"]) != customer_id:
            raise StateError(
                "vessel_not_owned_by_customer",
                f"vessel {vessel_id} does not belong to customer {customer_id}",
            )


def update_status(
    conn: sqlite3.Connection,
    actor: str,
    table: str,
    entity: str,
    record_id: int,
    target: str,
    action: str,
    detail: str = "",
    *,
    extra: dict[str, object] | None = None,
) -> None:
    """Move one job row to ``target`` (plus ``extra`` columns) and audit.

    These tables are not in ``store.set_status``'s allowlist and
    several transitions stamp a second column (final price,
    completion date), so the write is shared here instead.
    """
    assignments = ["status = ?"]
    params: list[object] = [target]
    for column, value in (extra or {}).items():
        assignments.append(f"{column} = ?")
        params.append(value)
    query = f"UPDATE {_require_table(table)} SET {', '.join(assignments)} WHERE id = ?"  # noqa: S608
    conn.execute(query, (*params, record_id))
    store.audit(conn, actor, action, entity, record_id, detail)


def transition(
    conn: sqlite3.Connection,
    actor: str,
    table: str,
    entity: str,
    record_id: int,
    get: Getter,
    allowed: str | tuple[str, ...],
    target: str,
    action: str,
    *,
    code: str | None = None,
    detail: str | Callable[[Record], str] = "",
    extra: dict[str, object] | None = None,
) -> Record:
    """A guarded status transition, audited, returning the fresh row."""
    with store.write_transaction(conn):
        record = get(conn, record_id)
        store.require_state(
            record,
            allowed,
            code or f"invalid_{entity}_transition",
            entity,
            record_id,
            target,
        )
        update_status(
            conn,
            actor,
            table,
            entity,
            record_id,
            target,
            action,
            detail(record) if callable(detail) else detail,
            extra=extra,
        )
    return get(conn, record_id)


class JobTransitions:
    """Guarded transitions bound to one family's table, entity, getter.

    A family binds these once and each move then declares only its
    allowed-from status, target and audit action. ``code`` defaults
    to ``invalid_<entity>_transition``; ``detail_is_target`` audits
    the target as the detail, as those families always did.
    """

    def __init__(
        self,
        table: str,
        entity: str,
        get: Getter,
        *,
        code: str | None = None,
        detail_is_target: bool = False,
    ) -> None:
        self._table = table
        self._entity = entity
        self._get = get
        self._code = code
        self._detail_is_target = detail_is_target

    def transition(
        self,
        conn: sqlite3.Connection,
        actor: str,
        record_id: int,
        allowed: str | tuple[str, ...],
        target: str,
        action: str,
        *,
        detail: str | Callable[[Record], str] | None = None,
        extra: dict[str, object] | None = None,
    ) -> Record:
        if detail is None:
            detail = target if self._detail_is_target else ""
        return transition(
            conn,
            actor,
            self._table,
            self._entity,
            record_id,
            self._get,
            allowed,
            target,
            action,
            code=self._code,
            detail=detail,
            extra=extra,
        )


@contextmanager
def invoicing(
    conn: sqlite3.Connection,
    entity: str,
    record_id: int,
    get: Getter,
    due_date: str,
    allowed: str | tuple[str, ...],
    state_code: str,
    *,
    label: str | None = None,
    already_first: bool = False,
) -> Iterator[Record]:
    """Open the invoice-once transaction and yield the checked record.

    The record must be in an invoiceable state and not already link
    to an invoice; the caller then prices its lines (refusing a zero
    charge with :func:`require_charge`) and calls
    :func:`link_invoice`, all inside the same write transaction so a
    second invoicing cannot slip between check and link.
    ``already_first`` preserves modules that report a repeat invoice
    before a wrong-state error.
    """
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        record = get(conn, record_id)

        def require_not_invoiced() -> None:
            if record["invoice_id"] is not None:
                raise StateError(
                    f"{entity}_already_invoiced",
                    f"{label or entity} {record_id} was already invoiced "
                    f"as invoice {record['invoice_id']}",
                )

        if already_first:
            require_not_invoiced()
        store.require_state(record, allowed, state_code, entity, record_id)
        if not already_first:
            require_not_invoiced()
        yield record


def require_charge(amount: int, code: str, message: str) -> int:
    """Refuse to invoice a zero charge rather than raise a zero invoice."""
    if amount == 0:
        raise StateError(code, message)
    return amount


def link_invoice(
    conn: sqlite3.Connection,
    actor: str,
    table: str,
    entity: str,
    record_id: int,
    customer_id: int,
    due_date: str,
    lines: list[tuple[str, int, int]],
    *,
    audit_detail: str | Callable[[int], str] | None = None,
    set_status: str | None = None,
) -> Record:
    """Create the draft invoice, link it to the job, and audit it.

    The link column is ``invoice_id``, not the
    ``invoiced_invoice_id`` convention ``store.mark_invoiced``
    expects, so the update is shared here. Returns the invoice.
    """
    invoice = billing.create_invoice(
        conn, actor, customer_id=customer_id, due_date=due_date, lines=lines
    )
    invoice_id = store.as_int(invoice["id"])
    assignments = "invoice_id = ?"
    if set_status is not None:
        assignments = f"status = '{set_status}', invoice_id = ?"
    query = f"UPDATE {_require_table(table)} SET {assignments} WHERE id = ?"  # noqa: S608
    conn.execute(query, (invoice_id, record_id))
    detail = f"invoice {invoice_id}"
    if audit_detail is not None:
        detail = audit_detail(invoice_id) if callable(audit_detail) else audit_detail
    store.audit(conn, actor, "invoice", entity, record_id, detail)
    return invoice


def overdue_records(
    conn: sqlite3.Connection,
    select: str,
    today: date,
    status_clause: str,
    date_column: str,
    order_by: str,
    extra_where: str = "",
) -> list[Record]:
    """Rows past their date, oldest first, with ``days_overdue``.

    ``select`` is the module's joined select; the days-overdue
    expression is spliced into its column list. The date comparison
    is strict: work due today is not overdue yet.
    """
    columns, _, rest = select.rpartition(" FROM ")
    query = (
        f"{columns}, CAST(julianday(?) - julianday({date_column}) AS INTEGER) "
        f"AS days_overdue FROM {rest} WHERE {status_clause} "
        f"AND {date_column} < ? {extra_where} ORDER BY {order_by}"
    )
    return store.fetch_all(conn, query, (today.isoformat(), today.isoformat()))


def status_counts(conn: sqlite3.Connection, table: str, statuses: Sequence[str]) -> dict[str, int]:
    """Zero-filled job counts by status."""
    query = f"SELECT status, COUNT(*) FROM {_require_table(table)} GROUP BY status"  # noqa: S608
    return store.grouped_counts(conn, query, statuses)


def overdue_count(
    conn: sqlite3.Connection,
    table: str,
    today: date,
    *,
    status_clause: str = "status = 'scheduled'",
    date_column: str = "scheduled_on",
) -> int:
    """How many rows are past their date (strictly before ``today``)."""
    query = (
        f"SELECT COUNT(*) FROM {_require_table(table)} "  # noqa: S608
        f"WHERE {status_clause} AND {date_column} < ?"
    )
    return store.fetch_count(conn, query, (today.isoformat(),))


def aggregate(conn: sqlite3.Connection, table: str, expression: str, where: str = "") -> int:
    """One ``COALESCE(SUM(...), 0)``-style aggregate over a job table."""
    query = f"SELECT {expression} FROM {_require_table(table)} {where}"  # noqa: S608
    return store.fetch_count(conn, query)


def invoiced_count(conn: sqlite3.Connection, table: str) -> int:
    return aggregate(conn, table, "COUNT(*)", "WHERE invoice_id IS NOT NULL")


def invoiced_revenue(conn: sqlite3.Connection, table: str) -> int:
    """Revenue summed from the invoice lines jobs link to, as billed."""
    query = (
        "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) "  # noqa: S608
        f"FROM invoice_lines il JOIN {_require_table(table)} j "
        "ON j.invoice_id = il.invoice_id"
    )
    return store.fetch_count(conn, query)


def kind_breakdown(
    conn: sqlite3.Connection,
    table: str,
    kinds: Sequence[str],
    amount_expression: str,
    extra_fields: Sequence[tuple[str, str]] = (),
) -> dict[str, dict[str, int]]:
    """Per-kind job counts and money, zero-filled for every kind.

    ``amount_expression`` is the SQL value of one uninvoiced done
    job (booked price, labour plus parts, ...); ``extra_fields``
    are ``(field, sql_expression)`` pairs reported alongside the
    standard fields, in order, right after the job count.
    """
    extras = "".join(f"{expression} AS {field}, " for field, expression in extra_fields)
    query = (
        f"SELECT j.kind AS kind, COUNT(*) AS jobs, {extras}"  # noqa: S608
        "SUM(j.status = 'done') AS done_jobs, "
        "SUM(j.invoice_id IS NOT NULL) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        f"THEN {amount_expression} ELSE 0 END), 0) AS uninvoiced_done_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        f"JOIN {_require_table(table)} j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.kind = j.kind), 0) AS invoiced_revenue_cents "
        f"FROM {_require_table(table)} j GROUP BY j.kind"
    )
    fields = (
        "jobs",
        *(field for field, _ in extra_fields),
        "done_jobs",
        "invoiced_jobs",
        "invoiced_revenue_cents",
        "uninvoiced_done_jobs",
        "uninvoiced_done_cents",
    )
    by_kind: dict[str, dict[str, int]] = {kind: dict.fromkeys(fields, 0) for kind in kinds}
    for row in store.fetch_all(conn, query):
        by_kind[str(row["kind"])] = {field: store.as_int(row[field]) for field in fields}
    return by_kind


def breakdown_totals(by_group: dict[str, dict[str, int]], fields: Sequence[str]) -> dict[str, int]:
    """Column totals over a per-group breakdown."""
    return {field: sum(entry[field] for entry in by_group.values()) for field in fields}


INVOICE_TOTAL_FIELDS = (
    "invoiced_jobs",
    "invoiced_revenue_cents",
    "uninvoiced_done_jobs",
    "uninvoiced_done_cents",
)


def invoice_totals(by_group: dict[str, dict[str, int]]) -> dict[str, int]:
    """Invoiced/uninvoiced totals over a per-kind job breakdown.

    The scheduled-job reports all carry the same four totals after
    their per-kind breakdown; naming them here once keeps the
    report keys identical across families.
    """
    return breakdown_totals(by_group, INVOICE_TOTAL_FIELDS)
