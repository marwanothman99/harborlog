"""Slip subletting: a contract holder lets their berth to another customer.

A sublet never outlives the contract it hangs from: the window must sit
inside the contract window, the contract must be active, and the
subtenant's vessel must fit the contract berth under the same clearance
rules as a reservation. Only one approved or active sublet may cover a
contract at a time, so two pending requests can compete but the second
approval over an overlapping window is refused, never queued silently.

The marina takes a fee in basis points of the sublet rent. Billing is by
whole calendar months from the sublet start, like locker rentals: the
rent and the marina fee are separate invoice lines, months already
invoiced are never billed twice, and the fee actually invoiced is
accumulated on the sublet row so the report reads recorded revenue, not
a recomputation that could drift from what was charged.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.bookings import check_fit
from moorwise.contracts import get_contract
from moorwise.errors import StateError, ValidationError
from moorwise.lockers import add_months, whole_months
from moorwise.registry import get_berth, get_customer, get_vessel

SUBLET_STATUSES = ("pending", "approved", "active", "ended", "rejected", "cancelled")
MAX_MARINA_FEE_BASIS_POINTS = 5000
DEFAULT_MARINA_FEE_BASIS_POINTS = 1000

# Approved and active sublets hold the berth; pending requests do not, so
# competing requests may overlap until one of them is approved.
_HOLDING_STATUSES = ("approved", "active")
_BILLABLE_STATUSES = ("approved", "active", "ended")

_SELECT = (
    "SELECT s.*, b.code AS berth_code, v.name AS vessel_name, "
    "sub.name AS subtenant_name, owner.name AS contract_customer_name, "
    "c.start_date AS contract_start, c.end_date AS contract_end "
    "FROM sublets s "
    "JOIN contracts c ON c.id = s.contract_id "
    "JOIN berths b ON b.id = c.berth_id "
    "JOIN vessels v ON v.id = s.vessel_id "
    "JOIN customers sub ON sub.id = s.subtenant_customer_id "
    "JOIN vessels cv ON cv.id = c.vessel_id "
    "JOIN customers owner ON owner.id = cv.customer_id "
)


def _require_no_overlap(
    conn: sqlite3.Connection,
    contract_id: int,
    starts_on: str,
    ends_on: str,
    *,
    exclude_sublet: int = 0,
) -> None:
    """Refuse a window already held by an approved or active sublet."""
    store.require_no_clash(
        conn,
        "SELECT id, starts_on, ends_on FROM sublets WHERE contract_id = ? "
        "AND status IN ('approved', 'active') AND id != ? "
        "AND starts_on < ? AND ? < ends_on ORDER BY starts_on, id LIMIT 1",
        (contract_id, exclude_sublet, ends_on, starts_on),
        "sublet_overlap",
        f"contract {contract_id} already has sublet {{clash}} over that window",
    )


def request_sublet(
    conn: sqlite3.Connection,
    actor: str,
    *,
    contract_id: int,
    subtenant_customer_id: int,
    vessel_id: int,
    starts_on: str,
    ends_on: str,
    monthly_cents: int,
    marina_fee_basis_points: int = DEFAULT_MARINA_FEE_BASIS_POINTS,
) -> dict[str, object]:
    """Record a pending sublet request after every structural check."""
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
    validate.require_non_negative(monthly_cents, "monthly_cents")
    validate.require_non_negative(marina_fee_basis_points, "marina_fee_basis_points")
    if marina_fee_basis_points > MAX_MARINA_FEE_BASIS_POINTS:
        raise ValidationError(
            "marina_fee_too_high",
            f"marina_fee_basis_points must be at most "
            f"{MAX_MARINA_FEE_BASIS_POINTS}, got {marina_fee_basis_points}",
        )
    with store.write_transaction(conn):
        contract = get_contract(conn, contract_id)
        store.require_state(contract, "active", "contract_not_active", "contract", contract_id)
        if start.isoformat() < str(contract["start_date"]) or end.isoformat() > str(
            contract["end_date"]
        ):
            raise ValidationError(
                "sublet_outside_contract",
                f"sublet {start.isoformat()}..{end.isoformat()} must sit inside "
                f"contract {contract_id} "
                f"({contract['start_date']}..{contract['end_date']})",
            )
        subtenant = get_customer(conn, subtenant_customer_id)
        store.require_state(
            subtenant, "active", "customer_not_active", "customer", subtenant_customer_id
        )
        if store.as_int(contract["customer_id"]) == subtenant_customer_id:
            raise ValidationError(
                "subtenant_is_contract_holder",
                "the subtenant must differ from the contract holder",
            )
        vessel = get_vessel(conn, vessel_id)
        if store.as_int(vessel["customer_id"]) != subtenant_customer_id:
            raise ValidationError(
                "vessel_customer_mismatch",
                f"vessel {vessel_id} does not belong to " f"customer {subtenant_customer_id}",
            )
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        check_fit(vessel, get_berth(conn, store.as_int(contract["berth_id"])))
        _require_no_overlap(conn, contract_id, start.isoformat(), end.isoformat())
        sublet_id = store.insert_row(
            conn,
            "INSERT INTO sublets (contract_id, subtenant_customer_id, vessel_id, "
            "starts_on, ends_on, monthly_cents, marina_fee_bp, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (
                contract_id,
                subtenant_customer_id,
                vessel_id,
                start.isoformat(),
                end.isoformat(),
                monthly_cents,
                marina_fee_basis_points,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "request", "sublet", sublet_id, f"contract {contract_id}")
    return get_sublet(conn, sublet_id)


def get_sublet(conn: sqlite3.Connection, sublet_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _SELECT + "WHERE s.id = ?", sublet_id, "sublet_id", "sublet")


def list_sublets(
    conn: sqlite3.Connection,
    *,
    contract_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SUBLET_STATUSES))
    return store.fetch_all(
        conn,
        _SELECT + "WHERE (? = 0 OR s.contract_id = ?) AND (? = '' OR s.status = ?) "
        "ORDER BY s.starts_on, s.id LIMIT ?",
        (contract_id, contract_id, status, status, limit),
    )


def _transition_sublet(
    conn: sqlite3.Connection, actor: str, sublet_id: int, target: str
) -> dict[str, object]:
    allowed = {
        "approved": ("pending",),
        "rejected": ("pending",),
        "active": ("approved",),
        "ended": ("active",),
        "cancelled": ("pending", "approved"),
    }[target]
    with store.write_transaction(conn):
        sublet = get_sublet(conn, sublet_id)
        store.require_state(
            sublet, allowed, "invalid_sublet_transition", "sublet", sublet_id, target
        )
        if target in _HOLDING_STATUSES:
            # Approval is where competing pending requests are decided, and
            # the contract may have ended since the request was recorded.
            contract = get_contract(conn, store.as_int(sublet["contract_id"]))
            store.require_state(
                contract, "active", "contract_not_active", "contract", sublet["contract_id"]
            )
            _require_no_overlap(
                conn,
                store.as_int(sublet["contract_id"]),
                str(sublet["starts_on"]),
                str(sublet["ends_on"]),
                exclude_sublet=sublet_id,
            )
        store.set_status(conn, actor, "sublets", sublet_id, target, action=target, detail="")
    return get_sublet(conn, sublet_id)


def approve_sublet(conn: sqlite3.Connection, actor: str, sublet_id: int) -> dict[str, object]:
    return _transition_sublet(conn, actor, sublet_id, "approved")


def reject_sublet(conn: sqlite3.Connection, actor: str, sublet_id: int) -> dict[str, object]:
    return _transition_sublet(conn, actor, sublet_id, "rejected")


def activate_sublet(conn: sqlite3.Connection, actor: str, sublet_id: int) -> dict[str, object]:
    return _transition_sublet(conn, actor, sublet_id, "active")


def end_sublet(conn: sqlite3.Connection, actor: str, sublet_id: int) -> dict[str, object]:
    return _transition_sublet(conn, actor, sublet_id, "ended")


def cancel_sublet(conn: sqlite3.Connection, actor: str, sublet_id: int) -> dict[str, object]:
    return _transition_sublet(conn, actor, sublet_id, "cancelled")


def invoice_sublet_months(
    conn: sqlite3.Connection,
    actor: str,
    *,
    sublet_id: int,
    months: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice the next ``months`` whole months, fee as its own line.

    The subtenant is billed rent plus the marina fee
    (``months * monthly_cents * marina_fee_bp // 10000``, floored once).
    A zero fee earns no line; a zero rent still bills the fee line alone
    only when the fee itself is positive, which a zero rent prevents, so
    a free sublet produces a single zero rent line rather than nothing.
    """
    validate.require_positive(months, "months")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        sublet = get_sublet(conn, sublet_id)
        store.require_state(sublet, _BILLABLE_STATUSES, "sublet_not_billable", "sublet", sublet_id)
        start = validate.parse_date(str(sublet["starts_on"]), "starts_on")
        end = validate.parse_date(str(sublet["ends_on"]), "ends_on")
        already = store.as_int(sublet["invoiced_months"])
        available = whole_months(start, end)
        if already + months > available:
            raise StateError(
                "sublet_months_exceeded",
                f"sublet {sublet_id} has {available} whole month(s), "
                f"{already} already invoiced; cannot bill {months} more",
            )
        monthly = store.as_int(sublet["monthly_cents"])
        fee_cents = months * monthly * store.as_int(sublet["marina_fee_bp"]) // 10000
        period_start = add_months(start, already)
        period_end = add_months(start, already + months)
        period = f"{period_start.isoformat()}..{period_end.isoformat()}"
        lines = [
            (
                f"Sublet berth {sublet['berth_code']} rent {period}",
                months,
                monthly,
            )
        ]
        if fee_cents > 0:
            lines.append((f"Marina sublet fee {period}", 1, fee_cents))
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(sublet["subtenant_customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        conn.execute(
            "UPDATE sublets SET invoiced_months = ?, "
            "invoiced_fee_cents = invoiced_fee_cents + ? WHERE id = ?",
            (already + months, fee_cents, sublet_id),
        )
        store.audit(
            conn,
            actor,
            "invoice",
            "sublet",
            sublet_id,
            f"{months} month(s), fee {fee_cents}",
        )
    return invoice


def sublets_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Active sublets, their monthly rent, and fee revenue invoiced so far."""
    counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM sublets GROUP BY status", SUBLET_STATUSES
    )
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(invoiced_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(invoiced_months), 0) AS months, "
        "COALESCE(SUM(CASE WHEN status = 'active' THEN monthly_cents ELSE 0 END), 0) "
        "AS active_monthly_cents FROM sublets",
    )[0]
    return {
        "by_status": counts,
        "active_sublets": list_sublets(conn, status="active"),
        "active_monthly_cents": store.as_int(totals["active_monthly_cents"]),
        "invoiced_months": store.as_int(totals["months"]),
        "invoiced_fee_cents": store.as_int(totals["fee_cents"]),
    }
