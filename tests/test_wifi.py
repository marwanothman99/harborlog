import re
import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from moorwise.wifi import (
    SCHEMA_SQL,
    check_voucher,
    create_plan,
    expire_vouchers,
    get_plan,
    get_voucher,
    get_voucher_by_code,
    issue_voucher,
    list_plans,
    list_vouchers,
    record_usage,
    revoke_voucher,
    wifi_report,
)

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def seed(conn: sqlite3.Connection) -> None:
    create_customer(conn, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_plan(conn, ACTOR, code="day", days=1, price_cents=500, data_mb=1000)
    create_plan(conn, ACTOR, code="WEEK", days=7, price_cents=2500, data_mb=10000)


def test_create_and_list_plans(conn: sqlite3.Connection) -> None:
    seed(conn)
    assert get_plan(conn, 1)["code"] == "DAY"
    assert [row["code"] for row in list_plans(conn)] == ["DAY", "WEEK"]
    free = create_plan(conn, ACTOR, code="FREE", days=30, price_cents=0, data_mb=100)
    assert free["price_cents"] == 0
    with pytest.raises(ConflictError) as exc:
        create_plan(conn, ACTOR, code="week", days=7, price_cents=1, data_mb=1)
    assert exc.value.code == "duplicate_wifi_plan_code"
    with pytest.raises(NotFoundError) as exc:
        get_plan(conn, 99)
    assert exc.value.code == "wifi_plan_not_found"


def test_create_plan_validation(conn: sqlite3.Connection) -> None:
    cases = [
        ({"code": " ", "days": 1, "price_cents": 1, "data_mb": 1}, "blank_field"),
        ({"code": "A B", "days": 1, "price_cents": 1, "data_mb": 1}, "invalid_code"),
        ({"code": "A", "days": 0, "price_cents": 1, "data_mb": 1}, "not_positive"),
        ({"code": "A", "days": True, "price_cents": 1, "data_mb": 1}, "invalid_integer"),
        ({"code": "A", "days": 1, "price_cents": -1, "data_mb": 1}, "negative_value"),
        ({"code": "A", "days": 1, "price_cents": 1.5, "data_mb": 1}, "invalid_integer"),
        ({"code": "A", "days": 1, "price_cents": 1, "data_mb": 0}, "not_positive"),
    ]
    for kwargs, code in cases:
        with pytest.raises(ValidationError) as exc:
            create_plan(conn, ACTOR, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert list_plans(conn) == []


def test_issue_voucher_window_and_customer(conn: sqlite3.Connection) -> None:
    seed(conn)
    voucher = issue_voucher(
        conn, ACTOR, plan_id=2, issued_on="2027-03-01", customer_id=1, code="wf-week-1"
    )
    assert voucher["code"] == "WF-WEEK-1"
    assert voucher["issued_on"] == "2027-03-01"
    assert voucher["expires_on"] == "2027-03-08"
    assert voucher["status"] == "active"
    assert voucher["data_used_mb"] == 0
    assert voucher["remaining_mb"] == 10000
    assert voucher["price_cents"] == 2500
    assert voucher["customer_name"] == "Ada Lovelace"
    assert get_voucher(conn, 1) == voucher
    assert get_voucher_by_code(conn, "wf-week-1") == voucher

    generated = issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01")
    assert re.fullmatch(r"WF-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}", str(generated["code"]))
    assert generated["expires_on"] == "2027-03-02"
    assert generated["customer_id"] is None
    assert generated["customer_name"] is None
    assert [row["id"] for row in list_vouchers(conn, customer_id=1)] == [1]
    assert [row["id"] for row in list_vouchers(conn, plan_id=1)] == [2]
    assert [row["id"] for row in list_vouchers(conn, status="active")] == [1, 2]


def test_issue_voucher_refusals(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", code="TAKEN")
    with pytest.raises(ConflictError) as exc:
        issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", code="taken")
    assert exc.value.code == "duplicate_wifi_voucher_code"
    with pytest.raises(NotFoundError) as exc:
        issue_voucher(conn, ACTOR, plan_id=99, issued_on="2027-03-01")
    assert exc.value.code == "wifi_plan_not_found"
    with pytest.raises(NotFoundError) as exc:
        issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", customer_id=99)
    assert exc.value.code == "customer_not_found"
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", customer_id=1)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(ValidationError) as exc:
        issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-3-1")
    assert exc.value.code == "invalid_date"
    assert len(list_vouchers(conn)) == 1


def test_check_voucher_boundaries(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_voucher(conn, ACTOR, plan_id=2, issued_on="2027-03-01", code="CHECK-1")
    before = check_voucher(conn, "CHECK-1", "2027-02-28")
    assert (before["valid"], before["reason"], before["remaining_days"]) == (
        False,
        "not_yet_started",
        7,
    )
    first = check_voucher(conn, "check-1", date(2027, 3, 1))
    assert (first["valid"], first["reason"], first["remaining_days"]) == (True, "valid", 7)
    last = check_voucher(conn, "CHECK-1", "2027-03-07")
    assert (last["valid"], last["reason"], last["remaining_days"]) == (True, "valid", 1)
    # Expiry day itself is outside the half-open window, sweep or not.
    expired = check_voucher(conn, "CHECK-1", "2027-03-08")
    assert (expired["valid"], expired["reason"], expired["remaining_days"]) == (
        False,
        "expired",
        0,
    )
    assert get_voucher(conn, 1)["status"] == "active"
    with pytest.raises(NotFoundError) as exc:
        check_voucher(conn, "NOPE", "2027-03-01")
    assert exc.value.code == "wifi_voucher_not_found"
    with pytest.raises(ValidationError) as exc:
        check_voucher(conn, "CHECK-1", datetime(2027, 3, 1, 9, 0))
    assert exc.value.code == "invalid_date"


def test_record_usage_and_exhaustion(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", code="USE-1")
    partial = record_usage(conn, ACTOR, 1, data_mb=400, on="2027-03-01")
    assert partial["data_used_mb"] == 400
    assert partial["remaining_mb"] == 600
    assert partial["status"] == "active"
    # Over the remaining allowance: refused whole, nothing recorded.
    with pytest.raises(ConflictError) as exc:
        record_usage(conn, ACTOR, 1, data_mb=601, on="2027-03-01")
    assert exc.value.code == "wifi_usage_exceeds_allowance"
    assert get_voucher(conn, 1)["data_used_mb"] == 400
    # Exactly the remaining allowance exhausts the voucher.
    spent = record_usage(conn, ACTOR, 1, data_mb=600, on="2027-03-01")
    assert spent["data_used_mb"] == 1000
    assert spent["remaining_mb"] == 0
    assert spent["status"] == "exhausted"
    checked = check_voucher(conn, "USE-1", "2027-03-01")
    assert (checked["valid"], checked["reason"]) == (False, "exhausted")
    with pytest.raises(StateError) as exc:
        record_usage(conn, ACTOR, 1, data_mb=1, on="2027-03-01")
    assert exc.value.code == "wifi_voucher_not_active"


def test_record_usage_window_and_validation(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_voucher(conn, ACTOR, plan_id=2, issued_on="2027-03-01", code="WIN-1")
    with pytest.raises(StateError) as exc:
        record_usage(conn, ACTOR, 1, data_mb=1, on="2027-02-28")
    assert exc.value.code == "wifi_voucher_not_yet_started"
    with pytest.raises(StateError) as exc:
        record_usage(conn, ACTOR, 1, data_mb=1, on="2027-03-08")
    assert exc.value.code == "wifi_voucher_expired"
    for amount, code in [(0, "not_positive"), (-5, "not_positive"), (True, "invalid_integer")]:
        with pytest.raises(ValidationError) as exc:
            record_usage(conn, ACTOR, 1, data_mb=amount, on="2027-03-01")  # type: ignore[arg-type]
        assert exc.value.code == code
    assert get_voucher(conn, 1)["data_used_mb"] == 0


def test_revoke_and_expire_sweep(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", code="DAY-1")
    issue_voucher(conn, ACTOR, plan_id=2, issued_on="2027-03-01", code="WEEK-1")
    issue_voucher(conn, ACTOR, plan_id=2, issued_on="2027-03-01", code="WEEK-2")
    revoked = revoke_voucher(conn, ACTOR, 3)
    assert revoked["status"] == "revoked"
    checked = check_voucher(conn, "WEEK-2", "2027-03-02")
    assert (checked["valid"], checked["reason"]) == (False, "revoked")
    with pytest.raises(StateError) as exc:
        revoke_voucher(conn, ACTOR, 3)
    assert exc.value.code == "wifi_voucher_not_active"

    # On 2 March the one-day voucher (expiring that day) is swept; the
    # week voucher expiring 8 March and the revoked one are untouched.
    swept = expire_vouchers(conn, ACTOR, "2027-03-02")
    assert [row["code"] for row in swept] == ["DAY-1"]
    assert swept[0]["status"] == "expired"
    assert expire_vouchers(conn, ACTOR, "2027-03-02") == []
    swept = expire_vouchers(conn, ACTOR, date(2027, 3, 8))
    assert [row["code"] for row in swept] == ["WEEK-1"]
    assert [row["status"] for row in list_vouchers(conn)] == [
        "expired",
        "expired",
        "revoked",
    ]


def test_wifi_report(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_voucher(conn, ACTOR, plan_id=2, issued_on="2027-03-01", code="R-1")
    issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", code="R-2")
    issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", code="R-3")
    record_usage(conn, ACTOR, 1, data_mb=2500, on="2027-03-02")
    record_usage(conn, ACTOR, 2, data_mb=1000, on="2027-03-01")
    revoke_voucher(conn, ACTOR, 3)
    report = wifi_report(conn)
    assert report["plans"] == 2
    assert report["by_status"] == {
        "active": 1,
        "expired": 0,
        "revoked": 1,
        "exhausted": 1,
    }
    assert report["total_vouchers"] == 3
    # Revenue at issue: 2500 + 500 + 500, revoked voucher included.
    assert report["revenue_cents"] == 3500
    assert report["data_used_mb"] == 3500
    assert report["data_allowance_mb"] == 12000
    assert report["utilisation_basis_points"] == 2916
    assert report["outstanding_vouchers"] == 1
    assert report["outstanding_data_mb"] == 7500
    assert report["outstanding_value_cents"] == 2500
    assert report["by_plan"] == [
        {
            "plan_id": 1,
            "plan_code": "DAY",
            "issued": 2,
            "revenue_cents": 1000,
            "active": 0,
        },
        {
            "plan_id": 2,
            "plan_code": "WEEK",
            "issued": 1,
            "revenue_cents": 2500,
            "active": 1,
        },
    ]


def test_wifi_report_empty(conn: sqlite3.Connection) -> None:
    create_plan(conn, ACTOR, code="DAY", days=1, price_cents=500, data_mb=1000)
    assert wifi_report(conn) == {
        "plans": 1,
        "by_status": {"active": 0, "expired": 0, "revoked": 0, "exhausted": 0},
        "total_vouchers": 0,
        "revenue_cents": 0,
        "data_used_mb": 0,
        "data_allowance_mb": 0,
        "utilisation_basis_points": None,
        "outstanding_vouchers": 0,
        "outstanding_data_mb": 0,
        "outstanding_value_cents": 0,
        "by_plan": [
            {
                "plan_id": 1,
                "plan_code": "DAY",
                "issued": 0,
                "revenue_cents": 0,
                "active": 0,
            }
        ],
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_voucher(conn, ACTOR, plan_id=1, issued_on="2027-03-01", code="AUD-1")
    record_usage(conn, ACTOR, 1, data_mb=1000, on="2027-03-01")
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity LIKE 'wifi%' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "create", "wifi_plan", 1, "DAY 1d 1000MB 500"),
        (ACTOR, "create", "wifi_plan", 2, "WEEK 7d 10000MB 2500"),
        (ACTOR, "issue", "wifi_voucher", 1, "AUD-1 plan DAY until 2027-03-02"),
        (ACTOR, "usage", "wifi_voucher", 1, "1000MB used 1000MB exhausted"),
    ]
