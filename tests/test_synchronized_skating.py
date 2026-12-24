import sqlite3

import pytest

from harborlog import synchronized_skating
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "SY1",
    kind: str = "indoor",
    rink_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int = 32,
    length_cm: int = 6100,
    width_cm: int = 3000,
    ceiling_cm: int = 1500,
    spectator_seats: int = 3000,
    changing_rooms: int = 8,
    floodlit: bool = False,
    scoreboard: bool = True,
    music_system: bool = True,
    judges_stand: bool = True,
    boards: bool = True,
    resurfacer: bool = True,
    skate_pairs: int = 32,
    costume_sets: int = 32,
    glove_sets: int = 32,
) -> dict[str, object]:
    return synchronized_skating.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour synchronized skating rink",
        kind=kind,
        rink_size=rink_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        music_system=music_system,
        judges_stand=judges_stand,
        boards=boards,
        resurfacer=resurfacer,
        skate_pairs=skate_pairs,
        costume_sets=costume_sets,
        glove_sets=glove_sets,
        hourly_cents=5000,
        deposit_cents=8000,
        skate_cents=600,
        costume_cents=900,
        glove_cents=200,
    )


def make_standard(conn: sqlite3.Connection, code: str = "SY2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="standard",
        capacity=24,
        length_cm=5500,
        width_cm=2500,
        ceiling_cm=0,
        spectator_seats=1000,
        changing_rooms=4,
        floodlit=True,
        skate_pairs=24,
        costume_sets=24,
        glove_sets=24,
    )


def make_training(conn: sqlite3.Connection, code: str = "SY3") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="training",
        surface="synthetic-ice",
        capacity=16,
        length_cm=4400,
        width_cm=2100,
        ceiling_cm=0,
        spectator_seats=0,
        changing_rooms=0,
        scoreboard=False,
        music_system=False,
        judges_stand=False,
        boards=False,
        resurfacer=False,
        skate_pairs=16,
        costume_sets=16,
        glove_sets=16,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    skaters: int = 16,
    rink_id: int = 1,
    format: str = "free-skate",
    purpose: str = "competition",
    division: str = "senior",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    technical_controller: str = "Tess Controller",
    music_operator: str = "",
    youngest_age: int = 0,
    elements: int = 10,
    lifts: int = 0,
    program_minutes: int = 4,
    program_runs: int = 1,
    music_declared: bool = True,
    ice_resurfaced: bool = True,
    wind_knots: int = 0,
    skates_used: int = 16,
    costumes_used: int = 16,
    gloves_used: int = 16,
) -> dict[str, object]:
    return synchronized_skating.book_rink(
        conn,
        ACTOR,
        rink_id=rink_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        skaters=skaters,
        format=format,
        purpose=purpose,
        division=division,
        level=level,
        coach=coach,
        referee=referee,
        technical_controller=technical_controller,
        music_operator=music_operator,
        youngest_age=youngest_age,
        elements=elements,
        lifts=lifts,
        program_minutes=program_minutes,
        program_runs=program_runs,
        music_declared=music_declared,
        ice_resurfaced=ice_resurfaced,
        wind_knots=wind_knots,
        skates_used=skates_used,
        costumes_used=costumes_used,
        gloves_used=gloves_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["rink_size"] == "championship"
    assert synchronized_skating.get_rink(seeded, 1)["code"] == "SY1"
    make_standard(seeded)
    assert [r["code"] for r in synchronized_skating.list_rinks(seeded, kind="outdoor")] == ["SY2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_synchronized_skating_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    standard = {
        "kind": "outdoor",
        "rink_size": "standard",
        "capacity": 24,
        "length_cm": 5500,
        "width_cm": 2500,
        "ceiling_cm": 0,
        "floodlit": True,
        "skate_pairs": 24,
        "costume_sets": 24,
        "glove_sets": 24,
    }
    training = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 16,
        "length_cm": 4400,
        "width_cm": 2100,
        "ceiling_cm": 0,
        "scoreboard": False,
        "music_system": False,
        "judges_stand": False,
        "boards": False,
        "resurfacer": False,
        "skate_pairs": 16,
        "costume_sets": 16,
        "glove_sets": 16,
    }
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"rink_size": "full"}, "invalid_choice"),
        ({"surface": "ice"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "synchronized_skating_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "synchronized_skating_championship_surface"),
        ({"capacity": 23}, "invalid_synchronized_skating_capacity"),
        ({"capacity": 33}, "invalid_synchronized_skating_capacity"),
        ({"capacity": True}, "invalid_synchronized_skating_capacity"),
        ({**standard, "capacity": 25}, "invalid_synchronized_skating_capacity"),
        ({**training, "capacity": 7}, "invalid_synchronized_skating_capacity"),
        ({"length_cm": 5599}, "invalid_synchronized_skating_length_cm"),
        ({"length_cm": 6101}, "invalid_synchronized_skating_length_cm"),
        ({**training, "length_cm": 2999}, "invalid_synchronized_skating_length_cm"),
        ({"width_cm": 2599}, "invalid_synchronized_skating_width_cm"),
        ({"width_cm": 3001}, "invalid_synchronized_skating_width_cm"),
        ({**standard, "width_cm": 2501}, "invalid_synchronized_skating_width_cm"),
        ({"ceiling_cm": 599}, "invalid_synchronized_skating_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_synchronized_skating_ceiling_cm"),
        ({**standard, "ceiling_cm": 1000}, "invalid_synchronized_skating_ceiling_cm"),
        ({"spectator_seats": 3001}, "invalid_synchronized_skating_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_synchronized_skating_changing_rooms"),
        ({"floodlit": True}, "synchronized_skating_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_synchronized_skating_scoreboard"),
        ({"music_system": 1}, "invalid_synchronized_skating_music_system"),
        ({"judges_stand": 1}, "invalid_synchronized_skating_judges_stand"),
        ({"boards": 1}, "invalid_synchronized_skating_boards"),
        ({"resurfacer": 1}, "invalid_synchronized_skating_resurfacer"),
        ({"music_system": False}, "synchronized_skating_judges_stand_needs_music"),
        ({"skate_pairs": 33}, "invalid_synchronized_skating_skate_pairs"),
        ({"costume_sets": 33}, "invalid_synchronized_skating_costume_sets"),
        ({"glove_sets": True}, "invalid_synchronized_skating_glove_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    rink = make_rink(
        seeded,
        **{
            **training,
            "capacity": 8,
            "length_cm": 3000,
            "width_cm": 1500,
            "skate_pairs": 8,
            "costume_sets": 8,
            "glove_sets": 8,
        },  # type: ignore[arg-type]
    )
    assert rink["rink_size"] == "training"


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_standard(seeded)
    make_training(seeded)
    short = {"format": "short-program", "elements": 6, "program_minutes": 3}
    exhibition = {
        "format": "exhibition",
        "skaters": 20,
        "elements": 6,
        "program_minutes": 3,
        "skates_used": 20,
        "costumes_used": 20,
        "gloves_used": 20,
    }
    elements = {
        "format": "elements-practice",
        "purpose": "practice",
        "skaters": 8,
        "elements": 4,
        "program_minutes": 2,
        "skates_used": 8,
        "costumes_used": 0,
        "gloves_used": 0,
    }
    for kwargs, code in [
        ({"format": "long"}, "invalid_choice"),
        ({"purpose": "match"}, "invalid_choice"),
        ({"division": "open"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"coach": "x" * 121}, "invalid_synchronized_skating_coach"),
        ({**elements, "purpose": "competition"}, "synchronized_skating_elements_not_competitive"),
        ({"purpose": "coaching"}, "synchronized_skating_coaching_needs_coach"),
        ({"level": "advanced"}, "synchronized_skating_advanced_needs_coach"),
        ({"referee": ""}, "synchronized_skating_competition_needs_referee"),
        (
            {"technical_controller": ""},
            "synchronized_skating_competition_needs_technical_controller",
        ),
        (
            {"purpose": "championship", "program_runs": 2},
            "synchronized_skating_championship_needs_music_operator",
        ),
        (
            {"purpose": "championship", "program_runs": 2, "music_operator": "rae referee"},
            "synchronized_skating_music_operator_is_referee",
        ),
        (
            {
                "purpose": "championship",
                "program_runs": 2,
                "music_operator": "Tess Controller",
            },
            "synchronized_skating_music_operator_is_technical_controller",
        ),
        (
            {"technical_controller": "rae referee"},
            "synchronized_skating_technical_controller_is_referee",
        ),
        (
            {
                "purpose": "championship",
                "program_runs": 2,
                "music_operator": "Mia Music",
                "level": "beginner",
                "division": "novice",
                "youngest_age": 12,
                "coach": "Sam Coach",
            },
            "synchronized_skating_beginner_championship",
        ),
        ({"level": "beginner"}, "synchronized_skating_beginner_division"),
        ({"skaters": 11}, "invalid_synchronized_skating_players"),
        (
            {"skaters": 17, "skates_used": 17, "costumes_used": 17},
            "invalid_synchronized_skating_players",
        ),
        (
            {**exhibition, "skaters": 7, "skates_used": 7, "costumes_used": 7, "gloves_used": 7},
            "invalid_synchronized_skating_players",
        ),
        ({**elements, "skaters": 3, "skates_used": 3}, "invalid_synchronized_skating_players"),
        ({"youngest_age": 7}, "synchronized_skating_too_young"),
        ({"youngest_age": 10, "division": "novice"}, "synchronized_skating_junior_needs_coach"),
        ({"division": "junior", "youngest_age": 18}, "synchronized_skating_junior_division_age"),
        ({"division": "masters", "youngest_age": 30}, "synchronized_skating_masters_division_age"),
        (
            {"division": "novice", "youngest_age": 18},
            "synchronized_skating_novice_division_age",
        ),
        ({"youngest_age": 14, "coach": "Sam Coach"}, "synchronized_skating_senior_division_age"),
        ({"elements": 7}, "invalid_synchronized_skating_elements"),
        ({"elements": 13}, "invalid_synchronized_skating_elements"),
        ({**short, "elements": 8}, "invalid_synchronized_skating_elements"),
        ({**elements, "elements": 9}, "invalid_synchronized_skating_elements"),
        ({"program_minutes": 3}, "invalid_synchronized_skating_program_minutes"),
        ({"program_minutes": 6}, "invalid_synchronized_skating_program_minutes"),
        ({**short, "program_minutes": 4}, "invalid_synchronized_skating_program_minutes"),
        ({"program_runs": 0}, "invalid_synchronized_skating_program_runs"),
        ({"program_runs": 13}, "invalid_synchronized_skating_program_runs"),
        (
            {"purpose": "championship", "music_operator": "Mia Music"},
            "invalid_synchronized_skating_program_runs",
        ),
        ({"lifts": 5}, "invalid_synchronized_skating_lifts"),
        ({"lifts": -1}, "invalid_synchronized_skating_lifts"),
        ({**short, "lifts": 1}, "synchronized_skating_lifts_format"),
        ({**elements, "lifts": 1}, "synchronized_skating_lifts_format"),
        (
            {"division": "novice", "youngest_age": 16, "lifts": 1},
            "synchronized_skating_lifts_division",
        ),
        (
            {"division": "masters", "youngest_age": 35, "lifts": 1},
            "synchronized_skating_lifts_division",
        ),
        (
            {"division": "junior", "youngest_age": 12, "coach": "Sam Coach", "lifts": 1},
            "synchronized_skating_lifts_age",
        ),
        ({"music_declared": 1}, "invalid_synchronized_skating_music_declared"),
        ({"music_declared": False}, "synchronized_skating_competition_needs_music"),
        ({"ice_resurfaced": 1}, "invalid_synchronized_skating_ice_resurfaced"),
        ({"ice_resurfaced": False}, "synchronized_skating_competition_needs_resurfaced_ice"),
        ({"wind_knots": 61}, "invalid_synchronized_skating_wind_knots"),
        ({"skates_used": 17}, "invalid_synchronized_skating_skates_used"),
        ({"costumes_used": 17}, "invalid_synchronized_skating_costumes_used"),
        ({"gloves_used": 17}, "invalid_synchronized_skating_gloves_used"),
        ({"skates_used": 15}, "synchronized_skating_competition_needs_skates"),
        ({"costumes_used": 15}, "synchronized_skating_competition_needs_costumes"),
        (
            {
                "purpose": "championship",
                "program_runs": 2,
                "music_operator": "Mia Music",
                "gloves_used": 15,
            },
            "synchronized_skating_championship_needs_gloves",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert synchronized_skating.list_bookings(seeded) == []
    for rink_id, kwargs, code in [
        (3, {}, "synchronized_skating_format_needs_full_rink"),
        (3, short, "synchronized_skating_format_needs_full_rink"),
        (
            2,
            {"purpose": "championship", "program_runs": 2, "music_operator": "Mia Music"},
            "synchronized_skating_championship_needs_championship_rink",
        ),
        (1, {"wind_knots": 1}, "synchronized_skating_indoor_wind"),
        (2, {"wind_knots": 16}, "synchronized_skating_wind_too_strong"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=rink_id, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    for field, code in [
        ("music_system", "synchronized_skating_competition_needs_music_system"),
        ("boards", "synchronized_skating_competition_needs_boards"),
        ("resurfacer", "synchronized_skating_competition_needs_resurfacer"),
    ]:
        make_rink(seeded, code=f"SY-{field}", **{field: False, "judges_stand": False})  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:30",
                rink_id=4 + ("music_system boards resurfacer".split().index(field)),
            )
        assert exc.value.code == code
    make_rink(seeded, code="SY7", scoreboard=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            rink_id=7,
            purpose="championship",
            program_runs=2,
            music_operator="Mia Music",
        )
    assert exc.value.code == "synchronized_skating_championship_needs_scoreboard"
    make_rink(seeded, code="SY8", judges_stand=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            rink_id=8,
            purpose="championship",
            program_runs=2,
            music_operator="Mia Music",
        )
    assert exc.value.code == "synchronized_skating_championship_needs_judges_stand"
    make_rink(seeded, code="SY9", skate_pairs=10, costume_sets=10, glove_sets=10)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=9)
    assert exc.value.code == "synchronized_skating_skates_exceed_rink"
    # Window: one 4-minute run plus reset and twenty breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:28")
    assert exc.value.code == "synchronized_skating_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T17:47",
            purpose="championship",
            program_runs=2,
            music_operator="Mia Music",
        )
    assert exc.value.code == "synchronized_skating_window_too_short"
    assert synchronized_skating.list_bookings(seeded) == []
    # Boundaries skate.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T17:48",
        purpose="championship",
        program_runs=2,
        music_operator="Mia Music",
        level="advanced",
        coach="Sam Coach",
        lifts=2,
        youngest_age=16,
    )
    book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T18:30",
        division="junior",
        youngest_age=13,
        coach="Sam Coach",
        lifts=1,
    )
    book(seeded, "2027-03-03T17:00", "2027-03-03T18:30", division="masters", youngest_age=35)
    book(
        seeded,
        "2027-03-04T17:00",
        "2027-03-04T18:30",
        division="novice",
        youngest_age=12,
        coach="Sam Coach",
        level="beginner",
    )
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=2, wind_knots=15)
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        rink_id=3,
        referee="",
        technical_controller="",
        music_declared=False,
        ice_resurfaced=False,
        **elements,
    )  # type: ignore[arg-type]
    practice = elements | {
        "referee": "",
        "technical_controller": "",
        "music_declared": False,
        "ice_resurfaced": False,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T18:00", "2027-03-02T19:01", rink_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "synchronized_skating_rink_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T23:00", "2027-03-03T00:30", rink_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "synchronized_skating_rink_not_floodlit"
    book(seeded, "2027-03-02T18:00", "2027-03-02T19:00", rink_id=3, **practice)  # type: ignore[arg-type]


def test_overlap_adjacency_and_length(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30")
    assert exc.value.code == "synchronized_skating_rink_occupied"
    book(seeded, "2027-03-01T18:30", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T13:00", "2027-03-02T18:01")
    assert exc.value.code == "synchronized_skating_booking_too_long"
    book(seeded, "2027-03-02T13:00", "2027-03-02T18:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["skate_cents"] == 600
    assert booking["costume_cents"] == 900
    synchronized_skating.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = synchronized_skating.invoice_booking(
        seeded, ACTOR, booking_id=1, due_date="2027-03-15"
    )
    # 1.5h bills 2 started hours at 5000, 16 skates at 600,
    # 16 costumes at 900 and 16 gloves at 200.
    assert invoice["total_cents"] == 10000 + 9600 + 14400 + 3200
    with pytest.raises(MoorwiseError) as exc:
        synchronized_skating.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "synchronized_skating_booking_already_invoiced"
    synchronized_skating.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = synchronized_skating.synchronized_skating_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["rinks_by_rink_size"] == {"championship": 1, "standard": 0, "training": 0}
    assert report["rinks_by_surface"] == {
        "artificial-ice": 1,
        "natural-ice": 0,
        "synthetic-ice": 0,
    }
    assert report["floodlit_rinks"] == 0
    assert report["scoreboard_rinks"] == 1
    assert report["music_system_rinks"] == 1
    assert report["judges_stand_rinks"] == 1
    assert report["boards_rinks"] == 1
    assert report["resurfacer_rinks"] == 1
    assert report["spectator_seats"] == 3000
    assert report["changing_rooms"] == 8
    assert report["skate_pairs"] == 32
    assert report["costume_sets"] == 32
    assert report["glove_sets"] == 32
    assert report["skaters"] == 16
    assert report["elements"] == 10
    assert report["lifts"] == 0
    assert report["program_runs"] == 1
    assert report["skates_used"] == 16
    assert report["costumes_used"] == 16
    assert report["gloves_used"] == 16
    assert report["bookings_by_format"] == {
        "free-skate": 1,
        "short-program": 0,
        "exhibition": 0,
        "elements-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "competition": 1,
        "practice": 0,
        "coaching": 0,
        "championship": 0,
    }
    assert report["bookings_by_division"] == {
        "senior": 1,
        "junior": 0,
        "novice": 0,
        "masters": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    synchronized_skating.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        synchronized_skating.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "synchronized_skating_deposit_forfeit_needs_completed"
    synchronized_skating.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        synchronized_skating.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "synchronized_skating_deposit_already_settled"
    booking = synchronized_skating.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        skaters=4,
        format="elements-practice",
        purpose="practice",
        elements=2,
        program_minutes=1,
    )
    assert booking["id"] == 2
    synchronized_skating.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = synchronized_skating.invoice_booking(
        seeded, ACTOR, booking_id=2, due_date="2027-03-15"
    )
    assert invoice["total_cents"] == 5000


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        synchronized_skating.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "synchronized_skating_rink_has_future_bookings"
    synchronized_skating.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert synchronized_skating.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == (
        "maintenance"
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "synchronized_skating_rink_not_available"
