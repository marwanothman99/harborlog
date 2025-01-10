"""Salvage cases: recovering a vessel and charging the salvage award.

A case is opened for one vessel and its owner after an incident, with
the salved vessel value and the agreed award rate in basis points.
The award is ``vessel_value_cents * award_bp // 10000`` (floored,
never rounded up at the owner's expense). A case moves open ->
settled -> closed, or open -> closed when the claim is abandoned.
Settlement records the amount actually agreed, defaulting to the
computed award; it may differ from the award after negotiation but
never exceeds the salved value, which is the legal ceiling on a
salvage award. Only a settled case can be invoiced, exactly once, at
the settled amount; a case settled at zero has nothing to invoice
and may be closed directly. A settled case with money outstanding
cannot be closed until it has been invoiced, so billing cannot be
lost by closing the file early. Only one case per vessel may be
open at a time: two live claims on the same hull would double-count
the same recovery.
"""

from __future__ import annotations

import sqlite3

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError, ValidationError

SALVAGE_STATUSES = ("open", "settled", "closed")
MAX_AWARD_BP = 10000

_SELECT = (
    "SELECT s.*, v.name AS vessel_name, v.registration AS vessel_registration, "
    "c.name AS customer_name FROM salvage_cases s "
    "JOIN vessels v ON v.id = s.vessel_id "
    "JOIN customers c ON c.id = s.customer_id"
)


def _award_cents(vessel_value_cents: int, award_bp: int) -> int:
    return vessel_value_cents * award_bp // MAX_AWARD_BP


def _with_award(case: dict[str, object]) -> dict[str, object]:
    case["award_cents"] = _award_cents(
        store.as_int(case["vessel_value_cents"]), store.as_int(case["award_bp"])
    )
    return case


def open_case(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    incident_on: str,
    description: str,
    vessel_value_cents: int,
    award_bp: int,
) -> dict[str, object]:
    """Open a salvage case; the returned row carries ``award_cents``."""
    clean_description = validate.require_text(description, "description", max_length=500)
    incident = validate.parse_date(incident_on, "incident_on")
    validate.require_non_negative(vessel_value_cents, "vessel_value_cents")
    validate.require_non_negative(award_bp, "award_bp")
    if award_bp > MAX_AWARD_BP:
        raise ValidationError(
            "award_bp_out_of_range",
            f"award_bp must be between 0 and {MAX_AWARD_BP}, got {award_bp}",
        )
    with store.write_transaction(conn):
        vessel = jobs_common.require_owned_vessel(
            conn, vessel_id, customer_id, customer_first=True, mismatch_error=StateError
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM salvage_cases WHERE vessel_id = ? AND status = 'open'",
            (vessel_id,),
            "salvage_case_already_open",
            f"vessel {vessel_id} already has open salvage case {{clash}}",
        )
        case_id = store.insert_row(
            conn,
            "INSERT INTO salvage_cases (vessel_id, customer_id, incident_on, "
            "description, vessel_value_cents, award_bp, status, settled_cents, "
            "invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'open', NULL, NULL, ?)",
            (
                vessel_id,
                customer_id,
                incident.isoformat(),
                clean_description,
                vessel_value_cents,
                award_bp,
                store.utc_now(),
            ),
        )
        award = _award_cents(vessel_value_cents, award_bp)
        store.audit(
            conn,
            actor,
            "open",
            "salvage_case",
            case_id,
            f"{vessel['name']} incident {incident.isoformat()}, "
            f"value {vessel_value_cents} cents at {award_bp}bp, "
            f"award {award} cents",
        )
    return get_case(conn, case_id)


def get_case(conn: sqlite3.Connection, case_id: int) -> dict[str, object]:
    found = jobs_common.get_record(conn, _SELECT, case_id, "case_id", "salvage_case", alias="s")
    return _with_award(found)


def list_cases(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    customer_id: int = 0,
    vessel_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SALVAGE_STATUSES))
    if customer_id:
        validate.require_positive(customer_id, "customer_id")
    if vessel_id:
        validate.require_positive(vessel_id, "vessel_id")
    rows = jobs_common.list_filtered(
        conn,
        _SELECT,
        [("s.status", status), ("s.customer_id", customer_id), ("s.vessel_id", vessel_id)],
        "s.incident_on, s.id",
        limit,
    )
    return [_with_award(row) for row in rows]


def case_award(conn: sqlite3.Connection, case_id: int) -> dict[str, object]:
    """The computed award for a case: value times rate, floored."""
    case = get_case(conn, case_id)
    return {
        "case_id": store.as_int(case["id"]),
        "vessel_value_cents": store.as_int(case["vessel_value_cents"]),
        "award_bp": store.as_int(case["award_bp"]),
        "award_cents": store.as_int(case["award_cents"]),
    }


def settle_case(
    conn: sqlite3.Connection,
    actor: str,
    case_id: int,
    *,
    settled_cents: int | None = None,
) -> dict[str, object]:
    """Settle an open case, defaulting to the computed award.

    A negotiated amount may differ from the award but never exceeds
    the salved vessel value.
    """
    if settled_cents is not None:
        validate.require_non_negative(settled_cents, "settled_cents")
    with store.write_transaction(conn):
        case = get_case(conn, case_id)
        store.require_state(case, "open", "invalid_salvage_transition", "salvage_case", case_id)
        amount = store.as_int(case["award_cents"]) if settled_cents is None else settled_cents
        value = store.as_int(case["vessel_value_cents"])
        if amount > value:
            raise StateError(
                "settlement_exceeds_value",
                f"settlement {amount} cents exceeds the salved vessel "
                f"value {value} cents on salvage_case {case_id}",
            )
        jobs_common.update_status(
            conn,
            actor,
            "salvage_cases",
            "salvage_case",
            case_id,
            "settled",
            "settle",
            f"settled {amount} cents, award {case['award_cents']} cents",
            extra={"settled_cents": amount},
        )
    return get_case(conn, case_id)


def close_case(conn: sqlite3.Connection, actor: str, case_id: int) -> dict[str, object]:
    """Close a case: abandoned while open, or settled and billed.

    A settled case with money outstanding must be invoiced first; a
    zero settlement has nothing to bill and closes directly.
    """
    with store.write_transaction(conn):
        case = get_case(conn, case_id)
        store.require_state(
            case,
            ("open", "settled"),
            "invalid_salvage_transition",
            "salvage_case",
            case_id,
            "closed",
        )
        settled = case["settled_cents"]
        if (
            case["status"] == "settled"
            and case["invoice_id"] is None
            and isinstance(settled, int)
            and settled > 0
        ):
            raise StateError(
                "salvage_case_not_invoiced",
                f"salvage_case {case_id} settled at {settled} cents "
                "and has not been invoiced; invoice it before closing",
            )
        jobs_common.update_status(
            conn,
            actor,
            "salvage_cases",
            "salvage_case",
            case_id,
            "closed",
            "close",
            "closed",
        )
    return get_case(conn, case_id)


def invoice_case(
    conn: sqlite3.Connection,
    actor: str,
    case_id: int,
    *,
    due_date: str,
) -> dict[str, object]:
    """Invoice a settled case once, at the settled amount."""
    with jobs_common.invoicing(
        conn, "salvage_case", case_id, get_case, due_date, "settled", "salvage_case_not_settled"
    ) as case:
        settled = store.as_int(case["settled_cents"])
        if settled == 0:
            raise StateError(
                "no_salvage_charge",
                f"salvage_case {case_id} settled at zero; there is nothing to invoice",
            )
        invoice = jobs_common.link_invoice(
            conn,
            actor,
            "salvage_cases",
            "salvage_case",
            case_id,
            store.as_int(case["customer_id"]),
            due_date,
            [
                (
                    f"Salvage award {case['vessel_name']} "
                    f"({case['vessel_registration']}) "
                    f"incident {case['incident_on']}",
                    1,
                    settled,
                )
            ],
            audit_detail=lambda invoice_id: f"invoice {invoice_id} for {settled} cents",
        )
    return invoice


def salvage_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Cases by status, open award exposure, settled and invoiced money."""
    counts = jobs_common.status_counts(conn, "salvage_cases", SALVAGE_STATUSES)
    # Integer division in SQLite truncates toward zero; values and
    # rates are non-negative, so this is the same floor as the award
    # computed per case in Python.
    open_award = jobs_common.aggregate(
        conn,
        "salvage_cases",
        "COALESCE(SUM(vessel_value_cents * award_bp / 10000), 0)",
        "WHERE status = 'open'",
    )
    settled_total = jobs_common.aggregate(
        conn, "salvage_cases", "COALESCE(SUM(settled_cents), 0)", "WHERE settled_cents IS NOT NULL"
    )
    uninvoiced = jobs_common.aggregate(
        conn, "salvage_cases", "COUNT(*)", "WHERE status = 'settled' AND invoice_id IS NULL"
    )
    uninvoiced_cents = jobs_common.aggregate(
        conn,
        "salvage_cases",
        "COALESCE(SUM(settled_cents), 0)",
        "WHERE status = 'settled' AND invoice_id IS NULL",
    )
    # Revenue is summed from invoice lines, not settled amounts, so
    # the report shows what was actually billed.
    revenue = jobs_common.invoiced_revenue(conn, "salvage_cases")
    return {
        "by_status": counts,
        "open_award_cents": open_award,
        "settled_cents": settled_total,
        "uninvoiced_settled_cases": uninvoiced,
        "uninvoiced_settled_cents": uninvoiced_cents,
        "invoiced_cases": jobs_common.invoiced_count(conn, "salvage_cases"),
        "invoiced_revenue_cents": revenue,
    }
