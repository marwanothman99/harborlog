"""Operating budgets and the expenses measured against them.

Budgets are monthly ceilings per category, in integer USD cents. Setting a
budget for a category and month that already has one replaces the ceiling;
the unique constraint makes that replacement explicit rather than leaving
two competing figures for the same month.

Expenses are recorded whether or not a budget exists. An expense in an
unbudgeted category is therefore visible as overspent with a zero ceiling,
instead of disappearing from the monthly comparison. Utilisation is
reported in floored basis points and is ``None`` when the ceiling is zero,
because a percentage of nothing would be a fabricated number.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.errors import NotFoundError, ValidationError

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL,
    month TEXT NOT NULL,
    budgeted_cents INTEGER NOT NULL CHECK (budgeted_cents >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (category, month)
);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL,
    spent_on TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS budgets_month_category
    ON budgets (month, category);
CREATE INDEX IF NOT EXISTS expenses_spent_category
    ON expenses (spent_on, category);
CREATE INDEX IF NOT EXISTS expenses_category_spent
    ON expenses (category, spent_on);
"""

_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


def _require_category(category: str) -> str:
    """Normalise a category so budget and expense spellings meet.

    Case and repeated whitespace are presentation, not different spending
    categories: ``" Harbour  Dues "`` and ``"harbour dues"`` are one line
    in the accounts.
    """
    return " ".join(validate.require_text(category, "category", max_length=80).split()).casefold()


def _require_month(month: str) -> str:
    match = _MONTH.match(month.strip())
    if match is None:
        raise ValidationError("invalid_month", f"month must be YYYY-MM: {month!r}")
    try:
        first = date(int(match.group(1)), int(match.group(2)), 1)
    except ValueError:
        raise ValidationError("invalid_month", f"month must be YYYY-MM: {month!r}") from None
    return first.strftime("%Y-%m")


def _require_year(year: int) -> int:
    if isinstance(year, bool) or not isinstance(year, int) or not 1 <= year <= 9999:
        raise ValidationError("invalid_year", "year must be an integer between 1 and 9999")
    return year


def _require_cents(value: int, field: str, *, positive: bool) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    if positive:
        return validate.require_positive(value, field)
    return validate.require_non_negative(value, field)


def _utilisation(actual_cents: int, budgeted_cents: int) -> int | None:
    if budgeted_cents == 0:
        return None
    return actual_cents * 10_000 // budgeted_cents


def _comparison_row(
    category: str, budgeted_cents: int, actual_cents: int, expense_count: int
) -> dict[str, object]:
    return {
        "category": category,
        "budgeted_cents": budgeted_cents,
        "actual_cents": actual_cents,
        "variance_cents": budgeted_cents - actual_cents,
        "overspent_cents": max(actual_cents - budgeted_cents, 0),
        "utilisation_basis_points": _utilisation(actual_cents, budgeted_cents),
        "overspent": actual_cents > budgeted_cents,
        "expense_count": expense_count,
    }


def _totals(rows: list[dict[str, object]]) -> dict[str, object]:
    budgeted = sum(store.as_int(row["budgeted_cents"]) for row in rows)
    actual = sum(store.as_int(row["actual_cents"]) for row in rows)
    return {
        "budgeted_cents": budgeted,
        "actual_cents": actual,
        "variance_cents": budgeted - actual,
        "overspent_cents": max(actual - budgeted, 0),
        "utilisation_basis_points": _utilisation(actual, budgeted),
        "overspent": actual > budgeted,
        "category_count": len(rows),
        "overspent_category_count": sum(1 for row in rows if row["overspent"]),
    }


def set_budget(
    conn: sqlite3.Connection,
    actor: str,
    *,
    category: str,
    month: str,
    budgeted_cents: int,
) -> dict[str, object]:
    """Set or replace one category's ceiling for one month."""
    clean_category = _require_category(category)
    clean_month = _require_month(month)
    amount = _require_cents(budgeted_cents, "budgeted_cents", positive=False)
    with store.write_transaction(conn):
        existing = store.fetch_first(
            conn,
            "SELECT id, budgeted_cents FROM budgets WHERE category = ? AND month = ?",
            (clean_category, clean_month),
        )
        if existing is None:
            budget_id = store.insert_row(
                conn,
                "INSERT INTO budgets (category, month, budgeted_cents, created_at) "
                "VALUES (?, ?, ?, ?)",
                (clean_category, clean_month, amount, store.utc_now()),
            )
            action = "create"
            detail = f"{clean_category} {clean_month} {amount}"
        else:
            budget_id = store.as_int(existing["id"])
            previous = store.as_int(existing["budgeted_cents"])
            conn.execute(
                "UPDATE budgets SET budgeted_cents = ? WHERE id = ?",
                (amount, budget_id),
            )
            action = "update"
            detail = f"{clean_category} {clean_month} {previous}->{amount}"
        store.audit(conn, actor, action, "budget", budget_id, detail)
    return get_budget(conn, category=clean_category, month=clean_month)


def get_budget(conn: sqlite3.Connection, *, category: str, month: str) -> dict[str, object]:
    """One budget by its natural key."""
    clean_category = _require_category(category)
    clean_month = _require_month(month)
    row = store.fetch_first(
        conn,
        "SELECT * FROM budgets WHERE category = ? AND month = ?",
        (clean_category, clean_month),
    )
    if row is None:
        raise NotFoundError("budget_not_found", f"no budget for {clean_category} in {clean_month}")
    return dict(row)


def list_budgets(
    conn: sqlite3.Connection,
    *,
    month: str = "",
    category: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Budgets by month then category, optionally filtered."""
    store.require_list_options(limit)
    clean_month = _require_month(month) if month else ""
    clean_category = _require_category(category) if category else ""
    return store.fetch_all(
        conn,
        "SELECT * FROM budgets "
        "WHERE (? = '' OR month = ?) AND (? = '' OR category = ?) "
        "ORDER BY month, category LIMIT ?",
        (clean_month, clean_month, clean_category, clean_category, limit),
    )


def record_expense(
    conn: sqlite3.Connection,
    actor: str,
    *,
    category: str,
    spent_on: str,
    amount_cents: int,
    description: str = "",
) -> dict[str, object]:
    """Record one operating expense, budgeted or not."""
    clean_category = _require_category(category)
    spent = validate.parse_date(spent_on, "spent_on")
    amount = _require_cents(amount_cents, "amount_cents", positive=True)
    clean_description = (
        validate.require_text(description, "description", max_length=500)
        if description.strip()
        else ""
    )
    with store.write_transaction(conn):
        expense_id = store.insert_row(
            conn,
            "INSERT INTO expenses "
            "(category, spent_on, amount_cents, description, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                clean_category,
                spent.isoformat(),
                amount,
                clean_description,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "record",
            "expense",
            expense_id,
            f"{clean_category} {spent.isoformat()} {amount}",
        )
    return get_expense(conn, expense_id)


def get_expense(conn: sqlite3.Connection, expense_id: int) -> dict[str, object]:
    """One expense by id."""
    return store.fetch_by_id(
        conn, "SELECT * FROM expenses WHERE id = ?", expense_id, "expense_id", "expense"
    )


def list_expenses(
    conn: sqlite3.Connection,
    *,
    month: str = "",
    category: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Expenses oldest first, optionally filtered by month or category."""
    store.require_list_options(limit)
    clean_month = _require_month(month) if month else ""
    clean_category = _require_category(category) if category else ""
    return store.fetch_all(
        conn,
        "SELECT * FROM expenses "
        "WHERE (? = '' OR substr(spent_on, 1, 7) = ?) "
        "AND (? = '' OR category = ?) "
        "ORDER BY spent_on, id LIMIT ?",
        (clean_month, clean_month, clean_category, clean_category, limit),
    )


def budget_vs_actual(conn: sqlite3.Connection, month: str) -> dict[str, object]:
    """Every budgeted or spent category in ``month``, against its ceiling.

    Variance is budgeted minus actual, so a positive figure is money still
    available and a negative figure is the overspend. Categories with
    spending but no budget appear with a zero ceiling and ``None``
    utilisation.
    """
    clean_month = _require_month(month)
    rows = store.fetch_all(
        conn,
        "WITH expense_totals AS ("
        "SELECT category, SUM(amount_cents) AS actual_cents, COUNT(*) AS expense_count "
        "FROM expenses WHERE substr(spent_on, 1, 7) = ? GROUP BY category"
        "), categories AS ("
        "SELECT category FROM budgets WHERE month = ? "
        "UNION SELECT category FROM expense_totals"
        ") "
        "SELECT c.category, COALESCE(b.budgeted_cents, 0) AS budgeted_cents, "
        "COALESCE(e.actual_cents, 0) AS actual_cents, "
        "COALESCE(e.expense_count, 0) AS expense_count "
        "FROM categories c "
        "LEFT JOIN budgets b ON b.category = c.category AND b.month = ? "
        "LEFT JOIN expense_totals e ON e.category = c.category "
        "ORDER BY c.category",
        (clean_month, clean_month, clean_month),
    )
    categories = [
        _comparison_row(
            str(row["category"]),
            store.as_int(row["budgeted_cents"]),
            store.as_int(row["actual_cents"]),
            store.as_int(row["expense_count"]),
        )
        for row in rows
    ]
    return {
        "month": clean_month,
        "categories": categories,
        "totals": _totals(categories),
        "overspent_categories": [row for row in categories if row["overspent"]],
    }


def overspent_categories(conn: sqlite3.Connection, month: str) -> list[dict[str, object]]:
    """Only the categories whose actual spending passed their ceiling."""
    result = budget_vs_actual(conn, month)["overspent_categories"]
    # budget_vs_actual builds this list itself; the cast-free narrowing is
    # for the type checker, which sees the report dict's object values.
    if not isinstance(result, list):  # pragma: no cover - internal invariant
        raise AssertionError("overspent_categories must be a list")
    return result


def yearly_summary(conn: sqlite3.Connection, year: int) -> dict[str, object]:
    """Twelve monthly comparisons rolled up, plus annual category totals.

    Every month of the year is present, including empty ones, so a caller
    charting the year never has to invent the missing points. Annual
    overspent categories compare the year's actual spending with the sum
    of that category's monthly ceilings.
    """
    clean_year = _require_year(year)
    year_text = f"{clean_year:04d}"
    budget_rows = store.fetch_all(
        conn,
        "SELECT month, SUM(budgeted_cents) AS budgeted_cents "
        "FROM budgets WHERE substr(month, 1, 4) = ? GROUP BY month",
        (year_text,),
    )
    expense_rows = store.fetch_all(
        conn,
        "SELECT substr(spent_on, 1, 7) AS month, SUM(amount_cents) AS actual_cents, "
        "COUNT(*) AS expense_count FROM expenses "
        "WHERE substr(spent_on, 1, 4) = ? GROUP BY month",
        (year_text,),
    )
    budgeted_by_month = {
        str(row["month"]): store.as_int(row["budgeted_cents"]) for row in budget_rows
    }
    actual_by_month = {
        str(row["month"]): (
            store.as_int(row["actual_cents"]),
            store.as_int(row["expense_count"]),
        )
        for row in expense_rows
    }
    months: list[dict[str, object]] = []
    for month_number in range(1, 13):
        month = f"{year_text}-{month_number:02d}"
        budgeted = budgeted_by_month.get(month, 0)
        actual, expense_count = actual_by_month.get(month, (0, 0))
        months.append(
            {
                "month": month,
                "budgeted_cents": budgeted,
                "actual_cents": actual,
                "variance_cents": budgeted - actual,
                "overspent_cents": max(actual - budgeted, 0),
                "utilisation_basis_points": _utilisation(actual, budgeted),
                "overspent": actual > budgeted,
                "expense_count": expense_count,
            }
        )

    category_rows = store.fetch_all(
        conn,
        "WITH budget_totals AS ("
        "SELECT category, SUM(budgeted_cents) AS budgeted_cents FROM budgets "
        "WHERE substr(month, 1, 4) = ? GROUP BY category"
        "), expense_totals AS ("
        "SELECT category, SUM(amount_cents) AS actual_cents, COUNT(*) AS expense_count "
        "FROM expenses WHERE substr(spent_on, 1, 4) = ? GROUP BY category"
        "), categories AS ("
        "SELECT category FROM budget_totals UNION SELECT category FROM expense_totals"
        ") "
        "SELECT c.category, COALESCE(b.budgeted_cents, 0) AS budgeted_cents, "
        "COALESCE(e.actual_cents, 0) AS actual_cents, "
        "COALESCE(e.expense_count, 0) AS expense_count "
        "FROM categories c "
        "LEFT JOIN budget_totals b ON b.category = c.category "
        "LEFT JOIN expense_totals e ON e.category = c.category "
        "ORDER BY c.category",
        (year_text, year_text),
    )
    categories = [
        _comparison_row(
            str(row["category"]),
            store.as_int(row["budgeted_cents"]),
            store.as_int(row["actual_cents"]),
            store.as_int(row["expense_count"]),
        )
        for row in category_rows
    ]
    return {
        "year": clean_year,
        "months": months,
        "categories": categories,
        "totals": _totals(categories),
        "overspent_categories": [row for row in categories if row["overspent"]],
    }
