import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.billing import create_invoice, issue_invoice, record_payment
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.reconciliation import (
    SCHEMA_SQL,
    auto_match,
    get_bank_line,
    ignore_line,
    import_bank_lines,
    list_bank_lines,
    manual_match,
    reconciliation_report,
)
from moorwise.registry import create_customer
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    yield connection
    connection.close()


def make_payment(conn: sqlite3.Connection, amount: int, received_date: str) -> int:
    """One issued invoice paid in full; returns the payment id."""
    invoice = create_invoice(
        conn, ACTOR, customer_id=1, due_date="2027-12-31", lines=[("Berthing", 1, amount)]
    )
    invoice_id = int(str(invoice["id"]))
    issue_invoice(conn, ACTOR, invoice_id, "2027-01-01")
    paid = record_payment(
        conn,
        ACTOR,
        invoice_id=invoice_id,
        amount_cents=amount,
        method="transfer",
        received_date=received_date,
    )
    return int(str(paid["payment_id"]))


def bank_line(
    statement_date: str, amount: int, description: str = "Transfer in", reference: str = ""
) -> dict[str, object]:
    return {
        "statement_date": statement_date,
        "description": description,
        "amount_cents": amount,
        "reference": reference,
    }


def audit_actions(conn: sqlite3.Connection) -> list[tuple[str, str, int]]:
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log WHERE entity = 'bank_line' " "ORDER BY id"
    ).fetchall()
    return [(row["action"], row["entity"], row["entity_id"]) for row in rows]


def test_import_signed_lines_with_defaults(conn: sqlite3.Connection) -> None:
    imported = import_bank_lines(
        conn,
        ACTOR,
        [
            bank_line("2027-02-10", 10000, reference="INV-1"),
            {"statement_date": "2027-02-11", "description": "Bank fee", "amount_cents": -250},
        ],
    )
    assert [(line["id"], line["amount_cents"], line["status"]) for line in imported] == [
        (1, 10000, "unmatched"),
        (2, -250, "unmatched"),
    ]
    assert imported[0]["reference"] == "INV-1"
    assert imported[1]["reference"] == ""
    assert imported[0]["payment_id"] is None
    assert audit_actions(conn) == [
        ("import", "bank_line", 1),
        ("import", "bank_line", 2),
    ]


@pytest.mark.parametrize(
    "bad_line",
    [
        {"statement_date": "2027-02-30", "description": "X", "amount_cents": 100},
        {"statement_date": "10/02/2027", "description": "X", "amount_cents": 100},
        {"statement_date": "2027-02-10", "description": "  ", "amount_cents": 100},
        {"statement_date": "2027-02-10", "description": "X", "amount_cents": 0},
        {"statement_date": "2027-02-10", "description": "X", "amount_cents": True},
        {"statement_date": "2027-02-10", "description": "X", "amount_cents": "100"},
        {"statement_date": "2027-02-10", "description": "X"},
        {
            "statement_date": "2027-02-10",
            "description": "X",
            "amount_cents": 100,
            "balance": 5,
        },
    ],
)
def test_import_is_all_or_nothing(conn: sqlite3.Connection, bad_line: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        import_bank_lines(conn, ACTOR, [bank_line("2027-02-10", 10000), bad_line])
    assert list_bank_lines(conn) == []


def test_import_empty_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as excinfo:
        import_bank_lines(conn, ACTOR, [])
    assert excinfo.value.code == "no_bank_lines"


def test_list_filter_and_invalid_status(conn: sqlite3.Connection) -> None:
    import_bank_lines(conn, ACTOR, [bank_line("2027-02-12", 5000), bank_line("2027-02-10", 7000)])
    ignore_line(conn, ACTOR, 1)
    # Oldest statement date first, whatever the import order.
    assert [line["id"] for line in list_bank_lines(conn)] == [2, 1]
    assert [line["id"] for line in list_bank_lines(conn, status="unmatched")] == [2]
    assert [line["id"] for line in list_bank_lines(conn, status="ignored")] == [1]
    assert list_bank_lines(conn, status="matched") == []
    with pytest.raises(ValidationError):
        list_bank_lines(conn, status="pending")


def test_auto_match_within_three_days_either_side(conn: sqlite3.Connection) -> None:
    early = make_payment(conn, 10000, "2027-02-07")
    late = make_payment(conn, 20000, "2027-02-13")
    import_bank_lines(conn, ACTOR, [bank_line("2027-02-10", 10000), bank_line("2027-02-10", 20000)])
    matched = auto_match(conn, ACTOR)
    assert [(pair["bank_line_id"], pair["payment_id"]) for pair in matched] == [
        (1, early),
        (2, late),
    ]
    assert matched[0]["amount_cents"] == 10000
    assert matched[0]["statement_date"] == "2027-02-10"
    assert matched[0]["received_date"] == "2027-02-07"
    line = get_bank_line(conn, 1)
    assert line["status"] == "matched"
    assert line["payment_id"] == early
    assert line["payment_received_date"] == "2027-02-07"
    # A second run has nothing left to pair.
    assert auto_match(conn, ACTOR) == []


def test_auto_match_outside_window_and_debit_lines(conn: sqlite3.Connection) -> None:
    make_payment(conn, 10000, "2027-02-06")
    make_payment(conn, 30000, "2027-02-14")
    import_bank_lines(
        conn,
        ACTOR,
        [
            bank_line("2027-02-10", 10000),  # payment 4 days before
            bank_line("2027-02-10", 30000),  # payment 4 days after
            bank_line("2027-02-10", -10000, description="Refund out"),
        ],
    )
    assert auto_match(conn, ACTOR) == []
    assert [line["status"] for line in list_bank_lines(conn)] == ["unmatched"] * 3


def test_auto_match_oldest_payment_first_one_to_one(conn: sqlite3.Connection) -> None:
    oldest = make_payment(conn, 10000, "2027-02-01")
    newer = make_payment(conn, 10000, "2027-02-04")
    import_bank_lines(conn, ACTOR, [bank_line("2027-02-04", 10000)])
    matched = auto_match(conn, ACTOR)
    # Both payments are in window; the oldest is claimed.
    assert [pair["payment_id"] for pair in matched] == [oldest]
    import_bank_lines(conn, ACTOR, [bank_line("2027-02-05", 10000)])
    matched = auto_match(conn, ACTOR)
    # The claimed payment is never reused; the remaining one pairs.
    assert [pair["payment_id"] for pair in matched] == [newer]
    assert auto_match(conn, ACTOR) == []


def test_auto_match_two_lines_one_payment_oldest_line_wins(
    conn: sqlite3.Connection,
) -> None:
    payment = make_payment(conn, 10000, "2027-02-10")
    import_bank_lines(conn, ACTOR, [bank_line("2027-02-11", 10000), bank_line("2027-02-09", 10000)])
    matched = auto_match(conn, ACTOR)
    assert [(pair["bank_line_id"], pair["payment_id"]) for pair in matched] == [(2, payment)]
    assert get_bank_line(conn, 1)["status"] == "unmatched"


def test_auto_match_amount_must_agree_exactly(conn: sqlite3.Connection) -> None:
    make_payment(conn, 9999, "2027-02-10")
    import_bank_lines(conn, ACTOR, [bank_line("2027-02-10", 10000)])
    assert auto_match(conn, ACTOR) == []


def test_manual_match_outside_window(conn: sqlite3.Connection) -> None:
    payment = make_payment(conn, 10000, "2027-01-05")
    import_bank_lines(conn, ACTOR, [bank_line("2027-02-10", 10000)])
    line = manual_match(conn, ACTOR, 1, payment)
    assert line["status"] == "matched"
    assert line["payment_id"] == payment
    assert ("match", "bank_line", 1) in audit_actions(conn)


def test_manual_match_refusals(conn: sqlite3.Connection) -> None:
    payment = make_payment(conn, 10000, "2027-02-10")
    other = make_payment(conn, 10000, "2027-02-10")
    import_bank_lines(
        conn,
        ACTOR,
        [
            bank_line("2027-02-10", 10000),
            bank_line("2027-02-10", 10000),
            bank_line("2027-02-10", 9000),
            bank_line("2027-02-10", -10000, description="Refund out"),
        ],
    )
    manual_match(conn, ACTOR, 1, payment)
    # Already matched line, and payment claimed by another line.
    with pytest.raises(StateError) as excinfo:
        manual_match(conn, ACTOR, 1, other)
    assert excinfo.value.code == "bank_line_already_matched"
    with pytest.raises(ConflictError) as excinfo:
        manual_match(conn, ACTOR, 2, payment)
    assert excinfo.value.code == "payment_already_matched"
    # Amounts must agree, including sign.
    with pytest.raises(ConflictError) as excinfo:
        manual_match(conn, ACTOR, 3, other)
    assert excinfo.value.code == "amount_mismatch"
    with pytest.raises(ConflictError) as excinfo:
        manual_match(conn, ACTOR, 4, other)
    assert excinfo.value.code == "amount_mismatch"
    # Unknown records.
    with pytest.raises(NotFoundError) as excinfo:
        manual_match(conn, ACTOR, 99, other)
    assert excinfo.value.code == "bank_line_not_found"
    with pytest.raises(NotFoundError) as excinfo:
        manual_match(conn, ACTOR, 2, 99)
    assert excinfo.value.code == "payment_not_found"
    # None of the refusals changed state.
    assert get_bank_line(conn, 2)["status"] == "unmatched"
    assert get_bank_line(conn, 3)["status"] == "unmatched"


def test_ignore_line_transitions(conn: sqlite3.Connection) -> None:
    payment = make_payment(conn, 10000, "2027-02-10")
    import_bank_lines(
        conn,
        ACTOR,
        [bank_line("2027-02-10", -250, description="Bank fee"), bank_line("2027-02-10", 10000)],
    )
    ignored = ignore_line(conn, ACTOR, 1)
    assert ignored["status"] == "ignored"
    with pytest.raises(StateError) as excinfo:
        ignore_line(conn, ACTOR, 1)
    assert excinfo.value.code == "bank_line_ignored"
    with pytest.raises(StateError) as excinfo:
        manual_match(conn, ACTOR, 1, payment)
    assert excinfo.value.code == "bank_line_ignored"
    manual_match(conn, ACTOR, 2, payment)
    with pytest.raises(StateError) as excinfo:
        ignore_line(conn, ACTOR, 2)
    assert excinfo.value.code == "bank_line_already_matched"
    with pytest.raises(NotFoundError):
        ignore_line(conn, ACTOR, 99)


def test_report_exact_totals(conn: sqlite3.Connection) -> None:
    matched_payment = make_payment(conn, 10000, "2027-02-10")
    make_payment(conn, 40000, "2027-02-10")  # never appears on the statement
    import_bank_lines(
        conn,
        ACTOR,
        [
            bank_line("2027-02-10", 10000),
            bank_line("2027-02-11", 7000),
            bank_line("2027-02-11", -250, description="Bank fee"),
            bank_line("2027-02-12", -1000, description="Own account transfer"),
        ],
    )
    manual_match(conn, ACTOR, 1, matched_payment)
    ignore_line(conn, ACTOR, 4)
    report = reconciliation_report(conn)
    assert report["total_lines"] == 4
    assert report["unmatched_count"] == 2
    assert report["unmatched_total_cents"] == 6750
    assert report["unmatched_credit_cents"] == 7000
    assert report["unmatched_debit_cents"] == -250
    assert report["matched_count"] == 1
    assert report["matched_total_cents"] == 10000
    assert report["ignored_count"] == 1
    assert report["ignored_total_cents"] == -1000
    assert report["unmatched_payments_count"] == 1
    assert report["unmatched_payments_total_cents"] == 40000
    statuses = {entry["status"]: entry["lines"] for entry in report["statuses"]}  # type: ignore[attr-defined]
    assert statuses == {"unmatched": 2, "matched": 1, "ignored": 1}


def test_report_empty(conn: sqlite3.Connection) -> None:
    report = reconciliation_report(conn)
    assert report["total_lines"] == 0
    assert report["unmatched_count"] == 0
    assert report["unmatched_total_cents"] == 0
    assert report["matched_total_cents"] == 0
    assert report["unmatched_payments_count"] == 0
    assert report["unmatched_payments_total_cents"] == 0
