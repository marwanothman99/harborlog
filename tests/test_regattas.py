import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.regattas import (
    SCHEMA_SQL,
    create_regatta,
    enter_regatta,
    get_entry,
    get_regatta,
    invoice_entry_fee,
    list_entries,
    list_regattas,
    mark_dnf,
    record_result,
    regatta_results,
    regattas_report,
    transition_regatta,
    withdraw_entry,
)
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from tests.conftest import ACTOR

BEFORE = date(2027, 6, 1)


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    for customer_id, name, registration in (
        (1, "Analytical", "REG-1"),
        (2, "Compiler", "REG-2"),
        (1, "Difference", "REG-3"),
    ):
        create_vessel(
            connection,
            ACTOR,
            customer_id=customer_id,
            name=name,
            registration=registration,
            length_cm=1000,
            beam_cm=350,
            draft_cm=180,
            insurance_expiry="2027-12-31",
        )
    yield connection
    connection.close()


def _regatta(
    conn: sqlite3.Connection, *, fee: int = 7500, max_entries: int = 2
) -> dict[str, object]:
    return create_regatta(
        conn,
        ACTOR,
        name="Midsummer Cup",
        race_date="2027-06-19",
        entry_fee_cents=fee,
        max_entries=max_entries,
    )


def test_create_and_list_regattas(conn: sqlite3.Connection) -> None:
    regatta = _regatta(conn)
    assert regatta["status"] == "open"
    assert regatta["entry_fee_cents"] == 7500
    assert [row["id"] for row in list_regattas(conn, status="open")] == [1]
    assert list_regattas(conn, status="finished") == []
    with pytest.raises(ValidationError) as caught:
        create_regatta(
            conn,
            ACTOR,
            name="Free Cup",
            race_date="2027-07-01",
            entry_fee_cents=-1,
            max_entries=10,
        )
    assert caught.value.code == "negative_value"
    with pytest.raises(ValidationError) as caught:
        create_regatta(
            conn,
            ACTOR,
            name="Empty Cup",
            race_date="2027-07-01",
            entry_fee_cents=0,
            max_entries=0,
        )
    assert caught.value.code == "not_positive"


def test_entry_normalises_sail_number(conn: sqlite3.Connection) -> None:
    _regatta(conn)
    entry = enter_regatta(
        conn, ACTOR, regatta_id=1, vessel_id=1, sail_number=" gb 123 ", today=BEFORE
    )
    assert entry["sail_number"] == "GB123"
    assert entry["status"] == "entered"
    assert entry["vessel_name"] == "Analytical"
    assert entry["customer_id"] == 1
    assert entry["finish_seconds"] is None
    with pytest.raises(ConflictError) as caught:
        enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=2, sail_number="GB123", today=BEFORE)
    assert caught.value.code == "sail_number_taken"
    with pytest.raises(ConflictError) as caught:
        enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=1, sail_number="GB999", today=BEFORE)
    assert caught.value.code == "vessel_already_entered"


def test_entries_close_on_race_day_and_when_not_open(conn: sqlite3.Connection) -> None:
    _regatta(conn)
    with pytest.raises(StateError) as caught:
        enter_regatta(
            conn,
            ACTOR,
            regatta_id=1,
            vessel_id=1,
            sail_number="GB1",
            today=date(2027, 6, 19),
        )
    assert caught.value.code == "entries_closed"
    transition_regatta(conn, ACTOR, 1, "closed")
    with pytest.raises(StateError) as caught:
        enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=1, sail_number="GB1", today=BEFORE)
    assert caught.value.code == "regatta_not_open"
    assert transition_regatta(conn, ACTOR, 1, "finished")["status"] == "finished"
    with pytest.raises(StateError) as caught:
        transition_regatta(conn, ACTOR, 1, "open")
    assert caught.value.code == "invalid_regatta_transition"
    assert get_regatta(conn, 1)["status"] == "finished"


def test_capacity_counts_dnf_and_withdrawal_frees_place(
    conn: sqlite3.Connection,
) -> None:
    _regatta(conn, max_entries=2)
    first = enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=1, sail_number="GB1", today=BEFORE)
    enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=2, sail_number="GB2", today=BEFORE)
    with pytest.raises(ConflictError) as caught:
        enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=3, sail_number="GB3", today=BEFORE)
    assert caught.value.code == "regatta_full"
    mark_dnf(conn, ACTOR, 2)
    with pytest.raises(ConflictError) as caught:
        enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=3, sail_number="GB3", today=BEFORE)
    assert caught.value.code == "regatta_full"
    assert withdraw_entry(conn, ACTOR, 1)["status"] == "withdrawn"
    assert first["id"] == 1
    # The freed place can be taken, but the withdrawn sail number stays used.
    with pytest.raises(ConflictError) as caught:
        enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=3, sail_number="GB1", today=BEFORE)
    assert caught.value.code == "sail_number_taken"
    third = enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=3, sail_number="GB3", today=BEFORE)
    assert third["status"] == "entered"
    assert [row["id"] for row in list_entries(conn, regatta_id=1, status="entered")] == [3]


def test_results_ordered_fastest_first_nulls_last(conn: sqlite3.Connection) -> None:
    _regatta(conn, max_entries=3)
    for vessel_id, sail in ((1, "GB1"), (2, "GB2"), (3, "GB3")):
        enter_regatta(
            conn, ACTOR, regatta_id=1, vessel_id=vessel_id, sail_number=sail, today=BEFORE
        )
    record_result(conn, ACTOR, 2, 3725)
    record_result(conn, ACTOR, 1, 3600)
    mark_dnf(conn, ACTOR, 3)
    results = regatta_results(conn, 1)
    assert [(row["sail_number"], row["finish_seconds"]) for row in results] == [
        ("GB1", 3600),
        ("GB2", 3725),
        ("GB3", None),
    ]
    # A corrected time reorders the results.
    record_result(conn, ACTOR, 2, 3599)
    assert [row["sail_number"] for row in regatta_results(conn, 1)] == [
        "GB2",
        "GB1",
        "GB3",
    ]
    with pytest.raises(ValidationError) as caught:
        record_result(conn, ACTOR, 1, 0)
    assert caught.value.code == "not_positive"
    with pytest.raises(StateError) as caught:
        mark_dnf(conn, ACTOR, 1)
    assert caught.value.code == "invalid_entry_transition"
    assert get_entry(conn, 3)["status"] == "dnf"


def test_invoice_entry_fee_once_to_vessel_owner(conn: sqlite3.Connection) -> None:
    _regatta(conn)
    enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=2, sail_number="GB2", today=BEFORE)
    invoice = invoice_entry_fee(conn, ACTOR, entry_id=1, due_date="2027-06-10")
    assert invoice["customer_id"] == 2
    assert invoice["total_cents"] == 7500
    assert invoice["status"] == "draft"
    assert get_entry(conn, 1)["invoiced_invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as caught:
        invoice_entry_fee(conn, ACTOR, entry_id=1, due_date="2027-06-10")
    assert caught.value.code == "entry_already_invoiced"


def test_zero_fee_and_withdrawn_entries_are_not_invoiced(
    conn: sqlite3.Connection,
) -> None:
    _regatta(conn, fee=0)
    enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=1, sail_number="GB1", today=BEFORE)
    with pytest.raises(StateError) as caught:
        invoice_entry_fee(conn, ACTOR, entry_id=1, due_date="2027-06-10")
    assert caught.value.code == "no_entry_fee"
    create_regatta(
        conn,
        ACTOR,
        name="Autumn Cup",
        race_date="2027-09-18",
        entry_fee_cents=5000,
        max_entries=10,
    )
    enter_regatta(conn, ACTOR, regatta_id=2, vessel_id=1, sail_number="GB1", today=BEFORE)
    withdraw_entry(conn, ACTOR, 2)
    with pytest.raises(StateError) as caught:
        invoice_entry_fee(conn, ACTOR, entry_id=2, due_date="2027-09-10")
    assert caught.value.code == "entry_withdrawn"


def test_report_counts_entries_and_invoiced_fees(conn: sqlite3.Connection) -> None:
    _regatta(conn, max_entries=3)
    create_regatta(
        conn,
        ACTOR,
        name="Autumn Cup",
        race_date="2027-09-18",
        entry_fee_cents=5000,
        max_entries=10,
    )
    enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=1, sail_number="GB1", today=BEFORE)
    enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=2, sail_number="GB2", today=BEFORE)
    enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=3, sail_number="GB3", today=BEFORE)
    withdraw_entry(conn, ACTOR, 3)
    invoice_entry_fee(conn, ACTOR, entry_id=1, due_date="2027-06-10")
    invoice_entry_fee(conn, ACTOR, entry_id=2, due_date="2027-06-10")
    report = regattas_report(conn)
    rows = report["regattas"]
    assert isinstance(rows, list)
    assert rows[0]["entries"] == 2
    assert rows[0]["withdrawn"] == 1
    assert rows[0]["fees_invoiced_cents"] == 15000
    assert rows[1]["entries"] == 0
    assert rows[1]["fees_invoiced_cents"] == 0
    assert report["total_entries"] == 2
    assert report["total_fees_invoiced_cents"] == 15000


def test_mutations_are_audited(conn: sqlite3.Connection) -> None:
    _regatta(conn)
    enter_regatta(conn, ACTOR, regatta_id=1, vessel_id=1, sail_number="GB1", today=BEFORE)
    record_result(conn, ACTOR, 1, 3600)
    invoice_entry_fee(conn, ACTOR, entry_id=1, due_date="2027-06-10")
    actions = [
        row[0]
        for row in conn.execute(
            "SELECT action FROM audit_log WHERE entity LIKE 'regatta%' ORDER BY id"
        ).fetchall()
    ]
    assert actions == ["create", "enter", "finished", "invoice"]
