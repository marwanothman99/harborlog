import json
import sqlite3
from pathlib import Path

import pytest

from moorwise import ski_jumping
from moorwise.cli import main
from moorwise.errors import MoorwiseError
from tests.conftest import ACTOR


def make_hill(conn: sqlite3.Connection, code: str = "SKJ1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "code": code,
        "name": "Harbour ski jumping hill",
        "kind": "snow",
        "hill_size": "large",
        "capacity": 48,
        "hill_size_m": 140,
        "k_point_m": 120,
        "inrun_length_m": 100,
        "outrun_length_m": 85,
        "spectator_seats": 30000,
        "changing_rooms": 12,
        "floodlit": True,
        "judge_tower": True,
        "wind_measurement": True,
        "scoreboard": True,
        "chairlift": True,
        "snowmaking": True,
        "inrun_refrigeration": True,
        "ski_pairs": 48,
        "helmet_sets": 48,
        "suit_sets": 48,
        "glove_sets": 48,
        "boot_sets": 48,
        "hourly_cents": 9000,
        "deposit_cents": 20000,
        "ski_cents": 2200,
        "helmet_cents": 500,
        "suit_cents": 1300,
        "glove_cents": 300,
        "boot_cents": 600,
    }
    args.update(over)
    return ski_jumping.create_hill(conn, ACTOR, **args)  # type: ignore[arg-type]


def make_normal(conn: sqlite3.Connection, code: str = "SKJ2", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "matting",
        "hill_size": "normal",
        "capacity": 32,
        "hill_size_m": 100,
        "k_point_m": 90,
        "inrun_length_m": 80,
        "outrun_length_m": 70,
        "spectator_seats": 4000,
        "changing_rooms": 6,
        "chairlift": False,
        "snowmaking": False,
        "inrun_refrigeration": False,
        "ski_pairs": 32,
        "helmet_sets": 32,
        "suit_sets": 32,
        "glove_sets": 32,
        "boot_sets": 32,
    }
    args.update(over)
    return make_hill(conn, code=code, **args)


def make_training(
    conn: sqlite3.Connection, code: str = "SKJ3", **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "matting",
        "hill_size": "training",
        "capacity": 16,
        "hill_size_m": 60,
        "k_point_m": 50,
        "inrun_length_m": 55,
        "outrun_length_m": 50,
        "spectator_seats": 0,
        "changing_rooms": 2,
        "floodlit": False,
        "judge_tower": False,
        "wind_measurement": False,
        "scoreboard": False,
        "chairlift": False,
        "snowmaking": False,
        "inrun_refrigeration": False,
        "ski_pairs": 16,
        "helmet_sets": 16,
        "suit_sets": 16,
        "glove_sets": 16,
        "boot_sets": 16,
    }
    args.update(over)
    return make_hill(conn, code=code, **args)


def make_flying(conn: sqlite3.Connection, code: str = "SKJ4", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "hill_size": "flying",
        "capacity": 64,
        "hill_size_m": 225,
        "k_point_m": 200,
        "inrun_length_m": 130,
        "outrun_length_m": 115,
        "ski_pairs": 64,
        "helmet_sets": 64,
        "suit_sets": 64,
        "glove_sets": 64,
        "boot_sets": 64,
    }
    args.update(over)
    return make_hill(conn, code=code, **args)


def book(
    conn: sqlite3.Connection,
    starts: str = "2027-03-01T17:00",
    ends_at: str = "2027-03-01T19:00",
    **over: object,
) -> dict[str, object]:
    args: dict[str, object] = {
        "hill_id": 1,
        "customer_id": 1,
        "starts_at": starts,
        "ends_at": ends_at,
        "jumpers": 24,
        "format": "individual",
        "purpose": "competition",
        "division": "men",
        "level": "all-levels",
        "coach": "",
        "referee": "Rob Referee",
        "judge": "Jay Judge",
        "technical_delegate": "",
        "youngest_age": 0,
        "rounds": 2,
        "gate_number": 20,
        "wind_compensation": True,
        "inrun_prepared": True,
        "wind_knots": 0,
        "skis_used": 24,
        "helmets_used": 24,
        "suits_used": 24,
        "gloves_used": 24,
        "boots_used": 24,
    }
    args.update(over)
    return ski_jumping.book_hill(conn, ACTOR, **args)  # type: ignore[arg-type]


def refused(conn: sqlite3.Connection, code: str, **over: object) -> None:
    with pytest.raises(MoorwiseError) as exc:
        book(conn, **over)
    assert exc.value.code == code


def test_hill_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    hill = make_hill(seeded)
    assert hill["kind"] == "snow"
    assert hill["hill_size"] == "large"
    assert hill["k_point_m"] == 120
    assert ski_jumping.get_hill(seeded, 1)["code"] == "SKJ1"
    make_normal(seeded)
    assert [h["code"] for h in ski_jumping.list_hills(seeded, kind="matting")] == ["SKJ2"]
    with pytest.raises(MoorwiseError) as exc:
        make_hill(seeded)
    assert exc.value.code == "duplicate_ski_jumping_code"


def test_hill_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"k_point_m": 140}, "invalid_ski_jumping_k_point_m"),
        ({"judge_tower": False}, "ski_jumping_hill_needs_judge_tower"),
        ({"chairlift": False}, "ski_jumping_hill_needs_chairlift"),
        ({"wind_measurement": False}, "ski_jumping_hill_needs_wind_measurement"),
        ({"capacity": 31}, "invalid_ski_jumping_capacity"),
        ({"hill_size_m": 109}, "invalid_ski_jumping_hill_size_m"),
        ({"k_point_m": 99}, "invalid_ski_jumping_k_point_m"),
        ({"inrun_length_m": 89}, "invalid_ski_jumping_inrun_length_m"),
        ({"outrun_length_m": 69}, "invalid_ski_jumping_outrun_length_m"),
        ({"spectator_seats": 30001}, "invalid_ski_jumping_spectator_seats"),
        ({"changing_rooms": 13}, "invalid_ski_jumping_changing_rooms"),
        ({"ski_pairs": 49}, "invalid_ski_jumping_ski_pairs"),
    ]
    for over, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_hill(seeded, **over)
        assert exc.value.code == code, over
    with pytest.raises(MoorwiseError) as exc:
        make_flying(seeded, kind="matting", snowmaking=False)
    assert exc.value.code == "ski_jumping_matting_not_flying"
    with pytest.raises(MoorwiseError) as exc:
        make_normal(seeded, snowmaking=True)
    assert exc.value.code == "ski_jumping_snowmaking_needs_snow"
    with pytest.raises(MoorwiseError) as exc:
        make_training(seeded, scoreboard=True)
    assert exc.value.code == "ski_jumping_scoreboard_needs_wind_measurement"
    assert ski_jumping.list_hills(seeded) == []
    training = make_training(seeded)
    assert training["judge_tower"] == 0
    assert training["wind_measurement"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_hill(seeded)
    refused(seeded, "ski_jumping_technique_not_competitive", format="technique-practice")
    refused(seeded, "ski_jumping_mixed_team_division", format="mixed-team")
    refused(seeded, "ski_jumping_coaching_needs_coach", purpose="coaching", referee="", judge="")
    refused(seeded, "ski_jumping_advanced_needs_coach", level="advanced")
    refused(seeded, "ski_jumping_competition_needs_referee", referee="")
    refused(seeded, "ski_jumping_competition_needs_judge", judge="")
    refused(seeded, "ski_jumping_championship_needs_technical_delegate", purpose="championship")
    refused(
        seeded,
        "ski_jumping_judge_is_referee",
        purpose="championship",
        technical_delegate="Tess Delegate",
        judge="rob referee",
    )
    refused(
        seeded,
        "ski_jumping_technical_delegate_is_referee",
        purpose="championship",
        technical_delegate="Rob Referee",
    )
    refused(
        seeded,
        "ski_jumping_technical_delegate_is_judge",
        purpose="championship",
        technical_delegate="Jay Judge",
    )
    refused(
        seeded,
        "ski_jumping_beginner_championship",
        purpose="championship",
        technical_delegate="Tess Delegate",
        level="beginner",
    )
    refused(seeded, "invalid_ski_jumping_players", jumpers=61)
    refused(
        seeded,
        "invalid_ski_jumping_players",
        format="technique-practice",
        purpose="practice",
        referee="",
        judge="",
        jumpers=33,
        skis_used=20,
    )
    refused(seeded, "invalid_ski_jumping_jumpers", format="team", jumpers=22)
    refused(
        seeded, "invalid_ski_jumping_jumpers", format="mixed-team", division="mixed", jumpers=22
    )
    refused(seeded, "ski_jumping_too_young", youngest_age=9)
    refused(seeded, "ski_jumping_junior_needs_coach", youngest_age=14)
    refused(
        seeded,
        "ski_jumping_junior_division_age",
        division="junior",
        youngest_age=18,
        coach="Cal Coach",
    )
    refused(seeded, "ski_jumping_masters_division_age", division="masters", youngest_age=30)
    refused(seeded, "invalid_ski_jumping_rounds", rounds=1)
    refused(
        seeded,
        "invalid_ski_jumping_rounds",
        format="technique-practice",
        purpose="practice",
        referee="",
        judge="",
        rounds=4,
    )
    refused(seeded, "invalid_ski_jumping_gate_number", gate_number=0)
    refused(seeded, "invalid_ski_jumping_gate_number", level="beginner", gate_number=21)
    refused(
        seeded,
        "invalid_ski_jumping_gate_number",
        division="junior",
        youngest_age=15,
        coach="Cal Coach",
        gate_number=26,
    )
    refused(
        seeded,
        "invalid_ski_jumping_gate_number",
        purpose="championship",
        technical_delegate="Tess Delegate",
        gate_number=9,
    )
    refused(
        seeded,
        "ski_jumping_competition_needs_wind_compensation",
        wind_compensation=False,
    )
    refused(seeded, "ski_jumping_competition_needs_prepared_inrun", inrun_prepared=False)
    refused(seeded, "invalid_ski_jumping_skis_used", skis_used=25)
    refused(seeded, "ski_jumping_competition_needs_skis", skis_used=23)
    refused(seeded, "ski_jumping_competition_needs_helmets", helmets_used=23)
    refused(seeded, "ski_jumping_competition_needs_suits", suits_used=23)
    refused(seeded, "ski_jumping_competition_needs_gloves", gloves_used=23)
    refused(seeded, "ski_jumping_competition_needs_boots", boots_used=23)
    refused(
        seeded,
        "ski_jumping_junior_needs_helmets",
        format="technique-practice",
        purpose="practice",
        referee="",
        judge="",
        coach="Cal Coach",
        youngest_age=14,
        jumpers=12,
        skis_used=12,
        helmets_used=11,
        suits_used=0,
        gloves_used=0,
        boots_used=0,
    )
    # Window too short for two rounds of 24 jumpers plus breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "ski_jumping_window_too_short"
    assert ski_jumping.list_bookings(seeded) == []


def test_booking_hill_gates(seeded: sqlite3.Connection) -> None:
    make_hill(seeded)
    make_normal(seeded)
    make_training(seeded, judge_tower=True, wind_measurement=True, scoreboard=True, floodlit=True)
    refused(
        seeded,
        "ski_jumping_team_needs_full_hill",
        hill_id=3,
        format="team",
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
    )
    refused(
        seeded,
        "ski_jumping_team_needs_full_hill",
        hill_id=3,
        format="mixed-team",
        division="mixed",
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
    )
    refused(
        seeded,
        "ski_jumping_technique_needs_small_hill",
        format="technique-practice",
        purpose="practice",
        referee="",
        judge="",
        jumpers=12,
        skis_used=12,
        helmets_used=12,
        suits_used=0,
        gloves_used=0,
        boots_used=0,
    )
    refused(
        seeded,
        "ski_jumping_championship_needs_big_hill",
        hill_id=2,
        purpose="championship",
        technical_delegate="Tess Delegate",
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
    )
    make_hill(seeded, code="SKJ5", kind="matting", snowmaking=False)
    refused(
        seeded,
        "ski_jumping_championship_needs_snow",
        hill_id=4,
        purpose="championship",
        technical_delegate="Tess Delegate",
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
    )
    flying = make_flying(seeded)
    assert flying["hill_size"] == "flying"
    refused(
        seeded,
        "ski_jumping_junior_not_flying",
        hill_id=5,
        division="junior",
        youngest_age=15,
        coach="Cal Coach",
    )
    refused(seeded, "ski_jumping_beginner_not_flying", hill_id=5, level="beginner")
    refused(seeded, "ski_jumping_wind_too_strong", hill_id=5, wind_knots=13)
    refused(seeded, "ski_jumping_wind_too_strong", wind_knots=16)
    make_training(seeded, code="SKJ6")
    refused(
        seeded,
        "ski_jumping_competition_needs_judge_tower",
        hill_id=6,
        jumpers=12,
        skis_used=12,
        helmets_used=12,
        suits_used=12,
        gloves_used=12,
        boots_used=12,
    )
    make_training(seeded, code="SKJ7", judge_tower=True)
    refused(
        seeded,
        "ski_jumping_competition_needs_wind_measurement",
        hill_id=7,
        jumpers=12,
        skis_used=12,
        helmets_used=12,
        suits_used=12,
        gloves_used=12,
        boots_used=12,
    )
    make_training(seeded, code="SKJ8", judge_tower=True, wind_measurement=True)
    refused(
        seeded,
        "ski_jumping_competition_needs_scoreboard",
        hill_id=8,
        jumpers=12,
        skis_used=12,
        helmets_used=12,
        suits_used=12,
        gloves_used=12,
        boots_used=12,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:00",
            hill_id=6,
            format="technique-practice",
            purpose="practice",
            referee="",
            judge="",
            jumpers=12,
            skis_used=12,
            helmets_used=12,
            suits_used=0,
            gloves_used=0,
            boots_used=0,
        )
    assert exc.value.code == "ski_jumping_hill_not_floodlit"
    make_hill(seeded, code="SKJ11", ski_pairs=23)
    refused(seeded, "ski_jumping_skis_exceed_hill", hill_id=9)
    refused(
        seeded,
        "ski_jumping_hill_too_small",
        hill_id=6,
        format="technique-practice",
        purpose="practice",
        referee="",
        judge="",
        jumpers=32,
        skis_used=16,
        helmets_used=16,
        suits_used=0,
        gloves_used=0,
        boots_used=0,
    )
    assert ski_jumping.list_bookings(seeded) == []

    first = book(
        seeded,
        hill_id=2,
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
        wind_knots=20,
    )
    assert first["wind_knots"] == 20
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:00",
            hill_id=2,
            jumpers=16,
            skis_used=16,
            helmets_used=16,
            suits_used=16,
            gloves_used=16,
            boots_used=16,
        )
    assert exc.value.code == "ski_jumping_hill_occupied"
    second = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T21:00",
        hill_id=2,
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
    )
    assert second["id"] == 2


def test_championship_chairlift_gate(seeded: sqlite3.Connection) -> None:
    # A large hill always carries a chairlift, so the championship
    # chairlift fitting is exercised on a normal snow hill that the
    # championship gate refuses first; assert that ordering holds.
    make_normal(seeded, kind="snow", snowmaking=True)
    refused(
        seeded,
        "ski_jumping_championship_needs_big_hill",
        purpose="championship",
        technical_delegate="Tess Delegate",
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
    )


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_hill(seeded)
    booking = book(seeded)
    assert booking["ski_cents"] == 2200
    assert booking["boot_cents"] == 600
    ski_jumping.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = ski_jumping.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2 hours at 9000, 24 skis at 2200, 24 helmets at 500, 24 suits
    # at 1300, 24 gloves at 300 and 24 boots at 600.
    assert invoice["total_cents"] == 18000 + 52800 + 12000 + 31200 + 7200 + 14400
    with pytest.raises(MoorwiseError) as exc:
        ski_jumping.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "ski_jumping_booking_already_invoiced"
    ski_jumping.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = ski_jumping.ski_jumping_report(seeded)
    assert report["hills"] == 1
    assert report["hills_by_kind"] == {"snow": 1, "matting": 0}
    assert report["hills_by_hill_size"] == {
        "flying": 0,
        "large": 1,
        "normal": 0,
        "training": 0,
    }
    assert report["judge_tower_hills"] == 1
    assert report["wind_measurement_hills"] == 1
    assert report["chairlift_hills"] == 1
    assert report["snowmaking_hills"] == 1
    assert report["inrun_refrigeration_hills"] == 1
    assert report["spectator_seats"] == 30000
    assert report["ski_pairs"] == 48
    assert report["hill_size_m"] == 140
    assert report["k_point_m"] == 120
    assert report["inrun_length_m"] == 100
    assert report["outrun_length_m"] == 85
    assert report["wind_knots"] == 0
    assert report["jumpers"] == 24
    assert report["rounds"] == 2
    assert report["gate_number"] == 20
    assert report["skis_used"] == 24
    assert report["bookings_by_format"] == {
        "individual": 1,
        "team": 0,
        "mixed-team": 0,
        "technique-practice": 0,
    }
    assert report["deposits_forfeited_cents"] == 20000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_hill(seeded)
    make_training(seeded)
    book(seeded)
    ski_jumping.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        ski_jumping.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "ski_jumping_deposit_forfeit_needs_completed"
    ski_jumping.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        ski_jumping.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "ski_jumping_deposit_already_settled"
    practice = ski_jumping.book_hill(
        seeded,
        ACTOR,
        hill_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        jumpers=12,
        format="technique-practice",
        purpose="practice",
        gate_number=15,
        skis_used=12,
        helmets_used=12,
    )
    assert practice["id"] == 2
    ski_jumping.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = ski_jumping.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 9000 + 12 * 2200 + 12 * 500


def test_championship_team_and_flying(seeded: sqlite3.Connection) -> None:
    make_hill(seeded)
    make_flying(seeded)
    championship = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:30",
        format="mixed-team",
        purpose="championship",
        division="mixed",
        level="advanced",
        coach="Cal Coach",
        technical_delegate="Tess Delegate",
        gate_number=25,
        wind_knots=10,
    )
    assert championship["format"] == "mixed-team"
    flying = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:00",
        hill_id=2,
        division="women",
        jumpers=20,
        skis_used=20,
        helmets_used=20,
        suits_used=20,
        gloves_used=20,
        boots_used=20,
        wind_knots=12,
    )
    assert flying["wind_knots"] == 12
    team = book(
        seeded,
        "2027-03-01T20:00",
        "2027-03-01T21:30",
        hill_id=2,
        format="team",
        division="masters",
        youngest_age=35,
        jumpers=16,
        skis_used=16,
        helmets_used=16,
        suits_used=16,
        gloves_used=16,
        boots_used=16,
    )
    assert team["division"] == "masters"


def test_hill_status_guard(seeded: sqlite3.Connection) -> None:
    make_hill(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        ski_jumping.set_hill_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "ski_jumping_hill_has_future_bookings"
    ski_jumping.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert ski_jumping.set_hill_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "ski_jumping_hill_not_available"


def test_cli_flags_are_forwarded(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "ski-jumping.db")

    def run(*argv: str) -> dict[str, object]:
        assert main(["--db", db, "--json", *argv]) == 0
        return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]

    run("init")
    run("customer", "add", "--name", "Ada", "--email", "ada@example.com")
    hill = run(
        "ski-jumping",
        "add-hill",
        "--code",
        "SKJ9",
        "--name",
        "CLI ski jumping hill",
        "--kind",
        "snow",
        "--hill-size",
        "normal",
        "--capacity",
        "36",
        "--hill-size-m",
        "105",
        "--k-point-m",
        "95",
        "--inrun-length-m",
        "85",
        "--outrun-length-m",
        "75",
        "--spectator-seats",
        "5000",
        "--changing-rooms",
        "7",
        "--floodlit",
        "--judge-tower",
        "--wind-measurement",
        "--scoreboard",
        "--chairlift",
        "--snowmaking",
        "--inrun-refrigeration",
        "--ski-pairs",
        "36",
        "--helmet-sets",
        "34",
        "--suit-sets",
        "32",
        "--glove-sets",
        "30",
        "--boot-sets",
        "28",
        "--hourly-cents",
        "8500",
        "--deposit-cents",
        "18000",
        "--ski-cents",
        "2100",
        "--helmet-cents",
        "450",
        "--suit-cents",
        "1200",
        "--glove-cents",
        "250",
        "--boot-cents",
        "550",
    )
    assert hill["hill_size_m"] == 105
    assert hill["k_point_m"] == 95
    assert hill["inrun_length_m"] == 85
    assert hill["outrun_length_m"] == 75
    assert hill["spectator_seats"] == 5000
    assert hill["changing_rooms"] == 7
    assert hill["floodlit"] == 1
    assert hill["judge_tower"] == 1
    assert hill["wind_measurement"] == 1
    assert hill["scoreboard"] == 1
    assert hill["chairlift"] == 1
    assert hill["snowmaking"] == 1
    assert hill["inrun_refrigeration"] == 1
    assert hill["ski_pairs"] == 36
    assert hill["suit_sets"] == 32
    assert hill["glove_sets"] == 30
    assert hill["boot_sets"] == 28
    assert hill["ski_cents"] == 2100
    assert hill["boot_cents"] == 550
    booking = run(
        "ski-jumping",
        "book",
        "--hill",
        "1",
        "--customer",
        "1",
        "--starts",
        "2027-03-01T17:00",
        "--ends",
        "2027-03-01T19:00",
        "--jumpers",
        "16",
        "--format",
        "team",
        "--purpose",
        "coaching",
        "--division",
        "mixed",
        "--level",
        "advanced",
        "--coach",
        "Cal Coach",
        "--referee",
        "Rob Referee",
        "--judge",
        "Jay Judge",
        "--technical-delegate",
        "Tess Delegate",
        "--youngest-age",
        "22",
        "--rounds",
        "3",
        "--gate-number",
        "24",
        "--wind-compensation",
        "--inrun-prepared",
        "--wind-knots",
        "9",
        "--skis-used",
        "16",
        "--helmets-used",
        "16",
        "--suits-used",
        "15",
        "--gloves-used",
        "14",
        "--boots-used",
        "13",
    )
    assert booking["guests"] == 16
    assert booking["format"] == "team"
    assert booking["purpose"] == "coaching"
    assert booking["division"] == "mixed"
    assert booking["level"] == "advanced"
    assert booking["coach"] == "Cal Coach"
    assert booking["referee"] == "Rob Referee"
    assert booking["judge"] == "Jay Judge"
    assert booking["technical_delegate"] == "Tess Delegate"
    assert booking["youngest_age"] == 22
    assert booking["rounds"] == 3
    assert booking["gate_number"] == 24
    assert booking["wind_compensation"] == 1
    assert booking["inrun_prepared"] == 1
    assert booking["wind_knots"] == 9
    assert booking["skis_used"] == 16
    assert booking["suits_used"] == 15
    assert booking["gloves_used"] == 14
    assert booking["boots_used"] == 13
