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

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS salvage_cases (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    incident_on TEXT NOT NULL,
    description TEXT NOT NULL,
    vessel_value_cents INTEGER NOT NULL CHECK (vessel_value_cents >= 0),
    award_bp INTEGER NOT NULL CHECK (award_bp BETWEEN 0 AND 10000),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'settled', 'closed')),
    settled_cents INTEGER CHECK (settled_cents IS NULL OR settled_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (status != 'open' OR settled_cents IS NULL),
    CHECK (status != 'settled' OR settled_cents IS NOT NULL),
    CHECK (invoice_id IS NULL OR settled_cents IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS salvage_cases_status_incident
    ON salvage_cases (status, incident_on);
CREATE INDEX IF NOT EXISTS salvage_cases_vessel_status
    ON salvage_cases (vessel_id, status);
CREATE INDEX IF NOT EXISTS salvage_cases_customer_status
    ON salvage_cases (customer_id, status);
"""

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
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        if store.as_int(vessel["customer_id"]) != customer_id:
            raise StateError(
                "vessel_customer_mismatch",
                f"vessel {vessel_id} belongs to customer "
                f"{vessel['customer_id']}, not customer {customer_id}",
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
    found = store.fetch_by_id(conn, _SELECT + " WHERE s.id = ?", case_id, "case_id", "salvage_case")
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
    rows = store.fetch_all(
        conn,
        _SELECT + " WHERE (? = '' OR s.status = ?) "
        "AND (? = 0 OR s.customer_id = ?) "
        "AND (? = 0 OR s.vessel_id = ?) "
        "ORDER BY s.incident_on, s.id LIMIT ?",
        (status, status, customer_id, customer_id, vessel_id, vessel_id, limit),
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
        # salvage_cases is not in store.set_status's allowlist, so the
        # status write is manual here and audited in the same transaction.
        conn.execute(
            "UPDATE salvage_cases SET status = 'settled', settled_cents = ? WHERE id = ?",
            (amount, case_id),
        )
        store.audit(
            conn,
            actor,
            "settle",
            "salvage_case",
            case_id,
            f"settled {amount} cents, award {case['award_cents']} cents",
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
        conn.execute("UPDATE salvage_cases SET status = 'closed' WHERE id = ?", (case_id,))
        store.audit(conn, actor, "close", "salvage_case", case_id, "closed")
    return get_case(conn, case_id)


def invoice_case(
    conn: sqlite3.Connection,
    actor: str,
    case_id: int,
    *,
    due_date: str,
) -> dict[str, object]:
    """Invoice a settled case once, at the settled amount."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        case = get_case(conn, case_id)
        store.require_state(case, "settled", "salvage_case_not_settled", "salvage_case", case_id)
        if case["invoice_id"] is not None:
            raise StateError(
                "salvage_case_already_invoiced",
                f"salvage_case {case_id} was already invoiced as invoice {case['invoice_id']}",
            )
        settled = store.as_int(case["settled_cents"])
        if settled == 0:
            raise StateError(
                "no_salvage_charge",
                f"salvage_case {case_id} settled at zero; there is nothing to invoice",
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(case["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Salvage award {case['vessel_name']} "
                    f"({case['vessel_registration']}) "
                    f"incident {case['incident_on']}",
                    1,
                    settled,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        # The brief's column is invoice_id, not invoiced_invoice_id, so
        # store.mark_invoiced does not apply; link and audit manually.
        conn.execute(
            "UPDATE salvage_cases SET invoice_id = ? WHERE id = ?",
            (invoice_id, case_id),
        )
        store.audit(
            conn,
            actor,
            "invoice",
            "salvage_case",
            case_id,
            f"invoice {invoice_id} for {settled} cents",
        )
    return invoice


def salvage_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Cases by status, open award exposure, settled and invoiced money."""
    counts = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM salvage_cases GROUP BY status",
        SALVAGE_STATUSES,
    )
    # Integer division in SQLite truncates toward zero; values and
    # rates are non-negative, so this is the same floor as the award
    # computed per case in Python.
    open_award = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(vessel_value_cents * award_bp / 10000), 0) "
        "FROM salvage_cases WHERE status = 'open'",
    )
    settled_total = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(settled_cents), 0) FROM salvage_cases "
        "WHERE settled_cents IS NOT NULL",
    )
    uninvoiced = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM salvage_cases " "WHERE status = 'settled' AND invoice_id IS NULL",
    )
    uninvoiced_cents = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(settled_cents), 0) FROM salvage_cases "
        "WHERE status = 'settled' AND invoice_id IS NULL",
    )
    # Revenue is summed from invoice lines, not settled amounts, so
    # the report shows what was actually billed.
    revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) "
        "FROM salvage_cases s JOIN invoice_lines l "
        "ON l.invoice_id = s.invoice_id",
    )
    return {
        "by_status": counts,
        "open_award_cents": open_award,
        "settled_cents": settled_total,
        "uninvoiced_settled_cases": uninvoiced,
        "uninvoiced_settled_cents": uninvoiced_cents,
        "invoiced_cases": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM salvage_cases WHERE invoice_id IS NOT NULL",
        ),
        "invoiced_revenue_cents": revenue,
    }
