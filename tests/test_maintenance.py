"""Exact-value tests for moorwise.maintenance."""

from datetime import date, timedelta

import pytest

from moorwise.errors import ValidationError
from moorwise.maintenance import (
    PRIORITY_WEIGHT,
    Priority,
    WorkOrderView,
    next_recurrence,
    sla_breaches,
    sort_queue,
    urgency_score,
)

TODAY = date(2026, 6, 15)


def order(
    *,
    order_id: int = 1,
    priority: Priority = "normal",
    status: str = "open",
    due: date | None = None,
    created: date = TODAY,
    estimated_cents: int = 1_000,
) -> WorkOrderView:
    return WorkOrderView(
        order_id=order_id,
        priority=priority,
        status=status,
        due=due,
        created=created,
        estimated_cents=estimated_cents,
    )


def test_priority_weights_exact_and_read_only() -> None:
    assert dict(PRIORITY_WEIGHT) == {
        "urgent": 40,
        "high": 30,
        "normal": 20,
        "low": 10,
    }
    with pytest.raises(TypeError):
        PRIORITY_WEIGHT["low"] = 99  # type: ignore[index]


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"priority": "critical"}, "invalid_priority"),
        ({"status": "pending"}, "invalid_work_order_status"),
        ({"estimated_cents": -1}, "invalid_estimated_cents"),
    ],
)
def test_work_order_validation(kwargs: dict[str, object], code: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        order(**kwargs)  # type: ignore[arg-type]
    assert excinfo.value.code == code


@pytest.mark.parametrize(
    "status", ["open", "in_progress", "blocked", "done", "cancelled"]
)
def test_work_order_accepts_known_statuses(status: str) -> None:
    assert order(status=status, estimated_cents=0).status == status


@pytest.mark.parametrize(
    ("priority", "weight"),
    [("urgent", 40), ("high", 30), ("normal", 20), ("low", 10)],
)
def test_urgency_score_base_weight(priority: Priority, weight: int) -> None:
    assert urgency_score(order(priority=priority), TODAY) == weight


def test_urgency_score_overdue_bonus_and_cap() -> None:
    # Due today or later earns no overdue bonus.
    assert urgency_score(order(due=TODAY), TODAY) == 20
    assert urgency_score(order(due=TODAY + timedelta(days=1)), TODAY) == 20
    assert urgency_score(order(due=TODAY - timedelta(days=1)), TODAY) == 21
    assert urgency_score(order(due=TODAY - timedelta(days=29)), TODAY) == 49
    # Cap bites at exactly 30 days and stays there.
    assert urgency_score(order(due=TODAY - timedelta(days=30)), TODAY) == 50
    assert urgency_score(order(due=TODAY - timedelta(days=31)), TODAY) == 50
    assert urgency_score(order(due=TODAY - timedelta(days=365)), TODAY) == 50


def test_urgency_score_age_bonus_and_cap() -> None:
    assert urgency_score(order(created=TODAY - timedelta(days=6)), TODAY) == 20
    assert urgency_score(order(created=TODAY - timedelta(days=7)), TODAY) == 21
    assert urgency_score(order(created=TODAY - timedelta(days=13)), TODAY) == 21
    assert urgency_score(order(created=TODAY - timedelta(days=69)), TODAY) == 29
    # Cap bites at exactly 70 days (10 weeks) and stays there.
    assert urgency_score(order(created=TODAY - timedelta(days=70)), TODAY) == 30
    assert urgency_score(order(created=TODAY - timedelta(days=700)), TODAY) == 30
    # Created in the future: no negative age bonus.
    assert urgency_score(order(created=TODAY + timedelta(days=30)), TODAY) == 20


def test_urgency_score_combines_bonuses() -> None:
    urgent = order(
        priority="urgent",
        due=TODAY - timedelta(days=10),
        created=TODAY - timedelta(days=14),
    )
    assert urgency_score(urgent, TODAY) == 52  # 40 + 10 overdue + 2 age


@pytest.mark.parametrize("status", ["done", "cancelled"])
def test_urgency_score_terminal_is_zero(status: str) -> None:
    stale = order(
        priority="urgent",
        status=status,
        due=TODAY - timedelta(days=365),
        created=TODAY - timedelta(days=365),
    )
    assert urgency_score(stale, TODAY) == 0


@pytest.mark.parametrize("status", ["open", "in_progress", "blocked"])
def test_urgency_score_open_statuses_scored(status: str) -> None:
    assert urgency_score(order(status=status, priority="high"), TODAY) == 30


def test_sort_queue_ordering_and_exclusions() -> None:
    orders = [
        order(order_id=5, priority="low", due=None),
        order(order_id=4, priority="low", due=date(2026, 6, 20)),
        order(
            order_id=90,
            priority="urgent",
            status="done",
            due=TODAY - timedelta(days=365),
            created=TODAY - timedelta(days=365),
        ),
        order(order_id=3, priority="low", due=date(2026, 6, 20)),
        order(order_id=1, priority="urgent", due=None),
        order(
            order_id=91,
            priority="urgent",
            status="cancelled",
            due=TODAY - timedelta(days=365),
            created=TODAY - timedelta(days=365),
        ),
        order(order_id=2, priority="low", due=date(2026, 6, 18)),
    ]
    # Score desc first (urgent 40 before lows 10, despite no due date);
    # among equal scores due asc with None last, then id asc.
    assert [o.order_id for o in sort_queue(orders, TODAY)] == [1, 2, 3, 4, 5]
    assert sort_queue([], TODAY) == []


def test_sort_queue_overdue_can_outrank_higher_priority() -> None:
    orders = [
        order(order_id=1, priority="high"),  # 30
        order(
            order_id=2,
            priority="low",
            due=TODAY - timedelta(days=25),
        ),  # 10 + 25 = 35
    ]
    assert [o.order_id for o in sort_queue(orders, TODAY)] == [2, 1]


def test_next_recurrence_exact_dates() -> None:
    assert next_recurrence(date(2026, 1, 31), 30) == date(2026, 3, 2)
    assert next_recurrence(date(2024, 2, 28), 1) == date(2024, 2, 29)
    assert next_recurrence(date(2026, 12, 31), 365) == date(2027, 12, 31)


@pytest.mark.parametrize("interval_days", [0, -1, -365])
def test_next_recurrence_rejects_non_positive_interval(interval_days: int) -> None:
    with pytest.raises(ValidationError) as excinfo:
        next_recurrence(TODAY, interval_days)
    assert excinfo.value.code == "invalid_interval_days"


SLA = {"urgent": 2, "high": 5, "normal": 10, "low": 30}


def test_sla_breaches_boundary_equal_is_not_breach() -> None:
    orders = [
        order(order_id=1, priority="urgent", created=TODAY - timedelta(days=2)),
        order(order_id=2, priority="urgent", created=TODAY - timedelta(days=3)),
        order(order_id=3, priority="high", created=TODAY - timedelta(days=5)),
        order(
            order_id=4,
            priority="high",
            status="in_progress",
            created=TODAY - timedelta(days=6),
        ),
        order(
            order_id=5,
            priority="normal",
            status="blocked",
            created=TODAY - timedelta(days=11),
        ),
        order(order_id=6, priority="low", created=TODAY - timedelta(days=30)),
        order(order_id=7, priority="low", created=TODAY - timedelta(days=31)),
        # Terminal orders never breach, however old.
        order(
            order_id=8,
            priority="urgent",
            status="done",
            created=TODAY - timedelta(days=365),
        ),
        order(
            order_id=9,
            priority="urgent",
            status="cancelled",
            created=TODAY - timedelta(days=365),
        ),
    ]
    breaches = sla_breaches(orders, TODAY, SLA)
    # Input order preserved; exactly-at-limit orders 1, 3, 6 excluded.
    assert [o.order_id for o in breaches] == [2, 4, 5, 7]
    assert sla_breaches([], TODAY, SLA) == []


def test_sla_breaches_missing_priority_raises() -> None:
    with pytest.raises(ValidationError) as excinfo:
        sla_breaches([order(priority="low")], TODAY, {"urgent": 2})
    assert excinfo.value.code == "missing_sla_days"
    # A terminal order needs no SLA entry, and extra keys are ignored.
    done = order(priority="low", status="done", created=TODAY - timedelta(days=99))
    assert sla_breaches([done], TODAY, {"urgent": 2, "bogus": 1}) == []


def test_sla_breaches_negative_limit_raises() -> None:
    with pytest.raises(ValidationError) as excinfo:
        sla_breaches([order(priority="low")], TODAY, {"low": -1})
    assert excinfo.value.code == "invalid_sla_days"
    # A zero-day SLA is valid: created yesterday already breaches.
    yesterday = order(priority="low", created=TODAY - timedelta(days=1))
    assert sla_breaches([yesterday], TODAY, {"low": 0}) == [yesterday]
    assert sla_breaches([order(priority="low")], TODAY, {"low": 0}) == []
