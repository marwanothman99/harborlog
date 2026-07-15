"""Grade round 34: shared guards, transition binders, sentinel lists.

The extraction must preserve every error code, message and audit
detail the per-family copies produced, so these tests pin those
strings at the shared helpers and through representative families.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from moorwise import (
    bikehire,
    jobs_common,
    lockers,
    sailrepair,
    storage_catalog,
    store,
    validate,
    window_common,
)
from moorwise.errors import StateError, ValidationError

ACTOR = "test-operator"


def test_require_int_and_cents_refusals() -> None:
    assert validate.require_int(7, "count") == 7
    for bad in (True, 1.5, "7"):
        with pytest.raises(ValidationError) as exc:
            validate.require_int(bad, "count")  # type: ignore[arg-type]
        assert exc.value.code == "invalid_integer"
        assert exc.value.message == "count must be an integer"
    assert validate.require_cents(0, "price_cents") == 0
    with pytest.raises(ValidationError) as exc:
        validate.require_cents(-1, "price_cents")
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        validate.require_cents(0, "price_cents", positive=True)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        validate.require_cents(True, "price_cents")
    assert exc.value.code == "invalid_integer"


def test_require_int_between_and_fuel_percent() -> None:
    assert validate.require_int_between(90, "direction_deg", 0, 359, "invalid_direction") == 90
    with pytest.raises(ValidationError) as exc:
        validate.require_int_between(360, "direction_deg", 0, 359, "invalid_direction")
    assert exc.value.code == "invalid_direction"
    assert exc.value.message == "direction_deg must be between 0 and 359"
    with pytest.raises(ValidationError) as exc:
        validate.require_int_between(True, "direction_deg", 0, 359, "invalid_direction")
    assert exc.value.code == "invalid_integer"
    assert validate.require_fuel_percent(100, "fuel_percent") == 100
    for bad in (-1, 101, True):
        with pytest.raises(ValidationError) as exc:
            validate.require_fuel_percent(bad, "fuel_percent")
        assert exc.value.code == "invalid_fuel_percent"
        assert exc.value.message == "fuel_percent must be a whole percent between 0 and 100"


def test_require_day_today_and_coerce_day() -> None:
    day = date(2027, 3, 1)
    assert validate.require_day(day, "on") == day
    with pytest.raises(ValidationError) as exc:
        validate.require_day(datetime(2027, 3, 1, 9, 0), "on")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"
    assert exc.value.message == "on must be a date"
    with pytest.raises(ValidationError) as exc:
        validate.require_day("2027-03-01", "today", iso_hint=True)  # type: ignore[arg-type]
    assert exc.value.message == "today must be a date (YYYY-MM-DD)"
    assert validate.require_today(day) == day
    assert validate.require_today() == date.today()
    with pytest.raises(ValidationError) as exc:
        validate.require_today(datetime(2027, 3, 1), "on")  # type: ignore[arg-type]
    assert exc.value.message == "on must be a date (YYYY-MM-DD)"
    assert validate.coerce_day(None, "on") == date.today()
    assert validate.coerce_day("2027-03-01", "on") == day
    assert validate.coerce_day(day, "on") == day
    with pytest.raises(ValidationError) as exc:
        validate.coerce_day(datetime(2027, 3, 1, 9, 0), "on")
    assert exc.value.message == "on must be a date, not a datetime"
    with pytest.raises(ValidationError) as exc:
        validate.coerce_day("01/03/2027", "on")
    assert exc.value.code == "invalid_date"


def test_jobs_common_reexports_validate_guards() -> None:
    assert jobs_common.require_today is validate.require_today
    assert jobs_common.require_cents is validate.require_cents
    assert window_common.list_filtered is store.list_filtered
    assert storage_catalog.list_bookings is store.list_filtered


def test_list_filtered_sentinels_choices_and_limit(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE widgets (id INTEGER PRIMARY KEY, kind TEXT, owner_id INTEGER)")
    conn.executemany(
        "INSERT INTO widgets (kind, owner_id) VALUES (?, ?)",
        [("a", 1), ("b", 1), ("a", 2)],
    )
    select = "SELECT * FROM widgets"
    rows = store.list_filtered(conn, select, [("kind", ""), ("owner_id", 0)], "id", 500)
    assert [row["id"] for row in rows] == [1, 2, 3]
    rows = store.list_filtered(conn, select, [("kind", "a"), ("owner_id", 1)], "id DESC", 1)
    assert [row["id"] for row in rows] == [1]
    rows = store.list_filtered(conn, select, [("kind", "a")], "id", None)
    assert [row["id"] for row in rows] == [1, 3]
    # The limit is refused before an unknown choice, as before.
    with pytest.raises(ValidationError) as exc:
        store.list_filtered(
            conn, select, [("kind", "z")], "id", 0, choices=(("z", "kind", ("a", "b")),)
        )
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        store.list_filtered(
            conn, select, [("kind", "z")], "id", 500, choices=(("z", "kind", ("a", "b")),)
        )
    assert exc.value.code == "invalid_choice"
    assert exc.value.message == "kind must be one of: a, b"


def test_job_transitions_binder_through_sailrepair(seeded: sqlite3.Connection) -> None:
    job = sailrepair.create_job(
        seeded,
        ACTOR,
        customer_id=1,
        sail_type="mainsail",
        received_on="2027-03-01",
        quote_cents=10000,
    )
    job_id = int(job["id"])  # type: ignore[arg-type]
    with pytest.raises(StateError) as exc:
        sailrepair.collect_job(seeded, ACTOR, job_id)
    assert exc.value.code == "invalid_sail_job_transition"
    assert sailrepair.start_job(seeded, ACTOR, job_id)["status"] == "in_progress"
    ready = sailrepair.complete_job(seeded, ACTOR, job_id, final_cents=12000)
    assert ready["status"] == "ready"
    assert ready["final_cents"] == 12000
    assert sailrepair.collect_job(seeded, ACTOR, job_id)["status"] == "collected"
    details = [
        row[0]
        for row in seeded.execute(
            "SELECT detail FROM audit_log WHERE entity = 'sail_job' ORDER BY id"
        )
    ]
    assert details[-3:] == ["", "final 12000 cents (quote 10000 cents)", ""]


def test_storage_transitions_binder_through_lockers(seeded: sqlite3.Connection) -> None:
    locker = lockers.create_locker(
        seeded, ACTOR, code="L1", kind="locker", size_label="M", monthly_cents=3000
    )
    rental = lockers.rent_locker(
        seeded,
        ACTOR,
        locker_id=int(locker["id"]),  # type: ignore[arg-type]
        customer_id=1,
        starts_on="2027-03-01",
        ends_on="2027-06-01",
    )
    rental_id = int(rental["id"])  # type: ignore[arg-type]
    assert lockers.end_rental(seeded, ACTOR, rental_id)["status"] == "ended"
    with pytest.raises(StateError) as exc:
        lockers.cancel_rental(seeded, ACTOR, rental_id)
    assert exc.value.code == "invalid_rental_transition"
    assert exc.value.message == f"rental {rental_id} is ended; cannot become cancelled"


def test_manual_status_derives_out_refusal(seeded: sqlite3.Connection) -> None:
    bike = bikehire.create_bike(seeded, ACTOR, code="BIKE-1", kind="city", hourly_cents=500)
    bike_id = int(bike["id"])  # type: ignore[arg-type]
    assert bikehire.set_bike_status(seeded, ACTOR, bike_id, "maintenance")["status"] == (
        "maintenance"
    )
    bikehire.set_bike_status(seeded, ACTOR, bike_id, "available")
    bikehire.hire_bike(seeded, ACTOR, bike_id=bike_id, customer_id=1, hired_at="2027-03-01T09:00")
    with pytest.raises(StateError) as exc:
        bikehire.set_bike_status(seeded, ACTOR, bike_id, "maintenance")
    assert exc.value.code == "bike_hired"
    assert exc.value.message == "bike BIKE-1 is out on hire; return or lose the hire first"
    with pytest.raises(ValidationError) as exc:
        bikehire.set_bike_status(seeded, ACTOR, bike_id, "hired")
    assert exc.value.code == "invalid_choice"
