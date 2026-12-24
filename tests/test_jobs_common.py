"""Direct tests for the shared job mechanics in ``jobs_common``.

The job modules exercise these helpers through their own rules; here
the helpers themselves are pinned down: validation codes, the table
allowlist, transition/invoice guards, and the report aggregates.
"""

import sqlite3
from datetime import date, datetime

import pytest

from harborlog import job_bookings, jobs_common
from harborlog.errors import (
    ConflictError,
    EnvironmentProblem,
    NotFoundError,
    StateError,
    ValidationError,
)
from tests.conftest import ACTOR

SELECT = "SELECT j.* FROM antifouling_jobs j"


def add_job(
    conn: sqlite3.Connection,
    *,
    scheduled_on: str = "2027-03-01",
    status: str = "scheduled",
    price_cents: int = 45000,
    invoice_id: int | None = None,
) -> int:
    cursor = conn.execute(
        "INSERT INTO antifouling_jobs (vessel_id, customer_id, scheduled_on, "
        "coats, paint_litres_x10, status, price_cents, invoice_id, created_at) "
        "VALUES (1, 1, ?, 2, 75, ?, ?, ?, '2027-01-01T00:00:00Z')",
        (scheduled_on, status, price_cents, invoice_id),
    )
    return int(cursor.lastrowid or 0)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, SELECT, job_id, "job_id", "antifouling_job")


def audit_rows(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for row in conn.execute(
            "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
        ).fetchall()
    ]


def test_require_today_defaults_and_passes_dates_through() -> None:
    assert jobs_common.require_today() == date.today()
    assert jobs_common.require_today(date(2027, 3, 1)) == date(2027, 3, 1)


def test_require_today_refuses_datetime_and_strings() -> None:
    with pytest.raises(ValidationError) as caught:
        jobs_common.require_today(datetime(2027, 3, 1, 9, 30))  # type: ignore[arg-type]
    assert caught.value.code == "invalid_date"
    assert caught.value.exit_status == 2
    with pytest.raises(ValidationError) as caught:
        jobs_common.require_today("2027-03-01", field="as_of")  # type: ignore[arg-type]
    assert caught.value.code == "invalid_date"
    assert "as_of" in caught.value.message


def test_require_cents() -> None:
    assert jobs_common.require_cents(0, "price_cents") == 0
    assert jobs_common.require_cents(12500, "price_cents") == 12500
    for bad in (True, 12.5, "100"):
        with pytest.raises(ValidationError) as caught:
            jobs_common.require_cents(bad, "price_cents")  # type: ignore[arg-type]
        assert caught.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as caught:
        jobs_common.require_cents(-1, "price_cents")
    assert caught.value.code == "negative_value"


def test_require_active_customer(seeded: sqlite3.Connection) -> None:
    assert jobs_common.require_active_customer(seeded, 1)["name"] == "Ada Lovelace"
    seeded.execute("UPDATE customers SET status = 'suspended' WHERE id = 1")
    with pytest.raises(StateError) as caught:
        jobs_common.require_active_customer(seeded, 1)
    assert caught.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as caught:
        jobs_common.require_active_customer(seeded, 99)
    assert caught.value.code == "customer_not_found"


def test_require_owned_vessel(seeded: sqlite3.Connection) -> None:
    assert jobs_common.require_owned_vessel(seeded, 1, 1)["name"] == "Analytical"
    seeded.execute(
        "INSERT INTO customers (name, email, phone, kind, status, notes, created_at) "
        "VALUES ('Bo', 'bo@example.com', '', 'individual', 'active', '', "
        "'2027-01-01T00:00:00Z')"
    )
    with pytest.raises(ConflictError) as caught:
        jobs_common.require_owned_vessel(seeded, 1, 2)
    assert caught.value.code == "vessel_customer_mismatch"
    assert "belongs to customer 1, not customer 2" in caught.value.message
    with pytest.raises(StateError) as caught:
        jobs_common.require_owned_vessel(seeded, 1, 2, mismatch_error=StateError)
    assert caught.value.code == "vessel_customer_mismatch"


def test_require_owned_vessel_error_ordering(seeded: sqlite3.Connection) -> None:
    # Both ids unknown: vessel-first reports the vessel, customer-first
    # the customer, preserving each module's historical first error.
    with pytest.raises(NotFoundError) as caught:
        jobs_common.require_owned_vessel(seeded, 99, 98)
    assert caught.value.code == "vessel_not_found"
    with pytest.raises(NotFoundError) as caught:
        jobs_common.require_owned_vessel(seeded, 99, 98, customer_first=True)
    assert caught.value.code == "customer_not_found"
    seeded.execute("UPDATE vessels SET status = 'sold' WHERE id = 1")
    with pytest.raises(StateError) as caught:
        jobs_common.require_owned_vessel(seeded, 1, 1)
    assert caught.value.code == "vessel_not_active"


def test_require_customer_and_optional_vessel(seeded: sqlite3.Connection) -> None:
    jobs_common.require_customer_and_optional_vessel(seeded, 1, 0)
    jobs_common.require_customer_and_optional_vessel(seeded, 1, 1)
    # A bench job's vessel need not be active, only owned.
    seeded.execute("UPDATE vessels SET status = 'removed' WHERE id = 1")
    jobs_common.require_customer_and_optional_vessel(seeded, 1, 1)
    seeded.execute(
        "INSERT INTO customers (name, email, phone, kind, status, notes, created_at) "
        "VALUES ('Bo', 'bo@example.com', '', 'individual', 'active', '', "
        "'2027-01-01T00:00:00Z')"
    )
    with pytest.raises(StateError) as caught:
        jobs_common.require_customer_and_optional_vessel(seeded, 2, 1)
    assert caught.value.code == "vessel_not_owned_by_customer"


def test_get_record_and_list_filtered(seeded: sqlite3.Connection) -> None:
    first = add_job(seeded, scheduled_on="2027-03-01")
    add_job(seeded, scheduled_on="2027-03-02", status="done")
    add_job(seeded, scheduled_on="2027-03-03")
    assert get_job(seeded, first)["scheduled_on"] == "2027-03-01"
    with pytest.raises(NotFoundError) as caught:
        get_job(seeded, 99)
    assert caught.value.code == "antifouling_job_not_found"
    # Zero/empty sentinels mean "no filter".
    rows = jobs_common.list_filtered(
        seeded, SELECT, [("j.vessel_id", 0), ("j.status", "")], "j.id", None
    )
    assert [row["id"] for row in rows] == [1, 2, 3]
    rows = jobs_common.list_filtered(seeded, SELECT, [("j.status", "done")], "j.id", None)
    assert [row["id"] for row in rows] == [2]
    rows = jobs_common.list_filtered(seeded, SELECT, [("j.vessel_id", 1)], "j.id DESC", 2)
    assert [row["id"] for row in rows] == [3, 2]


def test_update_status_audits_and_stamps_extra_columns(seeded: sqlite3.Connection) -> None:
    job_id = add_job(seeded)
    jobs_common.update_status(
        seeded,
        ACTOR,
        "antifouling_jobs",
        "antifouling_job",
        job_id,
        "done",
        "complete",
        "two coats",
        extra={"price_cents": 47000},
    )
    row = get_job(seeded, job_id)
    assert row["status"] == "done"
    assert row["price_cents"] == 47000
    assert audit_rows(seeded)[-1] == (
        ACTOR,
        "complete",
        "antifouling_job",
        job_id,
        "two coats",
    )


def test_transition_guards_state_and_returns_fresh_row(seeded: sqlite3.Connection) -> None:
    job_id = add_job(seeded)
    done = jobs_common.transition(
        seeded,
        ACTOR,
        "antifouling_jobs",
        "antifouling_job",
        job_id,
        get_job,
        "scheduled",
        "done",
        "complete",
        detail=lambda record: f"was {record['status']}",
    )
    assert done["status"] == "done"
    assert audit_rows(seeded)[-1][4] == "was scheduled"
    with pytest.raises(StateError) as caught:
        jobs_common.transition(
            seeded,
            ACTOR,
            "antifouling_jobs",
            "antifouling_job",
            job_id,
            get_job,
            "scheduled",
            "done",
            "complete",
        )
    assert caught.value.code == "invalid_antifouling_job_transition"
    with pytest.raises(StateError) as caught:
        jobs_common.transition(
            seeded,
            ACTOR,
            "antifouling_jobs",
            "antifouling_job",
            job_id,
            get_job,
            ("scheduled", "cancelled"),
            "done",
            "complete",
            code="job_not_scheduled",
        )
    assert caught.value.code == "job_not_scheduled"
    # The refused transitions wrote nothing.
    assert get_job(seeded, job_id)["status"] == "done"


def test_invoicing_links_draft_invoice_exactly_once(seeded: sqlite3.Connection) -> None:
    job_id = add_job(seeded, status="done")
    with jobs_common.invoicing(
        seeded, "antifouling_job", job_id, get_job, "2027-03-15", "done", "job_not_done"
    ) as record:
        assert record["id"] == job_id
        invoice = jobs_common.link_invoice(
            seeded,
            ACTOR,
            "antifouling_jobs",
            "antifouling_job",
            job_id,
            1,
            "2027-03-15",
            [("Antifouling Analytical 2027-03-01", 1, 45000)],
        )
    assert invoice["status"] == "draft"
    assert invoice["total_cents"] == 45000
    assert get_job(seeded, job_id)["invoice_id"] == invoice["id"]
    assert audit_rows(seeded)[-1] == (
        ACTOR,
        "invoice",
        "antifouling_job",
        job_id,
        f"invoice {invoice['id']}",
    )
    with (
        pytest.raises(StateError) as caught,
        jobs_common.invoicing(
            seeded, "antifouling_job", job_id, get_job, "2027-03-15", "done", "job_not_done"
        ),
    ):
        pass
    assert caught.value.code == "antifouling_job_already_invoiced"
    assert seeded.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoicing_state_and_ordering(seeded: sqlite3.Connection) -> None:
    scheduled = add_job(seeded)
    with (
        pytest.raises(StateError) as caught,
        jobs_common.invoicing(
            seeded, "antifouling_job", scheduled, get_job, "2027-03-15", "done", "job_not_done"
        ),
    ):
        pass
    assert caught.value.code == "job_not_done"
    # Wrong state and already invoiced: already_first picks the repeat.
    # (The table CHECK forbids storing that combination, so the getter
    # presents it the way a legacy row could still arrive.)
    odd = add_job(seeded, status="done")

    def odd_get(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
        return {**get_job(conn, job_id), "status": "cancelled", "invoice_id": 7}

    with (
        pytest.raises(StateError) as caught,
        jobs_common.invoicing(
            seeded, "antifouling_job", odd, odd_get, "2027-03-15", "done", "job_not_done"
        ),
    ):
        pass
    assert caught.value.code == "job_not_done"
    with (
        pytest.raises(StateError) as caught,
        jobs_common.invoicing(
            seeded,
            "antifouling_job",
            odd,
            odd_get,
            "2027-03-15",
            "done",
            "job_not_done",
            already_first=True,
        ),
    ):
        pass
    assert caught.value.code == "antifouling_job_already_invoiced"
    with (
        pytest.raises(ValidationError) as caught,
        jobs_common.invoicing(
            seeded, "antifouling_job", odd, odd_get, "15/03/2027", "done", "job_not_done"
        ),
    ):
        pass
    assert caught.value.code == "invalid_date"


def test_require_charge_and_link_invoice_variants(seeded: sqlite3.Connection) -> None:
    assert jobs_common.require_charge(1, "no_fee", "free") == 1
    with pytest.raises(StateError) as caught:
        jobs_common.require_charge(0, "no_fee", "free job")
    assert caught.value.code == "no_fee"
    job_id = add_job(seeded, status="done")
    invoice = jobs_common.link_invoice(
        seeded,
        ACTOR,
        "antifouling_jobs",
        "antifouling_job",
        job_id,
        1,
        "2027-03-15",
        [("Work", 2, 1000)],
        audit_detail=lambda invoice_id: f"settled by {invoice_id}",
        set_status="done",
    )
    assert invoice["total_cents"] == 2000
    assert audit_rows(seeded)[-1][4] == f"settled by {invoice['id']}"


def test_overdue_records_strict_boundary(seeded: sqlite3.Connection) -> None:
    add_job(seeded, scheduled_on="2027-02-25")
    add_job(seeded, scheduled_on="2027-03-01")
    add_job(seeded, scheduled_on="2027-02-20", status="done")
    rows = jobs_common.overdue_records(
        seeded,
        SELECT,
        date(2027, 3, 1),
        "j.status = 'scheduled'",
        "j.scheduled_on",
        "j.scheduled_on, j.id",
    )
    # Due today is not overdue; done work never is.
    assert [(row["id"], row["days_overdue"]) for row in rows] == [(1, 4)]
    assert jobs_common.overdue_count(seeded, "antifouling_jobs", date(2027, 3, 1)) == 1
    assert jobs_common.overdue_count(seeded, "antifouling_jobs", date(2027, 2, 25)) == 0


def test_report_aggregates(seeded: sqlite3.Connection) -> None:
    add_job(seeded, status="scheduled", price_cents=10000)
    done = add_job(seeded, status="done", price_cents=45000)
    add_job(seeded, status="done", price_cents=7000)
    assert jobs_common.status_counts(
        seeded, "antifouling_jobs", ("scheduled", "done", "cancelled")
    ) == {"scheduled": 1, "done": 2, "cancelled": 0}
    assert (
        jobs_common.aggregate(
            seeded, "antifouling_jobs", "COALESCE(SUM(price_cents), 0)", "WHERE status = 'done'"
        )
        == 52000
    )
    assert jobs_common.invoiced_count(seeded, "antifouling_jobs") == 0
    assert jobs_common.invoiced_revenue(seeded, "antifouling_jobs") == 0
    jobs_common.link_invoice(
        seeded,
        ACTOR,
        "antifouling_jobs",
        "antifouling_job",
        done,
        1,
        "2027-03-15",
        [("Antifouling", 1, 45000), ("Paint", 2, 500)],
    )
    assert jobs_common.invoiced_count(seeded, "antifouling_jobs") == 1
    # Revenue is what the invoice lines say, not the job price.
    assert jobs_common.invoiced_revenue(seeded, "antifouling_jobs") == 46000


def test_kind_breakdown_and_totals(seeded: sqlite3.Connection) -> None:
    rows = [
        ("freshwater", "done", 10001, 1, None),
        ("freshwater", "scheduled", 5000, 0, None),
        ("bilge", "done", 8000, 0, None),
    ]
    for kind, status, price, urgent, invoice_id in rows:
        seeded.execute(
            "INSERT INTO plumbing_jobs (vessel_id, customer_id, kind, scheduled_on, "
            "urgent, status, price_cents, invoice_id, created_at) "
            "VALUES (1, 1, ?, '2027-03-01', ?, ?, ?, ?, '2027-01-01T00:00:00Z')",
            (kind, urgent, status, price, invoice_id),
        )
    breakdown = jobs_common.kind_breakdown(
        seeded,
        "plumbing_jobs",
        ("freshwater", "wastewater", "bilge", "seacock"),
        "j.price_cents",
        extra_fields=(("urgent_jobs", "SUM(j.urgent)"),),
    )
    assert breakdown["freshwater"] == {
        "jobs": 2,
        "urgent_jobs": 1,
        "done_jobs": 1,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_done_cents": 10001,
    }
    assert breakdown["bilge"]["uninvoiced_done_cents"] == 8000
    assert breakdown["seacock"] == dict.fromkeys(breakdown["seacock"], 0)
    assert jobs_common.breakdown_totals(breakdown, ("jobs", "uninvoiced_done_cents")) == {
        "jobs": 3,
        "uninvoiced_done_cents": 18001,
    }


@pytest.mark.parametrize(
    "call",
    [
        lambda conn: jobs_common.update_status(
            conn, ACTOR, "customers", "customer", 1, "closed", "status"
        ),
        lambda conn: jobs_common.link_invoice(
            conn, ACTOR, "customers", "customer", 1, 1, "2027-03-15", [("x", 1, 1)]
        ),
        lambda conn: jobs_common.status_counts(conn, "customers", ("active",)),
        lambda conn: jobs_common.overdue_count(conn, "customers", date(2027, 3, 1)),
        lambda conn: jobs_common.aggregate(conn, "customers", "COUNT(*)"),
        lambda conn: jobs_common.invoiced_revenue(conn, "customers"),
        lambda conn: jobs_common.kind_breakdown(conn, "customers", ("a",), "1"),
        lambda conn: jobs_common.status_counts(conn, "antifouling_jobs; DROP TABLE x", ()),
    ],
)
def test_table_allowlist_refusals(seeded: sqlite3.Connection, call: object) -> None:
    with pytest.raises(EnvironmentProblem) as caught:
        call(seeded)  # type: ignore[operator]
    assert caught.value.code == "unknown_table"
    assert caught.value.exit_status == 2
    # Nothing was written on the way to the refusal.
    assert seeded.execute("SELECT status FROM customers WHERE id = 1").fetchone()[0] == "active"


def test_invoice_totals_and_bound_methods(seeded: sqlite3.Connection) -> None:
    breakdown = {
        "a": {
            "invoiced_jobs": 1,
            "invoiced_revenue_cents": 500,
            "uninvoiced_done_jobs": 2,
            "uninvoiced_done_cents": 700,
        },
        "b": {
            "invoiced_jobs": 0,
            "invoiced_revenue_cents": 0,
            "uninvoiced_done_jobs": 1,
            "uninvoiced_done_cents": 300,
        },
    }
    assert jobs_common.invoice_totals(breakdown) == {
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 500,
        "uninvoiced_done_jobs": 3,
        "uninvoiced_done_cents": 1000,
    }
    assert jobs_common.invoice_totals({}) == dict.fromkeys(jobs_common.INVOICE_TOTAL_FIELDS, 0)

    jobs = job_bookings.JobBookings("antifouling_jobs", "antifouling_job", SELECT)
    get_job, list_jobs, complete, cancel, invoice, overdue = jobs.bound_methods()
    assert list_jobs(seeded) == []
    assert overdue(seeded, date(2027, 3, 1)) == []
    with pytest.raises(TypeError, match="unexpected keyword argument 'kind'"):
        list_jobs(seeded, kind="full")
    for method in (get_job, complete, cancel, invoice):
        assert callable(method)
