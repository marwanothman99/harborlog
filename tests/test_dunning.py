import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.billing import create_invoice, issue_invoice, record_payment
from moorwise.dunning import (
    SCHEMA_SQL,
    dunning_candidates,
    dunning_report,
    dunning_stage,
    list_notices,
    run_dunning,
)
from moorwise.errors import ValidationError
from moorwise.registry import create_customer
from moorwise.store import connect

ACTOR = "test-operator"
TODAY = date(2027, 3, 1)


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    yield connection
    connection.close()


def issued_invoice(conn: sqlite3.Connection, total: int, due: str) -> int:
    invoice = create_invoice(
        conn, ACTOR, customer_id=1, due_date=due, lines=[("Berthing", 1, total)]
    )
    invoice_id = int(str(invoice["id"]))
    issue_invoice(conn, ACTOR, invoice_id, "2026-12-01")
    return invoice_id


def test_stage_boundaries() -> None:
    assert [dunning_stage(days) for days in (0, 6, 7, 29, 30, 59, 60, 365)] == [
        0,
        0,
        1,
        1,
        2,
        2,
        3,
        3,
    ]


def test_candidates_at_boundary_days(conn: sqlite3.Connection) -> None:
    # Due dates against TODAY = 2027-03-01: 6, 7, 29, 30, 59, 60 days.
    six = issued_invoice(conn, 600, "2027-02-23")
    seven = issued_invoice(conn, 700, "2027-02-22")
    twentynine = issued_invoice(conn, 2900, "2027-01-31")
    thirty = issued_invoice(conn, 3000, "2027-01-30")
    fiftynine = issued_invoice(conn, 5900, "2027-01-01")
    sixty = issued_invoice(conn, 6000, "2026-12-31")

    candidates = dunning_candidates(conn, TODAY)
    by_invoice = {
        int(str(c["invoice_id"])): (c["days_overdue"], c["stage"], c["balance_cents"])
        for c in candidates
    }
    assert six not in by_invoice
    assert by_invoice == {
        seven: (7, 1, 700),
        twentynine: (29, 1, 2900),
        thirty: (30, 2, 3000),
        fiftynine: (59, 2, 5900),
        sixty: (60, 3, 6000),
    }
    # Oldest due date first.
    assert [c["invoice_id"] for c in candidates] == [
        sixty,
        fiftynine,
        thirty,
        twentynine,
        seven,
    ]


def test_candidates_exclude_paid_draft_void_and_current(
    conn: sqlite3.Connection,
) -> None:
    paid = issued_invoice(conn, 5000, "2026-12-31")
    record_payment(
        conn,
        ACTOR,
        invoice_id=paid,
        amount_cents=5000,
        method="card",
        received_date="2027-01-10",
    )
    draft = create_invoice(
        conn, ACTOR, customer_id=1, due_date="2026-12-31", lines=[("Berthing", 1, 5000)]
    )
    current = issued_invoice(conn, 5000, "2027-03-15")
    partial = issued_invoice(conn, 10000, "2027-01-30")
    record_payment(
        conn,
        ACTOR,
        invoice_id=partial,
        amount_cents=2500,
        method="transfer",
        received_date="2027-02-01",
    )

    candidates = dunning_candidates(conn, TODAY)
    assert [c["invoice_id"] for c in candidates] == [partial]
    assert candidates[0]["balance_cents"] == 7500
    assert candidates[0]["total_cents"] == 10000
    assert candidates[0]["paid_cents"] == 2500
    assert candidates[0]["stage"] == 2
    assert int(str(draft["id"])) not in [c["invoice_id"] for c in candidates]
    assert current not in [c["invoice_id"] for c in candidates]


def test_run_creates_notices_and_rerun_creates_none(
    conn: sqlite3.Connection,
) -> None:
    first = issued_invoice(conn, 700, "2027-02-22")
    second = issued_invoice(conn, 6000, "2026-12-31")

    created = run_dunning(conn, ACTOR, TODAY)
    assert [(n["invoice_id"], n["stage"], n["balance_cents"]) for n in created] == [
        (second, 3, 6000),
        (first, 1, 700),
    ]
    assert [n["sent_on"] for n in created] == ["2027-03-01", "2027-03-01"]
    assert [n["customer_name"] for n in created] == ["Ada", "Ada"]

    # Idempotent: same day, and any day before the next threshold.
    assert run_dunning(conn, ACTOR, TODAY) == []
    assert run_dunning(conn, ACTOR, date(2027, 3, 5)) == []
    assert dunning_candidates(conn, TODAY) == []
    assert len(list_notices(conn)) == 2

    audits = conn.execute(
        "SELECT action, entity, detail FROM audit_log "
        "WHERE entity = 'dunning_notice' ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["entity"]) for row in audits] == [
        ("send", "dunning_notice"),
        ("send", "dunning_notice"),
    ]
    assert audits[0]["detail"] == f"invoice {second} stage 3 balance 6000"


def test_stage_progression_sends_each_stage_once(
    conn: sqlite3.Connection,
) -> None:
    invoice_id = issued_invoice(conn, 9000, "2027-01-01")

    stage1 = run_dunning(conn, ACTOR, date(2027, 1, 8))  # 7 days overdue
    assert [(n["stage"], n["sent_on"]) for n in stage1] == [(1, "2027-01-08")]
    assert run_dunning(conn, ACTOR, date(2027, 1, 30)) == []  # 29 days

    stage2 = run_dunning(conn, ACTOR, date(2027, 1, 31))  # 30 days
    assert [(n["stage"], n["sent_on"]) for n in stage2] == [(2, "2027-01-31")]

    stage3 = run_dunning(conn, ACTOR, date(2027, 3, 2))  # 60 days
    assert [(n["stage"], n["sent_on"]) for n in stage3] == [(3, "2027-03-02")]
    assert run_dunning(conn, ACTOR, date(2027, 6, 1)) == []

    notices = list_notices(conn, invoice_id=invoice_id)
    assert [n["stage"] for n in notices] == [1, 2, 3]
    assert [n["balance_cents"] for n in notices] == [9000, 9000, 9000]


def test_balance_snapshot_survives_later_payment(
    conn: sqlite3.Connection,
) -> None:
    invoice_id = issued_invoice(conn, 10000, "2027-01-30")
    created = run_dunning(conn, ACTOR, TODAY)
    assert created[0]["balance_cents"] == 10000

    record_payment(
        conn,
        ACTOR,
        invoice_id=invoice_id,
        amount_cents=10000,
        method="card",
        received_date="2027-03-02",
    )
    notices = list_notices(conn, invoice_id=invoice_id)
    assert notices[0]["balance_cents"] == 10000
    assert notices[0]["invoice_status"] == "paid"
    assert dunning_candidates(conn, date(2027, 4, 1)) == []


def test_report_counts_and_balance_by_stage(conn: sqlite3.Connection) -> None:
    assert dunning_report(conn) == {
        "stages": [
            {"stage": 1, "notices": 0, "balance_cents": 0},
            {"stage": 2, "notices": 0, "balance_cents": 0},
            {"stage": 3, "notices": 0, "balance_cents": 0},
        ],
        "total_notices": 0,
        "total_balance_chased_cents": 0,
    }

    issued_invoice(conn, 700, "2027-02-22")  # stage 1
    issued_invoice(conn, 3000, "2027-01-30")  # stage 2
    issued_invoice(conn, 6000, "2026-12-31")  # stage 3
    issued_invoice(conn, 4000, "2026-12-30")  # stage 3
    run_dunning(conn, ACTOR, TODAY)

    assert dunning_report(conn) == {
        "stages": [
            {"stage": 1, "notices": 1, "balance_cents": 700},
            {"stage": 2, "notices": 1, "balance_cents": 3000},
            {"stage": 3, "notices": 2, "balance_cents": 10000},
        ],
        "total_notices": 4,
        "total_balance_chased_cents": 13700,
    }
    assert len(list_notices(conn, stage=3)) == 2
    assert len(list_notices(conn, customer_id=1)) == 4
    assert len(list_notices(conn, customer_id=999)) == 0


def test_unique_invoice_stage_constraint(conn: sqlite3.Connection) -> None:
    invoice_id = issued_invoice(conn, 700, "2027-02-22")
    run_dunning(conn, ACTOR, TODAY)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO dunning_notices (invoice_id, customer_id, stage, "
            "sent_on, balance_cents, created_at) VALUES (?, 1, 1, "
            "'2027-03-02', 700, '2027-03-02T00:00:00Z')",
            (invoice_id,),
        )


def test_candidates_is_one_query(conn: sqlite3.Connection) -> None:
    for index in range(5):
        issued_invoice(conn, 1000 + index, "2027-01-30")
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    try:
        candidates = dunning_candidates(conn, TODAY)
    finally:
        conn.set_trace_callback(None)
    assert len(candidates) == 5
    selects = [s for s in statements if s.lstrip().upper().startswith(("SELECT", "WITH"))]
    assert len(selects) == 1


def test_invalid_inputs_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        dunning_candidates(conn, "2027-03-01")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        run_dunning(conn, "  ", TODAY)
    with pytest.raises(ValidationError):
        list_notices(conn, stage=4)
    with pytest.raises(ValidationError):
        list_notices(conn, limit=0)
    with pytest.raises(ValidationError):
        dunning_stage(True)  # type: ignore[arg-type]
