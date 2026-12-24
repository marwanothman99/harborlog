"""Money and pricing arithmetic.

All money is USD cents as ``int``; floats never represent money.
Intervals are half-open, ``[start, end)``, so the checkout day is free.
Bad input raises :class:`~harborlog.errors.ValidationError` with a stable
``code``; values are never silently clamped or defaulted.

Stable error codes:
    ``invalid_money``       unparseable money text
    ``invalid_amount``      a cents amount that is not a non-negative int
    ``invalid_date``        a value that is not a ``datetime.date``
    ``invalid_date_range``  ``end`` not after ``start``
    ``invalid_weights``     empty or non-positive split weights
    ``invalid_rate``        a basis-point rate outside its allowed range
    ``invalid_percent``     a percent outside 0..100
    ``invalid_days``        a negative or non-int day count
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fractions import Fraction

from harborlog.errors import ValidationError

__all__ = [
    "StayQuote",
    "TaxBreakdown",
    "apply_tax",
    "deposit_due",
    "format_money",
    "late_fee",
    "parse_money",
    "prorate_monthly",
    "quote_stay",
    "split_cents",
]

# Dollars: plain digits, or 1-3 digits then comma groups of exactly three.
# Optional fraction of one or two digits; three would be fractional cents.
_MONEY_RE = re.compile(r"\$?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?")


def _require_int(value: int, code: str, name: str) -> int:
    """Return ``value`` if it is a real int (bool is not money/counts)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(code, f"{name} must be an integer, got {value!r}")
    return value


def _require_cents(value: int, name: str) -> int:
    _require_int(value, "invalid_amount", name)
    if value < 0:
        raise ValidationError("invalid_amount", f"{name} must not be negative, got {value}")
    return value


def _require_range(start: date, end: date) -> int:
    """Validate a half-open date interval; return its length in days."""
    for name, value in (("start", start), ("end", end)):
        # datetime is a date subclass but carries a time this API ignores,
        # so accepting it would silently drop information.
        if isinstance(value, datetime) or not isinstance(value, date):
            raise ValidationError("invalid_date", f"{name} must be a date, got {value!r}")
    if end <= start:
        raise ValidationError(
            "invalid_date_range", f"end {end.isoformat()} must be after start {start.isoformat()}"
        )
    return (end - start).days


def _round_half_up(value: Fraction) -> int:
    """Round a non-negative fraction to the nearest int, halves up."""
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def parse_money(text: str) -> int:
    """Parse money text to cents.

    Accepts ``"12"``, ``"12.3"``, ``"12.34"``, with an optional leading
    ``$`` and thousands commas (``"$1,234.56"``). Surrounding whitespace
    is ignored. Refuses fractional cents (``"12.345"``), negatives,
    empty text, misplaced commas, and anything non-numeric.
    """
    if not isinstance(text, str):
        raise ValidationError("invalid_money", f"money must be text, got {text!r}")
    match = _MONEY_RE.fullmatch(text.strip())
    if match is None:
        raise ValidationError("invalid_money", f"cannot parse money: {text!r}")
    dollars = int(match.group(1).replace(",", ""))
    fraction = match.group(2)
    cents = int(fraction.ljust(2, "0")) if fraction is not None else 0
    return dollars * 100 + cents


def format_money(cents: int) -> str:
    """Format cents as dollars: ``123456 -> "$1,234.56"``, ``-100 -> "-$1.00"``."""
    _require_int(cents, "invalid_amount", "cents")
    sign = "-" if cents < 0 else ""
    dollars, remainder = divmod(abs(cents), 100)
    return f"{sign}${dollars:,}.{remainder:02d}"


@dataclass(frozen=True)
class StayQuote:
    nights: int
    nightly_cents: int
    subtotal_cents: int
    discount_cents: int
    total_cents: int


def discount_percent(nights: int) -> int:
    """Length-of-stay discount tier: the one home for this business rule."""
    if nights >= 30:
        return 20
    if nights >= 14:
        return 10
    if nights >= 7:
        return 5
    return 0


def quote_stay(nightly_cents: int, start: date, end: date) -> StayQuote:
    """Quote ``[start, end)`` at a nightly rate.

    Length-of-stay discount on the subtotal: 20% for 30+ nights, 10%
    for 14+, 5% for 7+, else none. The discount is floored to whole
    cents, so the marina never discounts a fraction of a cent.
    """
    _require_cents(nightly_cents, "nightly_cents")
    nights = _require_range(start, end)
    subtotal = nightly_cents * nights
    discount = subtotal * discount_percent(nights) // 100
    return StayQuote(
        nights=nights,
        nightly_cents=nightly_cents,
        subtotal_cents=subtotal,
        discount_cents=discount,
        total_cents=subtotal - discount,
    )


def prorate_monthly(monthly_cents: int, start: date, end: date) -> int:
    """Charge for ``[start, end)`` at a monthly rate, prorated per month.

    Each calendar month contributes ``monthly_cents * days_in_period /
    days_in_month``; the exact fractions are summed and rounded half-up
    once at the end, never per month and never via float.
    """
    _require_cents(monthly_cents, "monthly_cents")
    _require_range(start, end)
    total = Fraction(0)
    cursor = start
    while cursor < end:
        days_in_month = calendar.monthrange(cursor.year, cursor.month)[1]
        next_month = cursor.replace(day=1) + timedelta(days=days_in_month)
        segment_end = min(end, next_month)
        total += Fraction(monthly_cents * (segment_end - cursor).days, days_in_month)
        cursor = segment_end
    return _round_half_up(total)


def split_cents(total_cents: int, weights: Sequence[int]) -> list[int]:
    """Split ``total_cents`` proportionally to ``weights``, exactly.

    Largest-remainder allocation: each share is floored, then the
    leftover cents go one each to the largest fractional remainders,
    ties broken by lowest index, so the result is deterministic and
    always sums to ``total_cents``.
    """
    _require_cents(total_cents, "total_cents")
    if isinstance(weights, str | bytes) or not isinstance(weights, Sequence):
        raise ValidationError("invalid_weights", f"weights must be a sequence, got {weights!r}")
    if len(weights) == 0:
        raise ValidationError("invalid_weights", "weights must not be empty")
    for weight in weights:
        _require_int(weight, "invalid_weights", "weight")
        if weight <= 0:
            raise ValidationError("invalid_weights", f"weights must be positive, got {weight}")
    weight_sum = sum(weights)
    shares = [total_cents * weight // weight_sum for weight in weights]
    remainders = [total_cents * weight % weight_sum for weight in weights]
    leftover = total_cents - sum(shares)
    # Common denominator (weight_sum), so raw remainders compare directly.
    order = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for index in order[:leftover]:
        shares[index] += 1
    return shares


@dataclass(frozen=True)
class TaxBreakdown:
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    rate_basis_points: int


def apply_tax(subtotal_cents: int, rate_basis_points: int) -> TaxBreakdown:
    """Apply tax at ``rate_basis_points`` (825 = 8.25%), rounded half-up."""
    _require_cents(subtotal_cents, "subtotal_cents")
    _require_int(rate_basis_points, "invalid_rate", "rate_basis_points")
    if not 0 <= rate_basis_points <= 10_000:
        raise ValidationError(
            "invalid_rate", f"rate_basis_points must be 0..10000, got {rate_basis_points}"
        )
    tax = _round_half_up(Fraction(subtotal_cents * rate_basis_points, 10_000))
    return TaxBreakdown(
        subtotal_cents=subtotal_cents,
        tax_cents=tax,
        total_cents=subtotal_cents + tax,
        rate_basis_points=rate_basis_points,
    )


def deposit_due(total_cents: int, percent: int) -> int:
    """Deposit of ``percent`` of ``total_cents``, rounded up to whole cents."""
    _require_cents(total_cents, "total_cents")
    _require_int(percent, "invalid_percent", "percent")
    if not 0 <= percent <= 100:
        raise ValidationError("invalid_percent", f"percent must be 0..100, got {percent}")
    return -(-total_cents * percent // 100)


def late_fee(
    balance_cents: int,
    days_overdue: int,
    monthly_basis_points: int,
    grace_days: int = 0,
) -> int:
    """Late fee on a balance, prorated by days/30, rounded half-up.

    No fee accrues within the grace period; only days beyond
    ``grace_days`` are charged, at ``monthly_basis_points`` per
    30-day month (150 = 1.5% per month).
    """
    _require_cents(balance_cents, "balance_cents")
    for name, value in (("days_overdue", days_overdue), ("grace_days", grace_days)):
        _require_int(value, "invalid_days", name)
        if value < 0:
            raise ValidationError("invalid_days", f"{name} must not be negative, got {value}")
    _require_int(monthly_basis_points, "invalid_rate", "monthly_basis_points")
    if monthly_basis_points < 0:
        raise ValidationError(
            "invalid_rate", f"monthly_basis_points must not be negative, got {monthly_basis_points}"
        )
    chargeable_days = days_overdue - grace_days
    if chargeable_days <= 0:
        return 0
    fee = Fraction(balance_cents * monthly_basis_points * chargeable_days, 10_000 * 30)
    return _round_half_up(fee)
