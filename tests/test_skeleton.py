import json
import sqlite3
from pathlib import Path

import pytest

from moorwise import skeleton
from moorwise.cli import main
from moorwise.errors import MoorwiseError
from tests.conftest import ACTOR


def make_track(conn: sqlite3.Connection, code: str = "SKE1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "code": code,
        "name": "Harbour skeleton track",
        "kind": "refrigerated",
        "track_size": "championship",
        "capacity": 48,
        "length_m": 1450,
        "curves": 18,
        "drop_m": 125,
        "start_houses": 3,
        "spectator_seats": 7000,
        "changing_rooms": 9,
        "floodlit": True,
        "start_grooves": True,
        "braking_straight": True,
        "timing_system": True,
        "scoreboard": True,
        "sleds": 32,
        "helmet_sets": 48,
        "glove_sets": 48,
        "suit_sets": 48,
        "shoe_sets": 48,
        "hourly_cents": 7000,
        "deposit_cents": 13000,
        "sled_cents": 1500,
        "helmet_cents": 500,
        "glove_cents": 300,
        "suit_cents": 1100,
        "shoe_cents": 400,
    }
    args.update(over)
    return skeleton.create_track(conn, ACTOR, **args)  # type: ignore[arg-type]


def make_standard(
    conn: sqlite3.Connection, code: str = "SKE2", **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "natural",
        "track_size": "standard",
        "capacity": 32,
        "length_m": 1100,
        "curves": 14,
        "drop_m": 95,
        "start_houses": 2,
        "spectator_seats": 1800,
        "changing_rooms": 5,
        "sleds": 24,
        "helmet_sets": 32,
        "glove_sets": 32,
        "suit_sets": 32,
        "shoe_sets": 32,
    }
    args.update(over)
    return make_track(conn, code=code, **args)


def make_training(
    conn: sqlite3.Connection, code: str = "SKE3", **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "natural",
        "track_size": "training",
        "capacity": 16,
        "length_m": 700,
        "curves": 9,
        "drop_m": 55,
        "start_houses": 1,
        "spectator_seats": 0,
        "changing_rooms": 2,
        "floodlit": False,
        "start_grooves": False,
        "braking_straight": False,
        "timing_system": False,
        "scoreboard": False,
        "sleds": 12,
        "helmet_sets": 16,
        "glove_sets": 16,
        "suit_sets": 16,
        "shoe_sets": 16,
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
        "format": "singles",
        "purpose": "race",
        "division": "women",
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
        "sleds_used": 16,
        "helmets_used": 16,
        "gloves_used": 16,
        "suits_used": 16,
        "shoes_used": 16,
    }
    args.update(over)
    return skeleton.book_track(conn, ACTOR, **args)  # type: ignore[arg-type]


def refused(conn: sqlite3.Connection, code: str, **over: object) -> None:
    with pytest.raises(MoorwiseError) as exc:
        book(conn, **over)
    assert exc.value.code == code


def test_track_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    track = make_track(seeded)
    assert track["kind"] == "refrigerated"
    assert track["curves"] == 18
    assert skeleton.get_track(seeded, 1)["code"] == "SKE1"
    make_standard(seeded)
    assert [t["code"] for t in skeleton.list_tracks(seeded, kind="natural")] == ["SKE2"]
    with pytest.raises(MoorwiseError) as exc:
        make_track(seeded)
    assert exc.value.code == "duplicate_skeleton_code"


def test_track_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "natural"}, "skeleton_natural_track_not_championship"),
        ({"start_grooves": False}, "skeleton_track_needs_start_grooves"),
        ({"braking_straight": False}, "skeleton_track_needs_braking_straight"),
        ({"timing_system": False}, "skeleton_scoreboard_needs_timing"),
        ({"capacity": 31}, "invalid_skeleton_capacity"),
        ({"length_m": 1199}, "invalid_skeleton_length_m"),
        ({"curves": 14}, "invalid_skeleton_curves"),
        ({"drop_m": 99}, "invalid_skeleton_drop_m"),
        ({"start_houses": 1}, "invalid_skeleton_start_houses"),
        ({"start_houses": 4}, "invalid_skeleton_start_houses"),
        ({"spectator_seats": 7001}, "invalid_skeleton_spectator_seats"),
        ({"changing_rooms": 10}, "invalid_skeleton_changing_rooms"),
        ({"shoe_sets": 49}, "invalid_skeleton_shoe_sets"),
    ]
    for over, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_track(seeded, **over)
        assert exc.value.code == code, over
    assert skeleton.list_tracks(seeded) == []
    training = make_training(seeded)
    assert training["start_grooves"] == 0
    assert training["braking_straight"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    refused(seeded, "skeleton_push_practice_not_competitive", format="push-practice")
    refused(seeded, "skeleton_mixed_team_division", format="mixed-team")
    refused(seeded, "skeleton_coaching_needs_coach", purpose="coaching", referee="", starter="")
    refused(seeded, "skeleton_advanced_needs_coach", level="advanced")
    refused(seeded, "skeleton_race_needs_referee", referee="")
    refused(seeded, "skeleton_race_needs_starter", starter="")
    refused(seeded, "skeleton_championship_needs_jury_president", purpose="championship", runs=4)
    refused(
        seeded,
        "skeleton_starter_is_referee",
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
        starter="rob referee",
    )
    refused(
        seeded,
        "skeleton_jury_president_is_referee",
        purpose="championship",
        runs=4,
        jury_president="Rob Referee",
    )
    refused(
        seeded,
        "skeleton_jury_president_is_starter",
        purpose="championship",
        runs=4,
        jury_president="Sue Starter",
    )
    refused(
        seeded,
        "skeleton_beginner_championship",
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
        level="beginner",
        start_position="lower",
    )
    refused(seeded, "invalid_skeleton_players", athletes=33)
    refused(
        seeded,
        "invalid_skeleton_players",
        format="push-practice",
        purpose="practice",
        referee="",
        starter="",
        athletes=25,
        sleds_used=12,
    )
    refused(
        seeded,
        "invalid_skeleton_athletes",
        format="mixed-team",
        division="mixed",
        athletes=15,
        sleds_used=15,
        helmets_used=15,
        gloves_used=15,
        suits_used=15,
        shoes_used=15,
    )
    refused(seeded, "skeleton_too_young", youngest_age=13)
    refused(seeded, "skeleton_junior_needs_coach", youngest_age=16)
    refused(
        seeded,
        "skeleton_junior_division_age",
        division="junior",
        youngest_age=18,
        coach="Cal Coach",
        start_position="lower",
    )
    refused(seeded, "skeleton_masters_division_age", division="masters", youngest_age=30)
    refused(seeded, "invalid_skeleton_runs", runs=3)
    refused(
        seeded,
        "invalid_skeleton_runs",
        purpose="championship",
        runs=2,
        jury_president="Jo Jury",
    )
    refused(
        seeded,
        "invalid_skeleton_runs",
        format="push-practice",
        purpose="practice",
        referee="",
        starter="",
        runs=7,
        start_position="lower",
        sleds_used=8,
    )
    refused(
        seeded,
        "skeleton_championship_needs_top_start",
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
        start_position="lower",
    )
    refused(
        seeded,
        "skeleton_junior_lower_start",
        division="junior",
        youngest_age=16,
        coach="Cal Coach",
    )
    refused(seeded, "skeleton_beginner_lower_start", level="beginner")
    refused(seeded, "skeleton_race_needs_prepared_ice", ice_prepared=False)
    refused(seeded, "invalid_skeleton_sleds_used", sleds_used=17)
    refused(seeded, "invalid_skeleton_sleds_used", sleds_used=15)
    refused(seeded, "skeleton_race_needs_helmets", helmets_used=15)
    refused(seeded, "skeleton_race_needs_gloves", gloves_used=15)
    refused(seeded, "skeleton_race_needs_suits", suits_used=15)
    refused(seeded, "skeleton_race_needs_shoes", shoes_used=15)
    refused(
        seeded,
        "skeleton_junior_needs_helmets",
        format="push-practice",
        purpose="practice",
        referee="",
        starter="",
        coach="Cal Coach",
        youngest_age=16,
        start_position="lower",
        athletes=8,
        sleds_used=4,
        helmets_used=7,
        gloves_used=0,
        suits_used=0,
        shoes_used=0,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:30")
    assert exc.value.code == "skeleton_window_too_short"
    assert skeleton.list_bookings(seeded) == []


def test_booking_track_gates(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_standard(seeded)
    make_training(
        seeded,
        start_grooves=True,
        braking_straight=True,
        timing_system=True,
        scoreboard=True,
        floodlit=True,
    )
    refused(
        seeded,
        "skeleton_mixed_team_needs_full_track",
        track_id=3,
        format="mixed-team",
        division="mixed",
    )
    refused(
        seeded,
        "skeleton_push_practice_needs_small_track",
        format="push-practice",
        purpose="practice",
        referee="",
        starter="",
        start_position="lower",
        athletes=8,
        sleds_used=4,
        helmets_used=8,
        gloves_used=0,
        suits_used=0,
        shoes_used=0,
    )
    refused(
        seeded,
        "skeleton_championship_needs_championship_track",
        track_id=2,
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
    )
    make_training(seeded, code="SKE4")
    refused(seeded, "skeleton_race_needs_timing_system", track_id=4)
    make_training(seeded, code="SKE5", timing_system=True)
    refused(seeded, "skeleton_race_needs_start_grooves", track_id=5)
    make_training(seeded, code="SKE6", timing_system=True, start_grooves=True)
    refused(seeded, "skeleton_race_needs_braking_straight", track_id=6)
    make_track(seeded, code="SKE7", scoreboard=False)
    refused(
        seeded,
        "skeleton_championship_needs_scoreboard",
        track_id=7,
        purpose="championship",
        runs=4,
        jury_president="Jo Jury",
    )
    refused(seeded, "skeleton_wind_too_strong", wind_knots=21)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:00",
            track_id=4,
            format="push-practice",
            purpose="practice",
            referee="",
            starter="",
            start_position="lower",
            athletes=8,
            sleds_used=4,
            helmets_used=8,
            gloves_used=0,
            suits_used=0,
            shoes_used=0,
        )
    assert exc.value.code == "skeleton_track_not_floodlit"
    make_track(seeded, code="SKE8", sleds=15)
    refused(seeded, "skeleton_sleds_exceed_track", track_id=8)
    refused(
        seeded,
        "skeleton_track_too_small",
        track_id=4,
        format="push-practice",
        purpose="practice",
        referee="",
        starter="",
        start_position="lower",
        athletes=24,
        sleds_used=12,
        helmets_used=16,
        gloves_used=0,
        suits_used=0,
        shoes_used=0,
    )
    assert skeleton.list_bookings(seeded) == []

    first = book(seeded, track_id=2, wind_knots=20)
    assert first["wind_knots"] == 20
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00", track_id=2)
    assert exc.value.code == "skeleton_track_occupied"
    second = book(seeded, "2027-03-01T19:00", "2027-03-01T21:00", track_id=2)
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    booking = book(seeded)
    assert booking["sled_cents"] == 1500
    assert booking["shoe_cents"] == 400
    skeleton.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = skeleton.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2 hours at 7000, 16 sleds at 1500, 16 helmets at 500, 16 gloves
    # at 300, 16 suits at 1100 and 16 spike shoes at 400.
    assert invoice["total_cents"] == 14000 + 24000 + 8000 + 4800 + 17600 + 6400
    with pytest.raises(MoorwiseError) as exc:
        skeleton.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "skeleton_booking_already_invoiced"
    skeleton.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = skeleton.skeleton_report(seeded)
    assert report["tracks"] == 1
    assert report["tracks_by_kind"] == {"refrigerated": 1, "natural": 0}
    assert report["tracks_by_track_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["start_grooves_tracks"] == 1
    assert report["braking_straight_tracks"] == 1
    assert report["spectator_seats"] == 7000
    assert report["shoe_sets"] == 48
    assert report["length_m"] == 1450
    assert report["curves"] == 18
    assert report["drop_m"] == 125
    assert report["start_houses"] == 3
    assert report["wind_knots"] == 0
    assert report["athletes"] == 16
    assert report["runs"] == 2
    assert report["sleds_used"] == 16
    assert report["shoes_used"] == 16
    assert report["bookings_by_format"] == {
        "singles": 1,
        "mixed-team": 0,
        "push-practice": 0,
    }
    assert report["bookings_by_start_position"] == {"top": 1, "lower": 0}
    assert report["deposits_forfeited_cents"] == 13000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_training(seeded)
    book(seeded)
    skeleton.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        skeleton.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "skeleton_deposit_forfeit_needs_completed"
    skeleton.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        skeleton.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "skeleton_deposit_already_settled"
    practice = skeleton.book_track(
        seeded,
        ACTOR,
        track_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        athletes=8,
        format="push-practice",
        purpose="practice",
        start_position="lower",
        sleds_used=4,
        helmets_used=8,
    )
    assert practice["id"] == 2
    skeleton.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = skeleton.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 7000 + 4 * 1500 + 8 * 500


def test_championship_mixed_team_and_junior(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    make_standard(seeded)
    championship = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        format="mixed-team",
        purpose="championship",
        division="mixed",
        level="advanced",
        coach="Cal Coach",
        jury_president="Jo Jury",
        runs=4,
        wind_knots=5,
    )
    assert championship["runs"] == 4
    men = book(
        seeded, "2027-03-01T17:00", "2027-03-01T18:00", track_id=2, division="men", wind_knots=20
    )
    assert men["division"] == "men"
    junior = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        track_id=2,
        division="junior",
        coach="Cal Coach",
        youngest_age=16,
        start_position="lower",
        athletes=12,
        sleds_used=12,
        helmets_used=12,
        gloves_used=12,
        suits_used=12,
        shoes_used=12,
    )
    assert junior["start_position"] == "lower"


def test_track_status_guard(seeded: sqlite3.Connection) -> None:
    make_track(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        skeleton.set_track_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "skeleton_track_has_future_bookings"
    skeleton.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert skeleton.set_track_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "skeleton_track_not_available"


def test_cli_flags_are_forwarded(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "skeleton.db")

    def run(*argv: str) -> dict[str, object]:
        assert main(["--db", db, "--json", *argv]) == 0
        return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]

    run("init")
    run("customer", "add", "--name", "Ada", "--email", "ada@example.com")
    track = run(
        "skeleton",
        "add-track",
        "--code",
        "SKE9",
        "--name",
        "CLI skeleton track",
        "--kind",
        "refrigerated",
        "--track-size",
        "standard",
        "--capacity",
        "36",
        "--length-m",
        "1150",
        "--curves",
        "15",
        "--drop-m",
        "100",
        "--start-houses",
        "2",
        "--spectator-seats",
        "2800",
        "--changing-rooms",
        "6",
        "--floodlit",
        "--start-grooves",
        "--braking-straight",
        "--timing-system",
        "--scoreboard",
        "--sleds",
        "28",
        "--helmet-sets",
        "36",
        "--glove-sets",
        "34",
        "--suit-sets",
        "32",
        "--shoe-sets",
        "30",
        "--hourly-cents",
        "6800",
        "--deposit-cents",
        "12000",
        "--sled-cents",
        "1400",
        "--helmet-cents",
        "450",
        "--glove-cents",
        "250",
        "--suit-cents",
        "1000",
        "--shoe-cents",
        "350",
    )
    assert track["length_m"] == 1150
    assert track["curves"] == 15
    assert track["drop_m"] == 100
    assert track["start_houses"] == 2
    assert track["spectator_seats"] == 2800
    assert track["changing_rooms"] == 6
    assert track["floodlit"] == 1
    assert track["start_grooves"] == 1
    assert track["braking_straight"] == 1
    assert track["timing_system"] == 1
    assert track["scoreboard"] == 1
    assert track["sleds"] == 28
    assert track["glove_sets"] == 34
    assert track["suit_sets"] == 32
    assert track["shoe_sets"] == 30
    assert track["sled_cents"] == 1400
    assert track["shoe_cents"] == 350
    booking = run(
        "skeleton",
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
        "mixed-team",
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
        "21",
        "--runs",
        "3",
        "--start-position",
        "lower",
        "--ice-prepared",
        "--wind-knots",
        "8",
        "--sleds-used",
        "12",
        "--helmets-used",
        "12",
        "--gloves-used",
        "11",
        "--suits-used",
        "10",
        "--shoes-used",
        "9",
    )
    assert booking["guests"] == 12
    assert booking["format"] == "mixed-team"
    assert booking["purpose"] == "coaching"
    assert booking["division"] == "mixed"
    assert booking["level"] == "advanced"
    assert booking["coach"] == "Cal Coach"
    assert booking["referee"] == "Rob Referee"
    assert booking["starter"] == "Sue Starter"
    assert booking["jury_president"] == "Jo Jury"
    assert booking["youngest_age"] == 21
    assert booking["runs"] == 3
    assert booking["start_position"] == "lower"
    assert booking["ice_prepared"] == 1
    assert booking["wind_knots"] == 8
    assert booking["sleds_used"] == 12
    assert booking["gloves_used"] == 11
    assert booking["suits_used"] == 10
    assert booking["shoes_used"] == 9
