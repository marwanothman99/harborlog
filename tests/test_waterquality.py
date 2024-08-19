import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import NotFoundError, ValidationError
from moorwise.store import connect
from moorwise.waterquality import (
    SCHEMA_SQL,
    alerts,
    compliance,
    get_sample,
    list_samples,
    monthly_report,
    record_sample,
)

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def record(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "sampled_at": "2027-03-01T09:00",
        "location": "north dock",
        "ph_x100": 720,
        "dissolved_oxygen_x10": 80,
        "turbidity_ntu_x10": 12,
        "ecoli_cfu": 120,
        "temperature_c_x10": 145,
    }
    fields.update(overrides)
    return record_sample(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_record_and_get(conn: sqlite3.Connection) -> None:
    sample = record(conn, location="  north dock  ")
    assert sample["id"] == 1
    assert sample["sampled_at"] == "2027-03-01T09:00"
    assert sample["location"] == "north dock"
    assert sample["ph_x100"] == 720
    assert sample["compliance"] == {
        "ph_ok": True,
        "dissolved_oxygen_ok": True,
        "ecoli_ok": True,
        "compliant": True,
        "violations": [],
    }
    assert get_sample(conn, 1) == sample
    with pytest.raises(NotFoundError) as exc:
        get_sample(conn, 99)
    assert exc.value.code == "water_sample_not_found"


def test_record_validation(conn: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"sampled_at": "2027-03-01 09:00"}, "invalid_datetime"),
        ({"location": "   "}, "blank_field"),
        ({"ph_x100": -1}, "invalid_ph"),
        ({"ph_x100": 1401}, "invalid_ph"),
        ({"ph_x100": True}, "invalid_integer"),
        ({"dissolved_oxygen_x10": -1}, "negative_value"),
        ({"turbidity_ntu_x10": -5}, "negative_value"),
        ({"ecoli_cfu": -1}, "negative_value"),
        ({"temperature_c_x10": 601}, "invalid_temperature"),
        ({"temperature_c_x10": -601}, "invalid_temperature"),
    ]
    for overrides, code in cases:
        with pytest.raises(ValidationError) as exc:
            record(conn, **overrides)
        assert exc.value.code == code, overrides
    assert list_samples(conn) == []


def test_compliance_boundaries() -> None:
    def flags(ph: int, oxygen: int, ecoli: int) -> dict[str, object]:
        return compliance({"ph_x100": ph, "dissolved_oxygen_x10": oxygen, "ecoli_cfu": ecoli})

    # Every boundary value itself passes.
    assert flags(650, 50, 500)["compliant"] is True
    assert flags(850, 50, 500)["compliant"] is True
    # One step past each boundary fails, naming only that measure.
    assert flags(649, 80, 100)["violations"] == ["ph_out_of_range"]
    assert flags(851, 80, 100)["violations"] == ["ph_out_of_range"]
    assert flags(720, 49, 100)["violations"] == ["dissolved_oxygen_low"]
    assert flags(720, 80, 501)["violations"] == ["ecoli_high"]
    worst = flags(900, 40, 900)
    assert worst["compliant"] is False
    assert worst["violations"] == [
        "ph_out_of_range",
        "dissolved_oxygen_low",
        "ecoli_high",
    ]


def test_list_samples_filters(conn: sqlite3.Connection) -> None:
    record(conn, sampled_at="2027-03-01T09:00", location="north dock")
    record(conn, sampled_at="2027-03-02T09:00", location="fuel dock", ecoli_cfu=900)
    record(conn, sampled_at="2027-03-03T09:00", location="north dock")
    assert [row["id"] for row in list_samples(conn)] == [1, 2, 3]
    assert [row["id"] for row in list_samples(conn, location="north dock")] == [1, 3]
    bounded = list_samples(conn, from_at="2027-03-02T09:00", to_at="2027-03-03T09:00")
    assert [row["id"] for row in bounded] == [2, 3]
    assert bounded[0]["compliance"]["compliant"] is False  # type: ignore[index]
    assert [row["id"] for row in list_samples(conn, limit=2)] == [1, 2]
    with pytest.raises(ValidationError) as exc:
        list_samples(conn, from_at="2027-03-03T09:00", to_at="2027-03-01T09:00")
    assert exc.value.code == "invalid_interval"


def seed_march(conn: sqlite3.Connection) -> None:
    record(
        conn,
        sampled_at="2027-03-01T09:00",
        location="north dock",
        ph_x100=700,
        dissolved_oxygen_x10=80,
        turbidity_ntu_x10=10,
        ecoli_cfu=100,
        temperature_c_x10=150,
    )
    record(
        conn,
        sampled_at="2027-03-08T09:00",
        location="north dock",
        ph_x100=800,
        dissolved_oxygen_x10=60,
        turbidity_ntu_x10=20,
        ecoli_cfu=300,
        temperature_c_x10=170,
    )
    record(
        conn,
        sampled_at="2027-03-15T09:00",
        location="fuel dock",
        ph_x100=900,
        dissolved_oxygen_x10=40,
        turbidity_ntu_x10=35,
        ecoli_cfu=900,
        temperature_c_x10=200,
    )
    # A different month must not leak into the March figures.
    record(conn, sampled_at="2027-04-01T09:00", ph_x100=700)


def test_monthly_report_exact(conn: sqlite3.Connection) -> None:
    seed_march(conn)
    report = monthly_report(conn, "2027-03")
    assert report == {
        "month": "2027-03",
        "sample_count": 3,
        # (700 + 800 + 900) / 3, (80 + 60 + 40) / 3 exactly.
        "average_ph_x100": 800,
        "average_dissolved_oxygen_x10": 60,
        # 65 / 3 = 21.67 rounds half up to 22.
        "average_turbidity_ntu_x10": 22,
        # 1300 / 3 = 433.33 rounds down to 433.
        "average_ecoli_cfu": 433,
        # 520 / 3 = 173.33 rounds down to 173.
        "average_temperature_c_x10": 173,
        "compliant_count": 2,
        "noncompliant_count": 1,
        # 2 of 3 floored to basis points.
        "compliant_basis_points": 6666,
        "by_location": [
            {
                "location": "fuel dock",
                "sample_count": 1,
                "compliant_count": 0,
                "compliant_basis_points": 0,
            },
            {
                "location": "north dock",
                "sample_count": 2,
                "compliant_count": 2,
                "compliant_basis_points": 10000,
            },
        ],
    }


def test_monthly_report_empty_and_half_up(conn: sqlite3.Connection) -> None:
    empty = monthly_report(conn, "2027-03")
    assert empty["sample_count"] == 0
    assert empty["average_ph_x100"] is None
    assert empty["average_ecoli_cfu"] is None
    assert empty["compliant_count"] == 0
    assert empty["compliant_basis_points"] is None
    assert empty["by_location"] == []
    # 25 / 2 = 12.5 averages to 13; -25 / 2 averages to -13.
    record(conn, sampled_at="2027-05-01T09:00", turbidity_ntu_x10=10, temperature_c_x10=-10)
    record(conn, sampled_at="2027-05-02T09:00", turbidity_ntu_x10=15, temperature_c_x10=-15)
    may = monthly_report(conn, "2027-05")
    assert may["average_turbidity_ntu_x10"] == 13
    assert may["average_temperature_c_x10"] == -13
    assert may["compliant_basis_points"] == 10000
    with pytest.raises(ValidationError) as exc:
        monthly_report(conn, "2027-3")
    assert exc.value.code == "invalid_month"


def test_alerts_latest_noncompliant(conn: sqlite3.Connection) -> None:
    record(conn, sampled_at="2027-03-01T09:00", ecoli_cfu=900)
    record(conn, sampled_at="2027-03-02T09:00")  # compliant: never an alert
    record(conn, sampled_at="2027-03-03T09:00", ph_x100=600, dissolved_oxygen_x10=30)
    record(conn, sampled_at="2027-03-04T09:00", ecoli_cfu=501)
    found = alerts(conn)
    assert [row["id"] for row in found] == [4, 3, 1]
    assert found[0]["compliance"]["violations"] == ["ecoli_high"]  # type: ignore[index]
    assert found[1]["compliance"]["violations"] == [  # type: ignore[index]
        "ph_out_of_range",
        "dissolved_oxygen_low",
    ]
    assert [row["id"] for row in alerts(conn, limit=2)] == [4, 3]
    with pytest.raises(ValidationError) as exc:
        alerts(conn, limit=0)
    assert exc.value.code == "not_positive"


def test_audit_trail(conn: sqlite3.Connection) -> None:
    record(conn)
    record(conn, sampled_at="2027-03-02T09:00", location="fuel dock", ecoli_cfu=900)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "record", "water_sample", 1, "2027-03-01T09:00 north dock compliant"),
        (ACTOR, "record", "water_sample", 2, "2027-03-02T09:00 fuel dock noncompliant"),
    ]
