"""Pure invoice reporting aggregations.

All money is USD cents as ``int``.  Functions here take plain
:class:`InvoiceRow` values (typically projected from storage by a caller)
and never mutate, clamp, or silently skip a bad row: an invalid row
cannot be constructed, and invalid arguments raise
:class:`~moorwise.errors.ValidationError` with a stable code.

Status semantics, applied consistently below:

* ``void`` invoices are annulled: their balance is 0 and they contribute
  nothing to arrears, revenue, top customers, or the collection rate.
* ``draft`` invoices are not yet owed: their balance is the arithmetic
  ``total_cents - paid_cents``, but they are excluded from arrears and
  from the collection rate.  Any amount recorded as paid on a draft does
  count toward revenue by month and top customers, matching the rule
  that only ``void`` rows are excluded there.
* ``issued``, ``partial``, and ``paid`` invoices are the collectible
  population for the collection rate; only ``issued``/``partial`` rows
  with a positive balance can be in arrears.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from moorwise.errors import ValidationError

__all__ = [
    "InvoiceRow",
    "arrears_buckets",
    "balance_cents",
    "collection_rate_basis_points",
    "revenue_by_month",
    "top_customers",
]

_KNOWN_STATUSES = frozenset({"draft", "issued", "partial", "paid", "void"})
_ARREARS_STATUSES = frozenset({"issued", "partial"})
_COLLECTIBLE_STATUSES = frozenset({"issued", "partial", "paid"})
_ARREARS_KEYS = ("current", "days_1_30", "days_31_60", "days_61_90", "over_90")


@dataclass(frozen=True)
class InvoiceRow:
    """One invoice as reporting sees it; amounts are USD cents.

    Raises :class:`ValidationError` at construction when ``status`` is
    not one of ``draft``/``issued``/``partial``/``paid``/``void``, when
    either amount is negative, or when ``paid_cents`` exceeds
    ``total_cents``.  Dates are not cross-checked: a due date before the
    issued date is unusual but representable, and bucketing only ever
    compares ``due`` with ``today``.
    """

    customer_id: int
    customer_name: str
    issued: date
    due: date
    total_cents: int
    paid_cents: int
    status: str

    def __post_init__(self) -> None:
        if self.status not in _KNOWN_STATUSES:
            raise ValidationError(
                "invalid_invoice_status",
                f"unknown invoice status: {self.status!r}",
            )
        if self.total_cents < 0 or self.paid_cents < 0:
            raise ValidationError(
                "invalid_invoice_amount",
                "invoice total_cents and paid_cents must be >= 0, got "
                f"total_cents={self.total_cents}, paid_cents={self.paid_cents}",
            )
        if self.paid_cents > self.total_cents:
            raise ValidationError(
                "paid_exceeds_total",
                f"paid_cents={self.paid_cents} exceeds "
                f"total_cents={self.total_cents}",
            )


def balance_cents(row: InvoiceRow) -> int:
    """Return what remains unpaid on ``row``, in cents.

    ``void`` rows always balance to 0 (annulled, whatever was recorded).
    Every other status, including ``draft``, balances to
    ``total_cents - paid_cents``; excluding drafts from *arrears* is
    :func:`arrears_buckets`' job, not this function's.  Construction
    guarantees the result is never negative.
    """
    if row.status == "void":
        return 0
    return row.total_cents - row.paid_cents


def arrears_buckets(rows: Iterable[InvoiceRow], today: date) -> dict[str, int]:
    """Sum outstanding balances by how far past due they are.

    Only ``issued``/``partial`` rows with a positive balance count;
    ``draft``, ``paid``, and ``void`` rows never contribute.  A row is
    bucketed by ``(today - due).days``: ``<= 0`` is ``current`` (not yet
    due, or due today), then ``days_1_30``, ``days_31_60``,
    ``days_61_90``, and ``over_90`` for 91+ days.  The returned dict
    always has exactly those five keys, in that order, with 0 for
    empty buckets.
    """
    buckets = dict.fromkeys(_ARREARS_KEYS, 0)
    for row in rows:
        if row.status not in _ARREARS_STATUSES:
            continue
        balance = balance_cents(row)
        if balance <= 0:
            continue
        days_overdue = (today - row.due).days
        if days_overdue <= 0:
            key = "current"
        elif days_overdue <= 30:
            key = "days_1_30"
        elif days_overdue <= 60:
            key = "days_31_60"
        elif days_overdue <= 90:
            key = "days_61_90"
        else:
            key = "over_90"
        buckets[key] += balance
    return buckets


def revenue_by_month(rows: Iterable[InvoiceRow]) -> list[tuple[str, int]]:
    """Return ``(month, paid_cents)`` totals keyed by issued month.

    Months are ``"YYYY-MM"`` strings from each row's ``issued`` date,
    sorted ascending.  ``void`` rows are excluded; every other status
    contributes its ``paid_cents``.  Only months present among the
    non-void rows appear (no zero-filled gaps), and a present month
    appears even if its paid total is 0.
    """
    totals: dict[str, int] = {}
    for row in rows:
        if row.status == "void":
            continue
        month = f"{row.issued.year:04d}-{row.issued.month:02d}"
        totals[month] = totals.get(month, 0) + row.paid_cents
    return sorted(totals.items())


def top_customers(
    rows: Iterable[InvoiceRow], limit: int = 5
) -> list[tuple[int, str, int]]:
    """Return the ``limit`` customers with the most paid, in cents.

    Each entry is ``(customer_id, customer_name, paid_cents)`` summed
    over that customer's non-``void`` rows (a customer whose only rows
    are void does not appear; one with only unpaid rows appears with
    0).  Ordering is paid descending, ties broken by name ascending
    then customer id ascending, so the result is fully deterministic.
    If one id appears under several names, the first name seen is kept.

    Raises :class:`ValidationError` (``invalid_limit``) unless
    ``limit`` is a positive integer.
    """
    if isinstance(limit, bool) or limit <= 0:
        raise ValidationError(
            "invalid_limit", f"limit must be a positive integer, got {limit!r}"
        )
    names: dict[int, str] = {}
    paid: dict[int, int] = {}
    for row in rows:
        if row.status == "void":
            continue
        names.setdefault(row.customer_id, row.customer_name)
        paid[row.customer_id] = paid.get(row.customer_id, 0) + row.paid_cents
    ranked = sorted(
        ((cid, names[cid], total) for cid, total in paid.items()),
        key=lambda entry: (-entry[2], entry[1], entry[0]),
    )
    return ranked[:limit]


def collection_rate_basis_points(rows: Iterable[InvoiceRow]) -> int:
    """Return collected share of collectible invoices, in basis points.

    That is ``paid / total * 10000`` over ``issued``/``partial``/``paid``
    rows only (``draft`` and ``void`` rows count in neither the
    numerator nor the denominator), floored to an integer.  Returns 0
    when the collectible total is 0, including for empty input.
    """
    total = 0
    paid = 0
    for row in rows:
        if row.status not in _COLLECTIBLE_STATUSES:
            continue
        total += row.total_cents
        paid += row.paid_cents
    if total == 0:
        return 0
    return paid * 10_000 // total
