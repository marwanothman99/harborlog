"""Exact-value tests for harborlog.reporting."""

from datetime import date, timedelta

import pytest

from harborlog.errors import ValidationError
from harborlog.reporting import (
    InvoiceRow,
    arrears_buckets,
    balance_cents,
    collection_rate_basis_points,
    revenue_by_month,
    top_customers,
)

TODAY = date(2026, 6, 15)


def row(
    *,
    customer_id: int = 1,
    customer_name: str = "Alice",
    issued: date = date(2026, 1, 10),
    due: date = date(2026, 2, 9),
    total_cents: int = 1_000,
    paid_cents: int = 0,
    status: str = "issued",
) -> InvoiceRow:
    return InvoiceRow(
        customer_id=customer_id,
        customer_name=customer_name,
        issued=issued,
        due=due,
        total_cents=total_cents,
        paid_cents=paid_cents,
        status=status,
    )


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"status": "overdue"}, "invalid_invoice_status"),
        ({"status": ""}, "invalid_invoice_status"),
        ({"total_cents": -1}, "invalid_invoice_amount"),
        ({"paid_cents": -1}, "invalid_invoice_amount"),
        ({"total_cents": 100, "paid_cents": 101}, "paid_exceeds_total"),
    ],
)
def test_invoice_row_validation(kwargs: dict[str, object], code: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        row(**kwargs)  # type: ignore[arg-type]
    assert excinfo.value.code == code


@pytest.mark.parametrize("status", ["draft", "issued", "partial", "paid", "void"])
def test_invoice_row_accepts_known_statuses(status: str) -> None:
    assert row(status=status, total_cents=0, paid_cents=0).status == status


def test_balance_cents_by_status() -> None:
    assert balance_cents(row(status="issued", paid_cents=250)) == 750
    assert balance_cents(row(status="partial", paid_cents=999)) == 1
    assert balance_cents(row(status="paid", paid_cents=1_000)) == 0
    # Draft balance is arithmetic; arrears exclusion is separate.
    assert balance_cents(row(status="draft", paid_cents=250)) == 750
    # Void is annulled whatever was recorded.
    assert balance_cents(row(status="void", paid_cents=250)) == 0
    assert balance_cents(row(status="void", paid_cents=0)) == 0


def test_arrears_buckets_boundaries_and_exclusions() -> None:
    # (days overdue, balance) pairs straddling every bucket boundary.
    cases = [
        (-5, 50),  # not yet due -> current
        (0, 100),  # due today -> current
        (1, 200),
        (30, 300),
        (31, 400),
        (60, 500),
        (61, 600),
        (90, 700),
        (91, 800),
        (365, 900),
    ]
    rows = [
        row(
            due=TODAY - timedelta(days=days),
            total_cents=balance,
            status="partial" if days % 2 else "issued",
        )
        for days, balance in cases
    ]
    rows += [
        # None of these may contribute, however overdue they look.
        row(due=TODAY - timedelta(days=200), total_cents=10_000, status="draft"),
        row(due=TODAY - timedelta(days=200), total_cents=10_000, status="void"),
        row(
            due=TODAY - timedelta(days=200),
            total_cents=10_000,
            paid_cents=10_000,
            status="paid",
        ),
        # Issued but fully paid: zero balance, not arrears.
        row(
            due=TODAY - timedelta(days=200),
            total_cents=10_000,
            paid_cents=10_000,
            status="issued",
        ),
        # Partially paid: only the remaining balance is bucketed.
        row(
            due=TODAY - timedelta(days=10),
            total_cents=1_000,
            paid_cents=999,
            status="partial",
        ),
    ]
    buckets = arrears_buckets(rows, TODAY)
    assert list(buckets) == [
        "current",
        "days_1_30",
        "days_31_60",
        "days_61_90",
        "over_90",
    ]
    assert buckets == {
        "current": 150,
        "days_1_30": 501,  # 200 + 300 + 1 remaining cent
        "days_31_60": 900,
        "days_61_90": 1_300,
        "over_90": 1_700,
    }


def test_arrears_buckets_empty_input() -> None:
    assert arrears_buckets([], TODAY) == {
        "current": 0,
        "days_1_30": 0,
        "days_31_60": 0,
        "days_61_90": 0,
        "over_90": 0,
    }


def test_revenue_by_month_sorted_void_excluded() -> None:
    rows = [
        row(issued=date(2026, 2, 1), total_cents=300, paid_cents=300, status="paid"),
        row(issued=date(2025, 12, 31), total_cents=100, paid_cents=100),
        row(
            issued=date(2026, 2, 28),
            total_cents=500,
            paid_cents=200,
            status="partial",
        ),
        # Draft payments count; only void is excluded.
        row(issued=date(2026, 1, 5), total_cents=50, paid_cents=50, status="draft"),
        row(issued=date(2026, 3, 5), total_cents=999, paid_cents=999, status="void"),
        # A present month with nothing paid still appears, as 0.
        row(issued=date(2026, 4, 5), total_cents=700, paid_cents=0),
    ]
    assert revenue_by_month(rows) == [
        ("2025-12", 100),
        ("2026-01", 50),
        ("2026-02", 500),
        ("2026-04", 0),
    ]
    assert revenue_by_month([]) == []


def test_top_customers_ordering_ties_and_void_exclusion() -> None:
    rows = [
        row(customer_id=2, customer_name="Bob", total_cents=500, paid_cents=500),
        row(customer_id=3, customer_name="Alice", total_cents=500, paid_cents=500),
        row(customer_id=1, customer_name="Alice", total_cents=300, paid_cents=300),
        row(
            customer_id=1,
            customer_name="Alice",
            total_cents=200,
            paid_cents=200,
            status="paid",
        ),
        row(customer_id=4, customer_name="Carol", total_cents=900, paid_cents=900),
        # Void-only customer never appears; unpaid customer appears at 0.
        row(
            customer_id=5,
            customer_name="Dan",
            total_cents=9_999,
            paid_cents=9_999,
            status="void",
        ),
        row(customer_id=6, customer_name="Eve", total_cents=100, paid_cents=0),
        # Carol's void row must not inflate her total.
        row(
            customer_id=4,
            customer_name="Carol",
            total_cents=9_999,
            paid_cents=9_999,
            status="void",
        ),
    ]
    # Paid desc; the 500 tie breaks by name asc, then id asc.
    assert top_customers(rows) == [
        (4, "Carol", 900),
        (1, "Alice", 500),
        (3, "Alice", 500),
        (2, "Bob", 500),
        (6, "Eve", 0),
    ]
    assert top_customers(rows, limit=2) == [(4, "Carol", 900), (1, "Alice", 500)]
    assert top_customers(rows, limit=100) == top_customers(rows)
    assert top_customers([], limit=5) == []


@pytest.mark.parametrize("limit", [0, -1])
def test_top_customers_rejects_non_positive_limit(limit: int) -> None:
    with pytest.raises(ValidationError) as excinfo:
        top_customers([], limit=limit)
    assert excinfo.value.code == "invalid_limit"


def test_collection_rate_basis_points_exact() -> None:
    rows = [
        row(total_cents=1_000, paid_cents=250, status="issued"),
        row(total_cents=1_000, paid_cents=500, status="partial"),
        row(total_cents=2_000, paid_cents=2_000, status="paid"),
        # Draft and void count in neither numerator nor denominator.
        row(total_cents=10_000, paid_cents=10_000, status="draft"),
        row(total_cents=10_000, paid_cents=10_000, status="void"),
    ]
    # 2750 / 4000 = 68.75% exactly.
    assert collection_rate_basis_points(rows) == 6_875


def test_collection_rate_basis_points_floors() -> None:
    rows = [row(total_cents=300, paid_cents=100, status="partial")]
    assert collection_rate_basis_points(rows) == 3_333  # not 3334


def test_collection_rate_basis_points_zero_denominator() -> None:
    assert collection_rate_basis_points([]) == 0
    assert (
        collection_rate_basis_points(
            [
                row(total_cents=100, paid_cents=100, status="draft"),
                row(total_cents=100, paid_cents=100, status="void"),
                row(total_cents=0, paid_cents=0, status="issued"),
            ]
        )
        == 0
    )
    full = [row(total_cents=123, paid_cents=123, status="paid")]
    assert collection_rate_basis_points(full) == 10_000
