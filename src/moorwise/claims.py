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

from moorwise import store, validate
from moorwise.errors import ConflictError, ValidationError
from moorwise.registry import get_vessel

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
    return max(store.as_int(approved) - store.as_int(claim["deductible_cents"]), 0)


def _with_amounts(claim: dict[str, object]) -> dict[str, object]:
    payable = _payable(claim)
    claim["payable_cents"] = payable
    claim["outstanding_cents"] = (
        None if payable is None else payable - store.as_int(claim["paid_cents"])
    )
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
    clean_policy = validate.require_text(policy_number, "policy_number", max_length=64)
    clean_description = validate.require_text(description, "description", max_length=2000)
    incident = validate.parse_date(incident_on, "incident_on")
    filed = validate.parse_date(filed_on, "filed_on") if filed_on else date.today()
    if filed < incident:
        raise ValidationError(
            "filed_before_incident",
            f"filed_on {filed.isoformat()} is before incident_on {incident.isoformat()}",
        )
    validate.require_positive(claimed_cents, "claimed_cents")
    validate.require_non_negative(deductible_cents, "deductible_cents")
    with store.write_transaction(conn):
        get_vessel(conn, vessel_id)
        claim_id = store.insert_row(
            conn,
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
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "file",
            "claim",
            claim_id,
            f"{claimed_cents} under policy {clean_policy}",
        )
    return get_claim(conn, claim_id)


def get_claim(conn: sqlite3.Connection, claim_id: int) -> dict[str, object]:
    found = store.fetch_by_id(conn, _CLAIM_SELECT + "WHERE c.id = ?", claim_id, "claim_id", "claim")
    return _with_amounts(found)


def list_claims(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CLAIM_STATUSES))
    rows = store.fetch_all(
        conn,
        _CLAIM_SELECT + "WHERE (? = 0 OR c.vessel_id = ?) AND (? = '' OR c.status = ?) "
        "ORDER BY c.filed_on, c.id LIMIT ?",
        (vessel_id, vessel_id, status, status, limit),
    )
    return [_with_amounts(row) for row in rows]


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
    with store.write_transaction(conn):
        claim = get_claim(conn, claim_id)
        status = str(claim["status"])
        store.require_state(claim, allowed, "invalid_claim_transition", "claim", claim_id, target)
        if assignments:
            # ``assignments`` is a fixed internal fragment, never caller input.
            conn.execute(
                f"UPDATE claims SET {assignments.removeprefix(', ')} WHERE id = ?",  # noqa: S608
                (*params, claim_id),
            )
        store.set_status(
            conn,
            actor,
            "claims",
            claim_id,
            target,
            action=action,
            detail=detail or f"{status}->{target}",
        )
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
    validate.require_non_negative(approved_cents, "approved_cents")
    with store.write_transaction(conn):
        claim = get_claim(conn, claim_id)
        store.require_state(
            claim,
            ("filed", "under_review"),
            "invalid_claim_transition",
            "claim",
            claim_id,
            "approved",
        )
        claimed = store.as_int(claim["claimed_cents"])
        if approved_cents > claimed:
            raise ConflictError(
                "approved_exceeds_claimed",
                f"claim {claim_id} claimed {claimed} cents; " f"cannot approve {approved_cents}",
            )
        payable = max(approved_cents - store.as_int(claim["deductible_cents"]), 0)
        target = "paid" if payable == 0 else "approved"
        conn.execute(
            "UPDATE claims SET status = ?, approved_cents = ? WHERE id = ?",
            (target, approved_cents, claim_id),
        )
        store.audit(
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
    clean_reason = validate.require_text(reason, "reason", max_length=2000)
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
    validate.require_positive(amount_cents, "amount_cents")
    paid = validate.parse_date(paid_on, "paid_on") if paid_on else date.today()
    clean_reference = reference.strip()
    if len(clean_reference) > 200:
        raise ValidationError("field_too_long", "reference must be at most 200 characters")
    with store.write_transaction(conn):
        claim = get_claim(conn, claim_id)
        store.require_state(claim, ("approved", "paid"), "claim_not_payable", "claim", claim_id)
        if paid.isoformat() < str(claim["filed_on"]):
            raise ValidationError(
                "paid_before_filed",
                f"paid_on {paid.isoformat()} is before filed_on {claim['filed_on']}",
            )
        payable = _payable(claim)
        outstanding = (payable or 0) - store.as_int(claim["paid_cents"])
        if amount_cents > outstanding:
            raise ConflictError(
                "claim_overpayment",
                f"claim {claim_id} has {outstanding} cents outstanding; "
                f"cannot pay {amount_cents}",
            )
        store.insert_row(
            conn,
            "INSERT INTO claim_payments (claim_id, amount_cents, paid_on, "
            "reference, created_at) VALUES (?, ?, ?, ?, ?)",
            (claim_id, amount_cents, paid.isoformat(), clean_reference, store.utc_now()),
        )
        if amount_cents == outstanding:
            conn.execute("UPDATE claims SET status = 'paid' WHERE id = ?", (claim_id,))
        store.audit(
            conn,
            actor,
            "payment",
            "claim",
            claim_id,
            f"paid {amount_cents} on {paid.isoformat()}",
        )
    return get_claim(conn, claim_id)


def list_claim_payments(
    conn: sqlite3.Connection, claim_id: int, *, limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    get_claim(conn, claim_id)
    return store.fetch_all(
        conn,
        "SELECT * FROM claim_payments WHERE claim_id = ? ORDER BY paid_on, id LIMIT ?",
        (claim_id, limit),
    )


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
    rows = store.fetch_all(
        conn,
        "SELECT status, COUNT(*) AS claims, SUM(claimed_cents) AS claimed_cents, "
        "COALESCE(SUM(approved_cents), 0) AS approved_cents "
        "FROM claims GROUP BY status",
    )
    by_status: dict[str, object] = {
        status: {"claims": 0, "claimed_cents": 0, "approved_cents": 0} for status in CLAIM_STATUSES
    }
    for row in rows:
        by_status[str(row["status"])] = {
            "claims": store.as_int(row["claims"]),
            "claimed_cents": store.as_int(row["claimed_cents"]),
            "approved_cents": store.as_int(row["approved_cents"]),
        }
    outstanding = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS claims, COALESCE(SUM("
        "MAX(c.approved_cents - c.deductible_cents, 0) "
        "- COALESCE(p.paid_cents, 0)), 0) AS outstanding_cents "
        "FROM claims c LEFT JOIN (SELECT claim_id, SUM(amount_cents) AS paid_cents "
        "FROM claim_payments GROUP BY claim_id) p ON p.claim_id = c.id "
        "WHERE c.status = 'approved'",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT (SELECT COALESCE(SUM(amount_cents), 0) FROM claim_payments) "
        "AS total_paid_cents, (SELECT COUNT(*) FROM claims) AS total_claims",
    )[0]
    return {
        "by_status": by_status,
        "total_claims": store.as_int(totals["total_claims"]),
        "total_paid_cents": store.as_int(totals["total_paid_cents"]),
        "outstanding_claims": store.as_int(outstanding["claims"]),
        "outstanding_cents": store.as_int(outstanding["outstanding_cents"]),
    }
