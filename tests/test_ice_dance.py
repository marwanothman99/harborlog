import sqlite3

import pytest

from harborlog import ice_dance
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(conn: sqlite3.Connection, code: str = "ID1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "code": code,
        "name": "Harbour ice dance rink",
        "kind": "indoor",
        "rink_size": "championship",
        "surface": "artificial-ice",
        "capacity": 24,
        "length_cm": 6000,
        "width_cm": 3000,
        "ceiling_cm": 900,
        "spectator_seats": 3000,
        "changing_rooms": 8,
        "floodlit": False,
        "scoreboard": True,
        "sound_system": True,
        "judges_stand": True,
        "kiss_and_cry": True,
        "boards": True,
        "resurfacer": True,
        "skate_pairs": 24,
        "costume_sets": 24,
        "glove_sets": 24,
        "helmet_sets": 24,
        "hourly_cents": 5000,
        "deposit_cents": 10000,
        "skate_cents": 700,
        "costume_cents": 900,
        "glove_cents": 200,
        "helmet_cents": 300,
    }
    args.update(over)
    return ice_dance.create_rink(conn, ACTOR, **args)  # type: ignore[arg-type]


def make_outdoor(conn: sqlite3.Connection, code: str = "ID2", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "rink_size": "standard",
        "surface": "natural-ice",
        "capacity": 16,
        "length_cm": 5000,
        "width_cm": 2400,
        "ceiling_cm": 0,
        "spectator_seats": 500,
        "changing_rooms": 2,
        "floodlit": True,
        "skate_pairs": 16,
        "costume_sets": 16,
        "glove_sets": 16,
        "helmet_sets": 16,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)


def make_training(conn: sqlite3.Connection, code: str = "ID3", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 12,
        "length_cm": 4000,
        "width_cm": 2000,
        "ceiling_cm": 0,
        "spectator_seats": 0,
        "changing_rooms": 0,
        "floodlit": False,
        "scoreboard": False,
        "sound_system": False,
        "judges_stand": False,
        "kiss_and_cry": False,
        "boards": False,
        "resurfacer": False,
        "skate_pairs": 12,
        "costume_sets": 12,
        "glove_sets": 12,
        "helmet_sets": 12,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)


def book(
    conn: sqlite3.Connection,
    starts: str = "2027-03-01T17:00",
    ends_at: str = "2027-03-01T20:00",
    **over: object,
) -> dict[str, object]:
    args: dict[str, object] = {
        "rink_id": 1,
        "customer_id": 1,
        "starts_at": starts,
        "ends_at": ends_at,
        "dancers": 8,
        "format": "free-dance",
        "purpose": "competition",
        "division": "mixed",
        "level": "all-levels",
        "coach": "",
        "referee": "Rae Referee",
        "technical_controller": "",
        "technical_specialist": "Tess Specialist",
        "youngest_age": 0,
        "program_minutes": 4,
        "performances": 4,
        "lifts": 3,
        "music_declared": True,
        "ice_resurfaced": True,
        "wind_knots": 0,
        "skates_used": 8,
        "costumes_used": 8,
        "gloves_used": 8,
        "helmets_used": 0,
    }
    args.update(over)
    return ice_dance.book_rink(conn, ACTOR, **args)  # type: ignore[arg-type]


def refused(conn: sqlite3.Connection, code: str, **over: object) -> None:
    with pytest.raises(MoorwiseError) as exc:
        book(conn, **over)
    assert exc.value.code == code


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["rink_size"] == "championship"
    assert ice_dance.get_rink(seeded, 1)["code"] == "ID1"
    make_outdoor(seeded)
    assert [r["code"] for r in ice_dance.list_rinks(seeded, kind="outdoor")] == ["ID2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_ice_dance_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"surface": "natural-ice"}, "ice_dance_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "ice_dance_championship_surface"),
        ({"capacity": 11}, "invalid_ice_dance_capacity"),
        ({"length_cm": 5500}, "invalid_ice_dance_length_cm"),
        ({"width_cm": 2500}, "invalid_ice_dance_width_cm"),
        ({"ceiling_cm": 500}, "invalid_ice_dance_ceiling_cm"),
        ({"spectator_seats": 3001}, "invalid_ice_dance_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_ice_dance_changing_rooms"),
        ({"boards": False}, "ice_dance_rink_needs_boards"),
        ({"judges_stand": False}, "ice_dance_kiss_and_cry_needs_judges_stand"),
        ({"costume_sets": 25}, "invalid_ice_dance_costume_sets"),
    ]
    for over, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **over)
        assert exc.value.code == code, over
    assert ice_dance.list_rinks(seeded) == []
    # Training rinks may stand unboarded with no fittings.
    training = make_training(seeded)
    assert training["boards"] == 0
    assert training["sound_system"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    refused(
        seeded,
        "ice_dance_technique_not_competitive",
        format="technique-practice",
        lifts=0,
    )
    refused(seeded, "ice_dance_coaching_needs_coach", purpose="coaching", referee="")
    refused(seeded, "ice_dance_advanced_needs_coach", level="advanced")
    refused(seeded, "ice_dance_competition_needs_referee", referee="")
    refused(
        seeded,
        "ice_dance_competition_needs_technical_specialist",
        technical_specialist="",
    )
    refused(
        seeded,
        "ice_dance_championship_needs_technical_controller",
        purpose="championship",
    )
    refused(
        seeded,
        "ice_dance_technical_specialist_is_referee",
        technical_specialist="rae referee",
    )
    refused(
        seeded,
        "ice_dance_beginner_championship",
        purpose="championship",
        technical_controller="Con Controller",
        level="beginner",
    )
    refused(seeded, "invalid_ice_dance_players", dancers=1, skates_used=1, costumes_used=1)
    refused(
        seeded,
        "invalid_ice_dance_dancers",
        dancers=7,
        skates_used=7,
        costumes_used=7,
        gloves_used=7,
    )
    refused(seeded, "ice_dance_couple_division", division="women")
    refused(seeded, "ice_dance_too_young", youngest_age=4)
    refused(seeded, "ice_dance_junior_needs_coach", youngest_age=10, lifts=0, helmets_used=8)
    refused(seeded, "ice_dance_junior_division_age", division="junior", youngest_age=18)
    refused(seeded, "ice_dance_masters_division_age", division="masters", youngest_age=30)
    refused(seeded, "invalid_ice_dance_program_minutes", program_minutes=5)
    refused(
        seeded,
        "invalid_ice_dance_program_minutes",
        format="rhythm-dance",
        program_minutes=4,
        lifts=1,
    )
    refused(
        seeded,
        "invalid_ice_dance_program_minutes",
        division="junior",
        youngest_age=16,
        coach="Cal Coach",
        helmets_used=8,
    )
    refused(seeded, "invalid_ice_dance_program_minutes", program_minutes=3)
    refused(seeded, "invalid_ice_dance_performances", performances=0)
    refused(seeded, "invalid_ice_dance_performances", performances=3)
    refused(
        seeded,
        "invalid_ice_dance_performances",
        format="solo-dance",
        division="women",
        program_minutes=3,
        lifts=0,
        performances=7,
    )
    refused(seeded, "invalid_ice_dance_lifts", lifts=6)
    refused(seeded, "invalid_ice_dance_lifts", lifts=4)
    refused(
        seeded,
        "invalid_ice_dance_lifts",
        format="pattern-dance",
        program_minutes=2,
        lifts=1,
    )
    refused(
        seeded,
        "invalid_ice_dance_lifts",
        format="rhythm-dance",
        program_minutes=3,
        lifts=0,
    )
    refused(seeded, "invalid_ice_dance_lifts", lifts=1)
    refused(
        seeded,
        "ice_dance_junior_lifts",
        youngest_age=10,
        coach="Cal Coach",
        helmets_used=8,
    )
    refused(seeded, "ice_dance_competition_needs_music", music_declared=False)
    refused(seeded, "ice_dance_competition_needs_resurfaced_ice", ice_resurfaced=False)
    refused(seeded, "invalid_ice_dance_skates_used", skates_used=9)
    refused(seeded, "ice_dance_competition_needs_skates", skates_used=7)
    refused(seeded, "ice_dance_competition_needs_costumes", costumes_used=7)
    refused(
        seeded,
        "ice_dance_championship_needs_gloves",
        purpose="championship",
        technical_controller="Con Controller",
        gloves_used=7,
    )
    refused(
        seeded,
        "ice_dance_junior_needs_helmets",
        purpose="practice",
        referee="",
        technical_specialist="",
        youngest_age=10,
        coach="Cal Coach",
        lifts=0,
        helmets_used=7,
    )
    # Window too short for 4 x (4 + 2) + 20 breaks = 44 minutes.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:30")
    assert exc.value.code == "ice_dance_window_too_short"
    assert ice_dance.list_bookings(seeded) == []


def test_booking_rink_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    make_training(
        seeded,
        sound_system=True,
        judges_stand=True,
        resurfacer=True,
        boards=True,
    )
    refused(seeded, "ice_dance_format_needs_full_rink", rink_id=3)
    refused(
        seeded,
        "ice_dance_championship_needs_championship_rink",
        rink_id=2,
        purpose="championship",
        technical_controller="Con Controller",
    )
    make_rink(seeded, code="ID4", sound_system=False)
    refused(seeded, "ice_dance_competition_needs_sound_system", rink_id=4)
    make_rink(seeded, code="ID5", judges_stand=False, kiss_and_cry=False)
    refused(seeded, "ice_dance_competition_needs_judges_stand", rink_id=5)
    make_rink(seeded, code="ID6", resurfacer=False)
    refused(seeded, "ice_dance_competition_needs_resurfacer", rink_id=6)
    make_rink(seeded, code="ID7", scoreboard=False)
    refused(
        seeded,
        "ice_dance_championship_needs_scoreboard",
        rink_id=7,
        purpose="championship",
        technical_controller="Con Controller",
    )
    make_rink(seeded, code="ID8", kiss_and_cry=False)
    refused(
        seeded,
        "ice_dance_championship_needs_kiss_and_cry",
        rink_id=8,
        purpose="championship",
        technical_controller="Con Controller",
    )
    refused(seeded, "ice_dance_indoor_wind", wind_knots=5)
    refused(seeded, "ice_dance_wind_too_strong", rink_id=2, wind_knots=16)
    make_training(seeded, code="ID9")
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T19:30",
            rink_id=9,
            format="solo-dance",
            purpose="practice",
            division="women",
            referee="",
            technical_specialist="",
            dancers=2,
            program_minutes=3,
            performances=2,
            lifts=0,
            music_declared=False,
            ice_resurfaced=False,
            skates_used=2,
            costumes_used=2,
            gloves_used=0,
        )
    assert exc.value.code == "ice_dance_rink_not_floodlit"
    make_rink(seeded, code="ID10", costume_sets=7)
    refused(seeded, "ice_dance_costumes_exceed_rink", rink_id=10)
    refused(
        seeded,
        "guests_exceed_capacity",
        dancers=26,
        purpose="practice",
        referee="",
        technical_specialist="",
        music_declared=False,
        ice_resurfaced=False,
        skates_used=24,
        costumes_used=24,
        gloves_used=24,
    )
    assert ice_dance.list_bookings(seeded) == []

    first = book(seeded, rink_id=2, wind_knots=15)
    assert first["wind_knots"] == 15
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T21:00", rink_id=2)
    assert exc.value.code == "ice_dance_rink_occupied"
    second = book(seeded, "2027-03-01T20:00", "2027-03-01T23:00", rink_id=2)
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["skate_cents"] == 700
    assert booking["costume_cents"] == 900
    ice_dance.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = ice_dance.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h -> 2 started hours at 5000, 8 skates at 700, 8 costumes
    # at 900, 8 gloves at 200, no helmets.
    assert invoice["total_cents"] == 10000 + 5600 + 7200 + 1600
    with pytest.raises(MoorwiseError) as exc:
        ice_dance.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "ice_dance_booking_already_invoiced"
    ice_dance.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = ice_dance.ice_dance_report(seeded)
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
    assert report["sound_system_rinks"] == 1
    assert report["judges_stand_rinks"] == 1
    assert report["kiss_and_cry_rinks"] == 1
    assert report["boards_rinks"] == 1
    assert report["resurfacer_rinks"] == 1
    assert report["dancers"] == 8
    assert report["performances"] == 4
    assert report["lifts"] == 3
    assert report["costumes_used"] == 8
    assert report["bookings_by_format"] == {
        "rhythm-dance": 0,
        "free-dance": 1,
        "pattern-dance": 0,
        "solo-dance": 0,
        "technique-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "competition": 1,
        "practice": 0,
        "coaching": 0,
        "championship": 0,
    }
    assert report["deposits_forfeited_cents"] == 10000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_training(seeded)
    book(seeded)
    ice_dance.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        ice_dance.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "ice_dance_deposit_forfeit_needs_completed"
    ice_dance.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        ice_dance.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "ice_dance_deposit_already_settled"
    practice = ice_dance.book_rink(
        seeded,
        ACTOR,
        rink_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        dancers=2,
        format="technique-practice",
        purpose="practice",
        program_minutes=3,
        performances=1,
        skates_used=2,
    )
    assert practice["id"] == 2
    ice_dance.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = ice_dance.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 5000 + 2 * 700


def test_championship_and_junior_solo(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    # Championship: 4 x (4 + 2) + 30 breaks = 54 minutes.
    title = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T17:54",
        purpose="championship",
        level="advanced",
        coach="Cal Coach",
        technical_controller="Con Controller",
    )
    assert title["technical_controller"] == "Con Controller"
    solo = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        rink_id=2,
        format="solo-dance",
        division="junior",
        coach="Cal Coach",
        youngest_age=12,
        dancers=4,
        program_minutes=3,
        performances=4,
        lifts=0,
        skates_used=4,
        costumes_used=4,
        gloves_used=0,
        helmets_used=4,
        wind_knots=15,
    )
    assert solo["format"] == "solo-dance"


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        ice_dance.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "ice_dance_rink_has_future_bookings"
    ice_dance.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert ice_dance.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T20:00")
    assert exc.value.code == "ice_dance_rink_not_available"
