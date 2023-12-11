"""Customer credit control: limits, holds, and exposure.

Each customer may have one credit row. ``limit_cents`` is nullable on
purpose: NULL means no limit has been configured (unlimited), which is
not the same decision as a configured limit of 0 (no credit at all), so
the two are never conflated. A hold can be placed before any limit is
set; the row then exists with a NULL limit and ``hold = 1``.

Exposure is the open balance of issued and partially paid invoices
(line totals minus payments), computed set-based in one query. Draft
and void invoices are not exposure: nothing is owed on them yet, or
any more. A check is allowed when the customer is not on hold and
exposure plus the proposed additional amount does not exceed the
limit; landing exactly on the limit is allowed, one cent over is not.
"""

from __future__ import annotations

import sqlite3

from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_customer
from moorwise.store import as_int, audit, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import require_actor, require_non_negative, require_positive, require_text

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS credit_limits (
    customer_id INTEGER PRIMARY KEY REFERENCES customers(id),
    limit_cents INTEGER CHECK (limit_cents IS NULL OR limit_cents >= 0),
    hold INTEGER NOT NULL DEFAULT 0 CHECK (hold IN (0, 1)),
    hold_reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
"""

# Per-invoice open balance for issued/partial invoices. Aggregating
# lines and payments in separate subqueries keeps a multi-line,
# multi-payment invoice from being counted more than once.
_BALANCES_CTE = (
    "WITH balances AS ("
    "SELECT i.customer_id, "
    "COALESCE((SELECT SUM(quantity * unit_cents) FROM invoice_lines "
    "WHERE invoice_id = i.id), 0) "
    "- COALESCE((SELECT SUM(amount_cents) FROM payments "
    "WHERE invoice_id = i.id), 0) AS balance_cents "
    "FROM invoices i WHERE i.status IN ('issued', 'partial')"
    ") "
)


def _row(conn: sqlite3.Connection, customer_id: int) -> dict[str, object] | None:
    found = conn.execute(
        "SELECT customer_id, limit_cents, hold, hold_reason, updated_at "
        "FROM credit_limits WHERE customer_id = ?",
        (customer_id,),
    ).fetchone()
    return dict(found) if found is not None else None


def get_credit_limit(conn: sqlite3.Connection, customer_id: int) -> dict[str, object]:
    """The customer's credit row, or the unset default if none exists.

    Unset means ``limit_cents`` is None (unlimited), no hold, and
    ``configured`` False; a configured limit of 0 stays 0.
    """
    require_positive(customer_id, "customer_id")
    customer = get_customer(conn, customer_id)
    row = _row(conn, customer_id)
    if row is None:
        return {
            "customer_id": customer_id,
            "customer_name": customer["name"],
            "limit_cents": None,
            "hold": False,
            "hold_reason": "",
            "configured": False,
            "updated_at": None,
        }
    return {
        "customer_id": customer_id,
        "customer_name": customer["name"],
        "limit_cents": row["limit_cents"],
        "hold": bool(as_int(row["hold"])),
        "hold_reason": row["hold_reason"],
        "configured": True,
        "updated_at": row["updated_at"],
    }


def set_credit_limit(
    conn: sqlite3.Connection, actor: str, *, customer_id: int, limit_cents: int
) -> dict[str, object]:
    """Set (or replace) the limit, preserving any hold already placed."""
    clean_actor = require_actor(actor)
    require_positive(customer_id, "customer_id")
    require_non_negative(limit_cents, "limit_cents")
    with write_transaction(conn):
        get_customer(conn, customer_id)
        conn.execute(
            "INSERT INTO credit_limits "
            "(customer_id, limit_cents, hold, hold_reason, updated_at) "
            "VALUES (?, ?, 0, '', ?) "
            "ON CONFLICT(customer_id) DO UPDATE SET "
            "limit_cents = excluded.limit_cents, "
            "updated_at = excluded.updated_at",
            (customer_id, limit_cents, utc_now()),
        )
        audit(conn, clean_actor, "set_limit", "credit_limit", customer_id, str(limit_cents))
    return get_credit_limit(conn, customer_id)


def place_hold(
    conn: sqlite3.Connection, actor: str, *, customer_id: int, reason: str
) -> dict[str, object]:
    """Put the customer on credit hold; a reason is required.

    Works before any limit is configured (the row is created with a
    NULL limit). Placing a second hold is refused rather than quietly
    overwriting the original reason.
    """
    clean_actor = require_actor(actor)
    require_positive(customer_id, "customer_id")
    clean_reason = require_text(reason, "reason")
    with write_transaction(conn):
        get_customer(conn, customer_id)
        row = _row(conn, customer_id)
        if row is not None and as_int(row["hold"]):
            raise StateError(
                "already_on_hold",
                f"customer {customer_id} is already on hold: {row['hold_reason']}",
            )
        conn.execute(
            "INSERT INTO credit_limits "
            "(customer_id, limit_cents, hold, hold_reason, updated_at) "
            "VALUES (?, NULL, 1, ?, ?) "
            "ON CONFLICT(customer_id) DO UPDATE SET "
            "hold = 1, hold_reason = excluded.hold_reason, "
            "updated_at = excluded.updated_at",
            (customer_id, clean_reason, utc_now()),
        )
        audit(conn, clean_actor, "place_hold", "credit_limit", customer_id, clean_reason)
    return get_credit_limit(conn, customer_id)


def release_hold(conn: sqlite3.Connection, actor: str, *, customer_id: int) -> dict[str, object]:
    """Release a hold, clearing its reason; the limit is untouched."""
    clean_actor = require_actor(actor)
    require_positive(customer_id, "customer_id")
    with write_transaction(conn):
        get_customer(conn, customer_id)
        row = _row(conn, customer_id)
        if row is None or not as_int(row["hold"]):
            raise StateError("not_on_hold", f"customer {customer_id} is not on hold")
        conn.execute(
            "UPDATE credit_limits SET hold = 0, hold_reason = '', updated_at = ? "
            "WHERE customer_id = ?",
            (utc_now(), customer_id),
        )
        audit(conn, clean_actor, "release_hold", "credit_limit", customer_id)
    return get_credit_limit(conn, customer_id)


def customer_exposure(conn: sqlite3.Connection, customer_id: int) -> int:
    """Open issued/partial balance owed by the customer, in cents."""
    require_positive(customer_id, "customer_id")
    get_customer(conn, customer_id)
    row = conn.execute(
        _BALANCES_CTE + "SELECT COALESCE(SUM(balance_cents), 0) AS exposure_cents "
        "FROM balances WHERE customer_id = ?",
        (customer_id,),
    ).fetchone()
    return as_int(row["exposure_cents"]) if row is not None else 0


def check_credit(
    conn: sqlite3.Connection, customer_id: int, additional_cents: int = 0
) -> dict[str, object]:
    """Would ``additional_cents`` of new credit be allowed right now?

    Returns the decision with every reason it failed (``on_hold``,
    ``over_limit``), never just the first. Exactly at the limit is
    allowed. ``headroom_cents`` is None when no limit is configured.
    """
    require_positive(customer_id, "customer_id")
    require_non_negative(additional_cents, "additional_cents")
    credit = get_credit_limit(conn, customer_id)
    exposure = customer_exposure(conn, customer_id)
    limit = credit["limit_cents"]
    reasons: list[str] = []
    if credit["hold"]:
        reasons.append("on_hold")
    if limit is not None and exposure + additional_cents > as_int(limit):
        reasons.append("over_limit")
    return {
        "customer_id": customer_id,
        "customer_name": credit["customer_name"],
        "allowed": not reasons,
        "reasons": reasons,
        "exposure_cents": exposure,
        "additional_cents": additional_cents,
        "limit_cents": limit,
        "headroom_cents": None if limit is None else as_int(limit) - exposure,
        "hold": credit["hold"],
        "hold_reason": credit["hold_reason"],
    }


def assert_credit(
    conn: sqlite3.Connection, customer_id: int, additional_cents: int = 0
) -> dict[str, object]:
    """``check_credit`` that raises instead of returning a refusal.

    A hold is reported before the limit: it is the deliberate block,
    and lifting it is the first thing the operator must decide.
    """
    decision = check_credit(conn, customer_id, additional_cents)
    reasons = decision["reasons"]
    if isinstance(reasons, list) and "on_hold" in reasons:
        raise StateError(
            "credit_hold",
            f"customer {customer_id} is on credit hold: {decision['hold_reason']}",
        )
    if isinstance(reasons, list) and "over_limit" in reasons:
        raise ConflictError(
            "credit_limit_exceeded",
            f"customer {customer_id} exposure {decision['exposure_cents']} "
            f"plus {additional_cents} exceeds limit {decision['limit_cents']}",
        )
    return decision


def credit_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Every customer with limit, hold, exposure, and utilisation.

    Utilisation is exposure over limit in basis points, floored. It is
    None when no limit is configured or the limit is 0, where the
    ratio has no meaning; ``over_limit`` still flags exposure past a
    zero limit. Largest exposure first.
    """
    rows = conn.execute(
        _BALANCES_CTE + ", exposure AS ("
        "SELECT customer_id, SUM(balance_cents) AS exposure_cents "
        "FROM balances GROUP BY customer_id"
        ") "
        "SELECT c.id AS customer_id, c.name AS customer_name, "
        "cl.limit_cents, COALESCE(cl.hold, 0) AS hold, "
        "COALESCE(cl.hold_reason, '') AS hold_reason, "
        "COALESCE(e.exposure_cents, 0) AS exposure_cents "
        "FROM customers c "
        "LEFT JOIN credit_limits cl ON cl.customer_id = c.id "
        "LEFT JOIN exposure e ON e.customer_id = c.id "
        "ORDER BY exposure_cents DESC, c.id"
    ).fetchall()
    customers: list[dict[str, object]] = []
    for entry in rows_to_dicts(rows):
        limit = entry["limit_cents"]
        exposure = as_int(entry["exposure_cents"])
        customers.append(
            {
                "customer_id": entry["customer_id"],
                "customer_name": entry["customer_name"],
                "limit_cents": limit,
                "hold": bool(as_int(entry["hold"])),
                "hold_reason": entry["hold_reason"],
                "exposure_cents": exposure,
                "utilisation_basis_points": (
                    exposure * 10000 // as_int(limit)
                    if limit is not None and as_int(limit) > 0
                    else None
                ),
                "over_limit": limit is not None and exposure > as_int(limit),
            }
        )
    return {
        "customers": customers,
        "total_exposure_cents": sum(as_int(c["exposure_cents"]) for c in customers),
        "total_limit_cents": sum(
            as_int(c["limit_cents"]) for c in customers if c["limit_cents"] is not None
        ),
        "customers_on_hold": sum(1 for c in customers if c["hold"]),
        "customers_over_limit": sum(1 for c in customers if c["over_limit"]),
    }
