import sqlite3

import pytest

from harborlog import figure_skating
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(conn: sqlite3.Connection, code: str = "FS1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "code": code,
        "name": "Harbour figure skating rink",
        "kind": "indoor",
        "rink_size": "championship",
        "surface": "artificial-ice",
        "capacity": 40,
        "length_cm": 6000,
        "width_cm": 3000,
        "ceiling_cm": 1000,
        "spectator_seats": 5000,
        "changing_rooms": 8,
        "floodlit": False,
        "boards": True,
        "scoreboard": True,
        "music_system": True,
        "judging_stand": True,
        "resurfacer": True,
        "skate_pairs": 40,
        "helmet_sets": 40,
        "glove_sets": 40,
        "costume_sets": 40,
        "hourly_cents": 5000,
        "deposit_cents": 9000,
        "skate_cents": 700,
        "helmet_cents": 400,
        "glove_cents": 200,
        "costume_cents": 900,
    }
    args.update(over)
    return figure_skating.create_rink(conn, ACTOR, **args)  # type: ignore[arg-type]


def make_outdoor(conn: sqlite3.Connection, code: str = "FS2", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "rink_size": "standard",
        "surface": "natural-ice",
        "capacity": 32,
        "length_cm": 5400,
        "width_cm": 2600,
        "ceiling_cm": 0,
        "spectator_seats": 1000,
        "changing_rooms": 4,
        "floodlit": True,
        "skate_pairs": 32,
        "helmet_sets": 32,
        "glove_sets": 32,
        "costume_sets": 32,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)


def make_training(conn: sqlite3.Connection, code: str = "FS3", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 20,
        "length_cm": 4200,
        "width_cm": 2000,
        "ceiling_cm": 0,
        "spectator_seats": 0,
        "changing_rooms": 0,
        "floodlit": False,
        "boards": False,
        "scoreboard": False,
        "music_system": False,
        "judging_stand": False,
        "resurfacer": False,
        "skate_pairs": 20,
        "helmet_sets": 20,
        "glove_sets": 20,
        "costume_sets": 20,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)


def book(
    conn: sqlite3.Connection,
    starts: str = "2027-03-01T17:00",
    ends_at: str = "2027-03-01T19:00",
    **over: object,
) -> dict[str, object]:
    args: dict[str, object] = {
        "rink_id": 1,
        "customer_id": 1,
        "starts_at": starts,
        "ends_at": ends_at,
        "skaters": 12,
        "format": "singles",
        "purpose": "competition",
        "division": "women",
        "level": "all-levels",
        "coach": "",
        "referee": "Rob Referee",
        "judge": "Jay Judge",
        "technical_specialist": "",
        "youngest_age": 0,
        "segment": "free-skate",
        "routines": 12,
        "program_minutes": 4,
        "ice_resurfaced": True,
        "music_cleared": True,
        "wind_knots": 0,
        "skates_used": 12,
        "helmets_used": 0,
        "gloves_used": 12,
        "costumes_used": 12,
    }
    args.update(over)
    return figure_skating.book_rink(conn, ACTOR, **args)  # type: ignore[arg-type]


def refused(conn: sqlite3.Connection, code: str, **over: object) -> None:
    with pytest.raises(MoorwiseError) as exc:
        book(conn, **over)
    assert exc.value.code == code


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["rink_size"] == "championship"
    assert figure_skating.get_rink(seeded, 1)["code"] == "FS1"
    make_outdoor(seeded)
    assert [r["code"] for r in figure_skating.list_rinks(seeded, kind="outdoor")] == ["FS2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_figure_skating_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"surface": "natural-ice"}, "figure_skating_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "figure_skating_synthetic_ice_needs_small_rink"),
        ({"boards": False}, "figure_skating_rink_needs_boards"),
        (
            {"music_system": False},
            "figure_skating_judging_stand_needs_music",
        ),
        ({"capacity": 23}, "invalid_figure_skating_capacity"),
        ({"length_cm": 5700}, "invalid_figure_skating_length_cm"),
        ({"width_cm": 2700}, "invalid_figure_skating_width_cm"),
        ({"ceiling_cm": 500}, "invalid_figure_skating_ceiling_cm"),
        ({"spectator_seats": 5001}, "invalid_figure_skating_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_figure_skating_changing_rooms"),
        ({"skate_pairs": 41}, "invalid_figure_skating_skate_pairs"),
    ]
    for over, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **over)
        assert exc.value.code == code, over
    assert figure_skating.list_rinks(seeded) == []
    # A training rink may carry no boards or judging stand.
    training = make_training(seeded)
    assert training["boards"] == 0
    assert training["judging_stand"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    refused(seeded, "figure_skating_technique_not_competitive", format="technique-practice")
    refused(
        seeded,
        "figure_skating_partnered_division",
        format="pairs",
        routines=6,
    )
    refused(
        seeded,
        "figure_skating_synchronized_division",
        format="synchronized",
        division="men",
        skaters=16,
        routines=2,
        program_minutes=5,
        skates_used=16,
        gloves_used=16,
        costumes_used=16,
    )
    refused(
        seeded,
        "figure_skating_ice_dance_segment",
        format="ice-dance",
        division="mixed",
        routines=6,
    )
    refused(seeded, "figure_skating_dance_segment", segment="rhythm-dance", program_minutes=3)
    refused(
        seeded,
        "figure_skating_exhibition_not_competitive",
        segment="exhibition",
        program_minutes=3,
    )
    refused(
        seeded,
        "figure_skating_coaching_needs_coach",
        purpose="coaching",
        referee="",
        judge="",
    )
    refused(seeded, "figure_skating_advanced_needs_coach", level="advanced")
    refused(seeded, "figure_skating_competition_needs_referee", referee="")
    refused(seeded, "figure_skating_competition_needs_judge", judge="")
    refused(
        seeded,
        "figure_skating_championship_needs_technical_specialist",
        purpose="championship",
    )
    refused(
        seeded,
        "figure_skating_judge_is_referee",
        purpose="championship",
        technical_specialist="Tess Specialist",
        judge="rob referee",
    )
    refused(
        seeded,
        "figure_skating_technical_specialist_is_referee",
        purpose="championship",
        technical_specialist="Rob Referee",
    )
    refused(
        seeded,
        "figure_skating_technical_specialist_is_judge",
        purpose="championship",
        technical_specialist="Jay Judge",
    )
    refused(
        seeded,
        "figure_skating_beginner_championship",
        purpose="championship",
        technical_specialist="Tess Specialist",
        level="beginner",
    )
    refused(seeded, "invalid_figure_skating_players", skaters=25)
    refused(
        seeded,
        "invalid_figure_skating_players",
        format="synchronized",
        division="mixed",
        skaters=7,
        routines=2,
        program_minutes=5,
    )
    refused(
        seeded,
        "invalid_figure_skating_skaters",
        format="pairs",
        division="mixed",
        skaters=11,
        routines=6,
    )
    refused(seeded, "figure_skating_too_young", youngest_age=4)
    refused(
        seeded,
        "figure_skating_junior_needs_coach",
        youngest_age=10,
        helmets_used=12,
    )
    refused(
        seeded,
        "figure_skating_junior_division_age",
        division="junior",
        youngest_age=18,
        coach="Cal Coach",
    )
    refused(
        seeded,
        "figure_skating_masters_division_age",
        division="masters",
        youngest_age=30,
    )
    refused(seeded, "invalid_figure_skating_routines", routines=0)
    refused(seeded, "invalid_figure_skating_program_minutes", program_minutes=1)
    refused(
        seeded,
        "invalid_figure_skating_program_minutes",
        segment="short-program",
        program_minutes=4,
    )
    refused(seeded, "invalid_figure_skating_program_minutes", program_minutes=2)
    refused(
        seeded,
        "invalid_figure_skating_program_minutes",
        purpose="practice",
        referee="",
        judge="",
        segment="exhibition",
        program_minutes=5,
        routines=1,
    )
    refused(
        seeded,
        "invalid_figure_skating_program_minutes",
        division="junior",
        youngest_age=12,
        coach="Cal Coach",
        helmets_used=12,
        program_minutes=5,
    )
    refused(
        seeded,
        "invalid_figure_skating_program_minutes",
        format="synchronized",
        division="mixed",
        skaters=16,
        routines=2,
        program_minutes=3,
        skates_used=16,
        gloves_used=16,
        costumes_used=16,
    )
    refused(seeded, "invalid_figure_skating_program_minutes", program_minutes=3)
    refused(
        seeded,
        "invalid_figure_skating_routines",
        format="synchronized",
        division="mixed",
        skaters=16,
        routines=3,
        program_minutes=5,
        skates_used=16,
        gloves_used=16,
        costumes_used=16,
    )
    refused(seeded, "invalid_figure_skating_routines", routines=6)
    refused(
        seeded,
        "invalid_figure_skating_routines",
        format="pairs",
        division="mixed",
        routines=3,
    )
    refused(seeded, "figure_skating_competition_needs_music", music_cleared=False)
    refused(
        seeded,
        "figure_skating_competition_needs_resurfaced_ice",
        ice_resurfaced=False,
    )
    refused(seeded, "invalid_figure_skating_skates_used", skates_used=13)
    refused(seeded, "figure_skating_competition_needs_skates", skates_used=11)
    refused(seeded, "figure_skating_competition_needs_costumes", costumes_used=11)
    refused(
        seeded,
        "figure_skating_junior_needs_helmets",
        purpose="practice",
        referee="",
        judge="",
        coach="Cal Coach",
        youngest_age=10,
        segment="exhibition",
        program_minutes=3,
        routines=1,
        helmets_used=11,
        costumes_used=0,
    )
    # Window too short for 12 routines x 4 minutes + 20 breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "figure_skating_window_too_short"
    assert figure_skating.list_bookings(seeded) == []


def test_booking_rink_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    make_training(
        seeded,
        boards=True,
        scoreboard=True,
        music_system=True,
        judging_stand=True,
        resurfacer=True,
    )
    refused(
        seeded,
        "figure_skating_synchronized_needs_full_rink",
        rink_id=3,
        format="synchronized",
        division="mixed",
        skaters=16,
        routines=2,
        program_minutes=5,
        skates_used=16,
        gloves_used=16,
        costumes_used=16,
    )
    refused(
        seeded,
        "figure_skating_technique_needs_small_rink",
        format="technique-practice",
        purpose="practice",
        referee="",
        judge="",
        segment="exhibition",
        program_minutes=3,
        routines=1,
        costumes_used=0,
    )
    refused(
        seeded,
        "figure_skating_championship_needs_championship_rink",
        rink_id=2,
        purpose="championship",
        technical_specialist="Tess Specialist",
    )
    make_training(seeded, code="FS4")
    refused(seeded, "figure_skating_competition_needs_boards", rink_id=4)
    make_training(seeded, code="FS5", boards=True)
    refused(seeded, "figure_skating_competition_needs_music_system", rink_id=5)
    make_training(seeded, code="FS6", boards=True, music_system=True)
    refused(seeded, "figure_skating_competition_needs_judging_stand", rink_id=6)
    make_training(
        seeded,
        code="FS7",
        boards=True,
        music_system=True,
        judging_stand=True,
    )
    refused(seeded, "figure_skating_competition_needs_resurfacer", rink_id=7)
    make_rink(seeded, code="FS8", scoreboard=False)
    refused(
        seeded,
        "figure_skating_championship_needs_scoreboard",
        rink_id=8,
        purpose="championship",
        technical_specialist="Tess Specialist",
    )
    refused(seeded, "figure_skating_indoor_wind", wind_knots=5)
    refused(seeded, "figure_skating_wind_too_strong", rink_id=2, wind_knots=16)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:30",
            rink_id=4,
            format="technique-practice",
            purpose="practice",
            referee="",
            judge="",
            skaters=4,
            segment="exhibition",
            program_minutes=3,
            routines=1,
            skates_used=4,
            gloves_used=4,
            costumes_used=0,
        )
    assert exc.value.code == "figure_skating_rink_not_floodlit"
    make_rink(seeded, code="FS9", skate_pairs=11)
    refused(seeded, "figure_skating_skates_exceed_rink", rink_id=9)
    refused(
        seeded,
        "figure_skating_rink_too_small",
        rink_id=4,
        format="technique-practice",
        purpose="practice",
        referee="",
        judge="",
        skaters=24,
        segment="exhibition",
        program_minutes=3,
        routines=1,
        skates_used=20,
        gloves_used=20,
        costumes_used=0,
    )
    assert figure_skating.list_bookings(seeded) == []

    first = book(seeded, rink_id=2, wind_knots=15)
    assert first["wind_knots"] == 15
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00", rink_id=2)
    assert exc.value.code == "figure_skating_rink_occupied"
    second = book(seeded, "2027-03-01T19:00", "2027-03-01T21:00", rink_id=2)
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded)
    assert booking["skate_cents"] == 700
    assert booking["costume_cents"] == 900
    figure_skating.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = figure_skating.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2 hours at 5000, 12 skates at 700, 12 gloves at 200 and
    # 12 costumes at 900; no helmets hired.
    assert invoice["total_cents"] == 10000 + 8400 + 2400 + 10800
    with pytest.raises(MoorwiseError) as exc:
        figure_skating.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "figure_skating_booking_already_invoiced"
    figure_skating.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = figure_skating.figure_skating_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["rinks_by_rink_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["rinks_by_surface"] == {
        "artificial-ice": 1,
        "natural-ice": 0,
        "synthetic-ice": 0,
    }
    assert report["floodlit_rinks"] == 0
    assert report["boards_rinks"] == 1
    assert report["scoreboard_rinks"] == 1
    assert report["music_system_rinks"] == 1
    assert report["judging_stand_rinks"] == 1
    assert report["resurfacer_rinks"] == 1
    assert report["spectator_seats"] == 5000
    assert report["skate_pairs"] == 40
    assert report["skaters"] == 12
    assert report["routines"] == 12
    assert report["program_minutes"] == 4
    assert report["skates_used"] == 12
    assert report["costumes_used"] == 12
    assert report["bookings_by_format"] == {
        "singles": 1,
        "pairs": 0,
        "ice-dance": 0,
        "synchronized": 0,
        "technique-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "competition": 1,
        "practice": 0,
        "coaching": 0,
        "championship": 0,
    }
    assert report["bookings_by_segment"] == {
        "short-program": 0,
        "free-skate": 1,
        "rhythm-dance": 0,
        "free-dance": 0,
        "exhibition": 0,
    }
    assert report["deposits_forfeited_cents"] == 9000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_training(seeded)
    book(seeded)
    figure_skating.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        figure_skating.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "figure_skating_deposit_forfeit_needs_completed"
    figure_skating.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        figure_skating.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "figure_skating_deposit_already_settled"
    practice = figure_skating.book_rink(
        seeded,
        ACTOR,
        rink_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        skaters=4,
        format="technique-practice",
        purpose="practice",
        segment="exhibition",
        program_minutes=3,
        skates_used=4,
    )
    assert practice["id"] == 2
    figure_skating.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = figure_skating.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 5000 + 4 * 700


def test_championship_and_partnered_formats(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    # Championship synchronized: 2 routines x 5 minutes + 30 breaks.
    championship = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:10",
        format="synchronized",
        purpose="championship",
        division="mixed",
        level="advanced",
        coach="Cal Coach",
        technical_specialist="Tess Specialist",
        skaters=16,
        routines=2,
        program_minutes=5,
        skates_used=16,
        gloves_used=16,
        costumes_used=16,
    )
    assert championship["format"] == "synchronized"
    dance = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        rink_id=2,
        format="ice-dance",
        division="junior",
        coach="Cal Coach",
        youngest_age=12,
        segment="rhythm-dance",
        routines=6,
        program_minutes=3,
        helmets_used=12,
        wind_knots=15,
    )
    assert dance["segment"] == "rhythm-dance"
    pairs = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:30",
        rink_id=2,
        format="pairs",
        division="masters",
        youngest_age=35,
        routines=6,
        wind_knots=15,
    )
    assert pairs["division"] == "masters"


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        figure_skating.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "figure_skating_rink_has_future_bookings"
    figure_skating.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert figure_skating.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == (
        "maintenance"
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "figure_skating_rink_not_available"
