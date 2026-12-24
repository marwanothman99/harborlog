"""Refusal branches in core modules that the happy-path suites skip.

Each test pins the stable error code (and that nothing was written) for a
guard that previously had no coverage: work-order targets/transitions,
contract billing periods, invoice splits, credit/invoice customer
mismatches, waitlist matches/transitions, CSV headers, and scalar
rendering.
"""

import sqlite3

import pytest

from harborlog.billing import create_invoice, issue_invoice
from harborlog.contract_billing import invoice_from_contract, split_draft_invoice
from harborlog.contracts import create_contract
from harborlog.credits import allocate_payment, apply_credit, issue_credit
from harborlog.csv_io import import_customers_csv
from harborlog.errors import MoorwiseError
from harborlog.operations import create_work_order, transition_work_order
from harborlog.registry import create_customer
from harborlog.render import render_text
from harborlog.waitlist import join_waitlist, transition_waitlist, waitlist_matches
from tests.conftest import ACTOR


def _code(excinfo: pytest.ExceptionInfo[MoorwiseError]) -> str:
    return excinfo.value.code


def _issued(conn: sqlite3.Connection, customer_id: int = 1, total: int = 5000) -> int:
    invoice = create_invoice(
        conn, ACTOR, customer_id=customer_id, due_date="2027-02-01", lines=[("Berthing", 1, total)]
    )
    invoice_id = int(str(invoice["id"]))
    issue_invoice(conn, ACTOR, invoice_id, "2027-01-17")
    return invoice_id


def test_work_order_needs_a_target(seeded: sqlite3.Connection) -> None:
    with pytest.raises(MoorwiseError) as excinfo:
        create_work_order(seeded, ACTOR, title="Fix the cleat")
    assert _code(excinfo) == "work_order_needs_target"
    count = seeded.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0]
    assert count == 0


def test_work_order_invalid_transition_and_missing_actual_cost(
    seeded: sqlite3.Connection,
) -> None:
    order = create_work_order(seeded, ACTOR, title="Fix the cleat", berth_id=1)
    order_id = int(str(order["id"]))
    with pytest.raises(MoorwiseError) as excinfo:
        transition_work_order(seeded, ACTOR, order_id, "open")
    assert _code(excinfo) == "invalid_work_order_transition"
    with pytest.raises(MoorwiseError) as excinfo:
        transition_work_order(seeded, ACTOR, order_id, "done")
    assert _code(excinfo) == "actual_cost_required"
    done = transition_work_order(seeded, ACTOR, order_id, "done", actual_cents=0)
    assert done["status"] == "done"
    assert done["actual_cents"] == 0


def test_contract_billing_refuses_bad_period_and_draft_contract(
    seeded: sqlite3.Connection,
) -> None:
    contract = create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-01",
        end="2027-07-01",
        monthly_cents=30000,
    )
    contract_id = int(str(contract["id"]))
    with pytest.raises(MoorwiseError) as excinfo:
        invoice_from_contract(
            seeded,
            ACTOR,
            contract_id=contract_id,
            period_start="2027-02-01",
            period_end="2027-02-01",
            due_date="2027-02-15",
        )
    assert _code(excinfo) == "invalid_period"
    with pytest.raises(MoorwiseError) as excinfo:
        invoice_from_contract(
            seeded,
            ACTOR,
            contract_id=contract_id,
            period_start="2027-01-01",
            period_end="2027-02-01",
            due_date="2027-02-15",
        )
    assert _code(excinfo) == "contract_not_active"


def test_split_refuses_misaligned_weights_and_issued_invoice(
    seeded: sqlite3.Connection,
) -> None:
    invoice_id = _issued(seeded)
    with pytest.raises(MoorwiseError) as excinfo:
        split_draft_invoice(
            seeded,
            ACTOR,
            invoice_id=invoice_id,
            customer_ids=[1],
            weights=[],
            due_date="2027-03-01",
        )
    assert _code(excinfo) == "invalid_split"
    with pytest.raises(MoorwiseError) as excinfo:
        split_draft_invoice(
            seeded,
            ACTOR,
            invoice_id=invoice_id,
            customer_ids=[1],
            weights=[1],
            due_date="2027-03-01",
        )
    assert _code(excinfo) == "invoice_not_draft"


def test_credit_customer_mismatch_on_issue_and_apply(seeded: sqlite3.Connection) -> None:
    create_customer(seeded, ACTOR, name="Grace Hopper", email="grace@example.com")
    invoice_id = _issued(seeded, customer_id=1)
    with pytest.raises(MoorwiseError) as excinfo:
        issue_credit(
            seeded,
            ACTOR,
            customer_id=2,
            amount_cents=1000,
            reason="Goodwill",
            invoice_id=invoice_id,
        )
    assert _code(excinfo) == "invoice_customer_mismatch"
    credit = issue_credit(seeded, ACTOR, customer_id=2, amount_cents=1000, reason="Goodwill")
    with pytest.raises(MoorwiseError) as excinfo:
        apply_credit(
            seeded,
            ACTOR,
            credit_id=int(str(credit["id"])),
            invoice_id=invoice_id,
            received_date="2027-01-20",
        )
    assert _code(excinfo) == "invoice_customer_mismatch"


def test_allocate_payment_stops_when_money_runs_out(seeded: sqlite3.Connection) -> None:
    first = _issued(seeded, total=3000)
    second = _issued(seeded, total=3000)
    result = allocate_payment(
        seeded,
        ACTOR,
        customer_id=1,
        amount_cents=3000,
        method="transfer",
        received_date="2027-01-20",
    )
    assert result["allocations"] == [
        {"invoice_id": first, "applied_cents": 3000, "invoice_status": "paid", "balance_cents": 0}
    ]
    assert result["unallocated_cents"] == 0
    balance = seeded.execute("SELECT status FROM invoices WHERE id = ?", (second,)).fetchone()[0]
    assert balance == "issued"


def test_waitlist_no_candidates_and_invalid_transition(seeded: sqlite3.Connection) -> None:
    seeded.execute("UPDATE berths SET status = 'maintenance' WHERE id = 1")
    entry = join_waitlist(
        seeded, ACTOR, vessel_id=1, desired_start="2027-03-01", desired_end="2027-04-01"
    )
    entry_id = int(str(entry["id"]))
    assert waitlist_matches(seeded, entry_id) == []
    with pytest.raises(MoorwiseError) as excinfo:
        transition_waitlist(seeded, ACTOR, entry_id, "waiting")
    assert _code(excinfo) == "invalid_waitlist_transition"


def test_csv_import_refuses_missing_header_and_columns(seeded: sqlite3.Connection) -> None:
    with pytest.raises(MoorwiseError) as excinfo:
        import_customers_csv(seeded, ACTOR, "")
    assert _code(excinfo) == "invalid_csv"
    with pytest.raises(MoorwiseError) as excinfo:
        import_customers_csv(seeded, ACTOR, "name\nAda\n")
    assert _code(excinfo) == "invalid_csv"
    assert "email" in excinfo.value.message


def test_render_scalar_and_scalar_rows() -> None:
    assert render_text(None) == "-"
    assert render_text(True) == "yes"
    assert render_text(42) == "42"
    assert render_text(["a", 2, None]) == "a\n2\n-"
    assert render_text({"outer": {"inner": 1}, "flag": False}) == "flag: no\nouter:\n  inner: 1"
