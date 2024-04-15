"""Insurance claims against vessel policies.

A claim is filed for one vessel under a named policy, reviewed, and then
either approved for an amount up to the amount claimed or denied with a
recorded reason. The insurer pays the approved amount less the policy
deductible, in one or more payments; the claim is ``paid`` once payments
reach that payable amount exactly. Asking to pay more than remains payable
is refused, never clamped.

Lifecycle: ``filed`` -> ``under_review`` -> ``approved`` -> ``paid``, or
``filed``/``under_review`` -> ``denied``. Only ``denied`` and ``paid``
claims can be ``closed``. Approving an amount at or below the deductible
leaves nothing payable, so the claim settles straight to ``paid`` rather
than sitting approved with a zero balance nobody can close.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    policy_number TEXT NOT NULL,
    incident_on TEXT NOT NULL,
    description TEXT NOT NULL,
    claimed_cents INTEGER NOT NULL CHECK (claimed_cents > 0),
    approved_cents INTEGER CHECK (approved_cents IS NULL OR approved_cents >= 0),
    deductible_cents INTEGER NOT NULL DEFAULT 0 CHECK (deductible_cents >= 0),
    status TEXT NOT NULL DEFAULT 'filed'
        CHECK (status IN
            ('filed', 'under_review', 'approved', 'denied', 'paid', 'closed')),
    denial_reason TEXT,
    filed_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (approved_cents IS NULL OR approved_cents <= claimed_cents),
    CHECK (status != 'denied' OR denial_reason IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS claim_payments (
    id INTEGER PRIMARY KEY,
    claim_id INTEGER NOT NULL REFERENCES claims(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    paid_on TEXT NOT NULL,
    reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS claims_vessel_status
    ON claims (vessel_id, status, filed_on);
CREATE INDEX IF NOT EXISTS claim_payments_claim
    ON claim_payments (claim_id, paid_on);
"""

CLAIM_STATUSES = ("filed", "under_review", "approved", "denied", "paid", "closed")

_CLAIM_SELECT = (
    "SELECT c.*, v.name AS vessel_name, v.registration AS vessel_registration, "
    "COALESCE(p.paid_cents, 0) AS paid_cents FROM claims c "
    "JOIN vessels v ON v.id = c.vessel_id "
    "LEFT JOIN (SELECT claim_id, SUM(amount_cents) AS paid_cents "
    "FROM claim_payments GROUP BY claim_id) p ON p.claim_id = c.id "
)


def _payable(claim: dict[str, object]) -> int | None:
    """Approved less deductible, floored at zero; None before approval."""
    approved = claim["approved_cents"]
    if approved is None:
        return None
    return max(as_int(approved) - as_int(claim["deductible_cents"]), 0)


def _with_amounts(claim: dict[str, object]) -> dict[str, object]:
    payable = _payable(claim)
    claim["payable_cents"] = payable
    claim["outstanding_cents"] = None if payable is None else payable - as_int(claim["paid_cents"])
    return claim


def file_claim(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    policy_number: str,
    incident_on: str,
    description: str,
    claimed_cents: int,
    deductible_cents: int = 0,
    filed_on: str = "",
) -> dict[str, object]:
    """File a new claim; it starts ``filed`` with nothing approved."""
    clean_policy = require_text(policy_number, "policy_number", max_length=64)
    clean_description = require_text(description, "description", max_length=2000)
    incident = parse_date(incident_on, "incident_on")
    filed = parse_date(filed_on, "filed_on") if filed_on else date.today()
    if filed < incident:
        raise ValidationError(
            "filed_before_incident",
            f"filed_on {filed.isoformat()} is before incident_on {incident.isoformat()}",
        )
    require_positive(claimed_cents, "claimed_cents")
    require_non_negative(deductible_cents, "deductible_cents")
    with write_transaction(conn):
        get_vessel(conn, vessel_id)
        cur = conn.execute(
            "INSERT INTO claims (vessel_id, policy_number, incident_on, description, "
            "claimed_cents, deductible_cents, status, filed_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'filed', ?, ?)",
            (
                vessel_id,
                clean_policy,
                incident.isoformat(),
                clean_description,
                claimed_cents,
                deductible_cents,
                filed.isoformat(),
                utc_now(),
            ),
        )
        claim_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "file",
            "claim",
            claim_id,
            f"{claimed_cents} under policy {clean_policy}",
        )
    return get_claim(conn, claim_id)


def get_claim(conn: sqlite3.Connection, claim_id: int) -> dict[str, object]:
    require_positive(claim_id, "claim_id")
    found = fetch_one(conn, _CLAIM_SELECT + "WHERE c.id = ?", claim_id, "claim")
    return _with_amounts(found)


def list_claims(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", CLAIM_STATUSES)
    rows = conn.execute(
        _CLAIM_SELECT + "WHERE (? = 0 OR c.vessel_id = ?) AND (? = '' OR c.status = ?) "
        "ORDER BY c.filed_on, c.id LIMIT ?",
        (vessel_id, vessel_id, status, status, limit),
    ).fetchall()
    return [_with_amounts(row) for row in rows_to_dicts(rows)]


def _transition(
    conn: sqlite3.Connection,
    actor: str,
    claim_id: int,
    *,
    allowed: tuple[str, ...],
    target: str,
    action: str,
    detail: str = "",
    assignments: str = "",
    params: tuple[object, ...] = (),
) -> dict[str, object]:
    with write_transaction(conn):
        claim = get_claim(conn, claim_id)
        status = str(claim["status"])
        if status not in allowed:
            raise StateError(
                "invalid_claim_transition",
                f"claim {claim_id} is {status}; cannot move to {target}",
            )
        # ``assignments`` is a fixed internal fragment, never caller input.
        conn.execute(
            f"UPDATE claims SET status = ?{assignments} WHERE id = ?",  # noqa: S608
            (target, *params, claim_id),
        )
        audit(conn, actor, action, "claim", claim_id, detail or f"{status}->{target}")
    return get_claim(conn, claim_id)


def start_review(conn: sqlite3.Connection, actor: str, claim_id: int) -> dict[str, object]:
    """Move a filed claim into review."""
    return _transition(
        conn, actor, claim_id, allowed=("filed",), target="under_review", action="review"
    )


def approve_claim(
    conn: sqlite3.Connection, actor: str, claim_id: int, approved_cents: int
) -> dict[str, object]:
    """Approve a filed or under-review claim for at most the claimed amount.

    Approval at or below the deductible leaves nothing payable and settles
    the claim directly to ``paid``.
    """
    require_non_negative(approved_cents, "approved_cents")
    with write_transaction(conn):
        claim = get_claim(conn, claim_id)
        status = str(claim["status"])
        if status not in ("filed", "under_review"):
            raise StateError(
                "invalid_claim_transition",
                f"claim {claim_id} is {status}; cannot move to approved",
            )
        claimed = as_int(claim["claimed_cents"])
        if approved_cents > claimed:
            raise ConflictError(
                "approved_exceeds_claimed",
                f"claim {claim_id} claimed {claimed} cents; " f"cannot approve {approved_cents}",
            )
        payable = max(approved_cents - as_int(claim["deductible_cents"]), 0)
        target = "paid" if payable == 0 else "approved"
        conn.execute(
            "UPDATE claims SET status = ?, approved_cents = ? WHERE id = ?",
            (target, approved_cents, claim_id),
        )
        audit(
            conn,
            actor,
            "approve",
            "claim",
            claim_id,
            f"approved {approved_cents} of {claimed}; payable {payable}",
        )
    return get_claim(conn, claim_id)


def deny_claim(
    conn: sqlite3.Connection, actor: str, claim_id: int, reason: str
) -> dict[str, object]:
    """Deny a filed or under-review claim; the reason is kept on the record."""
    clean_reason = require_text(reason, "reason", max_length=2000)
    return _transition(
        conn,
        actor,
        claim_id,
        allowed=("filed", "under_review"),
        target="denied",
        action="deny",
        detail=clean_reason,
        assignments=", denial_reason = ?",
        params=(clean_reason,),
    )


def record_claim_payment(
    conn: sqlite3.Connection,
    actor: str,
    *,
    claim_id: int,
    amount_cents: int,
    paid_on: str = "",
    reference: str = "",
) -> dict[str, object]:
    """Record an insurer payment against an approved claim.

    Total payments may not exceed the payable amount (approved less
    deductible); reaching it exactly moves the claim to ``paid``.
    """
    require_positive(amount_cents, "amount_cents")
    paid = parse_date(paid_on, "paid_on") if paid_on else date.today()
    clean_reference = reference.strip()
    if len(clean_reference) > 200:
        raise ValidationError("field_too_long", "reference must be at most 200 characters")
    with write_transaction(conn):
        claim = get_claim(conn, claim_id)
        status = str(claim["status"])
        if status not in ("approved", "paid"):
            raise StateError(
                "claim_not_payable",
                f"claim {claim_id} is {status}; payments need an approved claim",
            )
        if paid.isoformat() < str(claim["filed_on"]):
            raise ValidationError(
                "paid_before_filed",
                f"paid_on {paid.isoformat()} is before filed_on {claim['filed_on']}",
            )
        payable = _payable(claim)
        outstanding = (payable or 0) - as_int(claim["paid_cents"])
        if amount_cents > outstanding:
            raise ConflictError(
                "claim_overpayment",
                f"claim {claim_id} has {outstanding} cents outstanding; "
                f"cannot pay {amount_cents}",
            )
        conn.execute(
            "INSERT INTO claim_payments (claim_id, amount_cents, paid_on, "
            "reference, created_at) VALUES (?, ?, ?, ?, ?)",
            (claim_id, amount_cents, paid.isoformat(), clean_reference, utc_now()),
        )
        if amount_cents == outstanding:
            conn.execute("UPDATE claims SET status = 'paid' WHERE id = ?", (claim_id,))
        audit(
            conn,
            actor,
            "payment",
            "claim",
            claim_id,
            f"paid {amount_cents} on {paid.isoformat()}",
        )
    return get_claim(conn, claim_id)


def list_claim_payments(conn: sqlite3.Connection, claim_id: int) -> list[dict[str, object]]:
    get_claim(conn, claim_id)
    rows = conn.execute(
        "SELECT * FROM claim_payments WHERE claim_id = ? ORDER BY paid_on, id",
        (claim_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def close_claim(conn: sqlite3.Connection, actor: str, claim_id: int) -> dict[str, object]:
    """Close a denied or fully paid claim; open claims cannot be closed."""
    return _transition(
        conn, actor, claim_id, allowed=("denied", "paid"), target="closed", action="close"
    )


def claims_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Counts and claimed totals by status, plus money still owed.

    Outstanding is the payable amount (approved less deductible, floored at
    zero) minus payments, over claims still in ``approved``; a claim leaves
    that set the moment it is fully paid.
    """
    rows = conn.execute(
        "SELECT status, COUNT(*) AS claims, SUM(claimed_cents) AS claimed_cents, "
        "COALESCE(SUM(approved_cents), 0) AS approved_cents "
        "FROM claims GROUP BY status"
    ).fetchall()
    by_status: dict[str, object] = {
        status: {"claims": 0, "claimed_cents": 0, "approved_cents": 0} for status in CLAIM_STATUSES
    }
    for row in rows_to_dicts(rows):
        by_status[str(row["status"])] = {
            "claims": as_int(row["claims"]),
            "claimed_cents": as_int(row["claimed_cents"]),
            "approved_cents": as_int(row["approved_cents"]),
        }
    outstanding = conn.execute(
        "SELECT COUNT(*) AS claims, COALESCE(SUM("
        "MAX(c.approved_cents - c.deductible_cents, 0) "
        "- COALESCE(p.paid_cents, 0)), 0) AS outstanding_cents "
        "FROM claims c LEFT JOIN (SELECT claim_id, SUM(amount_cents) AS paid_cents "
        "FROM claim_payments GROUP BY claim_id) p ON p.claim_id = c.id "
        "WHERE c.status = 'approved'"
    ).fetchone()
    totals = conn.execute(
        "SELECT (SELECT COALESCE(SUM(amount_cents), 0) FROM claim_payments) "
        "AS total_paid_cents, (SELECT COUNT(*) FROM claims) AS total_claims"
    ).fetchone()
    return {
        "by_status": by_status,
        "total_claims": int(totals["total_claims"]),
        "total_paid_cents": int(totals["total_paid_cents"]),
        "outstanding_claims": int(outstanding["claims"]),
        "outstanding_cents": int(outstanding["outstanding_cents"]),
    }
