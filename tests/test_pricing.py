"""Exact-value tests for moorwise.pricing (money is USD cents, int)."""

from dataclasses import FrozenInstanceError
from datetime import date, datetime

import pytest

from moorwise.errors import ValidationError
from moorwise.pricing import (
    StayQuote,
    TaxBreakdown,
    apply_tax,
    deposit_due,
    format_money,
    late_fee,
    parse_money,
    prorate_monthly,
    quote_stay,
    split_cents,
)


def assert_code(code: str, func, *args) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValidationError) as excinfo:
        func(*args)
    assert excinfo.value.code == code


# --- parse_money / format_money -------------------------------------------


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("12", 1200),
        ("12.3", 1230),
        ("12.34", 1234),
        ("$12.34", 1234),
        ("1,234.56", 123456),
        ("$1,234,567.89", 123456789),
        ("0", 0),
        ("0.00", 0),
        ("0.01", 1),
        ("0.1", 10),
        ("$0.99", 99),
        ("1000000", 100000000),
        ("  $2.50  ", 250),
    ],
)
def test_parse_money_exact(text: str, cents: int) -> None:
    assert parse_money(text) == cents


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "$",
        "-1",
        "-$1.00",
        "$-1.00",
        "+12",
        "12.345",  # fractional cents
        "12.",
        ".5",
        "abc",
        "12a",
        "a12",
        "1,23",
        "12,34.56",
        ",123",
        "123,",
        "1,,234",
        "1,2345",
        "$ 12",
        "1 2",
        "1e3",
        "12.3.4",
        "$12$",
        "1_000",
        "inf",
        "NaN",
    ],
)
def test_parse_money_refuses(text: str) -> None:
    assert_code("invalid_money", parse_money, text)


def test_parse_money_refuses_non_text() -> None:
    assert_code("invalid_money", parse_money, 1234)
    assert_code("invalid_money", parse_money, None)


@pytest.mark.parametrize(
    ("cents", "text"),
    [
        (0, "$0.00"),
        (1, "$0.01"),
        (5, "$0.05"),
        (50, "$0.50"),
        (100, "$1.00"),
        (123456, "$1,234.56"),
        (100000000, "$1,000,000.00"),
        (-1, "-$0.01"),
        (-100, "-$1.00"),
        (-123456, "-$1,234.56"),
    ],
)
def test_format_money_exact(cents: int, text: str) -> None:
    assert format_money(cents) == text
    if cents >= 0:
        assert parse_money(text) == cents


def test_format_money_refuses_non_int() -> None:
    assert_code("invalid_amount", format_money, True)
    assert_code("invalid_amount", format_money, 12.34)
    assert_code("invalid_amount", format_money, "1234")


# --- quote_stay ------------------------------------------------------------

JAN1 = date(2026, 1, 1)


@pytest.mark.parametrize(
    ("nights", "discount", "total"),
    [
        (1, 0, 10000),
        (6, 0, 60000),  # just below 5%
        (7, 3500, 66500),  # 5% starts
        (13, 6500, 123500),  # still 5%
        (14, 14000, 126000),  # 10% starts
        (29, 29000, 261000),  # still 10%
        (30, 60000, 240000),  # 20% starts
        (31, 62000, 248000),
    ],
)
def test_quote_stay_discount_boundaries(nights: int, discount: int, total: int) -> None:
    from datetime import timedelta

    quote = quote_stay(10000, JAN1, JAN1 + timedelta(days=nights))
    assert quote == StayQuote(
        nights=nights,
        nightly_cents=10000,
        subtotal_cents=10000 * nights,
        discount_cents=discount,
        total_cents=total,
    )


def test_quote_stay_discount_floored_to_cents() -> None:
    # 7 * 9999 = 69993; 5% = 3499.65 -> floored to 3499, not 3500.
    quote = quote_stay(9999, date(2026, 3, 1), date(2026, 3, 8))
    assert quote == StayQuote(7, 9999, 69993, 3499, 66494)


def test_quote_stay_zero_rate_and_frozen() -> None:
    quote = quote_stay(0, JAN1, date(2026, 1, 31))
    assert quote.total_cents == 0
    with pytest.raises(FrozenInstanceError):
        quote.total_cents = 1  # type: ignore[misc]


def test_quote_stay_refuses_bad_input() -> None:
    assert_code("invalid_date_range", quote_stay, 10000, JAN1, JAN1)
    assert_code("invalid_date_range", quote_stay, 10000, date(2026, 1, 8), JAN1)
    assert_code("invalid_amount", quote_stay, -1, JAN1, date(2026, 1, 8))
    assert_code("invalid_amount", quote_stay, True, JAN1, date(2026, 1, 8))
    assert_code("invalid_date", quote_stay, 10000, "2026-01-01", date(2026, 1, 8))
    assert_code(
        "invalid_date", quote_stay, 10000, datetime(2026, 1, 1), date(2026, 1, 8)
    )


# --- prorate_monthly -------------------------------------------------------


def test_prorate_full_and_partial_month() -> None:
    assert prorate_monthly(31000, date(2026, 1, 1), date(2026, 2, 1)) == 31000
    # 15 of 31 days at $310/mo is exactly $150.
    assert prorate_monthly(31000, date(2026, 1, 1), date(2026, 1, 16)) == 15000
    assert prorate_monthly(31000, date(2026, 1, 31), date(2026, 2, 1)) == 1000


def test_prorate_leap_and_non_leap_february() -> None:
    # Leap Feb 2024 has 29 days; non-leap Feb 2023 has 28.
    assert prorate_monthly(29000, date(2024, 2, 1), date(2024, 3, 1)) == 29000
    assert prorate_monthly(29000, date(2024, 2, 1), date(2024, 2, 15)) == 14000
    assert prorate_monthly(28000, date(2023, 2, 1), date(2023, 2, 15)) == 14000
    # Same 14 days in leap February at the non-leap rate: 28000*14/29.
    assert prorate_monthly(28000, date(2024, 2, 1), date(2024, 2, 15)) == 13517


def test_prorate_across_month_and_year_boundaries() -> None:
    # 17/31 of Dec + 14/31 of Jan at 31000 = 17000 + 14000.
    assert prorate_monthly(31000, date(2023, 12, 15), date(2024, 1, 15)) == 31000
    # 16/31 + 15/28 of 30000 = 15483.87.. + 16071.42.. = 31555.29.. -> 31555.
    assert prorate_monthly(30000, date(2023, 1, 16), date(2023, 2, 16)) == 31555
    # 17/31 + 14/29 (leap Feb) of 31000 = 17000 + 14965.51.. -> 31966.
    assert prorate_monthly(31000, date(2024, 1, 15), date(2024, 2, 15)) == 31966


def test_prorate_rounds_half_up_once_at_end() -> None:
    # 14 * 1/28 = 0.5 exactly -> 1 (half up, not banker's rounding).
    assert prorate_monthly(14, date(2023, 2, 1), date(2023, 2, 2)) == 1
    assert prorate_monthly(13, date(2023, 2, 1), date(2023, 2, 2)) == 0
    # 8/31 + 8/28 = 0.543.. -> 1; rounding per month would give 0 + 0.
    assert prorate_monthly(8, date(2023, 1, 31), date(2023, 2, 2)) == 1


def test_prorate_refuses_bad_input() -> None:
    assert_code("invalid_date_range", prorate_monthly, 31000, JAN1, JAN1)
    assert_code("invalid_date_range", prorate_monthly, 31000, date(2026, 2, 1), JAN1)
    assert_code("invalid_amount", prorate_monthly, -31000, JAN1, date(2026, 2, 1))


# --- split_cents -----------------------------------------------------------


@pytest.mark.parametrize(
    ("total", "weights", "expected"),
    [
        (100, [1, 1, 1], [34, 33, 33]),  # remainder tie -> lowest index
        (101, [1, 1, 1], [34, 34, 33]),
        (5, [1, 1], [3, 2]),
        (7, [1, 1, 1, 1], [2, 2, 2, 1]),
        (100, [2, 1], [67, 33]),
        (10, [1, 2, 3], [2, 3, 5]),
        (100, [3, 2], [60, 40]),
        (0, [3, 1], [0, 0]),
        (1, [1, 1, 1], [1, 0, 0]),
        (1000, [1, 1, 1, 1, 1, 1, 1], [143, 143, 143, 143, 143, 143, 142]),
        (999, (7, 2, 1), [699, 200, 100]),
    ],
)
def test_split_cents_exact(total: int, weights, expected: list[int]) -> None:  # type: ignore[no-untyped-def]
    result = split_cents(total, weights)
    assert result == expected
    assert sum(result) == total


def test_split_cents_refuses_bad_input() -> None:
    assert_code("invalid_weights", split_cents, 100, [])
    assert_code("invalid_weights", split_cents, 100, [1, 0])
    assert_code("invalid_weights", split_cents, 100, [1, -1])
    assert_code("invalid_weights", split_cents, 100, [1, True])
    assert_code("invalid_weights", split_cents, 100, [1, 1.5])
    assert_code("invalid_weights", split_cents, 100, "11")
    assert_code("invalid_amount", split_cents, -100, [1, 1])


# --- apply_tax / deposit_due / late_fee ------------------------------------


def test_apply_tax_exact() -> None:
    assert apply_tax(10000, 825) == TaxBreakdown(10000, 825, 10825, 825)
    # 999 * 8.25% = 82.4175 -> 82.
    assert apply_tax(999, 825) == TaxBreakdown(999, 82, 1081, 825)
    # Half a cent rounds up: 50 * 1% = 0.5 -> 1; 49 * 1% = 0.49 -> 0.
    assert apply_tax(50, 100).tax_cents == 1
    assert apply_tax(49, 100).tax_cents == 0
    assert apply_tax(1234, 0) == TaxBreakdown(1234, 0, 1234, 0)
    assert apply_tax(1234, 10000) == TaxBreakdown(1234, 1234, 2468, 10000)
    assert apply_tax(0, 825).total_cents == 0


def test_apply_tax_refuses_bad_input() -> None:
    assert_code("invalid_rate", apply_tax, 10000, -1)
    assert_code("invalid_rate", apply_tax, 10000, 10001)
    assert_code("invalid_rate", apply_tax, 10000, True)
    assert_code("invalid_amount", apply_tax, -10000, 825)


def test_deposit_due_exact() -> None:
    assert deposit_due(10000, 20) == 2000
    assert deposit_due(999, 10) == 100  # 99.9 -> ceil 100
    assert deposit_due(100, 33) == 33
    assert deposit_due(101, 33) == 34  # 33.33 -> ceil 34
    assert deposit_due(10000, 0) == 0
    assert deposit_due(10000, 100) == 10000
    assert deposit_due(0, 50) == 0
    assert deposit_due(1, 1) == 1  # any positive fraction ceils to a cent


def test_deposit_due_refuses_bad_input() -> None:
    assert_code("invalid_percent", deposit_due, 10000, -1)
    assert_code("invalid_percent", deposit_due, 10000, 101)
    assert_code("invalid_amount", deposit_due, -10000, 20)


def test_late_fee_exact() -> None:
    # 1.5%/month on $100: 30 days -> 150, 15 days -> 75, 1 day -> 5.
    assert late_fee(10000, 30, 150) == 150
    assert late_fee(10000, 15, 150) == 75
    assert late_fee(10000, 1, 150) == 5
    assert late_fee(10000, 60, 150) == 300
    # Half a cent rounds up: 1000 * 1.5% / 30 = 0.5 -> 1.
    assert late_fee(1000, 1, 150) == 1
    assert late_fee(0, 30, 150) == 0
    assert late_fee(10000, 0, 150) == 0
    assert late_fee(10000, 30, 0) == 0


def test_late_fee_grace_period() -> None:
    assert late_fee(10000, 4, 150, grace_days=5) == 0
    assert late_fee(10000, 5, 150, grace_days=5) == 0  # boundary: within grace
    # Only days beyond grace accrue: 6-5=1 day -> 5; 35-5=30 days -> 150.
    assert late_fee(10000, 6, 150, grace_days=5) == 5
    assert late_fee(10000, 35, 150, grace_days=5) == 150


def test_late_fee_refuses_bad_input() -> None:
    assert_code("invalid_amount", late_fee, -10000, 30, 150)
    assert_code("invalid_days", late_fee, 10000, -1, 150)
    assert_code("invalid_days", late_fee, 10000, 30, 150, -1)
    assert_code("invalid_days", late_fee, 10000, True, 150)
    assert_code("invalid_rate", late_fee, 10000, 30, -150)
