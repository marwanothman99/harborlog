"""Direct tests for the shared storage mechanics in ``storage_common``."""

import sqlite3
from dataclasses import replace
from datetime import date

import pytest

from harborlog import storage_common, store
from harborlog.errors import ConflictError, EnvironmentProblem, StateError, ValidationError
from tests.conftest import ACTOR


def add_locker(conn: sqlite3.Connection, code: str = "L1") -> int:
    cursor = conn.execute(
        "INSERT INTO lockers (code, kind, size_label, monthly_cents, status, "
        "created_at) VALUES (?, 'locker', 'M', 3000, 'available', "
        "'2027-01-01T00:00:00Z')",
        (code,),
    )
    return int(cursor.lastrowid or 0)


def add_rental(
    conn: sqlite3.Connection,
    locker_id: int,
    *,
    starts_on: str = "2027-03-01",
    ends_on: str = "2027-06-15",
    status: str = "active",
    invoiced_months: int = 0,
) -> int:
    cursor = conn.execute(
        "INSERT INTO locker_rentals (locker_id, customer_id, starts_on, ends_on, "
        "status, monthly_cents, invoiced_months, created_at) VALUES "
        "(?, 1, ?, ?, ?, 3000, ?, '2027-01-01T00:00:00Z')",
        (locker_id, starts_on, ends_on, status, invoiced_months),
    )
    return int(cursor.lastrowid or 0)


def get_rental(conn: sqlite3.Connection, rental_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM locker_rentals WHERE id = ?",
        rental_id,
        "rental_id",
        "locker_rental",
    )


def audit_rows(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for row in conn.execute(
            "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
        ).fetchall()
    ]


def test_resource_constants_are_consistent() -> None:
    assert {
        "lockers",
        "winter_spaces",
        "stack_slots",
        "moorings",
        "tender_spots",
        "parking_zones",
        "pedestals",
        "trailer_bays",
        "bait_freezer_lockers",
        "kennel_runs",
    } == storage_common.RESOURCE_TABLES
    assert "sublets" in storage_common.BOOKING_TABLES
    assert storage_common.PARKING_ZONES.statuses == ("open", "closed")
    assert storage_common.PARKING_ZONES.blocked_statuses == ("closed",)
    assert storage_common.LOCKERS.holding_statuses == ("active",)


def test_require_name_and_placeholders() -> None:
    assert storage_common.require_name("lockers", {"lockers"}, "writer") == "lockers"
    with pytest.raises(EnvironmentProblem) as caught:
        storage_common.require_name("customers", {"lockers"}, "writer")
    assert caught.value.code == "unknown_table"
    assert caught.value.exit_status == 2
    assert storage_common.placeholders(("a", "b", "c")) == "?, ?, ?"
    assert storage_common.placeholders(()) == ""


def test_add_months_clamps_and_rolls_years() -> None:
    assert storage_common.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert storage_common.add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert storage_common.add_months(date(2027, 12, 15), 2) == date(2028, 2, 15)
    assert storage_common.add_months(date(2027, 3, 31), -1) == date(2027, 2, 28)
    assert storage_common.add_months(date(2027, 3, 15), 0) == date(2027, 3, 15)
    assert storage_common.add_months(date(2027, 1, 15), 12) == date(2028, 1, 15)


def test_whole_months_counts_complete_months_only() -> None:
    assert storage_common.whole_months(date(2027, 3, 1), date(2027, 6, 1)) == 3
    assert storage_common.whole_months(date(2027, 3, 1), date(2027, 6, 15)) == 3
    assert storage_common.whole_months(date(2027, 3, 1), date(2027, 5, 31)) == 2
    assert storage_common.whole_months(date(2027, 1, 31), date(2027, 2, 28)) == 1
    assert storage_common.whole_months(date(2027, 3, 1), date(2027, 3, 20)) == 0
    assert storage_common.whole_months(date(2027, 3, 1), date(2027, 3, 1)) == 0


def test_parse_window() -> None:
    assert storage_common.parse_window("2027-03-01", "2027-06-01") == (
        date(2027, 3, 1),
        date(2027, 6, 1),
    )
    for starts, ends, code in (
        ("2027-03-01", "2027-03-01", "invalid_interval"),
        ("2027-06-01", "2027-03-01", "invalid_interval"),
        ("01/03/2027", "2027-06-01", "invalid_date"),
        ("2027-03-01", "not-a-date", "invalid_date"),
    ):
        with pytest.raises(ValidationError) as caught:
            storage_common.parse_window(starts, ends)
        assert caught.value.code == code


def test_require_window_free_clash_adjacent_and_cancelled(seeded: sqlite3.Connection) -> None:
    locker_id = add_locker(seeded)
    rental_id = add_rental(seeded, locker_id)
    add_rental(seeded, locker_id, starts_on="2027-07-01", ends_on="2027-08-01", status="cancelled")

    def probe(start: date, end: date) -> None:
        storage_common.require_window_free(
            seeded,
            storage_common.LOCKERS,
            locker_id,
            start,
            end,
            "locker_occupied",
            "clash with rental {clash}",
        )

    probe(date(2027, 6, 15), date(2027, 7, 15))  # adjacent; cancelled never holds
    probe(date(2027, 2, 1), date(2027, 3, 1))
    with pytest.raises(ConflictError) as caught:
        probe(date(2027, 6, 14), date(2027, 7, 1))
    assert caught.value.code == "locker_occupied"
    assert caught.value.message == f"clash with rental {rental_id}"


def test_require_window_free_allowlist_refusals(seeded: sqlite3.Connection) -> None:
    bad_table = replace(storage_common.LOCKERS, booking_table="customers")
    with pytest.raises(EnvironmentProblem) as caught:
        storage_common.require_window_free(
            seeded,
            bad_table,
            1,
            date(2027, 3, 1),
            date(2027, 4, 1),
            "locker_occupied",
            "clash {clash}",
        )
    assert caught.value.code == "unknown_table"
    bad_fk = replace(storage_common.LOCKERS, booking_fk="customer_id")
    with pytest.raises(EnvironmentProblem) as caught:
        storage_common.require_window_free(
            seeded,
            bad_fk,
            1,
            date(2027, 3, 1),
            date(2027, 4, 1),
            "locker_occupied",
            "clash {clash}",
        )
    assert caught.value.code == "unknown_table"


def test_transition_moves_and_audits(seeded: sqlite3.Connection) -> None:
    locker_id = add_locker(seeded)
    rental_id = add_rental(seeded, locker_id)
    ended = storage_common.transition(
        seeded,
        ACTOR,
        "locker_rentals",
        rental_id,
        "ended",
        get_rental,
        ("active",),
        "invalid_locker_rental_transition",
        "locker_rental",
    )
    assert ended["status"] == "ended"
    assert audit_rows(seeded)[-1][:4] == (ACTOR, "ended", "locker_rental", rental_id)
    with pytest.raises(StateError) as caught:
        storage_common.transition(
            seeded,
            ACTOR,
            "locker_rentals",
            rental_id,
            "ended",
            get_rental,
            ("active",),
            "invalid_locker_rental_transition",
            "locker_rental",
        )
    assert caught.value.code == "invalid_locker_rental_transition"
    assert "cannot become ended" in caught.value.message


def test_transition_cannot_message_and_before_set(seeded: sqlite3.Connection) -> None:
    locker_id = add_locker(seeded)
    rental_id = add_rental(seeded, locker_id, status="cancelled")
    with pytest.raises(StateError) as caught:
        storage_common.transition(
            seeded,
            ACTOR,
            "locker_rentals",
            rental_id,
            "active",
            get_rental,
            ("ended",),
            "invalid_locker_rental_transition",
            "locker rental",
            cannot_message=True,
        )
    assert (
        caught.value.message == f"locker rental {rental_id} is cancelled; it cannot become active"
    )

    def refuse(_conn: sqlite3.Connection, _record: dict[str, object]) -> None:
        raise ConflictError("locker_occupied", "window taken")

    active_id = add_rental(seeded, locker_id, starts_on="2027-09-01", ends_on="2027-10-01")
    with pytest.raises(ConflictError) as caught:
        storage_common.transition(
            seeded,
            ACTOR,
            "locker_rentals",
            active_id,
            "ended",
            get_rental,
            ("active",),
            "invalid_locker_rental_transition",
            "locker_rental",
            before_set=refuse,
        )
    assert caught.value.code == "locker_occupied"
    # The guard ran inside the transaction: nothing moved.
    assert get_rental(seeded, active_id)["status"] == "active"


def test_invoice_months_bills_next_whole_months(seeded: sqlite3.Connection) -> None:
    locker_id = add_locker(seeded)
    # 2027-03-01..2027-06-15 is 3 whole months; the trailing half
    # month is never billed.
    rental_id = add_rental(seeded, locker_id)
    periods: list[tuple[date, date]] = []

    def make_lines(start: date, end: date) -> list[tuple[str, int, int]]:
        periods.append((start, end))
        return [("Locker rental", 2, 3000)]

    with store.write_transaction(seeded):
        record = get_rental(seeded, rental_id)
        invoice = storage_common.invoice_months(
            seeded,
            ACTOR,
            storage_common.LOCKER_RENTAL_BILLING,
            record,
            rental_id,
            2,
            "2027-03-15",
            1,
            make_lines,
        )
    assert periods == [(date(2027, 3, 1), date(2027, 5, 1))]
    assert invoice["status"] == "draft"
    assert invoice["total_cents"] == 6000
    assert get_rental(seeded, rental_id)["invoiced_months"] == 2
    assert audit_rows(seeded)[-1] == (ACTOR, "invoice", "locker_rental", rental_id, "2 month(s)")
    # One whole month remains; billing two more is refused whole.
    with (
        pytest.raises(StateError) as caught,
        store.write_transaction(seeded),
    ):
        storage_common.invoice_months(
            seeded,
            ACTOR,
            storage_common.LOCKER_RENTAL_BILLING,
            get_rental(seeded, rental_id),
            rental_id,
            2,
            "2027-05-15",
            1,
            make_lines,
        )
    assert caught.value.code == "rental_months_exceeded"
    assert "3 whole month(s), 2 already invoiced" in caught.value.message
    assert get_rental(seeded, rental_id)["invoiced_months"] == 2
    assert seeded.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_months_extra_assignments_and_refusals(seeded: sqlite3.Connection) -> None:
    seeded.execute(
        "INSERT INTO contracts (vessel_id, berth_id, start_date, end_date, "
        "monthly_cents, deposit_cents, status, created_at) VALUES "
        "(1, 1, '2027-01-01', '2027-12-31', 50000, 0, 'active', "
        "'2027-01-01T00:00:00Z')"
    )
    seeded.execute(
        "INSERT INTO sublets (contract_id, subtenant_customer_id, vessel_id, "
        "starts_on, ends_on, monthly_cents, marina_fee_bp, status, "
        "invoiced_months, invoiced_fee_cents, created_at) VALUES "
        "(1, 1, 1, '2027-03-01', '2027-05-01', 50000, 1000, 'active', 0, 0, "
        "'2027-01-01T00:00:00Z')"
    )

    def get_sublet(conn: sqlite3.Connection, sublet_id: int) -> dict[str, object]:
        return store.fetch_by_id(
            conn, "SELECT * FROM sublets WHERE id = ?", sublet_id, "sublet_id", "sublet"
        )

    with store.write_transaction(seeded):
        invoice = storage_common.invoice_months(
            seeded,
            ACTOR,
            storage_common.SUBLET_BILLING,
            get_sublet(seeded, 1),
            1,
            2,
            "2027-03-15",
            1,
            lambda _start, _end: [("Sublet", 2, 50000), ("Marina fee", 1, 10000)],
            extra_assignments=(("invoiced_fee_cents", 10000),),
        )
    assert invoice["total_cents"] == 110000
    sublet = get_sublet(seeded, 1)
    assert sublet["invoiced_months"] == 2
    assert sublet["invoiced_fee_cents"] == 10000
    # Unknown extra columns and billing tables are refused, and the
    # caller's transaction rolls the half-raised invoice back.
    bad_billing = replace(storage_common.SUBLET_BILLING, table="customers")
    with (
        pytest.raises(EnvironmentProblem) as caught,
        store.write_transaction(seeded),
    ):
        storage_common.invoice_months(
            seeded,
            ACTOR,
            bad_billing,
            get_sublet(seeded, 1),
            1,
            1,
            "2027-03-15",
            1,
            lambda _s, _e: [("x", 1, 1)],
        )
    assert caught.value.code == "unknown_table"
    with (
        pytest.raises(EnvironmentProblem) as caught,
        store.write_transaction(seeded),
    ):
        storage_common.invoice_months(
            seeded,
            ACTOR,
            storage_common.LOCKER_RENTAL_BILLING,
            {"starts_on": "2027-03-01", "ends_on": "2027-05-01", "invoiced_months": 0},
            99,
            1,
            "2027-03-15",
            1,
            lambda _s, _e: [("x", 1, 1)],
            extra_assignments=(("monthly_cents", 1),),
        )
    assert caught.value.code == "unknown_table"
    assert seeded.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def add_assignment(conn: sqlite3.Connection, *, status: str = "ended") -> int:
    conn.execute(
        "INSERT OR IGNORE INTO pedestals (id, code, amps, status, "
        "created_at) VALUES (1, 'P1', 32, 'available', "
        "'2027-01-01T00:00:00Z')"
    )
    cursor = conn.execute(
        "INSERT INTO pedestal_assignments (pedestal_id, vessel_id, starts_on, "
        "ends_on, daily_cents, status, invoiced_invoice_id, created_at) VALUES "
        "(1, 1, '2027-03-01', '2027-03-05', 7500, ?, NULL, "
        "'2027-01-01T00:00:00Z')",
        (status,),
    )
    return int(cursor.lastrowid or 0)


def get_assignment(conn: sqlite3.Connection, assignment_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM pedestal_assignments WHERE id = ?",
        assignment_id,
        "assignment_id",
        "pedestal_assignment",
    )


def invoice_assignment(
    conn: sqlite3.Connection, assignment_id: int, **kwargs: object
) -> dict[str, object]:
    with store.write_transaction(conn):
        return storage_common.invoice_once(
            conn,
            ACTOR,
            table="pedestal_assignments",
            record=get_assignment(conn, assignment_id),
            record_id=assignment_id,
            due_date="2027-03-15",
            customer_id=1,
            cancelled_code="assignment_cancelled",
            cancelled_message="cancelled assignments never bill",
            already_code="assignment_already_invoiced",
            label="pedestal_assignment",
            make_lines=lambda days: [("Shore power", days, 7500)],
            **kwargs,  # type: ignore[arg-type]
        )


def test_invoice_once_bills_window_days_once(seeded: sqlite3.Connection) -> None:
    assignment_id = add_assignment(seeded)
    invoice = invoice_assignment(seeded, assignment_id)
    # 2027-03-01..2027-03-05 is 4 days at 7500.
    assert invoice["total_cents"] == 30000
    assert get_assignment(seeded, assignment_id)["invoiced_invoice_id"] == invoice["id"]
    assert audit_rows(seeded)[-1][:4] == (
        ACTOR,
        "invoice",
        "pedestal_assignment",
        assignment_id,
    )
    with pytest.raises(StateError) as caught:
        invoice_assignment(seeded, assignment_id)
    assert caught.value.code == "assignment_already_invoiced"
    assert seeded.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_once_cancelled_and_zero_check(seeded: sqlite3.Connection) -> None:
    cancelled_id = add_assignment(seeded, status="cancelled")
    with pytest.raises(StateError) as caught:
        invoice_assignment(seeded, cancelled_id)
    assert caught.value.code == "assignment_cancelled"

    def refuse_free(_record: dict[str, object]) -> None:
        raise StateError("no_assignment_fee", "free assignment")

    assignment_id = add_assignment(seeded)
    with pytest.raises(StateError) as caught:
        invoice_assignment(seeded, assignment_id, zero_check=refuse_free)
    assert caught.value.code == "no_assignment_fee"
    assert get_assignment(seeded, assignment_id)["invoiced_invoice_id"] is None
    assert seeded.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
