"""WiFi vouchers: prepaid marina internet access by days and data.

A plan fixes the validity length, price, and data allowance. Issuing a
voucher snapshots its calendar window as the half-open interval
``[issued_on, expires_on)`` where ``expires_on`` is exactly
``issued_on + plan.days``: a one-day voucher issued on 1 March is valid
on 1 March and no longer valid on 2 March. The expiry sweep moves
active vouchers whose expiry day has been reached to ``expired``;
``check_voucher`` reports the same boundary even before the sweep runs,
so a stale ``active`` status never makes an out-of-window voucher valid.

Usage is recorded in whole megabytes against the plan allowance.
Recording more than the remaining allowance is refused whole, never
clamped to the cap: the office records what was actually used or
corrects the figure. Usage that lands exactly on the cap moves the
voucher to ``exhausted`` in the same transaction. Revenue is recognised
at issue, so the report sums the plan price over every issued voucher,
while outstanding figures cover only vouchers still ``active``.
"""

from __future__ import annotations

import secrets
import sqlite3
from datetime import date, datetime, timedelta

from moorwise import store, validate
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS wifi_plans (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    days INTEGER NOT NULL CHECK (days > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    data_mb INTEGER NOT NULL CHECK (data_mb > 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wifi_vouchers (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES wifi_plans(id),
    code TEXT NOT NULL UNIQUE,
    customer_id INTEGER REFERENCES customers(id),
    issued_on TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    data_used_mb INTEGER NOT NULL DEFAULT 0 CHECK (data_used_mb >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'expired', 'revoked', 'exhausted')),
    created_at TEXT NOT NULL,
    CHECK (expires_on > issued_on)
);
CREATE INDEX IF NOT EXISTS wifi_vouchers_plan_status
    ON wifi_vouchers (plan_id, status);
CREATE INDEX IF NOT EXISTS wifi_vouchers_customer_status
    ON wifi_vouchers (customer_id, status);
CREATE INDEX IF NOT EXISTS wifi_vouchers_status_expires
    ON wifi_vouchers (status, expires_on);
"""

WIFI_VOUCHER_STATUSES = ("active", "expired", "revoked", "exhausted")

# Unambiguous alphabet: no 0/O or 1/I to misread off a printed voucher.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_VOUCHER_SELECT = (
    "SELECT v.*, p.code AS plan_code, p.days AS plan_days, "
    "p.price_cents AS price_cents, p.data_mb AS data_allowance_mb, "
    "MAX(p.data_mb - v.data_used_mb, 0) AS remaining_mb, "
    "cu.name AS customer_name "
    "FROM wifi_vouchers v "
    "JOIN wifi_plans p ON p.id = v.plan_id "
    "LEFT JOIN customers cu ON cu.id = v.customer_id "
)


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _coerce_day(value: date | str | None, field: str) -> date:
    """A calendar day from a date or ISO string; datetimes are refused."""
    if value is None:
        return date.today()
    if isinstance(value, datetime):
        raise ValidationError("invalid_date", f"{field} must be a date, not a datetime")
    if isinstance(value, date):
        return value
    return validate.parse_date(value, field)


def _generate_code(conn: sqlite3.Connection) -> str:
    """A fresh ``WF-XXXX-XXXX`` code that no existing voucher uses."""
    for _ in range(20):
        groups = ["".join(secrets.choice(_CODE_ALPHABET) for _ in range(4)) for _ in range(2)]
        code = f"WF-{groups[0]}-{groups[1]}"
        clash = store.fetch_first(conn, "SELECT id FROM wifi_vouchers WHERE code = ?", (code,))
        if clash is None:
            return code
    raise ConflictError("wifi_code_exhausted", "could not generate a unique wifi voucher code")


def create_plan(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    days: int,
    price_cents: int,
    data_mb: int,
) -> dict[str, object]:
    """Create a WiFi plan; codes are stored upper-case and unique."""
    clean_code = validate.require_code(code.strip().upper(), "code")
    clean_days = validate.require_positive(_require_int(days, "days"), "days")
    clean_price = validate.require_non_negative(
        _require_int(price_cents, "price_cents"), "price_cents"
    )
    clean_data = validate.require_positive(_require_int(data_mb, "data_mb"), "data_mb")
    with store.write_transaction(conn):
        # wifi_plans is not in store.require_unique's closed allowlist, so
        # the duplicate probe is written out here with the same semantics.
        clash = store.fetch_first(conn, "SELECT id FROM wifi_plans WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError("duplicate_wifi_plan_code", f"wifi plan {clean_code} exists")
        plan_id = store.insert_row(
            conn,
            "INSERT INTO wifi_plans (code, days, price_cents, data_mb, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (clean_code, clean_days, clean_price, clean_data, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "wifi_plan",
            plan_id,
            f"{clean_code} {clean_days}d {clean_data}MB {clean_price}",
        )
    return get_plan(conn, plan_id)


def get_plan(conn: sqlite3.Connection, plan_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM wifi_plans WHERE id = ?", plan_id, "plan_id", "wifi_plan"
    )


def list_plans(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(conn, "SELECT * FROM wifi_plans ORDER BY code LIMIT ?", (limit,))


def issue_voucher(
    conn: sqlite3.Connection,
    actor: str,
    *,
    plan_id: int,
    issued_on: str = "",
    customer_id: int = 0,
    code: str = "",
) -> dict[str, object]:
    """Issue an active voucher; the code is generated unless supplied.

    ``expires_on`` is ``issued_on + plan.days`` and the voucher is valid
    for the half-open window between the two. A named customer must
    exist and be active; ``customer_id=0`` issues a walk-up voucher.
    """
    issued = _coerce_day(issued_on or None, "issued_on")
    clean_customer = _require_int(customer_id, "customer_id")
    if clean_customer < 0:
        raise ValidationError("negative_value", "customer_id must not be negative")
    clean_code = validate.require_code(code.strip().upper(), "code") if code.strip() else ""
    with store.write_transaction(conn):
        plan = get_plan(conn, plan_id)
        if clean_customer:
            customer = get_customer(conn, clean_customer)
            store.require_state(
                customer, "active", "customer_not_active", "customer", clean_customer
            )
        if clean_code:
            clash = store.fetch_first(
                conn, "SELECT id FROM wifi_vouchers WHERE code = ?", (clean_code,)
            )
            if clash is not None:
                raise ConflictError(
                    "duplicate_wifi_voucher_code", f"wifi voucher code {clean_code} exists"
                )
        else:
            clean_code = _generate_code(conn)
        expires = issued + timedelta(days=store.as_int(plan["days"]))
        voucher_id = store.insert_row(
            conn,
            "INSERT INTO wifi_vouchers (plan_id, code, customer_id, issued_on, "
            "expires_on, data_used_mb, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 0, 'active', ?)",
            (
                plan_id,
                clean_code,
                clean_customer or None,
                issued.isoformat(),
                expires.isoformat(),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "issue",
            "wifi_voucher",
            voucher_id,
            f"{clean_code} plan {plan['code']} until {expires.isoformat()}",
        )
    return get_voucher(conn, voucher_id)


def get_voucher(conn: sqlite3.Connection, voucher_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _VOUCHER_SELECT + "WHERE v.id = ?", voucher_id, "voucher_id", "wifi_voucher"
    )


def get_voucher_by_code(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    clean_code = validate.require_code(code.strip().upper(), "code")
    found = store.row_dict(
        conn.execute(_VOUCHER_SELECT + "WHERE v.code = ?", (clean_code,)).fetchone()
    )
    if found is None:
        raise NotFoundError("wifi_voucher_not_found", f"wifi voucher {clean_code} does not exist")
    return found


def list_vouchers(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    plan_id: int = 0,
    customer_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", WIFI_VOUCHER_STATUSES))
    return store.fetch_all(
        conn,
        _VOUCHER_SELECT
        + "WHERE (? = '' OR v.status = ?) "
        + "AND (? = 0 OR v.plan_id = ?) "
        + "AND (? = 0 OR v.customer_id = ?) "
        + "ORDER BY v.id LIMIT ?",
        (status, status, plan_id, plan_id, customer_id, customer_id, limit),
    )


def check_voucher(
    conn: sqlite3.Connection, code: str, on: date | str | None = None
) -> dict[str, object]:
    """Whether a voucher may be used on a day, and why not when it may not.

    The reason is one of ``valid``, ``not_yet_started``, ``expired``,
    ``revoked``, or ``exhausted``. Calendar expiry is reported from the
    dates themselves, so the answer is correct even if the expiry sweep
    has not run yet.
    """
    day = _coerce_day(on, "on")
    voucher = get_voucher_by_code(conn, code)
    issued = validate.parse_date(str(voucher["issued_on"]), "issued_on")
    expires = validate.parse_date(str(voucher["expires_on"]), "expires_on")
    status = str(voucher["status"])
    if status == "revoked":
        reason = "revoked"
    elif status == "exhausted" or store.as_int(voucher["remaining_mb"]) == 0:
        reason = "exhausted"
    elif status == "expired" or day >= expires:
        reason = "expired"
    elif day < issued:
        reason = "not_yet_started"
    else:
        reason = "valid"
    remaining_days = (expires - max(day, issued)).days if day < expires else 0
    return {
        **voucher,
        "checked_on": day.isoformat(),
        "valid": reason == "valid",
        "reason": reason,
        "remaining_days": remaining_days,
    }


def record_usage(
    conn: sqlite3.Connection,
    actor: str,
    voucher_id: int,
    *,
    data_mb: int,
    on: date | str | None = None,
) -> dict[str, object]:
    """Record whole megabytes used against a voucher's allowance.

    Usage beyond the remaining allowance is refused whole rather than
    clamped; usage landing exactly on the cap exhausts the voucher.
    """
    amount = validate.require_positive(_require_int(data_mb, "data_mb"), "data_mb")
    day = _coerce_day(on, "on")
    with store.write_transaction(conn):
        voucher = get_voucher(conn, voucher_id)
        store.require_state(
            voucher, "active", "wifi_voucher_not_active", "wifi voucher", voucher_id
        )
        issued = validate.parse_date(str(voucher["issued_on"]), "issued_on")
        expires = validate.parse_date(str(voucher["expires_on"]), "expires_on")
        if day < issued:
            raise StateError(
                "wifi_voucher_not_yet_started",
                f"wifi voucher {voucher_id} starts on {issued.isoformat()}",
            )
        if day >= expires:
            raise StateError(
                "wifi_voucher_expired",
                f"wifi voucher {voucher_id} expired on {expires.isoformat()}",
            )
        remaining = store.as_int(voucher["remaining_mb"])
        if amount > remaining:
            raise ConflictError(
                "wifi_usage_exceeds_allowance",
                f"usage {amount}MB exceeds remaining {remaining}MB "
                f"on wifi voucher {voucher_id}",
            )
        used = store.as_int(voucher["data_used_mb"]) + amount
        status = "exhausted" if amount == remaining else "active"
        # wifi_vouchers is not in store.set_status's closed allowlist, and
        # the usage total moves with the status, so the write is manual.
        conn.execute(
            "UPDATE wifi_vouchers SET data_used_mb = ?, status = ? WHERE id = ?",
            (used, status, voucher_id),
        )
        store.audit(
            conn, actor, "usage", "wifi_voucher", voucher_id, f"{amount}MB used {used}MB {status}"
        )
    return get_voucher(conn, voucher_id)


def revoke_voucher(conn: sqlite3.Connection, actor: str, voucher_id: int) -> dict[str, object]:
    """Revoke an active voucher, e.g. a lost printed code."""
    with store.write_transaction(conn):
        voucher = get_voucher(conn, voucher_id)
        store.require_state(
            voucher, "active", "wifi_voucher_not_active", "wifi voucher", voucher_id, "revoked"
        )
        conn.execute("UPDATE wifi_vouchers SET status = 'revoked' WHERE id = ?", (voucher_id,))
        store.audit(conn, actor, "revoke", "wifi_voucher", voucher_id, str(voucher["code"]))
    return get_voucher(conn, voucher_id)


def expire_vouchers(
    conn: sqlite3.Connection, actor: str, today: date | str | None = None
) -> list[dict[str, object]]:
    """Sweep active vouchers whose expiry day has been reached.

    Validity is half-open, so a voucher expiring today is already out
    of its window and is swept; one expiring tomorrow is untouched.
    Returns the expired rows in id order.
    """
    as_of = _coerce_day(today, "today")
    with store.write_transaction(conn):
        rows = store.fetch_all(
            conn,
            "SELECT id FROM wifi_vouchers WHERE status = 'active' AND expires_on <= ? "
            "ORDER BY id",
            (as_of.isoformat(),),
        )
        for row in rows:
            voucher_id = store.as_int(row["id"])
            conn.execute("UPDATE wifi_vouchers SET status = 'expired' WHERE id = ?", (voucher_id,))
            store.audit(conn, actor, "expire", "wifi_voucher", voucher_id, as_of.isoformat())
    return [get_voucher(conn, store.as_int(row["id"])) for row in rows]


def wifi_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Revenue at issue, plus what is still outstanding on active vouchers."""
    by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM wifi_vouchers GROUP BY status",
        WIFI_VOUCHER_STATUSES,
    )
    totals = store.fetch_first(
        conn,
        "SELECT COALESCE(SUM(p.price_cents), 0) AS revenue_cents, "
        "COALESCE(SUM(v.data_used_mb), 0) AS data_used_mb, "
        "COALESCE(SUM(p.data_mb), 0) AS data_allowance_mb "
        "FROM wifi_vouchers v JOIN wifi_plans p ON p.id = v.plan_id",
    )
    outstanding = store.fetch_first(
        conn,
        "SELECT COUNT(*) AS vouchers, "
        "COALESCE(SUM(MAX(p.data_mb - v.data_used_mb, 0)), 0) AS data_mb, "
        "COALESCE(SUM(p.price_cents), 0) AS value_cents "
        "FROM wifi_vouchers v JOIN wifi_plans p ON p.id = v.plan_id "
        "WHERE v.status = 'active'",
    )
    revenue = store.as_int(totals["revenue_cents"]) if totals is not None else 0
    used = store.as_int(totals["data_used_mb"]) if totals is not None else 0
    allowance = store.as_int(totals["data_allowance_mb"]) if totals is not None else 0
    by_plan = store.fetch_all(
        conn,
        "SELECT p.id AS plan_id, p.code AS plan_code, COUNT(v.id) AS issued, "
        "COALESCE(SUM(CASE WHEN v.id IS NULL THEN 0 ELSE p.price_cents END), 0) "
        "AS revenue_cents, "
        "COALESCE(SUM(CASE WHEN v.status = 'active' THEN 1 ELSE 0 END), 0) AS active "
        "FROM wifi_plans p LEFT JOIN wifi_vouchers v ON v.plan_id = p.id "
        "GROUP BY p.id ORDER BY p.code",
    )
    return {
        "plans": store.fetch_count(conn, "SELECT COUNT(*) FROM wifi_plans"),
        "by_status": by_status,
        "total_vouchers": sum(by_status.values()),
        "revenue_cents": revenue,
        "data_used_mb": used,
        "data_allowance_mb": allowance,
        "utilisation_basis_points": used * 10000 // allowance if allowance else None,
        "outstanding_vouchers": store.as_int(outstanding["vouchers"])
        if outstanding is not None
        else 0,
        "outstanding_data_mb": store.as_int(outstanding["data_mb"])
        if outstanding is not None
        else 0,
        "outstanding_value_cents": store.as_int(outstanding["value_cents"])
        if outstanding is not None
        else 0,
        "by_plan": by_plan,
    }
