import json
import sqlite3
from pathlib import Path

import pytest

from moorwise import luge
from moorwise.cli import main
from moorwise.errors import MoorwiseError
from tests.conftest import ACTOR


def make_track(conn: sqlite3.Connection, code: str = "LUG1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "code": code,
        "name": "Harbour luge track",
        "kind": "refrigerated",
        "track_size": "championship",
        "capacity": 64,
        "length_m": 1250,
        "curves": 15,
        "drop_m": 115,
        "start_ramps": 3,
        "spectator_seats": 6000,
        "changing_rooms": 8,
        "floodlit": True,
        "start_handles": True,
        "finish_outrun": True,
        "timing_system": True,
        "scoreboard": True,
        "sleds": 40,
        "helmet_sets": 64,
        "glove_sets": 64,
        "suit_sets": 64,
        "boot_sets": 64,
        "hourly_cents": 6500,
        "deposit_cents": 11000,
        "sled_cents": 1800,
        "helmet_cents": 450,
        "glove_cents": 350,
        "suit_cents": 1000,
        "boot_cents": 300,
    }
    args.update(over)
    return luge.create_track(conn, ACTOR, **args)  # type: ignore[arg-type]


def make_standard(
    conn: sqlite3.Connection, code: str = "LUG2", **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "natural",
        "track_size": "standard",
        "capacity": 40,
        "length_m": 950,
        "curves": 12,
        "drop_m": 85,
        "start_ramps": 2,
        "spectator_seats": 1500,
        "changing_rooms": 5,
        "sleds": 30,
        "helmet_sets": 40,
        "glove_sets": 40,
        "suit_sets": 40,
        "boot_sets": 40,
    }
    args.update(over)
    return make_track(conn, code=code, **args)


def make_training(
    conn: sqlite3.Connection, code: str = "LUG3", **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "natural",
        "track_size": "training",
        "capacity": 20,
        "length_m": 600,
        "curves": 8,
        "drop_m": 45,
        "start_ramps": 1,
        "spectator_seats": 0,
        "changing_rooms": 2,
        "floodlit": False,
        "start_handles": False,
        "finish_outrun": False,
        "timing_system": False,
        "scoreboard": False,
        "sleds": 16,
        "helmet_sets": 20,
        "glove_sets": 20,
        "suit_sets": 20,
        "boot_sets": 20,
    }
    args.update(over)
    return make_track(conn, code=code, **args)


def book(
    conn: sqlite3.Connection,
    starts: str = "2027-03-01T17:00",
    ends_at: str = "2027-03-01T19:00",
    **over: object,
) -> dict[str, object]:
    args: dict[str, object] = {
        "track_id": 1,
        "customer_id": 1,
        "starts_at": starts,
        "ends_at": ends_at,
        "athletes": 20,
        "format": "singles",
        "purpose": "race",
        "division": "men",
        "level": "all-levels",
        "coach": "",
        "referee": "Rob Referee",
        "starter": "Sue Starter",
        "technical_delegate": "",
        "youngest_age": 0,
        "runs": 2,
        "start_position": "mens",
        "ice_prepared": True,
        "wind_knots": 0,
        "sleds_used": 20,
        "helmets_used": 20,
        "gloves_used": 20,
        "suits_used": 20,
        "boots_used": 20,
    }
    args.update(over)
    return luge.book_track(conn, ACTOR, **args)  # type: ignore[arg-type]


def refused(conn: sqlite3.Connection, code: str, **over: object) -> None:
    with pytest.raises(MoorwiseError) as exc:
        book(conn, **over)
    assert exc.value.code == code


def test_track_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    track = make_track(seeded)
    assert track["kind"] == "refrigerated"
    assert track["start_ramps"] == 3
    assert luge.get_track(seeded, 1)["code"] == "LUG1"
    make_standard(seeded)
    assert [t["code"] for t in luge.list_tracks(seeded, kind="natural")] == ["LUG2"]
    with pytest.raises(MoorwiseError) as exc:
        make_track(seeded)
    assert exc.value.code == "duplicate_luge_code"


def test_track_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "natural"}, "luge_natural_track_not_championship"),
        ({"finish_outrun": False}, "luge_track_needs_finish_outrun"),
        ({"start_handles": False}, "luge_track_needs_start_handles"),
        ({"timing_system": False}, "luge_scoreboard_needs_timing"),
        ({"capacity": 39}, "invalid_luge_capacity"),
        ({"length_m": 999}, "invalid_luge_length_m"),
        ({"curves": 11}, "invalid_luge_curves"),
        ({"drop_m": 89}, "invalid_luge_drop_m"),
        ({"start_ramps": 2}, "invalid_luge_start_ramps"),
        ({"start_ramps": 4}, "invalid_luge_start_ramps"),
        ({"spectator_seats": 6001}, "invalid_luge_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_luge_changing_rooms"),
        ({"boot_sets": 65}, "invalid_luge_boot_sets"),
    ]
    for over, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_track(seeded, **over)
        assert exc.value.code == code, over
    assert luge.list_tracks(seeded) == []
    training = make_training(seeded)
    assert training["start_handles"] == 0
    assert training["finish_outrun"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    refused(seeded, "luge_start_practice_not_competitive", format="start-practice")
    refused(seeded, "luge_team_relay_division", format="team-relay", sleds_used=15)
    refused(seeded, "luge_coaching_needs_coach", purpose="coaching", referee="", starter="")
    refused(seeded, "luge_advanced_needs_coach", level="advanced")
    refused(seeded, "luge_race_needs_referee", referee="")
    refused(seeded, "luge_race_needs_starter", starter="")
    refused(seeded, "luge_championship_needs_technical_delegate", purpose="championship")
    refused(
        seeded,
        "luge_starter_is_referee",
        purpose="championship",
        technical_delegate="Tess Delegate",
        starter="rob referee",
    )
    refused(
        seeded,
        "luge_technical_delegate_is_referee",
        purpose="championship",
        technical_delegate="Rob Referee",
    )
    refused(
        seeded,
        "luge_technical_delegate_is_starter",
        purpose="championship",
        technical_delegate="Sue Starter",
    )
    refused(
        seeded,
        "luge_beginner_championship",
        purpose="championship",
        technical_delegate="Tess Delegate",
        level="beginner",
        start_position="junior",
    )
    refused(seeded, "invalid_luge_players", athletes=41)
    refused(
        seeded,
        "invalid_luge_players",
        format="start-practice",
        purpose="practice",
        referee="",
        starter="",
        athletes=25,
        sleds_used=10,
    )
    refused(seeded, "invalid_luge_athletes", format="doubles", athletes=15, sleds_used=7)
    refused(
        seeded,
        "invalid_luge_athletes",
        format="team-relay",
        division="mixed",
        athletes=18,
        sleds_used=13,
    )
    refused(seeded, "luge_too_young", youngest_age=11)
    refused(seeded, "luge_junior_needs_coach", youngest_age=14)
    refused(
        seeded,
        "luge_junior_division_age",
        division="junior",
        youngest_age=18,
        coach="Cal Coach",
        start_position="junior",
    )
    refused(
        seeded,
        "luge_masters_division_age",
        division="masters",
        youngest_age=30,
        start_position="womens-doubles",
    )
    refused(seeded, "invalid_luge_runs", runs=1)
    refused(
        seeded,
        "invalid_luge_runs",
        purpose="championship",
        technical_delegate="Tess Delegate",
        runs=4,
    )
    refused(
        seeded,
        "invalid_luge_runs",
        format="start-practice",
        purpose="practice",
        referee="",
        starter="",
        runs=7,
        start_position="junior",
        sleds_used=10,
    )
    refused(
        seeded,
        "luge_junior_start",
        division="junior",
        youngest_age=15,
        coach="Cal Coach",
    )
    refused(seeded, "luge_beginner_start", level="beginner")
    refused(seeded, "luge_men_singles_start", start_position="womens-doubles")
    refused(seeded, "luge_womens_doubles_start", division="women")
    refused(
        seeded,
        "luge_womens_doubles_start",
        format="doubles",
        division="mixed",
        sleds_used=10,
    )
    refused(
        seeded,
        "luge_championship_start",
        format="team-relay",
        division="mixed",
        purpose="championship",
        technical_delegate="Tess Delegate",
        start_position="junior",
        sleds_used=15,
    )
    refused(seeded, "luge_race_needs_prepared_ice", ice_prepared=False)
    refused(seeded, "invalid_luge_sleds_used", sleds_used=21)
    refused(seeded, "invalid_luge_sleds_used", sleds_used=19)
    refused(
        seeded,
        "invalid_luge_sleds_used",
        format="team-relay",
        division="mixed",
        sleds_used=14,
    )
    refused(seeded, "luge_race_needs_helmets", helmets_used=19)
    refused(seeded, "luge_race_needs_gloves", gloves_used=19)
    refused(seeded, "luge_race_needs_suits", suits_used=19)
    refused(seeded, "luge_race_needs_boots", boots_used=19)
    refused(
        seeded,
        "luge_junior_needs_helmets",
        format="start-practice",
        purpose="practice",
        referee="",
        starter="",
        coach="Cal Coach",
        youngest_age=14,
        start_position="junior",
        athletes=10,
        sleds_used=5,
        helmets_used=9,
        gloves_used=0,
        suits_used=0,
        boots_used=0,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:30")
    assert exc.value.code == "luge_window_too_short"
    assert luge.list_bookings(seeded) == []


def test_booking_track_gates(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_standard(seeded)
    make_training(
        seeded,
        start_handles=True,
        finish_outrun=True,
        timing_system=True,
        scoreboard=True,
        floodlit=True,
    )
    refused(
        seeded,
        "luge_doubles_needs_full_track",
        track_id=3,
        format="doubles",
        division="mixed",
        start_position="womens-doubles",
        sleds_used=10,
    )
    refused(
        seeded,
        "luge_doubles_needs_full_track",
        track_id=3,
        format="team-relay",
        division="mixed",
        sleds_used=15,
    )
    refused(
        seeded,
        "luge_start_practice_needs_small_track",
        format="start-practice",
        purpose="practice",
        referee="",
        starter="",
        start_position="junior",
        athletes=10,
        sleds_used=5,
        helmets_used=10,
        gloves_used=0,
        suits_used=0,
        boots_used=0,
    )
    refused(
        seeded,
        "luge_championship_needs_championship_track",
        track_id=2,
        purpose="championship",
        technical_delegate="Tess Delegate",
    )
    make_training(seeded, code="LUG4")
    refused(
        seeded,
        "luge_race_needs_timing_system",
        track_id=4,
        athletes=16,
        sleds_used=16,
        helmets_used=16,
        gloves_used=16,
        suits_used=16,
        boots_used=16,
    )
    make_training(seeded, code="LUG5", timing_system=True)
    refused(
        seeded,
        "luge_race_needs_start_handles",
        track_id=5,
        athletes=16,
        sleds_used=16,
        helmets_used=16,
        gloves_used=16,
        suits_used=16,
        boots_used=16,
    )
    make_training(seeded, code="LUG6", timing_system=True, start_handles=True)
    refused(
        seeded,
        "luge_race_needs_finish_outrun",
        track_id=6,
        athletes=16,
        sleds_used=16,
        helmets_used=16,
        gloves_used=16,
        suits_used=16,
        boots_used=16,
    )
    make_track(seeded, code="LUG7", scoreboard=False)
    refused(
        seeded,
        "luge_championship_needs_scoreboard",
        track_id=7,
        purpose="championship",
        technical_delegate="Tess Delegate",
    )
    refused(seeded, "luge_wind_too_strong", wind_knots=16)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:00",
            track_id=4,
            format="start-practice",
            purpose="practice",
            referee="",
            starter="",
            start_position="junior",
            athletes=10,
            sleds_used=5,
            helmets_used=10,
            gloves_used=0,
            suits_used=0,
            boots_used=0,
        )
    assert exc.value.code == "luge_track_not_floodlit"
    make_track(seeded, code="LUG8", sleds=19)
    refused(seeded, "luge_sleds_exceed_track", track_id=8)
    refused(
        seeded,
        "luge_track_too_small",
        track_id=4,
        format="start-practice",
        purpose="practice",
        referee="",
        starter="",
        start_position="junior",
        athletes=24,
        sleds_used=12,
        helmets_used=20,
        gloves_used=0,
        suits_used=0,
        boots_used=0,
    )
    assert luge.list_bookings(seeded) == []

    first = book(
        seeded,
        track_id=2,
        athletes=16,
        sleds_used=16,
        helmets_used=16,
        gloves_used=16,
        suits_used=16,
        boots_used=16,
        wind_knots=15,
    )
    assert first["wind_knots"] == 15
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:00",
            track_id=2,
            athletes=16,
            sleds_used=16,
            helmets_used=16,
            gloves_used=16,
            suits_used=16,
            boots_used=16,
        )
    assert exc.value.code == "luge_track_occupied"
    second = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T21:00",
        track_id=2,
        athletes=16,
        sleds_used=16,
        helmets_used=16,
        gloves_used=16,
        suits_used=16,
        boots_used=16,
    )
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    booking = book(seeded)
    assert booking["sled_cents"] == 1800
    assert booking["boot_cents"] == 300
    luge.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = luge.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2 hours at 6500, 20 sleds at 1800, 20 helmets at 450, 20 gloves
    # at 350, 20 suits at 1000 and 20 booties at 300.
    assert invoice["total_cents"] == 13000 + 36000 + 9000 + 7000 + 20000 + 6000
    with pytest.raises(MoorwiseError) as exc:
        luge.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "luge_booking_already_invoiced"
    luge.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = luge.luge_report(seeded)
    assert report["tracks"] == 1
    assert report["tracks_by_kind"] == {"refrigerated": 1, "natural": 0}
    assert report["tracks_by_track_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["start_handles_tracks"] == 1
    assert report["finish_outrun_tracks"] == 1
    assert report["spectator_seats"] == 6000
    assert report["boot_sets"] == 64
    assert report["length_m"] == 1250
    assert report["curves"] == 15
    assert report["drop_m"] == 115
    assert report["start_ramps"] == 3
    assert report["wind_knots"] == 0
    assert report["athletes"] == 20
    assert report["runs"] == 2
    assert report["sleds_used"] == 20
    assert report["boots_used"] == 20
    assert report["bookings_by_format"] == {
        "singles": 1,
        "doubles": 0,
        "team-relay": 0,
        "start-practice": 0,
    }
    assert report["bookings_by_start_position"] == {
        "mens": 1,
        "womens-doubles": 0,
        "junior": 0,
    }
    assert report["deposits_forfeited_cents"] == 11000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_training(seeded)
    book(seeded)
    luge.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        luge.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "luge_deposit_forfeit_needs_completed"
    luge.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        luge.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "luge_deposit_already_settled"
    practice = luge.book_track(
        seeded,
        ACTOR,
        track_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        athletes=10,
        format="start-practice",
        purpose="practice",
        start_position="junior",
        sleds_used=5,
        helmets_used=10,
    )
    assert practice["id"] == 2
    luge.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = luge.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 6500 + 5 * 1800 + 10 * 450


def test_championship_relay_and_doubles(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_standard(seeded)
    championship = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        format="team-relay",
        purpose="championship",
        division="mixed",
        level="advanced",
        coach="Cal Coach",
        technical_delegate="Tess Delegate",
        sleds_used=15,
        wind_knots=5,
    )
    assert championship["format"] == "team-relay"
    doubles = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        track_id=2,
        format="doubles",
        division="women",
        start_position="womens-doubles",
        athletes=16,
        sleds_used=8,
        helmets_used=16,
        gloves_used=16,
        suits_used=16,
        boots_used=16,
        wind_knots=15,
    )
    assert doubles["start_position"] == "womens-doubles"
    junior = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        track_id=2,
        division="junior",
        coach="Cal Coach",
        youngest_age=15,
        start_position="junior",
        athletes=12,
        sleds_used=12,
        helmets_used=12,
        gloves_used=12,
        suits_used=12,
        boots_used=12,
    )
    assert junior["division"] == "junior"


def test_track_status_guard(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        luge.set_track_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "luge_track_has_future_bookings"
    luge.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert luge.set_track_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "luge_track_not_available"


def test_cli_flags_are_forwarded(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "luge.db")

    def run(*argv: str) -> dict[str, object]:
        assert main(["--db", db, "--json", *argv]) == 0
        return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]

    run("init")
    run("customer", "add", "--name", "Ada", "--email", "ada@example.com")
    track = run(
        "luge",
        "add-track",
        "--code",
        "LUG9",
        "--name",
        "CLI luge track",
        "--kind",
        "refrigerated",
        "--track-size",
        "standard",
        "--capacity",
        "36",
        "--length-m",
        "1000",
        "--curves",
        "13",
        "--drop-m",
        "95",
        "--start-ramps",
        "3",
        "--spectator-seats",
        "2500",
        "--changing-rooms",
        "4",
        "--floodlit",
        "--start-handles",
        "--finish-outrun",
        "--timing-system",
        "--scoreboard",
        "--sleds",
        "24",
        "--helmet-sets",
        "36",
        "--glove-sets",
        "34",
        "--suit-sets",
        "32",
        "--boot-sets",
        "30",
        "--hourly-cents",
        "6000",
        "--deposit-cents",
        "10000",
        "--sled-cents",
        "1700",
        "--helmet-cents",
        "400",
        "--glove-cents",
        "300",
        "--suit-cents",
        "900",
        "--boot-cents",
        "250",
    )
    assert track["length_m"] == 1000
    assert track["curves"] == 13
    assert track["drop_m"] == 95
    assert track["start_ramps"] == 3
    assert track["spectator_seats"] == 2500
    assert track["changing_rooms"] == 4
    assert track["floodlit"] == 1
    assert track["start_handles"] == 1
    assert track["finish_outrun"] == 1
    assert track["timing_system"] == 1
    assert track["scoreboard"] == 1
    assert track["sleds"] == 24
    assert track["glove_sets"] == 34
    assert track["suit_sets"] == 32
    assert track["boot_sets"] == 30
    assert track["sled_cents"] == 1700
    assert track["boot_cents"] == 250
    booking = run(
        "luge",
        "book",
        "--track",
        "1",
        "--customer",
        "1",
        "--starts",
        "2027-03-01T17:00",
        "--ends",
        "2027-03-01T19:00",
        "--athletes",
        "12",
        "--format",
        "doubles",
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
        "--starter",
        "Sue Starter",
        "--technical-delegate",
        "Tess Delegate",
        "--youngest-age",
        "20",
        "--runs",
        "3",
        "--start-position",
        "womens-doubles",
        "--ice-prepared",
        "--wind-knots",
        "6",
        "--sleds-used",
        "6",
        "--helmets-used",
        "12",
        "--gloves-used",
        "11",
        "--suits-used",
        "10",
        "--boots-used",
        "9",
    )
    assert booking["guests"] == 12
    assert booking["format"] == "doubles"
    assert booking["purpose"] == "coaching"
    assert booking["division"] == "mixed"
    assert booking["level"] == "advanced"
    assert booking["coach"] == "Cal Coach"
    assert booking["referee"] == "Rob Referee"
    assert booking["starter"] == "Sue Starter"
    assert booking["technical_delegate"] == "Tess Delegate"
    assert booking["youngest_age"] == 20
    assert booking["runs"] == 3
    assert booking["start_position"] == "womens-doubles"
    assert booking["ice_prepared"] == 1
    assert booking["wind_knots"] == 6
    assert booking["sleds_used"] == 6
    assert booking["gloves_used"] == 11
    assert booking["suits_used"] == 10
    assert booking["boots_used"] == 9
