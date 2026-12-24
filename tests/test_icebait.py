"""Ice and bait: batches, expiry, FIFO sales, refunds, invoicing."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from harborlog import icebait, icebait_sales
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def _stocked(conn: sqlite3.Connection) -> None:
    icebait.create_item(
        conn,
        ACTOR,
        code="ice-5kg",
        name="Ice bag",
        kind="ice",
        unit="bag",
        price_cents=600,
        reorder_level=3,
    )
    icebait.create_item(
        conn,
        ACTOR,
        code="BAIT-SHRIMP",
        name="Shrimp tub",
        kind="bait",
        unit="tub",
        price_cents=1200,
    )
    icebait.receive_batch(
        conn,
        ACTOR,
        item_id=1,
        batch_code="b1",
        quantity=5,
        received_on="2027-01-01",
        expires_on="2027-02-01",
        cost_cents=200,
    )
    icebait.receive_batch(
        conn,
        ACTOR,
        item_id=1,
        batch_code="B2",
        quantity=10,
        received_on="2027-01-05",
        expires_on="2027-03-01",
        cost_cents=220,
    )
    icebait.receive_batch(
        conn,
        ACTOR,
        item_id=2,
        batch_code="S1",
        quantity=4,
        received_on="2027-01-01",
        expires_on="2027-01-20",
        cost_cents=500,
    )


def test_item_codes_normalised_and_unique(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    item = icebait.get_item(seeded, 1, as_of=date(2027, 1, 10))
    assert item["code"] == "ICE-5KG"
    assert item["on_hand"] == 15
    assert item["expired_units"] == 0
    assert item["low_stock"] is False
    with pytest.raises(MoorwiseError) as exc:
        icebait.create_item(
            seeded,
            ACTOR,
            code="ICE-5KG",
            name="Again",
            kind="ice",
            unit="bag",
            price_cents=1,
        )
    assert exc.value.code == "duplicate_bait_item_code"


def test_receive_batch_validation(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    with pytest.raises(MoorwiseError) as exc:
        icebait.receive_batch(
            seeded,
            ACTOR,
            item_id=1,
            batch_code="B1",
            quantity=1,
            received_on="2027-01-02",
            expires_on="2027-02-02",
        )
    assert exc.value.code == "duplicate_batch_code"
    with pytest.raises(MoorwiseError) as exc:
        icebait.receive_batch(
            seeded,
            ACTOR,
            item_id=1,
            batch_code="B9",
            quantity=1,
            received_on="2027-02-02",
            expires_on="2027-02-01",
        )
    assert exc.value.code == "batch_expires_before_received"
    icebait.set_item_status(seeded, ACTOR, 2, "discontinued")
    with pytest.raises(MoorwiseError) as exc:
        icebait.receive_batch(
            seeded,
            ACTOR,
            item_id=2,
            batch_code="S2",
            quantity=1,
            received_on="2027-01-02",
            expires_on="2027-02-02",
        )
    assert exc.value.code == "bait_item_discontinued"


def test_fifo_sale_draws_earliest_expiry_first(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    sale = icebait_sales.sell(
        seeded, ACTOR, lines=[(1, 7), (2, 2)], customer_id=1, sold_on="2027-01-10"
    )
    assert sale["total_cents"] == 7 * 600 + 2 * 1200
    assert sale["units"] == 9
    lines = sale["lines"]
    assert isinstance(lines, list)
    assert [(line["batch_code"], line["quantity"]) for line in lines] == [
        ("B1", 5),
        ("B2", 2),
        ("S1", 2),
    ]
    assert icebait.get_batch(seeded, 1)["quantity_remaining"] == 0
    assert icebait.get_batch(seeded, 2)["quantity_remaining"] == 8
    assert icebait.get_item(seeded, 1, as_of=date(2027, 1, 10))["on_hand"] == 8


def test_expired_stock_never_sells(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    # On 2027-02-02 batch B1 (5 units) is expired; only B2's 10 sell.
    with pytest.raises(MoorwiseError) as exc:
        icebait_sales.sell(seeded, ACTOR, lines=[(1, 11)], sold_on="2027-02-02")
    assert exc.value.code == "insufficient_stock"
    # Expiry date itself is still sellable.
    sale = icebait_sales.sell(seeded, ACTOR, lines=[(2, 4)], sold_on="2027-01-20")
    assert sale["total_cents"] == 4800
    item = icebait.get_item(seeded, 1, as_of=date(2027, 2, 2))
    assert item["on_hand"] == 10
    assert item["expired_units"] == 5


def test_short_line_refuses_whole_basket(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    with pytest.raises(MoorwiseError) as exc:
        icebait_sales.sell(seeded, ACTOR, lines=[(1, 2), (2, 99)], sold_on="2027-01-10")
    assert exc.value.code == "insufficient_stock"
    assert icebait_sales.list_sales(seeded) == []
    assert icebait.get_batch(seeded, 1)["quantity_remaining"] == 5


def test_expire_sweep_is_idempotent(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    result = icebait.expire_batches(seeded, ACTOR, as_of=date(2027, 2, 2))
    assert result == {"as_of": "2027-02-02", "batches_expired": 2, "units_expired": 9}
    again = icebait.expire_batches(seeded, ACTOR, as_of=date(2027, 2, 3))
    assert again["batches_expired"] == 0
    assert icebait.get_batch(seeded, 1, as_of=date(2027, 2, 2))["status"] == "expired"
    assert icebait.get_batch(seeded, 2, as_of=date(2027, 2, 2))["status"] == "active"


def test_refund_restores_batches_once(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    sale = icebait_sales.sell(seeded, ACTOR, lines=[(1, 7)], sold_on="2027-01-10")
    refunded = icebait_sales.refund_sale(seeded, ACTOR, int(sale["id"]))  # type: ignore[arg-type]
    assert refunded["status"] == "refunded"
    assert icebait.get_batch(seeded, 1)["quantity_remaining"] == 5
    assert icebait.get_batch(seeded, 2)["quantity_remaining"] == 10
    with pytest.raises(MoorwiseError) as exc:
        icebait_sales.refund_sale(seeded, ACTOR, int(sale["id"]))  # type: ignore[arg-type]
    assert exc.value.code == "sale_already_refunded"


def test_invoice_once_and_blocks_refund(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    sale = icebait_sales.sell(
        seeded, ACTOR, lines=[(1, 7), (2, 2)], customer_id=1, sold_on="2027-01-10"
    )
    invoiced = icebait_sales.invoice_sale(
        seeded,
        ACTOR,
        int(sale["id"]),
        due_date="2027-03-01",  # type: ignore[arg-type]
    )
    assert invoiced["invoice_id"] is not None
    with pytest.raises(MoorwiseError) as exc:
        icebait_sales.invoice_sale(seeded, ACTOR, int(sale["id"]), due_date="2027-03-01")  # type: ignore[arg-type]
    assert exc.value.code == "sale_already_invoiced"
    with pytest.raises(MoorwiseError) as exc:
        icebait_sales.refund_sale(seeded, ACTOR, int(sale["id"]))  # type: ignore[arg-type]
    assert exc.value.code == "sale_already_invoiced"


def test_walk_in_sale_cannot_invoice(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    sale = icebait_sales.sell(seeded, ACTOR, lines=[(1, 1)], sold_on="2027-01-10")
    with pytest.raises(MoorwiseError) as exc:
        icebait_sales.invoice_sale(seeded, ACTOR, int(sale["id"]), due_date="2027-03-01")  # type: ignore[arg-type]
    assert exc.value.code == "sale_has_no_customer"


def test_discard_writes_off_remaining(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    discarded = icebait.discard_batch(seeded, ACTOR, 3, reason="spoiled")
    assert discarded["status"] == "discarded"
    assert discarded["quantity_remaining"] == 0
    with pytest.raises(MoorwiseError) as exc:
        icebait.discard_batch(seeded, ACTOR, 3)
    assert exc.value.code == "batch_already_discarded"


def test_report_reconciles(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    icebait_sales.sell(seeded, ACTOR, lines=[(1, 7), (2, 2)], customer_id=1, sold_on="2027-01-10")
    refunded = icebait_sales.sell(seeded, ACTOR, lines=[(1, 1)], sold_on="2027-01-11")
    icebait_sales.refund_sale(seeded, ACTOR, int(refunded["id"]))  # type: ignore[arg-type]
    report = icebait_sales.bait_report(seeded, as_of=date(2027, 1, 25))
    assert report["revenue_cents"] == 6600
    assert report["refunded_cents"] == 600
    assert report["units_sold"] == 9
    assert report["on_hand_units"] == 8
    assert report["expired_units"] == 2
    assert report["expired_cost_cents"] == 1000
    assert report["expiring_soon_units"] == 0
    by_kind = report["by_kind"]
    assert isinstance(by_kind, list)
    assert [(row["kind"], row["revenue_cents"]) for row in by_kind] == [
        ("bait", 2400),
        ("ice", 4200),
    ]


def test_price_snapshot_survives_repricing(seeded: sqlite3.Connection) -> None:
    _stocked(seeded)
    sale = icebait_sales.sell(seeded, ACTOR, lines=[(1, 2)], sold_on="2027-01-10")
    icebait.set_price(seeded, ACTOR, 1, 900)
    assert icebait_sales.get_sale(seeded, int(sale["id"]))["total_cents"] == 1200  # type: ignore[arg-type]
