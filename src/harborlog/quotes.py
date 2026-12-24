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

from harborlog import store, validate
from harborlog.bookings import DEPOSIT_PERCENT, check_bookable, check_fit, require_free
from harborlog.errors import StateError, ValidationError
from harborlog.pricing import deposit_due, discount_percent
from harborlog.registry import get_berth, get_customer, get_vessel
from harborlog.tariffs import seasonal_quote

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
    return store.fetch_by_id(conn, _SELECT + "WHERE q.id = ?", quote_id, "quote_id", "quote")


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
    validate.require_positive(vessel_length_cm, "vessel_length_cm")
    if isinstance(valid_days, bool) or not 1 <= valid_days <= MAX_VALID_DAYS:
        raise ValidationError(
            "invalid_valid_days",
            f"valid_days must be between 1 and {MAX_VALID_DAYS}, got {valid_days!r}",
        )
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
    issued = today if today is not None else date.today()
    expires = issued + timedelta(days=valid_days)
    with store.write_transaction(conn):
        berth = get_berth(conn, berth_id)
        if customer_id is not None:
            get_customer(conn, customer_id)
        store.require_state(berth, "available", "berth_not_available", "berth", berth["code"])
        if vessel_length_cm + LENGTH_CLEARANCE_CM > store.as_int(berth["length_cm"]):
            raise ValidationError(
                "vessel_does_not_fit",
                f"vessel length {vessel_length_cm}cm plus {LENGTH_CLEARANCE_CM}cm "
                f"clearance exceeds berth {berth['code']} length {berth['length_cm']}cm",
            )
        nightly = store.as_int(berth["nightly_cents"])
        priced = seasonal_quote(conn, nightly_cents=nightly, start=start, end=end)
        total = store.as_int(priced["total_cents"])
        discount_bp = discount_percent((end - start).days) * 100
        deposit = deposit_due(total, DEPOSIT_PERCENT)
        quote_id = store.insert_row(
            conn,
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
                store.utc_now(),
            ),
        )
        store.audit(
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
    store.require_list_options(limit, (status, "status", QUOTE_STATUSES))
    if berth_id:
        validate.require_positive(berth_id, "berth_id")
    if customer_id:
        validate.require_positive(customer_id, "customer_id")
    return store.fetch_all(
        conn,
        _SELECT + "WHERE (? = '' OR q.status = ?) AND (? = 0 OR q.berth_id = ?) "
        "AND (? = 0 OR q.customer_id = ?) ORDER BY q.starts_on, q.id LIMIT ?",
        (status, status, berth_id, berth_id, customer_id, customer_id, limit),
    )


def accept_quote(
    conn: sqlite3.Connection,
    actor: str,
    quote_id: int,
    *,
    today: date | None = None,
) -> dict[str, object]:
    """Accept an open quote on or before its expiry date."""
    validate.require_positive(quote_id, "quote_id")
    day = today if today is not None else date.today()
    with store.write_transaction(conn):
        quote = _get(conn, quote_id)
        store.require_state(
            quote, "open", "invalid_quote_transition", "quote", quote_id, "accepted"
        )
        if day.isoformat() > str(quote["expires_on"]):
            raise StateError(
                "quote_expired",
                f"quote {quote_id} expired on {quote['expires_on']}",
            )
        store.set_status(conn, actor, "quotes", quote_id, "accepted", action="accept", detail="")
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
    with store.write_transaction(conn):
        rows = store.fetch_all(
            conn,
            "SELECT id FROM quotes WHERE status = 'open' AND expires_on < ? "
            "ORDER BY expires_on, id",
            (day.isoformat(),),
        )
        for row in rows:
            quote_id = store.as_int(row["id"])
            store.set_status(conn, actor, "quotes", quote_id, "expired", action="expire", detail="")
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
    validate.require_positive(quote_id, "quote_id")
    with store.write_transaction(conn):
        quote = _get(conn, quote_id)
        store.require_state(quote, "accepted", "quote_not_accepted", "quote", quote_id)
        vessel = get_vessel(conn, vessel_id)
        if quote["customer_id"] is not None and store.as_int(vessel["customer_id"]) != store.as_int(
            quote["customer_id"]
        ):
            raise ValidationError(
                "quote_customer_mismatch",
                f"vessel {vessel_id} does not belong to quote customer " f"{quote['customer_id']}",
            )
        berth = get_berth(conn, store.as_int(quote["berth_id"]))
        start = validate.parse_date(str(quote["starts_on"]), "starts_on")
        end = validate.parse_date(str(quote["ends_on"]), "ends_on")
        check_bookable(vessel, berth, end)
        check_fit(vessel, berth)
        require_free(conn, berth, start, end)
        reservation_id = store.insert_row(
            conn,
            "INSERT INTO reservations (vessel_id, berth_id, start_date, end_date, "
            "status, quoted_cents, deposit_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?, ?)",
            (
                vessel_id,
                store.as_int(quote["berth_id"]),
                start.isoformat(),
                end.isoformat(),
                store.as_int(quote["total_cents"]),
                store.as_int(quote["deposit_cents"]),
                store.utc_now(),
            ),
        )
        conn.execute(
            "UPDATE quotes SET status = 'converted', reservation_id = ? WHERE id = ?",
            (reservation_id, quote_id),
        )
        store.audit(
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
    for row in store.fetch_all(
        conn,
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(total_cents), 0) AS cents "
        "FROM quotes GROUP BY status",
    ):
        by_status[str(row["status"])] = store.as_int(row["n"])
        totals[str(row["status"])] = store.as_int(row["cents"])
    total_quotes = sum(by_status.values())
    converted = by_status["converted"]
    by_month = [
        {
            "month": str(row["month"]),
            "quotes": store.as_int(row["quotes"]),
            "total_cents": store.as_int(row["total_cents"]),
            "converted": store.as_int(row["converted"]),
        }
        for row in store.fetch_all(
            conn,
            "SELECT substr(starts_on, 1, 7) AS month, COUNT(*) AS quotes, "
            "SUM(total_cents) AS total_cents, "
            "SUM(status = 'converted') AS converted FROM quotes "
            "GROUP BY substr(starts_on, 1, 7) ORDER BY 1",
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
