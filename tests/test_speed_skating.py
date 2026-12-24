import sqlite3

import pytest

from harborlog import speed_skating
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_oval(
    conn: sqlite3.Connection,
    code: str = "SS1",
    kind: str = "indoor",
    oval_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int = 48,
    length_cm: int = 16000,
    width_cm: int = 7000,
    ceiling_cm: int = 2000,
    lanes: int = 3,
    spectator_seats: int = 5000,
    changing_rooms: int = 8,
    floodlit: bool = False,
    scoreboard: bool = True,
    timing_system: bool = True,
    photo_finish: bool = True,
    safety_padding: bool = True,
    resurfacer: bool = True,
    skate_pairs: int = 48,
    helmet_sets: int = 48,
    glove_sets: int = 48,
    suit_sets: int = 48,
    timing_chips: int = 96,
) -> dict[str, object]:
    return speed_skating.create_oval(
        conn,
        ACTOR,
        code=code,
        name="Harbour speed skating oval",
        kind=kind,
        oval_size=oval_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        lanes=lanes,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        timing_system=timing_system,
        photo_finish=photo_finish,
        safety_padding=safety_padding,
        resurfacer=resurfacer,
        skate_pairs=skate_pairs,
        helmet_sets=helmet_sets,
        glove_sets=glove_sets,
        suit_sets=suit_sets,
        timing_chips=timing_chips,
        hourly_cents=6000,
        deposit_cents=9000,
        skate_cents=700,
        helmet_cents=400,
        glove_cents=200,
        suit_cents=900,
        chip_cents=150,
    )


def make_standard(conn: sqlite3.Connection, code: str = "SS2") -> dict[str, object]:
    return make_oval(
        conn,
        code=code,
        kind="outdoor",
        oval_size="standard",
        capacity=36,
        length_cm=14400,
        width_cm=5400,
        ceiling_cm=0,
        lanes=2,
        spectator_seats=1000,
        changing_rooms=4,
        floodlit=True,
        skate_pairs=36,
        helmet_sets=36,
        glove_sets=36,
        suit_sets=36,
        timing_chips=72,
    )


def make_training(conn: sqlite3.Connection, code: str = "SS3") -> dict[str, object]:
    return make_oval(
        conn,
        code=code,
        kind="outdoor",
        oval_size="training",
        surface="synthetic-ice",
        capacity=24,
        length_cm=11900,
        width_cm=4400,
        ceiling_cm=0,
        lanes=1,
        spectator_seats=0,
        changing_rooms=0,
        floodlit=False,
        scoreboard=False,
        timing_system=False,
        photo_finish=False,
        safety_padding=False,
        resurfacer=False,
        skate_pairs=24,
        helmet_sets=24,
        glove_sets=24,
        suit_sets=24,
        timing_chips=24,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    skaters: int = 12,
    oval_id: int = 1,
    format: str = "long-track",
    purpose: str = "race",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rob Referee",
    timekeeper: str = "Tim Timekeeper",
    starter: str = "",
    youngest_age: int = 0,
    distance_m: int = 1500,
    heats: int = 6,
    lanes_used: int = 2,
    ice_resurfaced: bool = True,
    wind_knots: int = 0,
    skates_used: int = 12,
    helmets_used: int = 12,
    gloves_used: int = 12,
    suits_used: int = 12,
    chips_used: int = 12,
) -> dict[str, object]:
    return speed_skating.book_oval(
        conn,
        ACTOR,
        oval_id=oval_id,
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
        timekeeper=timekeeper,
        starter=starter,
        youngest_age=youngest_age,
        distance_m=distance_m,
        heats=heats,
        lanes_used=lanes_used,
        ice_resurfaced=ice_resurfaced,
        wind_knots=wind_knots,
        skates_used=skates_used,
        helmets_used=helmets_used,
        gloves_used=gloves_used,
        suits_used=suits_used,
        chips_used=chips_used,
    )


def test_oval_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    oval = make_oval(seeded)
    assert oval["kind"] == "indoor"
    assert oval["oval_size"] == "championship"
    assert speed_skating.get_oval(seeded, 1)["code"] == "SS1"
    make_standard(seeded)
    assert [o["code"] for o in speed_skating.list_ovals(seeded, kind="outdoor")] == ["SS2"]
    with pytest.raises(MoorwiseError) as exc:
        make_oval(seeded)
    assert exc.value.code == "duplicate_speed_skating_code"


def test_oval_validation(seeded: sqlite3.Connection) -> None:
    standard = {
        "kind": "outdoor",
        "oval_size": "standard",
        "capacity": 36,
        "length_cm": 14400,
        "width_cm": 5400,
        "ceiling_cm": 0,
        "lanes": 2,
        "floodlit": True,
        "skate_pairs": 36,
        "helmet_sets": 36,
        "glove_sets": 36,
        "suit_sets": 36,
    }
    training = {
        "kind": "outdoor",
        "oval_size": "training",
        "surface": "synthetic-ice",
        "capacity": 24,
        "length_cm": 11900,
        "width_cm": 4400,
        "ceiling_cm": 0,
        "lanes": 1,
        "scoreboard": False,
        "timing_system": False,
        "photo_finish": False,
        "safety_padding": False,
        "resurfacer": False,
        "skate_pairs": 24,
        "helmet_sets": 24,
        "glove_sets": 24,
        "suit_sets": 24,
    }
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"oval_size": "full"}, "invalid_choice"),
        ({"surface": "ice"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "speed_skating_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "speed_skating_championship_surface"),
        ({"capacity": 23}, "invalid_speed_skating_capacity"),
        ({"capacity": 49}, "invalid_speed_skating_capacity"),
        ({"capacity": True}, "invalid_speed_skating_capacity"),
        ({**standard, "capacity": 37}, "invalid_speed_skating_capacity"),
        ({**training, "capacity": 7}, "invalid_speed_skating_capacity"),
        ({"length_cm": 14499}, "invalid_speed_skating_length_cm"),
        ({"length_cm": 16001}, "invalid_speed_skating_length_cm"),
        ({**training, "length_cm": 7999}, "invalid_speed_skating_length_cm"),
        ({"width_cm": 5499}, "invalid_speed_skating_width_cm"),
        ({"width_cm": 7001}, "invalid_speed_skating_width_cm"),
        ({**standard, "width_cm": 5401}, "invalid_speed_skating_width_cm"),
        ({"lanes": 1}, "invalid_speed_skating_lanes"),
        ({"lanes": 4}, "invalid_speed_skating_lanes"),
        ({**training, "lanes": 3}, "invalid_speed_skating_lanes"),
        ({"ceiling_cm": 799}, "invalid_speed_skating_ceiling_cm"),
        ({"ceiling_cm": 2001}, "invalid_speed_skating_ceiling_cm"),
        ({**standard, "ceiling_cm": 1000}, "invalid_speed_skating_ceiling_cm"),
        ({"spectator_seats": 5001}, "invalid_speed_skating_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_speed_skating_changing_rooms"),
        ({"timing_chips": 97}, "invalid_speed_skating_timing_chips"),
        ({"floodlit": True}, "speed_skating_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_speed_skating_scoreboard"),
        ({"timing_system": 1}, "invalid_speed_skating_timing_system"),
        ({"photo_finish": 1}, "invalid_speed_skating_photo_finish"),
        ({"safety_padding": 1}, "invalid_speed_skating_safety_padding"),
        ({"resurfacer": 1}, "invalid_speed_skating_resurfacer"),
        ({"timing_system": False}, "speed_skating_photo_finish_needs_timing"),
        ({"skate_pairs": 49}, "invalid_speed_skating_skate_pairs"),
        ({"helmet_sets": 49}, "invalid_speed_skating_helmet_sets"),
        ({"glove_sets": True}, "invalid_speed_skating_glove_sets"),
        ({"suit_sets": 49}, "invalid_speed_skating_suit_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_oval(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Boundaries are allowed: smallest training oval, one
    # lane, synthetic ice outdoors, no fittings.
    oval = make_oval(
        seeded,
        **{
            **training,
            "capacity": 8,
            "length_cm": 8000,
            "width_cm": 3000,
            "spectator_seats": 0,
            "changing_rooms": 0,
            "skate_pairs": 8,
            "helmet_sets": 8,
            "glove_sets": 8,
            "suit_sets": 8,
            "timing_chips": 0,
        },  # type: ignore[arg-type]
    )
    assert oval["oval_size"] == "training"
    assert oval["lanes"] == 1


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    make_standard(seeded)
    make_training(seeded)
    short = {
        "format": "short-track",
        "distance_m": 1000,
        "heats": 2,
        "lanes_used": 1,
    }
    mass = {"format": "mass-start", "distance_m": 1600, "heats": 1}
    pursuit = {"format": "team-pursuit", "distance_m": 3200, "heats": 2}
    technique = {
        "format": "technique-practice",
        "purpose": "practice",
        "distance_m": 500,
        "heats": 1,
        "lanes_used": 1,
        "skaters": 4,
        "skates_used": 4,
        "helmets_used": 4,
        "gloves_used": 4,
        "suits_used": 0,
        "chips_used": 0,
    }
    for kwargs, code in [
        ({"format": "sprint"}, "invalid_choice"),
        ({"purpose": "match"}, "invalid_choice"),
        ({"division": "open"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"coach": "x" * 121}, "invalid_speed_skating_coach"),
        ({**technique, "purpose": "race"}, "speed_skating_technique_not_competitive"),
        ({"purpose": "coaching"}, "speed_skating_coaching_needs_coach"),
        ({"level": "advanced"}, "speed_skating_advanced_needs_coach"),
        ({"referee": ""}, "speed_skating_race_needs_referee"),
        ({"timekeeper": ""}, "speed_skating_race_needs_timekeeper"),
        ({"purpose": "championship"}, "speed_skating_championship_needs_starter"),
        (
            {"purpose": "championship", "starter": "rob referee"},
            "speed_skating_starter_is_referee",
        ),
        (
            {"purpose": "championship", "starter": "Tim Timekeeper"},
            "speed_skating_starter_is_timekeeper",
        ),
        ({"timekeeper": "rob referee"}, "speed_skating_timekeeper_is_referee"),
        (
            {"purpose": "championship", "starter": "Sue Starter", "level": "beginner"},
            "speed_skating_beginner_championship",
        ),
        ({"skaters": 1}, "invalid_speed_skating_players"),
        ({**short, "skaters": 3}, "invalid_speed_skating_players"),
        ({**mass, "skaters": 5}, "invalid_speed_skating_players"),
        ({**pursuit, "skaters": 5}, "invalid_speed_skating_players"),
        ({"youngest_age": 5}, "speed_skating_too_young"),
        ({"youngest_age": 10, "distance_m": 1000}, "speed_skating_junior_needs_coach"),
        (
            {"division": "junior", "youngest_age": 18},
            "speed_skating_junior_division_age",
        ),
        ({"division": "masters", "youngest_age": 30}, "speed_skating_masters_division_age"),
        ({"distance_m": 499}, "invalid_speed_skating_distance_m"),
        ({"distance_m": 10001}, "invalid_speed_skating_distance_m"),
        ({"distance_m": 1600}, "invalid_speed_skating_distance_m"),
        ({**short, "distance_m": 5000}, "invalid_speed_skating_distance_m"),
        ({**mass, "distance_m": 1500}, "invalid_speed_skating_distance_m"),
        ({**pursuit, "distance_m": 3000}, "invalid_speed_skating_distance_m"),
        (
            {"division": "women", "distance_m": 10000, "heats": 6},
            "invalid_speed_skating_distance_m",
        ),
        (
            {"division": "masters", "youngest_age": 35, "distance_m": 10000},
            "invalid_speed_skating_distance_m",
        ),
        (
            {"division": "junior", "youngest_age": 16, "distance_m": 5000},
            "invalid_speed_skating_distance_m",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "division": "mixed"},
            "invalid_speed_skating_distance_m",
        ),
        (
            {
                "youngest_age": 13,
                "coach": "Sam Coach",
                "division": "mixed",
                "distance_m": 3000,
            },
            "invalid_speed_skating_distance_m",
        ),
        ({"heats": 0}, "invalid_speed_skating_heats"),
        ({"heats": 25}, "invalid_speed_skating_heats"),
        ({**mass, "heats": 2}, "invalid_speed_skating_heats"),
        ({"heats": 5}, "invalid_speed_skating_heats"),
        ({**short, "heats": 1}, "invalid_speed_skating_heats"),
        ({**pursuit, "heats": 1}, "invalid_speed_skating_heats"),
        ({"lanes_used": 0}, "invalid_speed_skating_lanes_used"),
        ({"lanes_used": 4}, "invalid_speed_skating_lanes_used"),
        ({"lanes_used": 1}, "invalid_speed_skating_lanes_used"),
        ({**short, "lanes_used": 2}, "invalid_speed_skating_lanes_used"),
        ({"ice_resurfaced": 1}, "invalid_speed_skating_ice_resurfaced"),
        ({"ice_resurfaced": False}, "speed_skating_race_needs_resurfaced_ice"),
        ({"wind_knots": 61}, "invalid_speed_skating_wind_knots"),
        ({"skates_used": 13}, "invalid_speed_skating_skates_used"),
        ({"helmets_used": 13}, "invalid_speed_skating_helmets_used"),
        ({"gloves_used": 13}, "invalid_speed_skating_gloves_used"),
        ({"suits_used": 13}, "invalid_speed_skating_suits_used"),
        ({"chips_used": 13}, "invalid_speed_skating_chips_used"),
        ({"skates_used": 11}, "speed_skating_race_needs_skates"),
        ({"helmets_used": 11}, "speed_skating_race_needs_helmets"),
        ({"gloves_used": 11}, "speed_skating_race_needs_gloves"),
        ({"chips_used": 11}, "speed_skating_race_needs_chips"),
        (
            {"purpose": "championship", "starter": "Sue Starter", "suits_used": 11},
            "speed_skating_championship_needs_suits",
        ),
        (
            {
                "youngest_age": 17,
                "purpose": "practice",
                "referee": "",
                "timekeeper": "",
                "helmets_used": 11,
            },
            "speed_skating_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert speed_skating.list_bookings(seeded) == []
    # Oval-shape gates, checked against the oval booked.
    for oval_id, kwargs, code in [
        (3, {}, "speed_skating_format_needs_full_oval"),
        (3, mass, "speed_skating_format_needs_full_oval"),
        (3, pursuit, "speed_skating_format_needs_full_oval"),
        (1, short, "speed_skating_short_track_needs_small_oval"),
        (1, {"wind_knots": 1}, "speed_skating_indoor_wind"),
        (2, {"wind_knots": 21}, "speed_skating_wind_too_strong"),
        (3, technique | {"lanes_used": 2}, "speed_skating_lanes_beyond_oval"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", oval_id=oval_id, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Fittings: a race needs timing, padding and a resurfacer;
    # a championship a scoreboard and photo finish.
    for field, code in [
        ("timing_system", "speed_skating_race_needs_timing_system"),
        ("safety_padding", "speed_skating_race_needs_safety_padding"),
        ("resurfacer", "speed_skating_race_needs_resurfacer"),
    ]:
        make_oval(seeded, code=f"SS-{field}", **{field: False, "photo_finish": False})  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:30",
                oval_id=4 + ("timing_system safety_padding resurfacer".split().index(field)),
            )
        assert exc.value.code == code
    make_oval(seeded, code="SS7", scoreboard=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            oval_id=7,
            purpose="championship",
            starter="Sue Starter",
        )
    assert exc.value.code == "speed_skating_championship_needs_scoreboard"
    make_oval(seeded, code="SS8", photo_finish=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            oval_id=8,
            purpose="championship",
            starter="Sue Starter",
        )
    assert exc.value.code == "speed_skating_championship_needs_photo_finish"
    # Inventory beyond what the oval holds is refused whole.
    make_oval(
        seeded,
        code="SS9",
        skate_pairs=10,
        helmet_sets=10,
        glove_sets=10,
        suit_sets=10,
        timing_chips=10,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", oval_id=9)
    assert exc.value.code == "speed_skating_skates_exceed_oval"
    # The window must hold the racing clock plus breaks:
    # six 1500-metre heats at four minutes plus twenty.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:43")
    assert exc.value.code == "speed_skating_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T17:53",
            purpose="championship",
            starter="Sue Starter",
        )
    assert exc.value.code == "speed_skating_window_too_short"
    assert speed_skating.list_bookings(seeded) == []
    # Boundaries skate: a championship in exactly the minimum
    # window, junior coaching, masters, women, outdoor wind at
    # the limit, short-track and technique on training.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T17:54",
        purpose="championship",
        starter="Sue Starter",
        level="advanced",
        coach="Sam Coach",
    )
    book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T18:30",
        division="junior",
        youngest_age=10,
        coach="Sam Coach",
        distance_m=1000,
    )
    book(seeded, "2027-03-03T17:00", "2027-03-03T18:30", division="masters", youngest_age=35)
    book(seeded, "2027-03-04T17:00", "2027-03-04T18:30", division="women", distance_m=5000)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", oval_id=2, wind_knots=20)
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        oval_id=3,
        referee="",
        timekeeper="",
        ice_resurfaced=False,
        **technique,
    )  # type: ignore[arg-type]
    # An unlit outdoor oval closes at 19:00, exactly allowed.
    practice = technique | {"referee": "", "timekeeper": "", "ice_resurfaced": False}
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T18:00", "2027-03-02T19:01", oval_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "speed_skating_oval_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T23:00", "2027-03-03T00:30", oval_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "speed_skating_oval_not_floodlit"
    book(seeded, "2027-03-02T18:00", "2027-03-02T19:00", oval_id=3, **practice)  # type: ignore[arg-type]


def test_overlap_adjacency_and_length(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30")
    assert exc.value.code == "speed_skating_oval_occupied"
    # Adjacent windows do not clash.
    book(seeded, "2027-03-01T18:30", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T13:00", "2027-03-02T18:01")
    assert exc.value.code == "speed_skating_booking_too_long"
    # Exactly five hours is allowed.
    book(seeded, "2027-03-02T13:00", "2027-03-02T18:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["skate_cents"] == 700
    assert booking["suit_cents"] == 900
    assert booking["chip_cents"] == 150
    speed_skating.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = speed_skating.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 6000, 12 skates at 700,
    # 12 helmets at 400, 12 gloves at 200, 12 suits at 900
    # and 12 timing chips at 150.
    assert invoice["total_cents"] == 12000 + 8400 + 4800 + 2400 + 10800 + 1800
    with pytest.raises(MoorwiseError) as exc:
        speed_skating.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "speed_skating_booking_already_invoiced"
    speed_skating.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = speed_skating.speed_skating_report(seeded)
    assert report["ovals"] == 1
    assert report["ovals_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["ovals_by_oval_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["ovals_by_surface"] == {
        "artificial-ice": 1,
        "natural-ice": 0,
        "synthetic-ice": 0,
    }
    assert report["floodlit_ovals"] == 0
    assert report["scoreboard_ovals"] == 1
    assert report["timing_system_ovals"] == 1
    assert report["photo_finish_ovals"] == 1
    assert report["safety_padding_ovals"] == 1
    assert report["resurfacer_ovals"] == 1
    assert report["lanes"] == 3
    assert report["spectator_seats"] == 5000
    assert report["changing_rooms"] == 8
    assert report["skate_pairs"] == 48
    assert report["helmet_sets"] == 48
    assert report["glove_sets"] == 48
    assert report["suit_sets"] == 48
    assert report["timing_chips"] == 96
    assert report["skaters"] == 12
    assert report["heats"] == 6
    assert report["lanes_used"] == 2
    assert report["skates_used"] == 12
    assert report["helmets_used"] == 12
    assert report["gloves_used"] == 12
    assert report["suits_used"] == 12
    assert report["chips_used"] == 12
    assert report["bookings_by_format"] == {
        "long-track": 1,
        "short-track": 0,
        "mass-start": 0,
        "team-pursuit": 0,
        "technique-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "race": 1,
        "practice": 0,
        "coaching": 0,
        "championship": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 1,
        "women": 0,
        "mixed": 0,
        "junior": 0,
        "masters": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["deposits_forfeited_cents"] == 9000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    speed_skating.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        speed_skating.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "speed_skating_deposit_forfeit_needs_completed"
    speed_skating.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        speed_skating.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "speed_skating_deposit_already_settled"
    # The cancelled window is free again; technique practice
    # with no hire invoices the hour alone.
    booking = speed_skating.book_oval(
        seeded,
        ACTOR,
        oval_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        skaters=2,
        format="technique-practice",
        purpose="practice",
        distance_m=500,
        lanes_used=1,
    )
    assert booking["id"] == 2
    speed_skating.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = speed_skating.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 6000


def test_oval_status_guard(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        speed_skating.set_oval_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "speed_skating_oval_has_future_bookings"
    speed_skating.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert speed_skating.set_oval_status(seeded, ACTOR, 1, "maintenance")["status"] == (
        "maintenance"
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "speed_skating_oval_not_available"
