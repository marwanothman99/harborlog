import sqlite3

import pytest

from harborlog.billing import record_meter_reading
from harborlog.errors import StateError
from harborlog.utility_billing import bill_berth_utilities, unbilled_consumption
from tests.conftest import ACTOR


def test_bill_utilities_exact(seeded: sqlite3.Connection) -> None:
    record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="electricity", reading=1000, reading_date="2027-01-01"
    )
    record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="electricity", reading=1040, reading_date="2027-02-01"
    )
    record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="water", reading=50, reading_date="2027-01-01"
    )
    record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="water", reading=53, reading_date="2027-02-01"
    )
    result = bill_berth_utilities(seeded, ACTOR, berth_id=1, customer_id=1, due_date="2027-02-15")
    invoice = result["invoice"]
    assert isinstance(invoice, dict)
    # 40 kWh * 38 + 3 m3 * 210 = 1520 + 630
    assert invoice["total_cents"] == 2150
    skipped = result["skipped_readings"]
    assert isinstance(skipped, list) and len(skipped) == 2
    assert unbilled_consumption(seeded, 1)[0]["consumption"] is None
    with pytest.raises(StateError) as exc:
        bill_berth_utilities(seeded, ACTOR, berth_id=1, customer_id=1, due_date="2027-03-15")
    assert exc.value.code == "nothing_to_bill"
