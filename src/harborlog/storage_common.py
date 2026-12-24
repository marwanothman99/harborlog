"""Shared mechanics for storage-like resources (lockers, winter, stack,
moorings, tenders, parking, pedestals, sublets, visitors): window
clashes, guarded transitions, and whole-month invoicing. Interpolated
table/column names are restricted to closed sets, as in store.
"""

from __future__ import annotations

import calendar
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from harborlog import store, validate
from harborlog.billing import create_invoice
from harborlog.errors import EnvironmentProblem, StateError

Record = dict[str, object]
Getter = Callable[[sqlite3.Connection, int], Record]

_EXTRA_COLUMNS = {"invoiced_fee_cents"}


@dataclass(frozen=True)
class Resource:
    """One coded resource and the bookings that hold it."""

    table: str
    booking_table: str
    booking_fk: str
    holding_statuses: tuple[str, ...]
    blocked_statuses: tuple[str, ...]
    statuses: tuple[str, ...]
    error_code: str
    label: str
    noun: str


_AVAILABLE = ("available", "maintenance", "closed")
_OUT_OF_SERVICE = ("maintenance", "closed")


def _resource(
    table: str,
    booking_table: str,
    booking_fk: str,
    holding: tuple[str, ...],
    error_code: str,
    label: str,
    noun: str,
    blocked: tuple[str, ...] = _OUT_OF_SERVICE,
    statuses: tuple[str, ...] = _AVAILABLE,
) -> Resource:
    return Resource(
        table, booking_table, booking_fk, holding, blocked, statuses, error_code, label, noun
    )


LOCKERS = _resource(
    "lockers",
    "locker_rentals",
    "locker_id",
    ("active",),
    "locker_has_active_rentals",
    "locker",
    "rental",
)
WINTER_SPACES = _resource(
    "winter_spaces",
    "winter_bookings",
    "space_id",
    ("booked", "stored"),
    "winter_space_has_future_bookings",
    "winter space",
    "booking",
)
STACK_SLOTS = _resource(
    "stack_slots",
    "stack_bookings",
    "slot_id",
    ("booked", "stored"),
    "stack_slot_has_future_bookings",
    "stack slot",
    "booking",
)
MOORINGS = _resource(
    "moorings",
    "mooring_stays",
    "mooring_id",
    ("booked", "occupied"),
    "mooring_has_future_stays",
    "mooring",
    "stay",
)
TENDER_SPOTS = _resource(
    "tender_spots",
    "tender_assignments",
    "spot_id",
    ("active",),
    "tender_spot_has_active_assignments",
    "tender spot",
    "assignment",
)
PARKING_ZONES = _resource(
    "parking_zones",
    "parking_permits",
    "zone_id",
    ("active",),
    "parking_zone_has_active_permits",
    "parking zone",
    "permit",
    blocked=("closed",),
    statuses=("open", "closed"),
)
BAIT_FREEZERS = _resource(
    "bait_freezer_lockers",
    "bait_freezer_rentals",
    "locker_id",
    ("active",),
    "bait_freezer_has_active_rentals",
    "bait freezer locker",
    "rental",
)
KENNELS = _resource(
    "kennel_runs",
    "kennel_bookings",
    "run_id",
    ("booked", "checked_in"),
    "kennel_has_future_bookings",
    "kennel run",
    "booking",
)
TRAILER_BAYS = _resource(
    "trailer_bays",
    "trailer_bookings",
    "bay_id",
    ("booked", "stored"),
    "trailer_bay_has_future_bookings",
    "trailer bay",
    "booking",
)
PEDESTALS = _resource(
    "pedestals",
    "pedestal_assignments",
    "pedestal_id",
    ("active",),
    "pedestal_has_future_assignments",
    "pedestal",
    "assignment",
)

_RESOURCES = (
    LOCKERS,
    WINTER_SPACES,
    STACK_SLOTS,
    MOORINGS,
    TENDER_SPOTS,
    PARKING_ZONES,
    PEDESTALS,
    TRAILER_BAYS,
    BAIT_FREEZERS,
    KENNELS,
)
RESOURCE_TABLES = {resource.table for resource in _RESOURCES}
BOOKING_TABLES = {resource.booking_table for resource in _RESOURCES} | {"sublets"}
BOOKING_FKS = {resource.booking_fk for resource in _RESOURCES}


@dataclass(frozen=True)
class MonthlyBilling:
    """One monthly-billed booking table and its invoice wording."""

    table: str
    entity: str
    exceeded_code: str
    subject: str


LOCKER_RENTAL_BILLING = MonthlyBilling(
    "locker_rentals", "locker_rental", "rental_months_exceeded", "rental"
)
WINTER_BOOKING_BILLING = MonthlyBilling(
    "winter_bookings", "winter_booking", "winter_months_exceeded", "booking"
)
STACK_BOOKING_BILLING = MonthlyBilling(
    "stack_bookings", "stack_booking", "stack_months_exceeded", "booking"
)
TENDER_ASSIGNMENT_BILLING = MonthlyBilling(
    "tender_assignments", "tender_assignment", "assignment_months_exceeded", "assignment"
)
SUBLET_BILLING = MonthlyBilling("sublets", "sublet", "sublet_months_exceeded", "sublet")
BAIT_FREEZER_RENTAL_BILLING = MonthlyBilling(
    "bait_freezer_rentals", "bait_freezer_rental", "bait_freezer_months_exceeded", "rental"
)
TRAILER_BOOKING_BILLING = MonthlyBilling(
    "trailer_bookings", "trailer_booking", "trailer_months_exceeded", "booking"
)


def require_name(name: str, allowed: set[str], what: str) -> str:
    if name not in allowed:
        raise EnvironmentProblem("unknown_table", f"no {what} for {name}")
    return name


def placeholders(values: Sequence[str]) -> str:
    return ", ".join("?" for _ in values)


def add_months(day: date, months: int) -> date:
    """``day`` shifted by whole calendar months, clamping to month end."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def whole_months(start: date, end: date) -> int:
    """Complete calendar months in ``[start, end)``."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if add_months(start, months) > end:
        months -= 1
    return max(months, 0)


def parse_window(starts_on: str, ends_on: str) -> tuple[date, date]:
    """Parse and validate a half-open ``[starts_on, ends_on)`` window."""
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
    return start, end


def require_window_free(
    conn: sqlite3.Connection,
    resource: Resource,
    resource_id: int,
    start: date,
    end: date,
    code: str,
    message: str,
    *,
    limit_one: bool = False,
) -> None:
    """Refuse when a holding booking overlaps ``[start, end)``.

    Must be called inside the caller's write transaction so the probe
    and the insert it guards are atomic. ``message`` may contain
    ``{clash}``, filled with the clashing booking's id.
    """
    table = require_name(resource.booking_table, BOOKING_TABLES, "window probe")
    fk = require_name(resource.booking_fk, BOOKING_FKS, "window probe")
    query = (
        f"SELECT id FROM {table} WHERE {fk} = ? "  # noqa: S608
        f"AND status IN ({placeholders(resource.holding_statuses)}) "
        "AND starts_on < ? AND ? < ends_on"
    )
    if limit_one:
        query += " LIMIT 1"
    store.require_no_clash(
        conn,
        query,
        (resource_id, *resource.holding_statuses, end.isoformat(), start.isoformat()),
        code,
        message,
    )


def transition(
    conn: sqlite3.Connection,
    actor: str,
    table: str,
    record_id: int,
    target: str,
    get: Getter,
    allowed_from: Sequence[str],
    error_code: str,
    label: str,
    *,
    action: str | None = None,
    cannot_message: bool = False,
    before_set: Callable[[sqlite3.Connection, Record], None] | None = None,
) -> Record:
    """Move a booking to ``target`` if its current status allows it.

    The current row is re-read inside the write transaction;
    ``before_set`` runs there too, for guards that must be atomic with
    the move (for example a sublet approval re-checking overlap).
    """
    with store.write_transaction(conn):
        current = get(conn, record_id)
        if cannot_message:
            if current["status"] not in allowed_from:
                raise StateError(
                    error_code,
                    f"{label} {record_id} is {current['status']}; " f"it cannot become {target}",
                )
        else:
            store.require_state(current, tuple(allowed_from), error_code, label, record_id, target)
        if before_set is not None:
            before_set(conn, current)
        store.set_status(conn, actor, table, record_id, target, action=action or target, detail="")
    return get(conn, record_id)


class StorageTransitions:
    """Guarded transitions bound to one family's table and getter.

    A family binds its table, getter, refusal code and label once;
    each move then declares only its target and allowed-from set.
    """

    def __init__(
        self,
        table: str,
        get: Getter,
        code: str,
        label: str,
        *,
        cannot_message: bool = False,
    ) -> None:
        self._table = table
        self._get = get
        self._code = code
        self._label = label
        self._cannot_message = cannot_message

    def transition(
        self,
        conn: sqlite3.Connection,
        actor: str,
        record_id: int,
        target: str,
        allowed_from: Sequence[str],
        *,
        action: str | None = None,
        before_set: Callable[[sqlite3.Connection, Record], None] | None = None,
    ) -> Record:
        return transition(
            conn,
            actor,
            self._table,
            record_id,
            target,
            self._get,
            allowed_from,
            self._code,
            self._label,
            action=action,
            cannot_message=self._cannot_message,
            before_set=before_set,
        )


def invoice_months(
    conn: sqlite3.Connection,
    actor: str,
    billing: MonthlyBilling,
    record: Record,
    record_id: int,
    months: int,
    due_date: str,
    customer_id: int,
    make_lines: Callable[[date, date], list[tuple[str, int, int]]],
    *,
    audit_detail: str | None = None,
    extra_assignments: Sequence[tuple[str, int]] = (),
) -> Record:
    """Invoice the next ``months`` whole months not yet billed.

    The caller has validated ``months``/``due_date``, opened the write
    transaction, fetched ``record`` inside it, and applied its own
    billable-state guard. Partial months at the end of the window are
    never billed and invoiced months are never billed twice; the
    ``invoiced_months`` counter (plus any ``extra_assignments``
    increments, such as a sublet's accumulated marina fee) and the
    audit row move in the same transaction as the draft invoice.
    """
    bookings = require_name(billing.table, BOOKING_TABLES, "monthly invoicing")
    start = validate.parse_date(str(record["starts_on"]), "starts_on")
    end = validate.parse_date(str(record["ends_on"]), "ends_on")
    already = store.as_int(record["invoiced_months"])
    available = whole_months(start, end)
    if already + months > available:
        raise StateError(
            billing.exceeded_code,
            f"{billing.subject} {record_id} has {available} whole month(s), "
            f"{already} already invoiced; cannot bill {months} more",
        )
    period_start = add_months(start, already)
    period_end = add_months(start, already + months)
    invoice = create_invoice(
        conn,
        actor,
        customer_id=customer_id,
        due_date=due_date,
        lines=make_lines(period_start, period_end),
    )
    assignments = ["invoiced_months = ?"]
    params: list[object] = [already + months]
    for column, increment in extra_assignments:
        checked = require_name(column, _EXTRA_COLUMNS, "monthly invoicing")
        assignments.append(f"{checked} = {checked} + ?")
        params.append(increment)
    params.append(record_id)
    conn.execute(
        f"UPDATE {bookings} SET {', '.join(assignments)} WHERE id = ?",  # noqa: S608
        tuple(params),
    )
    store.audit(
        conn,
        actor,
        "invoice",
        billing.entity,
        record_id,
        audit_detail if audit_detail is not None else f"{months} month(s)",
    )
    return invoice


def invoice_once(
    conn: sqlite3.Connection,
    actor: str,
    *,
    table: str,
    record: Record,
    record_id: int,
    due_date: str,
    customer_id: int,
    cancelled_code: str,
    cancelled_message: str,
    already_code: str,
    label: str,
    make_lines: Callable[[int], list[tuple[str, int, int]]],
    zero_check: Callable[[Record], None] | None = None,
) -> Record:
    """Invoice a whole booking window exactly once, as a draft.

    Caller validated ``due_date``, opened the write transaction, and
    fetched ``record`` inside it. Cancelled bookings never bill;
    ``make_lines`` receives the window length in days.
    """
    if record["status"] == "cancelled":
        raise StateError(cancelled_code, cancelled_message)
    store.require_not_invoiced(record, already_code, label, record_id)
    if zero_check is not None:
        zero_check(record)
    days = (
        date.fromisoformat(str(record["ends_on"])) - date.fromisoformat(str(record["starts_on"]))
    ).days
    invoice = create_invoice(
        conn, actor, customer_id=customer_id, due_date=due_date, lines=make_lines(days)
    )
    store.mark_invoiced(conn, actor, table, record_id, store.as_int(invoice["id"]))
    return invoice
