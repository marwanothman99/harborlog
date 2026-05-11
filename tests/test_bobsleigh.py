import json
import sqlite3
from pathlib import Path

import pytest

from moorwise import bobsleigh
from moorwise.cli import main
from moorwise.errors import MoorwiseError
from tests.conftest import ACTOR


def make_track(conn: sqlite3.Connection, code: str = "BOB1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "code": code,
        "name": "Harbour bobsleigh track",
        "kind": "refrigerated",
        "track_size": "championship",
        "capacity": 64,
        "length_m": 1450,
        "curves": 16,
        "drop_m": 120,
        "start_houses": 3,
        "spectator_seats": 8000,
        "changing_rooms": 10,
        "floodlit": True,
        "braking_straight": True,
        "timing_system": True,
        "scoreboard": True,
        "sleds": 20,
        "helmet_sets": 64,
        "glove_sets": 64,
        "suit_sets": 64,
        "spike_shoe_pairs": 64,
        "hourly_cents": 8000,
        "deposit_cents": 15000,
        "sled_cents": 2500,
        "helmet_cents": 500,
        "glove_cents": 300,
        "suit_cents": 1200,
        "spike_shoe_cents": 400,
    }
    args.update(over)
    return bobsleigh.create_track(conn, ACTOR, **args)  # type: ignore[arg-type]


def make_standard(
    conn: sqlite3.Connection, code: str = "BOB2", **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "natural",
        "track_size": "standard",
        "capacity": 48,
        "length_m": 1150,
        "curves": 12,
        "drop_m": 90,
        "start_houses": 2,
        "spectator_seats": 2000,
        "changing_rooms": 6,
        "sleds": 16,
        "helmet_sets": 48,
        "glove_sets": 48,
        "suit_sets": 48,
        "spike_shoe_pairs": 48,
    }
    args.update(over)
    return make_track(conn, code=code, **args)


def make_training(
    conn: sqlite3.Connection, code: str = "BOB3", **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "natural",
        "track_size": "training",
        "capacity": 24,
        "length_m": 800,
        "curves": 8,
        "drop_m": 50,
        "start_houses": 1,
        "spectator_seats": 0,
        "changing_rooms": 2,
        "floodlit": False,
        "braking_straight": False,
        "timing_system": False,
        "scoreboard": False,
        "sleds": 10,
        "helmet_sets": 24,
        "glove_sets": 24,
        "suit_sets": 24,
        "spike_shoe_pairs": 24,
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
        "athletes": 16,
        "format": "four-man",
        "purpose": "race",
        "division": "men",
        "level": "all-levels",
        "coach": "",
        "referee": "Rob Referee",
        "starter": "Sue Starter",
        "jury_president": "",
        "youngest_age": 0,
        "runs": 2,
        "start_position": "top",
        "ice_prepared": True,
        "wind_knots": 0,
        "sleds_used": 4,
        "helmets_used": 16,
        "gloves_used": 16,
        "suits_used": 16,
        "spike_shoes_used": 16,
    }
    args.update(over)
    return bobsleigh.book_track(conn, ACTOR, **args)  # type: ignore[arg-type]


def refused(conn: sqlite3.Connection, code: str, **over: object) -> None:
    with pytest.raises(MoorwiseError) as exc:
        book(conn, **over)
    assert exc.value.code == code


def test_track_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    track = make_track(seeded)
    assert track["kind"] == "refrigerated"
    assert track["track_size"] == "championship"
    assert track["length_m"] == 1450
    assert bobsleigh.get_track(seeded, 1)["code"] == "BOB1"
    make_standard(seeded)
    assert [t["code"] for t in bobsleigh.list_tracks(seeded, kind="natural")] == ["BOB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_track(seeded)
    assert exc.value.code == "duplicate_bobsleigh_code"


def test_track_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "natural"}, "bobsleigh_natural_track_not_championship"),
        ({"braking_straight": False}, "bobsleigh_track_needs_braking_straight"),
        ({"timing_system": False}, "bobsleigh_scoreboard_needs_timing"),
        ({"capacity": 47}, "invalid_bobsleigh_capacity"),
        ({"length_m": 1299}, "invalid_bobsleigh_length_m"),
        ({"curves": 13}, "invalid_bobsleigh_curves"),
        ({"drop_m": 99}, "invalid_bobsleigh_drop_m"),
        ({"start_houses": 1}, "invalid_bobsleigh_start_houses"),
        ({"start_houses": 4}, "invalid_bobsleigh_start_houses"),
        ({"spectator_seats": 8001}, "invalid_bobsleigh_spectator_seats"),
        ({"changing_rooms": 11}, "invalid_bobsleigh_changing_rooms"),
        ({"sleds": 65}, "invalid_bobsleigh_sleds"),
        ({"helmet_sets": 65}, "invalid_bobsleigh_helmet_sets"),
    ]
    for over, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_track(seeded, **over)
        assert exc.value.code == code, over
    assert bobsleigh.list_tracks(seeded) == []
    # A training track may carry no braking straight or timing.
    training = make_training(seeded)
    assert training["braking_straight"] == 0
    assert training["timing_system"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    refused(seeded, "bobsleigh_driving_practice_not_competitive", format="driving-practice")
    refused(seeded, "bobsleigh_women_format_division", format="monobob", athletes=8, sleds_used=8)
    refused(
        seeded,
        "bobsleigh_women_format_division",
        format="two-woman",
        division="mixed",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    refused(
        seeded,
        "bobsleigh_two_man_division",
        format="two-man",
        division="women",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    refused(seeded, "bobsleigh_four_man_division", division="junior", youngest_age=16)
    refused(seeded, "bobsleigh_coaching_needs_coach", purpose="coaching", referee="", starter="")
    refused(seeded, "bobsleigh_advanced_needs_coach", level="advanced")
    refused(seeded, "bobsleigh_race_needs_referee", referee="")
    refused(seeded, "bobsleigh_race_needs_starter", starter="")
    refused(seeded, "bobsleigh_championship_needs_jury_president", purpose="championship", runs=4)
    refused(
        seeded,
        "bobsleigh_starter_is_referee",
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
        starter="rob referee",
    )
    refused(
        seeded,
        "bobsleigh_jury_president_is_referee",
        purpose="championship",
        runs=4,
        jury_president="Rob Referee",
    )
    refused(
        seeded,
        "bobsleigh_jury_president_is_starter",
        purpose="championship",
        runs=4,
        jury_president="Sue Starter",
    )
    refused(
        seeded,
        "bobsleigh_beginner_championship",
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
        level="beginner",
        start_position="middle",
    )
    refused(seeded, "invalid_bobsleigh_players", athletes=36)
    refused(seeded, "invalid_bobsleigh_players", format="monobob", division="women", athletes=25)
    refused(seeded, "invalid_bobsleigh_athletes", athletes=15)
    refused(
        seeded,
        "invalid_bobsleigh_athletes",
        format="two-man",
        athletes=15,
        sleds_used=7,
    )
    refused(seeded, "bobsleigh_too_young", youngest_age=13)
    refused(seeded, "bobsleigh_junior_needs_coach", youngest_age=16)
    refused(
        seeded,
        "bobsleigh_junior_division_age",
        format="two-man",
        division="junior",
        youngest_age=18,
        coach="Cal Coach",
        start_position="middle",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    refused(seeded, "bobsleigh_masters_division_age", division="masters", youngest_age=30)
    refused(seeded, "invalid_bobsleigh_runs", runs=0)
    refused(seeded, "invalid_bobsleigh_runs", runs=3)
    refused(
        seeded,
        "invalid_bobsleigh_runs",
        purpose="championship",
        runs=2,
        jury_president="Jo Jury",
    )
    refused(
        seeded,
        "invalid_bobsleigh_runs",
        format="driving-practice",
        purpose="practice",
        referee="",
        starter="",
        runs=5,
        start_position="middle",
        sleds_used=4,
    )
    refused(
        seeded,
        "bobsleigh_championship_needs_top_start",
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
        start_position="middle",
    )
    refused(seeded, "bobsleigh_four_man_needs_top_start", start_position="lower")
    refused(
        seeded,
        "bobsleigh_junior_lower_start",
        format="two-man",
        division="junior",
        youngest_age=16,
        coach="Cal Coach",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    refused(
        seeded,
        "bobsleigh_beginner_lower_start",
        format="two-man",
        level="beginner",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    refused(seeded, "bobsleigh_race_needs_prepared_ice", ice_prepared=False)
    refused(seeded, "invalid_bobsleigh_sleds_used", sleds_used=17)
    refused(seeded, "invalid_bobsleigh_sleds_used", sleds_used=3)
    refused(seeded, "bobsleigh_race_needs_helmets", helmets_used=15)
    refused(seeded, "bobsleigh_race_needs_gloves", gloves_used=15)
    refused(seeded, "bobsleigh_race_needs_suits", suits_used=15)
    refused(seeded, "bobsleigh_race_needs_spike_shoes", spike_shoes_used=15)
    refused(
        seeded,
        "bobsleigh_junior_needs_helmets",
        format="driving-practice",
        purpose="practice",
        referee="",
        starter="",
        coach="Cal Coach",
        youngest_age=16,
        start_position="lower",
        athletes=8,
        sleds_used=2,
        helmets_used=7,
        gloves_used=0,
        suits_used=0,
        spike_shoes_used=0,
    )
    # Window too short for two runs at twelve minutes plus breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:30")
    assert exc.value.code == "bobsleigh_window_too_short"
    assert bobsleigh.list_bookings(seeded) == []


def test_booking_track_gates(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_standard(seeded)
    make_training(seeded, braking_straight=True, timing_system=True, scoreboard=True, floodlit=True)
    refused(seeded, "bobsleigh_four_man_needs_full_track", track_id=3)
    refused(
        seeded,
        "bobsleigh_driving_practice_needs_small_track",
        format="driving-practice",
        purpose="practice",
        referee="",
        starter="",
        start_position="middle",
        athletes=8,
        sleds_used=2,
        helmets_used=8,
        gloves_used=0,
        suits_used=0,
        spike_shoes_used=0,
    )
    refused(
        seeded,
        "bobsleigh_championship_needs_championship_track",
        track_id=2,
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
    )
    make_training(seeded, code="BOB4")
    refused(
        seeded,
        "bobsleigh_race_needs_timing_system",
        track_id=4,
        format="two-man",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    make_training(seeded, code="BOB5", timing_system=True)
    refused(
        seeded,
        "bobsleigh_race_needs_braking_straight",
        track_id=5,
        format="two-man",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    make_track(seeded, code="BOB6", scoreboard=False)
    refused(
        seeded,
        "bobsleigh_championship_needs_scoreboard",
        track_id=6,
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
    )
    refused(seeded, "bobsleigh_wind_too_strong", wind_knots=21)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:00",
            track_id=4,
            format="driving-practice",
            purpose="practice",
            referee="",
            starter="",
            start_position="lower",
            athletes=8,
            sleds_used=2,
            helmets_used=8,
            gloves_used=0,
            suits_used=0,
            spike_shoes_used=0,
        )
    assert exc.value.code == "bobsleigh_track_not_floodlit"
    make_track(seeded, code="BOB7", sleds=3)
    refused(seeded, "bobsleigh_sleds_exceed_track", track_id=7)
    refused(
        seeded,
        "bobsleigh_track_too_small",
        track_id=4,
        format="driving-practice",
        purpose="practice",
        referee="",
        starter="",
        start_position="lower",
        athletes=32,
        sleds_used=8,
        helmets_used=24,
        gloves_used=0,
        suits_used=0,
        spike_shoes_used=0,
    )
    assert bobsleigh.list_bookings(seeded) == []

    first = book(seeded, track_id=2, wind_knots=20)
    assert first["wind_knots"] == 20
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00", track_id=2)
    assert exc.value.code == "bobsleigh_track_occupied"
    second = book(seeded, "2027-03-01T19:00", "2027-03-01T21:00", track_id=2)
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    booking = book(seeded)
    assert booking["sled_cents"] == 2500
    assert booking["spike_shoe_cents"] == 400
    bobsleigh.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = bobsleigh.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2 hours at 8000, 4 sleds at 2500, 16 helmets at 500, 16 gloves
    # at 300, 16 suits at 1200 and 16 spike shoes at 400.
    assert invoice["total_cents"] == 16000 + 10000 + 8000 + 4800 + 19200 + 6400
    with pytest.raises(MoorwiseError) as exc:
        bobsleigh.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "bobsleigh_booking_already_invoiced"
    bobsleigh.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = bobsleigh.bobsleigh_report(seeded)
    assert report["tracks"] == 1
    assert report["tracks_by_kind"] == {"refrigerated": 1, "natural": 0}
    assert report["tracks_by_track_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["floodlit_tracks"] == 1
    assert report["braking_straight_tracks"] == 1
    assert report["timing_system_tracks"] == 1
    assert report["scoreboard_tracks"] == 1
    assert report["spectator_seats"] == 8000
    assert report["sleds"] == 20
    assert report["length_m"] == 1450
    assert report["curves"] == 16
    assert report["drop_m"] == 120
    assert report["start_houses"] == 3
    assert report["wind_knots"] == 0
    assert report["athletes"] == 16
    assert report["runs"] == 2
    assert report["sleds_used"] == 4
    assert report["spike_shoes_used"] == 16
    assert report["bookings_by_format"] == {
        "two-man": 0,
        "two-woman": 0,
        "four-man": 1,
        "monobob": 0,
        "driving-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "race": 1,
        "practice": 0,
        "coaching": 0,
        "championship": 0,
    }
    assert report["bookings_by_start_position"] == {"top": 1, "middle": 0, "lower": 0}
    assert report["deposits_forfeited_cents"] == 15000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_training(seeded)
    book(seeded)
    bobsleigh.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        bobsleigh.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "bobsleigh_deposit_forfeit_needs_completed"
    bobsleigh.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        bobsleigh.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "bobsleigh_deposit_already_settled"
    practice = bobsleigh.book_track(
        seeded,
        ACTOR,
        track_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        athletes=8,
        format="driving-practice",
        purpose="practice",
        start_position="lower",
        sleds_used=2,
        helmets_used=8,
    )
    assert practice["id"] == 2
    bobsleigh.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = bobsleigh.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 8000 + 2 * 2500 + 8 * 500


def test_championship_and_women_formats(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_standard(seeded)
    championship = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        purpose="championship",
        level="advanced",
        coach="Cal Coach",
        jury_president="Jo Jury",
        runs=4,
        wind_knots=5,
    )
    assert championship["runs"] == 4
    monobob = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        track_id=2,
        format="monobob",
        division="women",
        athletes=10,
        sleds_used=10,
        helmets_used=10,
        gloves_used=10,
        suits_used=10,
        spike_shoes_used=10,
        wind_knots=10,
    )
    assert monobob["format"] == "monobob"
    two_woman = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        track_id=2,
        format="two-woman",
        division="masters",
        youngest_age=35,
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=8,
        suits_used=8,
        spike_shoes_used=8,
    )
    assert two_woman["division"] == "masters"


def test_track_status_guard(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        bobsleigh.set_track_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "bobsleigh_track_has_future_bookings"
    bobsleigh.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert bobsleigh.set_track_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "bobsleigh_track_not_available"


def test_cli_flags_are_forwarded(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "bobsleigh.db")

    def run(*argv: str) -> dict[str, object]:
        assert main(["--db", db, "--json", *argv]) == 0
        return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]

    run("init")
    run("customer", "add", "--name", "Ada", "--email", "ada@example.com")
    track = run(
        "bobsleigh",
        "add-track",
        "--code",
        "BOB9",
        "--name",
        "CLI bobsleigh track",
        "--kind",
        "refrigerated",
        "--track-size",
        "standard",
        "--capacity",
        "40",
        "--length-m",
        "1200",
        "--curves",
        "13",
        "--drop-m",
        "95",
        "--start-houses",
        "2",
        "--spectator-seats",
        "3000",
        "--changing-rooms",
        "5",
        "--floodlit",
        "--braking-straight",
        "--timing-system",
        "--scoreboard",
        "--sleds",
        "12",
        "--helmet-sets",
        "40",
        "--glove-sets",
        "38",
        "--suit-sets",
        "36",
        "--spike-shoe-pairs",
        "34",
        "--hourly-cents",
        "7000",
        "--deposit-cents",
        "12000",
        "--sled-cents",
        "2400",
        "--helmet-cents",
        "450",
        "--glove-cents",
        "250",
        "--suit-cents",
        "1100",
        "--spike-shoe-cents",
        "350",
    )
    assert track["length_m"] == 1200
    assert track["curves"] == 13
    assert track["drop_m"] == 95
    assert track["start_houses"] == 2
    assert track["spectator_seats"] == 3000
    assert track["changing_rooms"] == 5
    assert track["floodlit"] == 1
    assert track["braking_straight"] == 1
    assert track["timing_system"] == 1
    assert track["scoreboard"] == 1
    assert track["sleds"] == 12
    assert track["glove_sets"] == 38
    assert track["suit_sets"] == 36
    assert track["spike_shoe_pairs"] == 34
    assert track["sled_cents"] == 2400
    assert track["spike_shoe_cents"] == 350
    booking = run(
        "bobsleigh",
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
        "two-man",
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
        "--jury-president",
        "Jo Jury",
        "--youngest-age",
        "20",
        "--runs",
        "3",
        "--start-position",
        "middle",
        "--ice-prepared",
        "--wind-knots",
        "7",
        "--sleds-used",
        "6",
        "--helmets-used",
        "12",
        "--gloves-used",
        "11",
        "--suits-used",
        "10",
        "--spike-shoes-used",
        "9",
    )
    assert booking["guests"] == 12
    assert booking["format"] == "two-man"
    assert booking["purpose"] == "coaching"
    assert booking["division"] == "mixed"
    assert booking["level"] == "advanced"
    assert booking["coach"] == "Cal Coach"
    assert booking["referee"] == "Rob Referee"
    assert booking["starter"] == "Sue Starter"
    assert booking["jury_president"] == "Jo Jury"
    assert booking["youngest_age"] == 20
    assert booking["runs"] == 3
    assert booking["start_position"] == "middle"
    assert booking["ice_prepared"] == 1
    assert booking["wind_knots"] == 7
    assert booking["sleds_used"] == 6
    assert booking["gloves_used"] == 11
    assert booking["suits_used"] == 10
    assert booking["spike_shoes_used"] == 9
