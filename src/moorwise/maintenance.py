"""Work-order queue planning: urgency, ordering, recurrence, SLAs.

Pure functions over plain :class:`WorkOrderView` values; money is USD
cents as ``int``.  "Open" work means any status other than the terminal
``done``/``cancelled`` -- that is, ``open``, ``in_progress``, and
``blocked``.  Invalid input raises
:class:`~moorwise.errors.ValidationError` with a stable code; nothing
is silently clamped, defaulted, or skipped.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from types import MappingProxyType
from typing import Literal, TypeAlias

from moorwise.errors import ValidationError

__all__ = [
    "PRIORITY_WEIGHT",
    "Priority",
    "WorkOrderView",
    "next_recurrence",
    "sla_breaches",
    "sort_queue",
    "urgency_score",
]

Priority: TypeAlias = Literal["low", "normal", "high", "urgent"]

#: Base urgency points per priority.  Read-only: callers may look
#: weights up but not retune scoring by mutating this mapping.
PRIORITY_WEIGHT: Mapping[Priority, int] = MappingProxyType(
    {"urgent": 40, "high": 30, "normal": 20, "low": 10}
)

_KNOWN_STATUSES = frozenset({"open", "in_progress", "blocked", "done", "cancelled"})
_TERMINAL_STATUSES = frozenset({"done", "cancelled"})
_MAX_OVERDUE_BONUS = 30
_MAX_AGE_BONUS = 10


@dataclass(frozen=True)
class WorkOrderView:
    """One maintenance work order as queue planning sees it.

    ``due`` may be ``None`` for unscheduled work.  Raises
    :class:`ValidationError` at construction when ``priority`` is not
    ``low``/``normal``/``high``/``urgent``, when ``status`` is not
    ``open``/``in_progress``/``blocked``/``done``/``cancelled``, or
    when ``estimated_cents`` is negative.  (``Literal`` is not enforced
    at runtime, so priority is checked explicitly.)
    """

    order_id: int
    priority: Priority
    status: str
    due: date | None
    created: date
    estimated_cents: int

    def __post_init__(self) -> None:
        if self.priority not in PRIORITY_WEIGHT:
            raise ValidationError(
                "invalid_priority", f"unknown priority: {self.priority!r}"
            )
        if self.status not in _KNOWN_STATUSES:
            raise ValidationError(
                "invalid_work_order_status",
                f"unknown work order status: {self.status!r}",
            )
        if self.estimated_cents < 0:
            raise ValidationError(
                "invalid_estimated_cents",
                f"estimated_cents must be >= 0, got {self.estimated_cents}",
            )


def _is_open(order: WorkOrderView) -> bool:
    return order.status not in _TERMINAL_STATUSES


def urgency_score(order: WorkOrderView, today: date) -> int:
    """Return how urgently ``order`` needs attention on ``today``.

    Terminal (``done``/``cancelled``) orders score 0.  Open orders
    score their :data:`PRIORITY_WEIGHT`, plus an overdue bonus of one
    point per day past ``due`` capped at 30 (only when ``due`` is set
    and before ``today``; due today earns nothing), plus an age bonus
    of one point per full week since ``created`` capped at 10.  An
    order created in the future earns no age bonus rather than a
    negative one.
    """
    if not _is_open(order):
        return 0
    score = PRIORITY_WEIGHT[order.priority]
    if order.due is not None and order.due < today:
        score += min(_MAX_OVERDUE_BONUS, (today - order.due).days)
    age_days = (today - order.created).days
    if age_days > 0:
        score += min(_MAX_AGE_BONUS, age_days // 7)
    return score


def sort_queue(
    orders: Iterable[WorkOrderView], today: date
) -> list[WorkOrderView]:
    """Return open orders in the order they should be worked.

    ``done``/``cancelled`` orders are excluded.  The rest sort by
    :func:`urgency_score` descending, then ``due`` ascending with
    unscheduled (``None``) due dates last, then ``order_id``
    ascending, so the ordering is fully deterministic.
    """
    open_orders = [order for order in orders if _is_open(order)]
    return sorted(
        open_orders,
        key=lambda order: (
            -urgency_score(order, today),
            order.due is None,
            order.due if order.due is not None else date.max,
            order.order_id,
        ),
    )


def next_recurrence(last_done: date, interval_days: int) -> date:
    """Return the next due date ``interval_days`` after ``last_done``.

    Raises :class:`ValidationError` (``invalid_interval_days``) unless
    ``interval_days`` is a positive integer; a zero or negative
    interval is a configuration error, not "due immediately".
    """
    if isinstance(interval_days, bool) or interval_days <= 0:
        raise ValidationError(
            "invalid_interval_days",
            f"interval_days must be a positive integer, got {interval_days!r}",
        )
    return last_done + timedelta(days=interval_days)


def sla_breaches(
    orders: Iterable[WorkOrderView],
    today: date,
    sla_days: Mapping[str, int],
) -> list[WorkOrderView]:
    """Return open orders older than their priority's SLA allows.

    An open order (not ``done``/``cancelled``) breaches when
    ``(today - created).days > sla_days[priority]``; sitting exactly
    at the limit is not a breach.  Results preserve input order.

    ``sla_days`` need only cover priorities that actually occur among
    open orders, but if an open order's priority is missing this
    raises :class:`ValidationError` (``missing_sla_days``) rather than
    guessing a limit, and a negative limit raises
    ``invalid_sla_days``.  Extra keys are ignored.
    """
    breaches: list[WorkOrderView] = []
    for order in orders:
        if not _is_open(order):
            continue
        if order.priority not in sla_days:
            raise ValidationError(
                "missing_sla_days",
                f"no SLA days configured for priority {order.priority!r}",
            )
        limit = sla_days[order.priority]
        if isinstance(limit, bool) or limit < 0:
            raise ValidationError(
                "invalid_sla_days",
                f"SLA days for priority {order.priority!r} must be >= 0, "
                f"got {limit!r}",
            )
        if (today - order.created).days > limit:
            breaches.append(order)
    return breaches
