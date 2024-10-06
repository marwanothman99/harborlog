"""Harbour dues: tonnage-based charges for time spent in the harbour.

Each vessel class (sailing yacht, motor yacht, commercial, ...) carries
a rate in cents per gross tonne per day. A charge opens when a vessel
arrives and closes when it departs; the amount is then frozen as
``days * gross_tonnage * rate`` with a minimum of one day, so a vessel
that arrives and leaves on the same calendar day still pays for that
day. Days are counted on the half-open interval [arrived, departed):
arriving on the 1st and departing on the 4th is three days.

The rate applied is the one in force at closing time, because the
charge row records the class rather than a snapshot of the rate; the
frozen ``amount_cents`` is authoritative from then on, and repricing a
class never rewrites a closed or invoiced charge. A closed charge is
invoiced once, as a single-line draft invoice; a zero amount (a class
rated at zero cents) closes normally but has nothing to invoice and is
refused rather than raising a zero invoice. A vessel may hold only one
open charge at a time: it cannot be in the harbour twice.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dues_rates (
    id INTEGER PRIMARY KEY,
    vessel_class TEXT NOT NULL UNIQUE,
    cents_per_gt_per_day INTEGER NOT NULL CHECK (cents_per_gt_per_day >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dues_charges (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_class TEXT NOT NULL,
    gross_tonnage INTEGER NOT NULL CHECK (gross_tonnage > 0),
    arrived_on TEXT NOT NULL,
    departed_on TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'closed', 'invoiced')),
    amount_cents INTEGER CHECK (amount_cents IS NULL OR amount_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (departed_on IS NULL OR departed_on >= arrived_on),
    CHECK (
        (status = 'open' AND departed_on IS NULL
            AND amount_cents IS NULL AND invoice_id IS NULL)
        OR (status = 'closed' AND departed_on IS NOT NULL
            AND amount_cents IS NOT NULL AND invoice_id IS NULL)
        OR (status = 'invoiced' AND departed_on IS NOT NULL
            AND amount_cents IS NOT NULL AND invoice_id IS NOT NULL)
    )
);
CREATE UNIQUE INDEX IF NOT EXISTS dues_charges_one_open_per_vessel
    ON dues_charges (vessel_id) WHERE status = 'open';
CREATE INDEX IF NOT EXISTS dues_charges_status_arrived
    ON dues_charges (status, arrived_on);
CREATE INDEX IF NOT EXISTS dues_charges_customer_status
    ON dues_charges (customer_id, status);
CREATE INDEX IF NOT EXISTS dues_charges_class_status
    ON dues_charges (vessel_class, status);
"""

CHARGE_STATUSES = ("open", "closed", "invoiced")

_CHARGE_SELECT = (
    "SELECT d.*, v.name AS vessel_name, c.name AS customer_name "
    "FROM dues_charges d JOIN vessels v ON v.id = d.vessel_id "
    "JOIN customers c ON c.id = d.customer_id"
)


def _require_class(vessel_class: str) -> str:
    """Normalise a vessel class so rate and charge spellings meet.

    Case and repeated whitespace are presentation, not different
    classes: ``" Motor  Yacht "`` and ``"motor yacht"`` share a rate.
    """
    return " ".join(
        validate.require_text(vessel_class, "vessel_class", max_length=80).split()
    ).casefold()


def _require_int(value: int, field: str, *, positive: bool) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    if positive:
        return validate.require_positive(value, field)
    return validate.require_non_negative(value, field)


def _require_today(today: date | None) -> date:
    if today is None:
        return date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


def charge_days(arrived_on: date, departed_on: date) -> int:
    """Billable days for a stay: half-open, with a one-day minimum."""
    return max(1, (departed_on - arrived_on).days)


def charge_amount(days: int, gross_tonnage: int, cents_per_gt_per_day: int) -> int:
    """Dues in cents for ``days`` at ``gross_tonnage``; exact integers."""
    return days * gross_tonnage * cents_per_gt_per_day


def _decorate(charge: dict[str, object]) -> dict[str, object]:
    """Add the billable day count once a departure is recorded."""
    departed = charge["departed_on"]
    if departed is None:
        charge["days_charged"] = None
    else:
        arrived = validate.parse_date(str(charge["arrived_on"]), "arrived_on")
        charge["days_charged"] = charge_days(
            arrived, validate.parse_date(str(departed), "departed_on")
        )
    return charge


def set_rate(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_class: str,
    cents_per_gt_per_day: int,
) -> dict[str, object]:
    """Create or replace the dues rate for a vessel class.

    Repricing affects charges closed from now on, including ones
    already open; closed and invoiced amounts are frozen.
    """
    klass = _require_class(vessel_class)
    rate = _require_int(cents_per_gt_per_day, "cents_per_gt_per_day", positive=False)
    with store.write_transaction(conn):
        existing = store.fetch_first(
            conn, "SELECT id FROM dues_rates WHERE vessel_class = ?", (klass,)
        )
        if existing is None:
            rate_id = store.insert_row(
                conn,
                "INSERT INTO dues_rates (vessel_class, cents_per_gt_per_day, created_at) "
                "VALUES (?, ?, ?)",
                (klass, rate, store.utc_now()),
            )
            action = "create"
        else:
            rate_id = int(existing[0])
            conn.execute(
                "UPDATE dues_rates SET cents_per_gt_per_day = ? WHERE id = ?",
                (rate, rate_id),
            )
            action = "update"
        store.audit(conn, actor, action, "dues_rate", rate_id, f"{klass} {rate} cents/gt/day")
    return get_rate(conn, rate_id)


def get_rate(conn: sqlite3.Connection, rate_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM dues_rates WHERE id = ?", rate_id, "rate_id", "dues_rate"
    )


def rate_for_class(conn: sqlite3.Connection, vessel_class: str) -> dict[str, object]:
    """The rate row for a class, or a typed error if none is set."""
    klass = _require_class(vessel_class)
    row = store.fetch_first(conn, "SELECT * FROM dues_rates WHERE vessel_class = ?", (klass,))
    if row is None:
        raise NotFoundError(
            "dues_rate_not_found", f"no harbour dues rate is set for class {klass!r}"
        )
    return dict(row)


def list_rates(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(conn, "SELECT * FROM dues_rates ORDER BY vessel_class LIMIT ?", (limit,))


def open_charge(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    vessel_class: str,
    gross_tonnage: int,
    arrived_on: str,
) -> dict[str, object]:
    """Open a dues charge for an arriving vessel.

    The vessel must be active, belong to the (active) customer who
    will be billed, and have a rate set for its class; it may not
    already hold an open charge.
    """
    klass = _require_class(vessel_class)
    tonnage = _require_int(gross_tonnage, "gross_tonnage", positive=True)
    arrived = validate.parse_date(arrived_on, "arrived_on")
    with store.write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        if store.as_int(vessel["customer_id"]) != customer_id:
            raise ConflictError(
                "vessel_customer_mismatch",
                f"vessel {vessel_id} belongs to customer {vessel['customer_id']}, "
                f"not customer {customer_id}",
            )
        rate_for_class(conn, klass)
        store.require_no_clash(
            conn,
            "SELECT id FROM dues_charges WHERE vessel_id = ? AND status = 'open'",
            (vessel_id,),
            "duplicate_open_dues_charge",
            f"vessel {vessel_id} already has an open harbour dues charge (charge {{clash}})",
        )
        charge_id = store.insert_row(
            conn,
            "INSERT INTO dues_charges (vessel_id, customer_id, vessel_class, "
            "gross_tonnage, arrived_on, departed_on, status, amount_cents, "
            "invoice_id, created_at) VALUES (?, ?, ?, ?, ?, NULL, 'open', NULL, NULL, ?)",
            (vessel_id, customer_id, klass, tonnage, arrived.isoformat(), store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "open",
            "dues_charge",
            charge_id,
            f"{vessel['name']} {klass} {tonnage}gt {arrived.isoformat()}",
        )
    return get_charge(conn, charge_id)


def get_charge(conn: sqlite3.Connection, charge_id: int) -> dict[str, object]:
    charge = store.fetch_by_id(
        conn, _CHARGE_SELECT + " WHERE d.id = ?", charge_id, "charge_id", "dues_charge"
    )
    return _decorate(charge)


def list_charges(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    customer_id: int = 0,
    vessel_class: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CHARGE_STATUSES))
    klass = _require_class(vessel_class) if vessel_class else ""
    rows = store.fetch_all(
        conn,
        _CHARGE_SELECT + " WHERE (? = 0 OR d.vessel_id = ?) AND (? = 0 OR d.customer_id = ?) "
        "AND (? = '' OR d.vessel_class = ?) AND (? = '' OR d.status = ?) "
        "ORDER BY d.arrived_on, d.id LIMIT ?",
        (vessel_id, vessel_id, customer_id, customer_id, klass, klass, status, status, limit),
    )
    return [_decorate(row) for row in rows]


def close_charge(
    conn: sqlite3.Connection, actor: str, charge_id: int, *, departed_on: str
) -> dict[str, object]:
    """Close an open charge at departure and freeze its amount.

    Days are half-open with a one-day minimum; departing before the
    arrival date is refused, never silently corrected.
    """
    departed = validate.parse_date(departed_on, "departed_on")
    with store.write_transaction(conn):
        charge = get_charge(conn, charge_id)
        store.require_state(
            charge, "open", "invalid_dues_charge_transition", "dues_charge", charge_id, "closed"
        )
        arrived = validate.parse_date(str(charge["arrived_on"]), "arrived_on")
        if departed < arrived:
            raise ValidationError(
                "departed_before_arrived",
                f"departed_on {departed.isoformat()} is before arrived_on {arrived.isoformat()}",
            )
        rate_row = rate_for_class(conn, str(charge["vessel_class"]))
        rate = store.as_int(rate_row["cents_per_gt_per_day"])
        days = charge_days(arrived, departed)
        amount = charge_amount(days, store.as_int(charge["gross_tonnage"]), rate)
        # store.set_status's allowlist does not cover this table yet.
        conn.execute(
            "UPDATE dues_charges SET status = 'closed', departed_on = ?, amount_cents = ? "
            "WHERE id = ?",
            (departed.isoformat(), amount, charge_id),
        )
        store.audit(
            conn,
            actor,
            "close",
            "dues_charge",
            charge_id,
            f"{departed.isoformat()} {days} days {amount} cents",
        )
    return get_charge(conn, charge_id)


def invoice_charge(
    conn: sqlite3.Connection, actor: str, *, charge_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a closed charge once, at its frozen amount, as a draft."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        charge = get_charge(conn, charge_id)
        if charge["status"] == "invoiced":
            raise StateError(
                "dues_charge_already_invoiced",
                f"dues_charge {charge_id} was already invoiced as invoice {charge['invoice_id']}",
            )
        store.require_state(charge, "closed", "dues_charge_not_closed", "dues_charge", charge_id)
        amount = store.as_int(charge["amount_cents"])
        if amount == 0:
            raise StateError("no_harbour_dues", f"dues charge {charge_id} has a zero amount")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(charge["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Harbour dues {charge['vessel_name']} "
                    f"{charge['arrived_on']} to {charge['departed_on']} "
                    f"({charge['days_charged']} days, {charge['gross_tonnage']} GT, "
                    f"{charge['vessel_class']})",
                    1,
                    amount,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        # The link column is invoice_id, so store.mark_invoiced (which
        # writes invoiced_invoice_id) does not apply here.
        conn.execute(
            "UPDATE dues_charges SET status = 'invoiced', invoice_id = ? WHERE id = ?",
            (invoice_id, charge_id),
        )
        store.audit(conn, actor, "invoice", "dues_charge", charge_id, f"invoice {invoice_id}")
    return get_charge(conn, charge_id)


def open_charges(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Open charges with days so far and dues accrued at today's rate.

    Accrual uses the same half-open, minimum-one-day rule as closing,
    so closing today would freeze exactly the accrued figure. A
    charge arriving in the future has accrued nothing yet.
    """
    checked = _require_today(today)
    rows = store.fetch_all(
        conn,
        "SELECT d.*, v.name AS vessel_name, c.name AS customer_name, "
        "r.cents_per_gt_per_day AS cents_per_gt_per_day "
        "FROM dues_charges d JOIN vessels v ON v.id = d.vessel_id "
        "JOIN customers c ON c.id = d.customer_id "
        "JOIN dues_rates r ON r.vessel_class = d.vessel_class "
        "WHERE d.status = 'open' ORDER BY d.arrived_on, d.id",
    )
    for row in rows:
        arrived = validate.parse_date(str(row["arrived_on"]), "arrived_on")
        days = 0 if checked < arrived else charge_days(arrived, checked)
        row["days_so_far"] = days
        row["accrued_cents"] = charge_amount(
            days,
            store.as_int(row["gross_tonnage"]),
            store.as_int(row["cents_per_gt_per_day"]),
        )
    return rows


def dues_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Charge counts, open accrual, and revenue by vessel class.

    Invoiced revenue is summed from the invoice lines charges link
    to, so it reflects what was billed; closed-but-uninvoiced figures
    use the frozen amounts. Every class with a rate or a charge is
    reported, zero-filled.
    """
    checked = _require_today(today)
    open_rows = open_charges(conn, checked)
    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM dues_charges GROUP BY status", CHARGE_STATUSES
    )
    class_rows = store.fetch_all(
        conn,
        "SELECT vessel_class, COUNT(*) AS charges, "
        "SUM(status = 'open') AS open_charges, "
        "SUM(status = 'closed') AS closed_charges, "
        "SUM(status = 'invoiced') AS invoiced_charges, "
        "COALESCE(SUM(CASE WHEN status = 'closed' THEN amount_cents ELSE 0 END), 0) "
        "AS uninvoiced_cents "
        "FROM dues_charges GROUP BY vessel_class",
    )
    revenue_rows = store.fetch_all(
        conn,
        "SELECT d.vessel_class AS vessel_class, "
        "COALESCE(SUM(il.quantity * il.unit_cents), 0) AS invoiced_revenue_cents "
        "FROM dues_charges d JOIN invoice_lines il ON il.invoice_id = d.invoice_id "
        "GROUP BY d.vessel_class",
    )
    empty: dict[str, int] = {
        "charges": 0,
        "open_charges": 0,
        "closed_charges": 0,
        "invoiced_charges": 0,
        "uninvoiced_cents": 0,
        "invoiced_revenue_cents": 0,
        "open_accrued_cents": 0,
    }
    by_class: dict[str, dict[str, int]] = {
        str(rate["vessel_class"]): dict(empty) for rate in list_rates(conn)
    }
    for row in class_rows:
        entry = by_class.setdefault(str(row["vessel_class"]), dict(empty))
        for field in (
            "charges",
            "open_charges",
            "closed_charges",
            "invoiced_charges",
            "uninvoiced_cents",
        ):
            entry[field] = store.as_int(row[field])
    for row in revenue_rows:
        entry = by_class.setdefault(str(row["vessel_class"]), dict(empty))
        entry["invoiced_revenue_cents"] = store.as_int(row["invoiced_revenue_cents"])
    for row in open_rows:
        entry = by_class.setdefault(str(row["vessel_class"]), dict(empty))
        entry["open_accrued_cents"] += store.as_int(row["accrued_cents"])
    return {
        "charges_by_status": by_status,
        "open_charges": len(open_rows),
        "open_accrued_cents": sum(store.as_int(row["accrued_cents"]) for row in open_rows),
        "uninvoiced_closed_charges": by_status["closed"],
        "uninvoiced_closed_cents": sum(entry["uninvoiced_cents"] for entry in by_class.values()),
        "invoiced_charges": by_status["invoiced"],
        "invoiced_revenue_cents": sum(
            entry["invoiced_revenue_cents"] for entry in by_class.values()
        ),
        "by_class": by_class,
    }
