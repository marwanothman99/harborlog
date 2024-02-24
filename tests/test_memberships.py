import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.memberships import (
    SCHEMA_SQL,
    cancel_membership,
    create_tier,
    expire_memberships,
    get_membership,
    join_membership,
    list_memberships,
    list_tiers,
    member_discount,
    memberships_report,
    renew_membership,
    use_guest_pass,
)
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    create_tier(
        connection,
        ACTOR,
        code="GOLD",
        name="Gold",
        annual_cents=120000,
        discount_bp=1000,
        guest_passes_per_year=4,
    )
    create_tier(connection, ACTOR, code="SOCIAL", name="Social", annual_cents=0)
    yield connection
    connection.close()


def _join(conn: sqlite3.Connection, customer_id: int = 1, tier_id: int = 1) -> dict[str, object]:
    return join_membership(
        conn, ACTOR, customer_id=customer_id, tier_id=tier_id, starts_on="2027-01-01"
    )


def test_join_invoices_annual_fee_once_as_draft(conn: sqlite3.Connection) -> None:
    membership = _join(conn)
    assert membership["starts_on"] == "2027-01-01"
    assert membership["ends_on"] == "2028-01-01"  # 365 days, half-open
    assert membership["status"] == "active"
    assert membership["renewals"] == 0
    assert membership["guest_passes_remaining"] == 4
    invoice = get_invoice(conn, int(membership["invoiced_invoice_id"]))  # type: ignore[arg-type]
    assert invoice["status"] == "draft"
    assert invoice["total_cents"] == 120000
    assert invoice["due_date"] == "2027-01-31"  # start + 30 days


def test_free_tier_joins_without_invoice(conn: sqlite3.Connection) -> None:
    membership = _join(conn, customer_id=2, tier_id=2)
    assert membership["invoiced_invoice_id"] is None
    assert membership["guest_passes_remaining"] == 0
    report = memberships_report(conn)
    assert report["revenue_invoiced_cents"] == 0
    assert report["charges"] == 1


def test_tier_validation_and_duplicate_code(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as excinfo:
        create_tier(conn, ACTOR, code="GOLD", name="Again", annual_cents=1)
    assert excinfo.value.code == "duplicate_tier_code"
    with pytest.raises(ValidationError) as excinfo:
        create_tier(conn, ACTOR, code="X", name="X", annual_cents=1, discount_bp=5001)
    assert excinfo.value.code == "discount_too_large"
    assert [tier["code"] for tier in list_tiers(conn)] == ["SOCIAL", "GOLD"]


def test_one_active_membership_per_customer(conn: sqlite3.Connection) -> None:
    _join(conn)
    with pytest.raises(ConflictError) as excinfo:
        join_membership(conn, ACTOR, customer_id=1, tier_id=2, starts_on="2027-06-01")
    assert excinfo.value.code == "membership_overlap"
    # Adjacent term starting the day the first ends is allowed.
    second = join_membership(conn, ACTOR, customer_id=1, tier_id=2, starts_on="2028-01-01")
    assert second["ends_on"] == "2028-12-31"  # 2028 is a leap year
    # Another customer is unaffected.
    _join(conn, customer_id=2)


def test_join_refuses_suspended_customer(conn: sqlite3.Connection) -> None:
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as excinfo:
        _join(conn)
    assert excinfo.value.code == "customer_not_active"


def test_renew_extends_resets_passes_and_invoices_again(conn: sqlite3.Connection) -> None:
    membership = _join(conn)
    first_invoice = membership["invoiced_invoice_id"]
    use_guest_pass(conn, ACTOR, 1, today=date(2027, 3, 1))
    renewed = renew_membership(conn, ACTOR, 1)
    assert renewed["ends_on"] == "2028-12-31"
    assert renewed["renewals"] == 1
    assert renewed["guest_passes_used"] == 0
    assert renewed["invoiced_invoice_id"] != first_invoice
    invoice = get_invoice(conn, int(renewed["invoiced_invoice_id"]))  # type: ignore[arg-type]
    assert invoice["total_cents"] == 120000
    assert invoice["due_date"] == "2028-01-31"  # old end + 30 days
    report = memberships_report(conn)
    assert report["revenue_invoiced_cents"] == 240000
    assert report["charges"] == 2


def test_cancelled_membership_cannot_renew_or_recancel(conn: sqlite3.Connection) -> None:
    _join(conn)
    assert cancel_membership(conn, ACTOR, 1)["status"] == "cancelled"
    with pytest.raises(StateError) as excinfo:
        renew_membership(conn, ACTOR, 1)
    assert excinfo.value.code == "membership_cancelled"
    with pytest.raises(StateError):
        cancel_membership(conn, ACTOR, 1)
    # Cancelling frees the customer to join again in the same window.
    rejoined = join_membership(conn, ACTOR, customer_id=1, tier_id=2, starts_on="2027-06-01")
    assert rejoined["status"] == "active"


def test_guest_passes_refused_beyond_allowance(conn: sqlite3.Connection) -> None:
    _join(conn)
    for expected_used in (1, 2, 3, 4):
        membership = use_guest_pass(conn, ACTOR, 1, today=date(2027, 5, 1))
        assert membership["guest_passes_used"] == expected_used
    with pytest.raises(ConflictError) as excinfo:
        use_guest_pass(conn, ACTOR, 1, today=date(2027, 5, 2))
    assert excinfo.value.code == "guest_passes_exhausted"
    assert get_membership(conn, 1)["guest_passes_remaining"] == 0


def test_guest_pass_requires_current_membership(conn: sqlite3.Connection) -> None:
    _join(conn)
    with pytest.raises(StateError) as excinfo:
        use_guest_pass(conn, ACTOR, 1, today=date(2026, 12, 31))
    assert excinfo.value.code == "membership_not_current"
    with pytest.raises(StateError):
        use_guest_pass(conn, ACTOR, 1, today=date(2028, 1, 1))  # end day excluded


def test_member_discount_floored_and_only_when_current(conn: sqlite3.Connection) -> None:
    _join(conn)
    # 10% of 9999 = 999.9, floored to 999.
    assert member_discount(conn, 1, 9999, date(2027, 6, 1)) == 999
    assert member_discount(conn, 1, 9999, date(2026, 12, 31)) == 0
    assert member_discount(conn, 1, 9999, date(2028, 1, 1)) == 0
    assert member_discount(conn, 2, 9999, date(2027, 6, 1)) == 0
    cancel_membership(conn, ACTOR, 1)
    assert member_discount(conn, 1, 9999, date(2027, 6, 1)) == 0


def test_expire_memberships_and_renew_after_expiry(conn: sqlite3.Connection) -> None:
    _join(conn)
    assert expire_memberships(conn, ACTOR, date(2027, 12, 31)) == []
    expired = expire_memberships(conn, ACTOR, date(2028, 1, 1))
    assert [row["id"] for row in expired] == [1]
    assert expired[0]["status"] == "expired"
    renewed = renew_membership(conn, ACTOR, 1)
    assert renewed["status"] == "active"
    assert renewed["ends_on"] == "2028-12-31"


def test_report_members_by_tier_and_revenue(conn: sqlite3.Connection) -> None:
    _join(conn)
    _join(conn, customer_id=2)
    report = memberships_report(conn)
    assert report["active_members"] == 2
    assert report["active_annual_cents"] == 240000
    assert report["revenue_invoiced_cents"] == 240000
    by_tier = report["by_tier"]
    assert isinstance(by_tier, list)
    gold = next(row for row in by_tier if row["tier_code"] == "GOLD")
    social = next(row for row in by_tier if row["tier_code"] == "SOCIAL")
    assert gold["active_members"] == 2
    assert social["active_members"] == 0
    assert len(list_memberships(conn, status="active")) == 2
    assert len(list_memberships(conn, customer_id=2)) == 1


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _join(conn)
    use_guest_pass(conn, ACTOR, 1, today=date(2027, 2, 1))
    renew_membership(conn, ACTOR, 1)
    actions = [
        row[0]
        for row in conn.execute(
            "SELECT action FROM audit_log WHERE entity = 'membership' ORDER BY id"
        ).fetchall()
    ]
    assert actions == ["join", "guest_pass", "renew"]
