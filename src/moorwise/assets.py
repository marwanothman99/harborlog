"""Marina fixed assets and straight-line depreciation.

Depreciation is monthly straight-line over the useful life, from cost
down to salvage value and never below it. The monthly charge is the
depreciable amount divided by the life in months, floored to whole
cents; the flooring remainder is charged in the final month, so the
schedule sums to exactly ``cost_cents - salvage_cents`` and the book
value lands exactly on salvage at the end of the life.

Whole calendar months drive the clock: an asset bought on 2027-01-15
has one month of depreciation on 2027-02-15 and none on 2027-02-14.
Disposal stops the clock -- book value after disposal is the value at
the disposal date, and reports exclude disposed assets from the
in-service totals as of any date on or after disposal.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import store, validate
from moorwise.errors import ConflictError, ValidationError
from moorwise.lockers import add_months, whole_months

ASSET_STATUSES = ("in_service", "disposed")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    purchased_on TEXT NOT NULL,
    cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
    useful_life_months INTEGER NOT NULL CHECK (useful_life_months > 0),
    salvage_cents INTEGER NOT NULL DEFAULT 0 CHECK (salvage_cents >= 0),
    status TEXT NOT NULL DEFAULT 'in_service'
        CHECK (status IN ('in_service', 'disposed')),
    disposed_on TEXT,
    created_at TEXT NOT NULL,
    CHECK (salvage_cents <= cost_cents),
    CHECK ((status = 'disposed') = (disposed_on IS NOT NULL)),
    CHECK (disposed_on IS NULL OR disposed_on >= purchased_on)
);
CREATE INDEX IF NOT EXISTS assets_status_category
    ON assets (status, category);
CREATE INDEX IF NOT EXISTS assets_purchased_on
    ON assets (purchased_on);
"""


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _require_day(value: date | str, field: str) -> date:
    if isinstance(value, str):
        return validate.parse_date(value, field)
    # datetime is a date subclass; a timestamp where a day is meant would
    # silently compare against the wrong boundary.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValidationError("invalid_date", f"{field} must be a date")
    return value


def register_asset(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    category: str,
    purchased_on: str,
    cost_cents: int,
    useful_life_months: int,
    salvage_cents: int = 0,
) -> dict[str, object]:
    """Register a fixed asset; salvage may not exceed cost."""
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    clean_category = validate.require_text(category, "category", max_length=64)
    purchased = validate.parse_date(purchased_on, "purchased_on")
    cost = validate.require_non_negative(_require_int(cost_cents, "cost_cents"), "cost_cents")
    life = validate.require_positive(
        _require_int(useful_life_months, "useful_life_months"), "useful_life_months"
    )
    salvage = validate.require_non_negative(
        _require_int(salvage_cents, "salvage_cents"), "salvage_cents"
    )
    if salvage > cost:
        raise ValidationError(
            "salvage_exceeds_cost",
            f"salvage_cents {salvage} cannot exceed cost_cents {cost}",
        )
    with store.write_transaction(conn):
        clash = store.fetch_first(conn, "SELECT id FROM assets WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError("duplicate_asset_code", f"asset code {clean_code} already exists")
        asset_id = store.insert_row(
            conn,
            "INSERT INTO assets (code, name, category, purchased_on, cost_cents, "
            "useful_life_months, salvage_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                clean_code,
                clean_name,
                clean_category,
                purchased.isoformat(),
                cost,
                life,
                salvage,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "register", "asset", asset_id, clean_code)
    return get_asset(conn, asset_id)


def get_asset(conn: sqlite3.Connection, asset_id: int) -> dict[str, object]:
    """One asset by id."""
    return store.fetch_by_id(
        conn, "SELECT * FROM assets WHERE id = ?", asset_id, "asset_id", "asset"
    )


def list_assets(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    category: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Assets by code, optionally filtered by status and category."""
    store.require_list_options(limit, (status, "status", ASSET_STATUSES))
    clean_category = category.strip()
    return store.fetch_all(
        conn,
        "SELECT * FROM assets WHERE (? = '' OR status = ?) "
        "AND (? = '' OR category = ?) ORDER BY code LIMIT ?",
        (status, status, clean_category, clean_category, limit),
    )


def _depreciable(asset: dict[str, object]) -> int:
    return store.as_int(asset["cost_cents"]) - store.as_int(asset["salvage_cents"])


def _monthly_charge(asset: dict[str, object]) -> int:
    return _depreciable(asset) // store.as_int(asset["useful_life_months"])


def monthly_depreciation(conn: sqlite3.Connection, asset_id: int) -> int:
    """The regular monthly charge, floored to whole cents.

    The flooring remainder is not lost: it is charged in the final
    month of the schedule, so the total still equals the depreciable
    amount exactly.
    """
    return _monthly_charge(get_asset(conn, asset_id))


def _accumulated(asset: dict[str, object], on: date) -> int:
    purchased = validate.parse_date(str(asset["purchased_on"]), "purchased_on")
    if on < purchased:
        raise ValidationError(
            "date_before_purchase",
            f"{on.isoformat()} is before purchase on {purchased.isoformat()}",
        )
    disposed_raw = asset["disposed_on"]
    valued_on = on
    if disposed_raw is not None:
        disposed = validate.parse_date(str(disposed_raw), "disposed_on")
        valued_on = min(on, disposed)
    life = store.as_int(asset["useful_life_months"])
    elapsed = min(whole_months(purchased, valued_on), life)
    if elapsed >= life:
        return _depreciable(asset)
    return elapsed * _monthly_charge(asset)


def accumulated_depreciation(conn: sqlite3.Connection, asset_id: int, on: date | str) -> int:
    """Depreciation charged from purchase through ``on`` (whole months)."""
    return _accumulated(get_asset(conn, asset_id), _require_day(on, "on"))


def book_value(conn: sqlite3.Connection, asset_id: int, on: date | str) -> int:
    """Cost less accumulated depreciation on ``on``, floored at salvage."""
    asset = get_asset(conn, asset_id)
    value = store.as_int(asset["cost_cents"]) - _accumulated(asset, _require_day(on, "on"))
    return max(value, store.as_int(asset["salvage_cents"]))


def depreciation_schedule(conn: sqlite3.Connection, asset_id: int) -> list[dict[str, object]]:
    """The full planned schedule, one row per month of useful life.

    Every month charges the floored monthly amount except the last,
    which also takes the flooring remainder; the final book value is
    exactly the salvage value.
    """
    asset = get_asset(conn, asset_id)
    purchased = validate.parse_date(str(asset["purchased_on"]), "purchased_on")
    life = store.as_int(asset["useful_life_months"])
    depreciable = _depreciable(asset)
    monthly = _monthly_charge(asset)
    remainder = depreciable - monthly * life
    schedule: list[dict[str, object]] = []
    accumulated = 0
    for month in range(1, life + 1):
        charge = monthly + remainder if month == life else monthly
        accumulated += charge
        schedule.append(
            {
                "asset_id": store.as_int(asset["id"]),
                "month_number": month,
                "period_start": add_months(purchased, month - 1).isoformat(),
                "period_end": add_months(purchased, month).isoformat(),
                "depreciation_cents": charge,
                "accumulated_cents": accumulated,
                "book_value_cents": store.as_int(asset["cost_cents"]) - accumulated,
            }
        )
    return schedule


def dispose_asset(
    conn: sqlite3.Connection, actor: str, asset_id: int, disposed_on: str
) -> dict[str, object]:
    """Mark an asset disposed; depreciation stops at the disposal date."""
    disposed = validate.parse_date(disposed_on, "disposed_on")
    with store.write_transaction(conn):
        asset = get_asset(conn, asset_id)
        store.require_state(asset, ("in_service",), "asset_already_disposed", "asset", asset_id)
        purchased = validate.parse_date(str(asset["purchased_on"]), "purchased_on")
        if disposed < purchased:
            raise ValidationError(
                "disposed_before_purchase",
                f"disposed_on {disposed.isoformat()} is before purchase "
                f"on {purchased.isoformat()}",
            )
        conn.execute(
            "UPDATE assets SET status = 'disposed', disposed_on = ? WHERE id = ?",
            (disposed.isoformat(), asset_id),
        )
        value = store.as_int(asset["cost_cents"]) - _accumulated(
            {**asset, "disposed_on": disposed.isoformat()}, disposed
        )
        store.audit(
            conn, actor, "dispose", "asset", asset_id, f"{disposed.isoformat()} book {value}"
        )
    return get_asset(conn, asset_id)


def assets_report(conn: sqlite3.Connection, on: date | str | None = None) -> dict[str, object]:
    """Register totals as of ``on`` (today by default).

    Assets bought after ``on`` are not counted at all; an asset disposed
    after ``on`` still counts as in service on that date. Book value and
    accumulated depreciation cover in-service assets only, so a disposal
    removes the asset from the balance sheet rather than leaving its
    salvage value behind.
    """
    as_of = _require_day(on, "on") if on is not None else date.today()
    rows = store.fetch_all(
        conn, "SELECT * FROM assets WHERE purchased_on <= ? ORDER BY code", (as_of.isoformat(),)
    )
    by_status = {"in_service": 0, "disposed": 0}
    categories: dict[str, dict[str, int]] = {}
    total_cost = 0
    in_service_cost = 0
    disposed_cost = 0
    accumulated = 0
    book = 0
    for asset in rows:
        cost = store.as_int(asset["cost_cents"])
        total_cost += cost
        disposed_raw = asset["disposed_on"]
        disposed_by_then = (
            disposed_raw is not None
            and validate.parse_date(str(disposed_raw), "disposed_on") <= as_of
        )
        if disposed_by_then:
            by_status["disposed"] += 1
            disposed_cost += cost
            continue
        by_status["in_service"] += 1
        in_service_cost += cost
        charged = _accumulated(asset, as_of)
        value = max(cost - charged, store.as_int(asset["salvage_cents"]))
        accumulated += charged
        book += value
        bucket = categories.setdefault(
            str(asset["category"]),
            {"asset_count": 0, "cost_cents": 0, "book_value_cents": 0},
        )
        bucket["asset_count"] += 1
        bucket["cost_cents"] += cost
        bucket["book_value_cents"] += value
    return {
        "as_of": as_of.isoformat(),
        "asset_count": len(rows),
        "by_status": by_status,
        "total_cost_cents": total_cost,
        "in_service_cost_cents": in_service_cost,
        "disposed_cost_cents": disposed_cost,
        "accumulated_depreciation_cents": accumulated,
        "book_value_cents": book,
        "by_category": [{"category": name, **categories[name]} for name in sorted(categories)],
    }
