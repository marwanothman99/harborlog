"""Berth quotes: priced offers kept as history until they convert.

A quote freezes the money at offer time: the berth's nightly rate is
snapshotted, seasonal tariff multipliers are applied night by night, and
the length-of-stay discount and deposit are computed once and stored.
Later rate or tariff changes never rewrite an issued quote, and
converting an accepted quote books the reservation at the quoted total
rather than repricing it. Quotes do not hold the berth; occupancy is
checked again at conversion, so a quote can lose its berth to a firm
booking in the meantime and conversion then refuses.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise.bookings import DEPOSIT_PERCENT, check_bookable, check_fit, require_free
from moorwise.errors import StateError, ValidationError
from moorwise.pricing import deposit_due, discount_percent
from moorwise.registry import get_berth, get_customer, get_vessel
from moorwise.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from moorwise.tariffs import seasonal_quote
from moorwise.validate import parse_date, require_choice, require_interval, require_positive

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    berth_id INTEGER NOT NULL REFERENCES berths(id),
    vessel_length_cm INTEGER NOT NULL CHECK (vessel_length_cm > 0),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    discount_bp INTEGER NOT NULL DEFAULT 0
        CHECK (discount_bp BETWEEN 0 AND 10000),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'accepted', 'expired', 'converted')),
    expires_on TEXT NOT NULL,
    reservation_id INTEGER REFERENCES reservations(id),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on),
    CHECK ((status = 'converted') = (reservation_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS quotes_status_expiry
    ON quotes (status, expires_on);
CREATE INDEX IF NOT EXISTS quotes_berth_window
    ON quotes (berth_id, starts_on, ends_on);
"""

QUOTE_STATUSES = ("open", "accepted", "expired", "converted")
DEFAULT_VALID_DAYS = 14
MAX_VALID_DAYS = 365
# Same clearance the fit check uses for a real vessel, applied to the
# quoted length so a quote is never issued for a boat that cannot fit.
LENGTH_CLEARANCE_CM = 50

_SELECT = (
    "SELECT q.*, b.code AS berth_code, c.name AS customer_name, "
    "CAST(julianday(q.ends_on) - julianday(q.starts_on) AS INTEGER) AS nights "
    "FROM quotes q JOIN berths b ON b.id = q.berth_id "
    "LEFT JOIN customers c ON c.id = q.customer_id "
)


def _get(conn: sqlite3.Connection, quote_id: int) -> dict[str, object]:
    require_positive(quote_id, "quote_id")
    return fetch_one(conn, _SELECT + "WHERE q.id = ?", quote_id, "quote")


def create_quote(
    conn: sqlite3.Connection,
    actor: str,
    *,
    berth_id: int,
    vessel_length_cm: int,
    starts_on: str,
    ends_on: str,
    customer_id: int | None = None,
    valid_days: int = DEFAULT_VALID_DAYS,
    today: date | None = None,
) -> dict[str, object]:
    """Price a stay and store the offer, valid for ``valid_days`` days.

    The quote is acceptable through ``expires_on`` inclusive. Seasonal
    tariffs price each night; with no tariff covering a night the berth's
    standard nightly rate applies, so the plain-rate case needs no
    special path.
    """
    require_positive(vessel_length_cm, "vessel_length_cm")
    if isinstance(valid_days, bool) or not 1 <= valid_days <= MAX_VALID_DAYS:
        raise ValidationError(
            "invalid_valid_days",
            f"valid_days must be between 1 and {MAX_VALID_DAYS}, got {valid_days!r}",
        )
    start = parse_date(starts_on, "starts_on")
    end = parse_date(ends_on, "ends_on")
    require_interval(start, end, start_field="starts_on")
    issued = today if today is not None else date.today()
    expires = issued + timedelta(days=valid_days)
    with write_transaction(conn):
        berth = get_berth(conn, berth_id)
        if customer_id is not None:
            get_customer(conn, customer_id)
        if berth["status"] != "available":
            raise StateError("berth_not_available", f"berth {berth['code']} is {berth['status']}")
        if vessel_length_cm + LENGTH_CLEARANCE_CM > as_int(berth["length_cm"]):
            raise ValidationError(
                "vessel_does_not_fit",
                f"vessel length {vessel_length_cm}cm plus {LENGTH_CLEARANCE_CM}cm "
                f"clearance exceeds berth {berth['code']} length {berth['length_cm']}cm",
            )
        nightly = as_int(berth["nightly_cents"])
        priced = seasonal_quote(conn, nightly_cents=nightly, start=start, end=end)
        total = as_int(priced["total_cents"])
        discount_bp = discount_percent((end - start).days) * 100
        deposit = deposit_due(total, DEPOSIT_PERCENT)
        cur = conn.execute(
            "INSERT INTO quotes (customer_id, berth_id, vessel_length_cm, "
            "starts_on, ends_on, nightly_cents, discount_bp, total_cents, "
            "deposit_cents, status, expires_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                customer_id,
                berth_id,
                vessel_length_cm,
                start.isoformat(),
                end.isoformat(),
                nightly,
                discount_bp,
                total,
                deposit,
                expires.isoformat(),
                utc_now(),
            ),
        )
        quote_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "create",
            "quote",
            quote_id,
            f"berth {berth['code']} {starts_on}..{ends_on} "
            f"total {total} cents expires {expires.isoformat()}",
        )
    return _get(conn, quote_id)


def get_quote(conn: sqlite3.Connection, quote_id: int) -> dict[str, object]:
    return _get(conn, quote_id)


def list_quotes(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    berth_id: int = 0,
    customer_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    clauses: list[str] = []
    params: list[object] = []
    if status:
        require_choice(status, "status", QUOTE_STATUSES)
        clauses.append("q.status = ?")
        params.append(status)
    if berth_id:
        require_positive(berth_id, "berth_id")
        clauses.append("q.berth_id = ?")
        params.append(berth_id)
    if customer_id:
        require_positive(customer_id, "customer_id")
        clauses.append("q.customer_id = ?")
        params.append(customer_id)
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    rows = conn.execute(
        _SELECT + where + "ORDER BY q.starts_on, q.id LIMIT ?",
        (*params, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def accept_quote(
    conn: sqlite3.Connection,
    actor: str,
    quote_id: int,
    *,
    today: date | None = None,
) -> dict[str, object]:
    """Accept an open quote on or before its expiry date."""
    require_positive(quote_id, "quote_id")
    day = today if today is not None else date.today()
    with write_transaction(conn):
        quote = _get(conn, quote_id)
        if quote["status"] != "open":
            raise StateError(
                "invalid_quote_transition",
                f"quote {quote_id} is {quote['status']}, only open quotes can be accepted",
            )
        if day.isoformat() > str(quote["expires_on"]):
            raise StateError(
                "quote_expired",
                f"quote {quote_id} expired on {quote['expires_on']}",
            )
        conn.execute("UPDATE quotes SET status = 'accepted' WHERE id = ?", (quote_id,))
        audit(conn, actor, "accept", "quote", quote_id)
    return _get(conn, quote_id)


def expire_quotes(
    conn: sqlite3.Connection,
    actor: str,
    *,
    today: date | None = None,
) -> list[dict[str, object]]:
    """Expire open quotes whose validity ended before ``today``.

    Accepted quotes never expire here: acceptance is the customer's
    commitment, and only conversion or a manual decision ends it.
    """
    day = today if today is not None else date.today()
    expired: list[dict[str, object]] = []
    with write_transaction(conn):
        rows = conn.execute(
            "SELECT id FROM quotes WHERE status = 'open' AND expires_on < ? "
            "ORDER BY expires_on, id",
            (day.isoformat(),),
        ).fetchall()
        for row in rows:
            quote_id = as_int(row[0])
            conn.execute("UPDATE quotes SET status = 'expired' WHERE id = ?", (quote_id,))
            audit(conn, actor, "expire", "quote", quote_id)
            expired.append(_get(conn, quote_id))
    return expired


def convert_quote(
    conn: sqlite3.Connection,
    actor: str,
    quote_id: int,
    *,
    vessel_id: int,
) -> dict[str, object]:
    """Book the reservation for an accepted quote at the quoted total.

    The full reservation gate runs again inside the transaction (vessel
    active, insurance, fit, berth free); only the price is taken from
    the quote instead of being recomputed.
    """
    require_positive(quote_id, "quote_id")
    with write_transaction(conn):
        quote = _get(conn, quote_id)
        if quote["status"] != "accepted":
            raise StateError(
                "quote_not_accepted",
                f"quote {quote_id} is {quote['status']}, only accepted quotes convert",
            )
        vessel = get_vessel(conn, vessel_id)
        if quote["customer_id"] is not None and as_int(vessel["customer_id"]) != as_int(
            quote["customer_id"]
        ):
            raise ValidationError(
                "quote_customer_mismatch",
                f"vessel {vessel_id} does not belong to quote customer " f"{quote['customer_id']}",
            )
        berth = get_berth(conn, as_int(quote["berth_id"]))
        start = parse_date(str(quote["starts_on"]), "starts_on")
        end = parse_date(str(quote["ends_on"]), "ends_on")
        check_bookable(vessel, berth, end)
        check_fit(vessel, berth)
        require_free(conn, berth, start, end)
        cur = conn.execute(
            "INSERT INTO reservations (vessel_id, berth_id, start_date, end_date, "
            "status, quoted_cents, deposit_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?, ?)",
            (
                vessel_id,
                as_int(quote["berth_id"]),
                start.isoformat(),
                end.isoformat(),
                as_int(quote["total_cents"]),
                as_int(quote["deposit_cents"]),
                utc_now(),
            ),
        )
        reservation_id = int(cur.lastrowid or 0)
        conn.execute(
            "UPDATE quotes SET status = 'converted', reservation_id = ? WHERE id = ?",
            (reservation_id, quote_id),
        )
        audit(
            conn,
            actor,
            "convert",
            "quote",
            quote_id,
            f"reservation {reservation_id} at quoted {quote['total_cents']} cents",
        )
    return _get(conn, quote_id)


def quotes_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Counts by status, conversion rate, and quotes by start month.

    ``conversion_basis_points`` is converted quotes as a floored share
    of all quotes ever issued (0 when none), so expired and still-open
    quotes both count against it.
    """
    by_status = {status: 0 for status in QUOTE_STATUSES}
    totals = {status: 0 for status in QUOTE_STATUSES}
    for row in conn.execute(
        "SELECT status, COUNT(*), COALESCE(SUM(total_cents), 0) " "FROM quotes GROUP BY status"
    ):
        by_status[str(row[0])] = as_int(row[1])
        totals[str(row[0])] = as_int(row[2])
    total_quotes = sum(by_status.values())
    converted = by_status["converted"]
    by_month = [
        {
            "month": str(row[0]),
            "quotes": as_int(row[1]),
            "total_cents": as_int(row[2]),
            "converted": as_int(row[3]),
        }
        for row in conn.execute(
            "SELECT substr(starts_on, 1, 7), COUNT(*), SUM(total_cents), "
            "SUM(status = 'converted') FROM quotes "
            "GROUP BY substr(starts_on, 1, 7) ORDER BY 1"
        )
    ]
    return {
        "total_quotes": total_quotes,
        "by_status": by_status,
        "total_cents_by_status": totals,
        "converted": converted,
        "conversion_basis_points": converted * 10000 // total_quotes if total_quotes else 0,
        "open_total_cents": totals["open"],
        "converted_total_cents": totals["converted"],
        "by_month": by_month,
    }
