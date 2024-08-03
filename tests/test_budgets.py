import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.budgets import (
    SCHEMA_SQL,
    budget_vs_actual,
    get_budget,
    get_expense,
    list_budgets,
    list_expenses,
    overspent_categories,
    record_expense,
    set_budget,
    yearly_summary,
)
from moorwise.errors import NotFoundError, ValidationError
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def seed_month(conn: sqlite3.Connection) -> None:
    set_budget(conn, ACTOR, category="Fuel", month="2027-03", budgeted_cents=100_000)
    set_budget(conn, ACTOR, category="Maintenance", month="2027-03", budgeted_cents=50_000)
    set_budget(conn, ACTOR, category="Utilities", month="2027-03", budgeted_cents=30_000)
    record_expense(
        conn,
        ACTOR,
        category="fuel",
        spent_on="2027-03-04",
        amount_cents=40_000,
        description="Diesel delivery",
    )
    record_expense(
        conn,
        ACTOR,
        category=" Fuel ",
        spent_on="2027-03-20",
        amount_cents=25_000,
        description="Petrol delivery",
    )
    record_expense(
        conn,
        ACTOR,
        category="maintenance",
        spent_on="2027-03-11",
        amount_cents=62_500,
        description="Crane repair",
    )
    record_expense(
        conn,
        ACTOR,
        category="insurance",
        spent_on="2027-03-01",
        amount_cents=12_000,
        description="Harbour policy",
    )
    # Outside the month: must not leak into the March comparison.
    record_expense(
        conn,
        ACTOR,
        category="fuel",
        spent_on="2027-04-01",
        amount_cents=99_000,
        description="April diesel",
    )


def test_set_budget_creates_then_replaces(conn: sqlite3.Connection) -> None:
    created = set_budget(
        conn, ACTOR, category=" Harbour  Dues ", month="2027-03", budgeted_cents=80_000
    )
    assert created["id"] == 1
    assert created["category"] == "harbour dues"
    assert created["month"] == "2027-03"
    assert created["budgeted_cents"] == 80_000

    replaced = set_budget(
        conn, ACTOR, category="harbour dues", month="2027-03", budgeted_cents=75_000
    )
    assert replaced["id"] == 1
    assert replaced["budgeted_cents"] == 75_000
    assert replaced["created_at"] == created["created_at"]
    assert len(list_budgets(conn)) == 1
    assert get_budget(conn, category="HARBOUR DUES", month="2027-03") == replaced

    # The same category in another month is a separate ceiling.
    april = set_budget(conn, ACTOR, category="harbour dues", month="2027-04", budgeted_cents=82_000)
    assert april["id"] == 2
    assert [row["month"] for row in list_budgets(conn, category="Harbour Dues")] == [
        "2027-03",
        "2027-04",
    ]
    assert [row["id"] for row in list_budgets(conn, month="2027-04")] == [2]
    with pytest.raises(NotFoundError) as exc:
        get_budget(conn, category="fuel", month="2027-03")
    assert exc.value.code == "budget_not_found"


def test_budget_validation(conn: sqlite3.Connection) -> None:
    for month in ("2027-3", "2027-13", "2027-00", "0000-01", "March 2027", ""):
        with pytest.raises(ValidationError) as exc:
            set_budget(conn, ACTOR, category="fuel", month=month, budgeted_cents=1)
        assert exc.value.code == "invalid_month"
    with pytest.raises(ValidationError) as exc:
        set_budget(conn, ACTOR, category="  ", month="2027-03", budgeted_cents=1)
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        set_budget(conn, ACTOR, category="fuel", month="2027-03", budgeted_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        set_budget(
            conn,
            ACTOR,
            category="fuel",
            month="2027-03",
            budgeted_cents=True,  # type: ignore[arg-type]
        )
    assert exc.value.code == "invalid_integer"
    # A zero ceiling is a real decision, distinct from no budget at all.
    zero = set_budget(conn, ACTOR, category="fuel", month="2027-03", budgeted_cents=0)
    assert zero["budgeted_cents"] == 0
    assert list_budgets(conn, month="2027-04") == []


def test_record_expense(conn: sqlite3.Connection) -> None:
    expense = record_expense(
        conn,
        ACTOR,
        category=" Maintenance ",
        spent_on="2027-03-11",
        amount_cents=62_500,
        description="  Crane repair  ",
    )
    assert expense["id"] == 1
    assert expense["category"] == "maintenance"
    assert expense["spent_on"] == "2027-03-11"
    assert expense["amount_cents"] == 62_500
    assert expense["description"] == "Crane repair"
    assert get_expense(conn, 1) == expense

    bare = record_expense(conn, ACTOR, category="fuel", spent_on="2027-03-12", amount_cents=100)
    assert bare["description"] == ""
    assert [row["id"] for row in list_expenses(conn, month="2027-03")] == [1, 2]
    assert [row["id"] for row in list_expenses(conn, category="FUEL")] == [2]
    assert list_expenses(conn, month="2027-04") == []
    with pytest.raises(NotFoundError) as exc:
        get_expense(conn, 99)
    assert exc.value.code == "expense_not_found"


def test_expense_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        record_expense(conn, ACTOR, category="fuel", spent_on="2027-02-30", amount_cents=1)
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        record_expense(conn, ACTOR, category="fuel", spent_on="2027-03-01", amount_cents=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        record_expense(
            conn,
            ACTOR,
            category="fuel",
            spent_on="2027-03-01",
            amount_cents=12.5,  # type: ignore[arg-type]
        )
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        record_expense(conn, ACTOR, category="", spent_on="2027-03-01", amount_cents=1)
    assert exc.value.code == "blank_field"
    assert list_expenses(conn) == []


def test_budget_vs_actual_exact(conn: sqlite3.Connection) -> None:
    seed_month(conn)
    report = budget_vs_actual(conn, "2027-03")
    assert report["month"] == "2027-03"
    assert report["categories"] == [
        {
            "category": "fuel",
            "budgeted_cents": 100_000,
            "actual_cents": 65_000,
            "variance_cents": 35_000,
            "overspent_cents": 0,
            "utilisation_basis_points": 6500,
            "overspent": False,
            "expense_count": 2,
        },
        {
            "category": "insurance",
            "budgeted_cents": 0,
            "actual_cents": 12_000,
            "variance_cents": -12_000,
            "overspent_cents": 12_000,
            "utilisation_basis_points": None,
            "overspent": True,
            "expense_count": 1,
        },
        {
            "category": "maintenance",
            "budgeted_cents": 50_000,
            "actual_cents": 62_500,
            "variance_cents": -12_500,
            "overspent_cents": 12_500,
            "utilisation_basis_points": 12_500,
            "overspent": True,
            "expense_count": 1,
        },
        {
            "category": "utilities",
            "budgeted_cents": 30_000,
            "actual_cents": 0,
            "variance_cents": 30_000,
            "overspent_cents": 0,
            "utilisation_basis_points": 0,
            "overspent": False,
            "expense_count": 0,
        },
    ]
    assert report["totals"] == {
        "budgeted_cents": 180_000,
        "actual_cents": 139_500,
        "variance_cents": 40_500,
        "overspent_cents": 0,
        "utilisation_basis_points": 7750,
        "overspent": False,
        "category_count": 4,
        "overspent_category_count": 2,
    }
    assert [row["category"] for row in overspent_categories(conn, "2027-03")] == [
        "insurance",
        "maintenance",
    ]


def test_budget_vs_actual_boundaries_and_empty(conn: sqlite3.Connection) -> None:
    empty = budget_vs_actual(conn, "2027-03")
    assert empty == {
        "month": "2027-03",
        "categories": [],
        "totals": {
            "budgeted_cents": 0,
            "actual_cents": 0,
            "variance_cents": 0,
            "overspent_cents": 0,
            "utilisation_basis_points": None,
            "overspent": False,
            "category_count": 0,
            "overspent_category_count": 0,
        },
        "overspent_categories": [],
    }

    # Spending exactly the ceiling is fully utilised, not overspent.
    set_budget(conn, ACTOR, category="fuel", month="2027-03", budgeted_cents=30_000)
    record_expense(conn, ACTOR, category="fuel", spent_on="2027-03-02", amount_cents=30_000)
    # One cent over a zero ceiling is overspent with no utilisation figure.
    set_budget(conn, ACTOR, category="events", month="2027-03", budgeted_cents=0)
    record_expense(conn, ACTOR, category="events", spent_on="2027-03-03", amount_cents=1)
    categories = budget_vs_actual(conn, "2027-03")["categories"]
    assert categories == [
        {
            "category": "events",
            "budgeted_cents": 0,
            "actual_cents": 1,
            "variance_cents": -1,
            "overspent_cents": 1,
            "utilisation_basis_points": None,
            "overspent": True,
            "expense_count": 1,
        },
        {
            "category": "fuel",
            "budgeted_cents": 30_000,
            "actual_cents": 30_000,
            "variance_cents": 0,
            "overspent_cents": 0,
            "utilisation_basis_points": 10_000,
            "overspent": False,
            "expense_count": 1,
        },
    ]
    with pytest.raises(ValidationError) as exc:
        budget_vs_actual(conn, "2027-13")
    assert exc.value.code == "invalid_month"


def test_utilisation_floors(conn: sqlite3.Connection) -> None:
    set_budget(conn, ACTOR, category="fuel", month="2027-03", budgeted_cents=30_000)
    record_expense(conn, ACTOR, category="fuel", spent_on="2027-03-02", amount_cents=10_000)
    row = budget_vs_actual(conn, "2027-03")["categories"][0]  # type: ignore[index]
    # 10000 / 30000 = 3333.33... basis points, floored.
    assert row["utilisation_basis_points"] == 3333


def test_yearly_summary_exact(conn: sqlite3.Connection) -> None:
    seed_month(conn)
    set_budget(conn, ACTOR, category="fuel", month="2027-04", budgeted_cents=80_000)
    set_budget(conn, ACTOR, category="maintenance", month="2027-01", budgeted_cents=20_000)
    record_expense(conn, ACTOR, category="maintenance", spent_on="2027-01-15", amount_cents=5_000)
    # Another year must not leak in.
    set_budget(conn, ACTOR, category="fuel", month="2028-01", budgeted_cents=1)
    record_expense(conn, ACTOR, category="fuel", spent_on="2028-01-01", amount_cents=1)

    summary = yearly_summary(conn, 2027)
    assert summary["year"] == 2027
    months = summary["months"]
    assert isinstance(months, list)
    assert [row["month"] for row in months] == [f"2027-{month:02d}" for month in range(1, 13)]
    assert months[0] == {
        "month": "2027-01",
        "budgeted_cents": 20_000,
        "actual_cents": 5_000,
        "variance_cents": 15_000,
        "overspent_cents": 0,
        "utilisation_basis_points": 2500,
        "overspent": False,
        "expense_count": 1,
    }
    assert months[1] == {
        "month": "2027-02",
        "budgeted_cents": 0,
        "actual_cents": 0,
        "variance_cents": 0,
        "overspent_cents": 0,
        "utilisation_basis_points": None,
        "overspent": False,
        "expense_count": 0,
    }
    assert months[2]["budgeted_cents"] == 180_000
    assert months[2]["actual_cents"] == 139_500
    assert months[3] == {
        "month": "2027-04",
        "budgeted_cents": 80_000,
        "actual_cents": 99_000,
        "variance_cents": -19_000,
        "overspent_cents": 19_000,
        "utilisation_basis_points": 12_375,
        "overspent": True,
        "expense_count": 1,
    }
    assert summary["categories"] == [
        {
            "category": "fuel",
            "budgeted_cents": 180_000,
            "actual_cents": 164_000,
            "variance_cents": 16_000,
            "overspent_cents": 0,
            "utilisation_basis_points": 9111,
            "overspent": False,
            "expense_count": 3,
        },
        {
            "category": "insurance",
            "budgeted_cents": 0,
            "actual_cents": 12_000,
            "variance_cents": -12_000,
            "overspent_cents": 12_000,
            "utilisation_basis_points": None,
            "overspent": True,
            "expense_count": 1,
        },
        {
            "category": "maintenance",
            "budgeted_cents": 70_000,
            "actual_cents": 67_500,
            "variance_cents": 2_500,
            "overspent_cents": 0,
            "utilisation_basis_points": 9642,
            "overspent": False,
            "expense_count": 2,
        },
        {
            "category": "utilities",
            "budgeted_cents": 30_000,
            "actual_cents": 0,
            "variance_cents": 30_000,
            "overspent_cents": 0,
            "utilisation_basis_points": 0,
            "overspent": False,
            "expense_count": 0,
        },
    ]
    assert summary["totals"] == {
        "budgeted_cents": 280_000,
        "actual_cents": 243_500,
        "variance_cents": 36_500,
        "overspent_cents": 0,
        "utilisation_basis_points": 8696,
        "overspent": False,
        "category_count": 4,
        "overspent_category_count": 1,
    }
    overspent = summary["overspent_categories"]
    assert isinstance(overspent, list)
    assert [row["category"] for row in overspent] == ["insurance"]


def test_yearly_summary_empty_and_validation(conn: sqlite3.Connection) -> None:
    summary = yearly_summary(conn, 2027)
    months = summary["months"]
    assert isinstance(months, list)
    assert len(months) == 12
    assert all(row["budgeted_cents"] == 0 for row in months)
    assert all(row["actual_cents"] == 0 for row in months)
    assert summary["categories"] == []
    assert summary["overspent_categories"] == []
    for year in (0, 10_000, True):
        with pytest.raises(ValidationError) as exc:
            yearly_summary(conn, year)  # type: ignore[arg-type]
        assert exc.value.code == "invalid_year"


def test_audit_trail(conn: sqlite3.Connection) -> None:
    set_budget(conn, ACTOR, category="fuel", month="2027-03", budgeted_cents=100_000)
    set_budget(conn, ACTOR, category="fuel", month="2027-03", budgeted_cents=90_000)
    record_expense(
        conn,
        ACTOR,
        category="fuel",
        spent_on="2027-03-04",
        amount_cents=40_000,
        description="Diesel delivery",
    )
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "create", "budget", 1, "fuel 2027-03 100000"),
        (ACTOR, "update", "budget", 1, "fuel 2027-03 100000->90000"),
        (ACTOR, "record", "expense", 1, "fuel 2027-03-04 40000"),
    ]
