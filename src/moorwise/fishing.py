"""Fishing permits and catch logs for the marina's fishing water.

A permit type fixes both the length and the price: a day permit runs
one day, a week permit seven, and a season permit ninety. The window
is half-open, ``[starts_on, ends_on)`` with ``ends_on`` exactly
``starts_on + duration``, so a day permit starting 1 March covers
1 March only. The price is snapshotted onto the permit at issue, so a
later change to the price map never rewrites what was charged.

One customer may hold only one active permit at a time: issuing a
permit whose window overlaps an existing active permit for the same
customer is refused whole. Adjacent windows (one starting the day the
other ends) do not overlap. Revoked and expired permits never block a
new issue. The expiry sweep moves active permits whose end day has
been reached to ``expired``; ``check_permit`` reports the same
boundary from the dates themselves, so a stale ``active`` status never
makes an out-of-window permit valid.

Catch is logged against a permit, on a day inside its window, in
whole grams with an explicit kept/released flag. Revenue in the
report sums the snapshotted price over permits that were not revoked:
a revoked permit is treated as refunded and earns nothing.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise import store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fishing_permits (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    permit_type TEXT NOT NULL
        CHECK (permit_type IN ('day', 'week', 'season')),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked', 'expired')),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE TABLE IF NOT EXISTS catch_logs (
    id INTEGER PRIMARY KEY,
    permit_id INTEGER NOT NULL REFERENCES fishing_permits(id),
    caught_on TEXT NOT NULL,
    species TEXT NOT NULL,
    weight_grams INTEGER NOT NULL CHECK (weight_grams > 0),
    released INTEGER NOT NULL DEFAULT 0 CHECK (released IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS fishing_permits_customer_status
    ON fishing_permits (customer_id, status, starts_on);
CREATE INDEX IF NOT EXISTS fishing_permits_status_ends
    ON fishing_permits (status, ends_on);
CREATE INDEX IF NOT EXISTS catch_logs_permit_date
    ON catch_logs (permit_id, caught_on);
CREATE INDEX IF NOT EXISTS catch_logs_species
    ON catch_logs (species, caught_on);
"""

PERMIT_TYPES = ("day", "week", "season")
PERMIT_STATUSES = ("active", "revoked", "expired")
PERMIT_DURATIONS = {"day": 1, "week": 7, "season": 90}
PERMIT_PRICES = {"day": 1500, "week": 6000, "season": 25000}

_PERMIT_SELECT = (
    "SELECT p.*, cu.name AS customer_name "
    "FROM fishing_permits p "
    "JOIN customers cu ON cu.id = p.customer_id "
)
_CATCH_SELECT = (
    "SELECT c.*, p.customer_id AS customer_id, p.permit_type AS permit_type "
    "FROM catch_logs c "
    "JOIN fishing_permits p ON p.id = c.permit_id "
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


def issue_permit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    permit_type: str,
    starts_on: str = "",
) -> dict[str, object]:
    """Issue an active permit at the fixed price for its type.

    The window is ``[starts_on, starts_on + duration)``. The customer
    must exist and be active, and the window must not overlap another
    active permit held by the same customer.
    """
    clean_type = validate.require_choice(permit_type, "permit_type", PERMIT_TYPES)
    clean_customer = validate.require_positive(
        _require_int(customer_id, "customer_id"), "customer_id"
    )
    starts = _coerce_day(starts_on or None, "starts_on")
    ends = starts + timedelta(days=PERMIT_DURATIONS[clean_type])
    price = PERMIT_PRICES[clean_type]
    with store.write_transaction(conn):
        customer = get_customer(conn, clean_customer)
        store.require_state(customer, "active", "customer_not_active", "customer", clean_customer)
        store.require_no_clash(
            conn,
            "SELECT id FROM fishing_permits "
            "WHERE customer_id = ? AND status = 'active' "
            "AND starts_on < ? AND ends_on > ? ORDER BY id LIMIT 1",
            (clean_customer, ends.isoformat(), starts.isoformat()),
            "overlapping_fishing_permit",
            "customer already holds active fishing permit {clash} " "overlapping this window",
        )
        permit_id = store.insert_row(
            conn,
            "INSERT INTO fishing_permits (customer_id, permit_type, starts_on, "
            "ends_on, price_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                clean_customer,
                clean_type,
                starts.isoformat(),
                ends.isoformat(),
                price,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "issue",
            "fishing_permit",
            permit_id,
            f"{clean_type} {starts.isoformat()} to {ends.isoformat()} {price}",
        )
    return get_permit(conn, permit_id)


def get_permit(conn: sqlite3.Connection, permit_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _PERMIT_SELECT + "WHERE p.id = ?", permit_id, "permit_id", "fishing_permit"
    )


def list_permits(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    permit_type: str = "",
    customer_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (status, "status", PERMIT_STATUSES),
        (permit_type, "permit_type", PERMIT_TYPES),
    )
    return store.fetch_all(
        conn,
        _PERMIT_SELECT
        + "WHERE (? = '' OR p.status = ?) "
        + "AND (? = '' OR p.permit_type = ?) "
        + "AND (? = 0 OR p.customer_id = ?) "
        + "ORDER BY p.starts_on, p.id LIMIT ?",
        (status, status, permit_type, permit_type, customer_id, customer_id, limit),
    )


def check_permit(
    conn: sqlite3.Connection, permit_id: int, on: date | str | None = None
) -> dict[str, object]:
    """Whether a permit may be fished on a day, and why not when it may not.

    The reason is one of ``valid``, ``not_yet_started``, ``expired``,
    or ``revoked``. Calendar expiry is reported from the dates
    themselves, so the answer is correct even if the expiry sweep has
    not run yet.
    """
    day = _coerce_day(on, "on")
    permit = get_permit(conn, permit_id)
    starts = validate.parse_date(str(permit["starts_on"]), "starts_on")
    ends = validate.parse_date(str(permit["ends_on"]), "ends_on")
    status = str(permit["status"])
    if status == "revoked":
        reason = "revoked"
    elif status == "expired" or day >= ends:
        reason = "expired"
    elif day < starts:
        reason = "not_yet_started"
    else:
        reason = "valid"
    remaining_days = (ends - max(day, starts)).days if day < ends else 0
    return {
        **permit,
        "checked_on": day.isoformat(),
        "valid": reason == "valid",
        "reason": reason,
        "remaining_days": remaining_days,
    }


def revoke_permit(conn: sqlite3.Connection, actor: str, permit_id: int) -> dict[str, object]:
    """Revoke an active permit, e.g. a rule breach or a refund."""
    with store.write_transaction(conn):
        permit = get_permit(conn, permit_id)
        store.require_state(
            permit, "active", "fishing_permit_not_active", "fishing permit", permit_id, "revoked"
        )
        # fishing_permits is not in store.set_status's closed allowlist,
        # so the status write is manual and audited here.
        conn.execute("UPDATE fishing_permits SET status = 'revoked' WHERE id = ?", (permit_id,))
        store.audit(conn, actor, "revoke", "fishing_permit", permit_id, str(permit["permit_type"]))
    return get_permit(conn, permit_id)


def expire_permits(
    conn: sqlite3.Connection, actor: str, today: date | str | None = None
) -> list[dict[str, object]]:
    """Sweep active permits whose end day has been reached.

    Validity is half-open, so a permit ending today is already out of
    its window and is swept; one ending tomorrow is untouched.
    Returns the expired rows in id order.
    """
    as_of = _coerce_day(today, "today")
    with store.write_transaction(conn):
        rows = store.fetch_all(
            conn,
            "SELECT id FROM fishing_permits WHERE status = 'active' AND ends_on <= ? "
            "ORDER BY id",
            (as_of.isoformat(),),
        )
        for row in rows:
            permit_id = store.as_int(row["id"])
            conn.execute("UPDATE fishing_permits SET status = 'expired' WHERE id = ?", (permit_id,))
            store.audit(conn, actor, "expire", "fishing_permit", permit_id, as_of.isoformat())
    return [get_permit(conn, store.as_int(row["id"])) for row in rows]


def log_catch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    permit_id: int,
    species: str,
    weight_grams: int,
    caught_on: str = "",
    released: bool = False,
) -> dict[str, object]:
    """Log one fish against an active permit, inside its window.

    The catch day must fall in ``[starts_on, ends_on)``; a catch on
    the end day itself is outside the permit and refused, never
    backdated into the window.
    """
    clean_species = validate.require_text(species, "species", max_length=80)
    clean_weight = validate.require_positive(
        _require_int(weight_grams, "weight_grams"), "weight_grams"
    )
    if not isinstance(released, bool):
        raise ValidationError("invalid_boolean", "released must be a boolean")
    caught = _coerce_day(caught_on or None, "caught_on")
    with store.write_transaction(conn):
        permit = get_permit(conn, permit_id)
        store.require_state(
            permit, "active", "fishing_permit_not_active", "fishing permit", permit_id
        )
        starts = validate.parse_date(str(permit["starts_on"]), "starts_on")
        ends = validate.parse_date(str(permit["ends_on"]), "ends_on")
        if caught < starts:
            raise StateError(
                "catch_before_permit_start",
                f"fishing permit {permit_id} starts on {starts.isoformat()}",
            )
        if caught >= ends:
            raise StateError(
                "catch_after_permit_end",
                f"fishing permit {permit_id} ended on {ends.isoformat()}",
            )
        catch_id = store.insert_row(
            conn,
            "INSERT INTO catch_logs (permit_id, caught_on, species, weight_grams, "
            "released, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                permit_id,
                caught.isoformat(),
                clean_species,
                clean_weight,
                1 if released else 0,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "log",
            "catch_log",
            catch_id,
            f"{clean_species} {clean_weight}g {'released' if released else 'kept'} "
            f"permit {permit_id}",
        )
    return get_catch(conn, catch_id)


def get_catch(conn: sqlite3.Connection, catch_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _CATCH_SELECT + "WHERE c.id = ?", catch_id, "catch_id", "catch_log"
    )


def list_catches(
    conn: sqlite3.Connection,
    *,
    permit_id: int = 0,
    species: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    clean_species = species.strip()
    return store.fetch_all(
        conn,
        _CATCH_SELECT
        + "WHERE (? = 0 OR c.permit_id = ?) "
        + "AND (? = '' OR c.species = ?) "
        + "ORDER BY c.caught_on, c.id LIMIT ?",
        (permit_id, permit_id, clean_species, clean_species, limit),
    )


def fishing_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Permit revenue (revoked excluded) and the catch recorded against them."""
    by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM fishing_permits GROUP BY status",
        PERMIT_STATUSES,
    )
    by_type = store.grouped_counts(
        conn,
        "SELECT permit_type, COUNT(*) FROM fishing_permits GROUP BY permit_type",
        PERMIT_TYPES,
    )
    revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(price_cents), 0) FROM fishing_permits " "WHERE status != 'revoked'",
    )
    catch = store.fetch_first(
        conn,
        "SELECT COUNT(*) AS catches, "
        "COALESCE(SUM(released), 0) AS released, "
        "COALESCE(SUM(weight_grams), 0) AS weight_grams, "
        "COALESCE(SUM(CASE WHEN released = 0 THEN weight_grams ELSE 0 END), 0) "
        "AS kept_weight_grams "
        "FROM catch_logs",
    )
    catches = store.as_int(catch["catches"]) if catch is not None else 0
    released = store.as_int(catch["released"]) if catch is not None else 0
    weight = store.as_int(catch["weight_grams"]) if catch is not None else 0
    kept_weight = store.as_int(catch["kept_weight_grams"]) if catch is not None else 0
    by_species = store.fetch_all(
        conn,
        "SELECT species, COUNT(*) AS catches, "
        "SUM(weight_grams) AS weight_grams, "
        "SUM(CASE WHEN released = 0 THEN 1 ELSE 0 END) AS kept, "
        "SUM(released) AS released "
        "FROM catch_logs GROUP BY species ORDER BY species",
    )
    return {
        "total_permits": sum(by_status.values()),
        "by_status": by_status,
        "by_type": by_type,
        "revenue_cents": revenue,
        "total_catches": catches,
        "kept_catches": catches - released,
        "released_catches": released,
        "released_basis_points": released * 10000 // catches if catches else None,
        "total_weight_grams": weight,
        "kept_weight_grams": kept_weight,
        "average_weight_grams": weight // catches if catches else None,
        "by_species": by_species,
    }
