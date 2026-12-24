import sqlite3

import pytest

from harborlog import short_track
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "ST1",
    kind: str = "indoor",
    rink_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int = 36,
    length_cm: int = 6100,
    width_cm: int = 3000,
    ceiling_cm: int = 1500,
    track_m: int = 111,
    spectator_seats: int = 3000,
    changing_rooms: int = 8,
    floodlit: bool = False,
    scoreboard: bool = True,
    timing_system: bool = True,
    photo_finish: bool = True,
    safety_mats: bool = True,
    resurfacer: bool = True,
    skate_pairs: int = 36,
    helmet_sets: int = 36,
    glove_sets: int = 36,
    suit_sets: int = 36,
    neck_guard_sets: int = 36,
    timing_chips: int = 72,
) -> dict[str, object]:
    return short_track.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour short track rink",
        kind=kind,
        rink_size=rink_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        track_m=track_m,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        timing_system=timing_system,
        photo_finish=photo_finish,
        safety_mats=safety_mats,
        resurfacer=resurfacer,
        skate_pairs=skate_pairs,
        helmet_sets=helmet_sets,
        glove_sets=glove_sets,
        suit_sets=suit_sets,
        neck_guard_sets=neck_guard_sets,
        timing_chips=timing_chips,
        hourly_cents=5000,
        deposit_cents=8000,
        skate_cents=600,
        helmet_cents=350,
        glove_cents=150,
        suit_cents=800,
        neck_guard_cents=100,
        chip_cents=120,
    )


def make_standard(conn: sqlite3.Connection, code: str = "ST2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="standard",
        capacity=28,
        length_cm=5700,
        width_cm=2700,
        ceiling_cm=0,
        track_m=111,
        spectator_seats=1000,
        changing_rooms=4,
        floodlit=True,
        skate_pairs=28,
        helmet_sets=28,
        glove_sets=28,
        suit_sets=28,
        neck_guard_sets=28,
        timing_chips=56,
    )


def make_training(conn: sqlite3.Connection, code: str = "ST3") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="training",
        surface="synthetic-ice",
        capacity=20,
        length_cm=4900,
        width_cm=2300,
        ceiling_cm=0,
        track_m=100,
        spectator_seats=0,
        changing_rooms=0,
        floodlit=False,
        scoreboard=False,
        timing_system=False,
        photo_finish=False,
        safety_mats=False,
        resurfacer=False,
        skate_pairs=20,
        helmet_sets=20,
        glove_sets=20,
        suit_sets=20,
        neck_guard_sets=20,
        timing_chips=20,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    skaters: int = 12,
    rink_id: int = 1,
    format: str = "individual",
    purpose: str = "race",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rob Referee",
    starter: str = "Sue Starter",
    timekeeper: str = "",
    youngest_age: int = 0,
    distance_m: int = 1000,
    heats: int = 2,
    ice_resurfaced: bool = True,
    wind_knots: int = 0,
    skates_used: int = 12,
    helmets_used: int = 12,
    gloves_used: int = 12,
    suits_used: int = 12,
    neck_guards_used: int = 12,
    chips_used: int = 12,
) -> dict[str, object]:
    return short_track.book_rink(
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
        starter=starter,
        timekeeper=timekeeper,
        youngest_age=youngest_age,
        distance_m=distance_m,
        heats=heats,
        ice_resurfaced=ice_resurfaced,
        wind_knots=wind_knots,
        skates_used=skates_used,
        helmets_used=helmets_used,
        gloves_used=gloves_used,
        suits_used=suits_used,
        neck_guards_used=neck_guards_used,
        chips_used=chips_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["rink_size"] == "championship"
    assert short_track.get_rink(seeded, 1)["code"] == "ST1"
    make_standard(seeded)
    assert [r["code"] for r in short_track.list_rinks(seeded, kind="outdoor")] == ["ST2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_short_track_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    standard = {
        "kind": "outdoor",
        "rink_size": "standard",
        "capacity": 28,
        "length_cm": 5700,
        "width_cm": 2700,
        "ceiling_cm": 0,
        "track_m": 111,
        "floodlit": True,
        "skate_pairs": 28,
        "helmet_sets": 28,
        "glove_sets": 28,
        "suit_sets": 28,
        "neck_guard_sets": 28,
    }
    training = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 20,
        "length_cm": 4900,
        "width_cm": 2300,
        "ceiling_cm": 0,
        "track_m": 100,
        "scoreboard": False,
        "timing_system": False,
        "photo_finish": False,
        "safety_mats": False,
        "resurfacer": False,
        "skate_pairs": 20,
        "helmet_sets": 20,
        "glove_sets": 20,
        "suit_sets": 20,
        "neck_guard_sets": 20,
    }
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"rink_size": "full"}, "invalid_choice"),
        ({"surface": "ice"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "short_track_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "short_track_championship_surface"),
        ({"capacity": 23}, "invalid_short_track_capacity"),
        ({"capacity": 37}, "invalid_short_track_capacity"),
        ({"capacity": True}, "invalid_short_track_capacity"),
        ({**standard, "capacity": 29}, "invalid_short_track_capacity"),
        ({**training, "capacity": 7}, "invalid_short_track_capacity"),
        ({"length_cm": 5799}, "invalid_short_track_length_cm"),
        ({"length_cm": 6101}, "invalid_short_track_length_cm"),
        ({**training, "length_cm": 3499}, "invalid_short_track_length_cm"),
        ({"width_cm": 2799}, "invalid_short_track_width_cm"),
        ({"width_cm": 3001}, "invalid_short_track_width_cm"),
        ({**standard, "width_cm": 2701}, "invalid_short_track_width_cm"),
        ({"track_m": 110}, "invalid_short_track_track_m"),
        ({**standard, "track_m": 99}, "invalid_short_track_track_m"),
        ({**training, "track_m": 101}, "invalid_short_track_track_m"),
        ({"ceiling_cm": 499}, "invalid_short_track_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_short_track_ceiling_cm"),
        ({**standard, "ceiling_cm": 1000}, "invalid_short_track_ceiling_cm"),
        ({"spectator_seats": 3001}, "invalid_short_track_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_short_track_changing_rooms"),
        ({"timing_chips": 73}, "invalid_short_track_timing_chips"),
        ({"floodlit": True}, "short_track_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_short_track_scoreboard"),
        ({"timing_system": 1}, "invalid_short_track_timing_system"),
        ({"photo_finish": 1}, "invalid_short_track_photo_finish"),
        ({"safety_mats": 1}, "invalid_short_track_safety_mats"),
        ({"resurfacer": 1}, "invalid_short_track_resurfacer"),
        ({"timing_system": False}, "short_track_photo_finish_needs_timing"),
        ({"skate_pairs": 37}, "invalid_short_track_skate_pairs"),
        ({"helmet_sets": 37}, "invalid_short_track_helmet_sets"),
        ({"glove_sets": True}, "invalid_short_track_glove_sets"),
        ({"suit_sets": 37}, "invalid_short_track_suit_sets"),
        ({"neck_guard_sets": 37}, "invalid_short_track_neck_guard_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Boundaries are allowed: smallest training rink, the
    # shortest circuit, synthetic ice outdoors, no fittings.
    rink = make_rink(
        seeded,
        **{
            **training,
            "capacity": 8,
            "length_cm": 3500,
            "width_cm": 1800,
            "track_m": 85,
            "spectator_seats": 0,
            "changing_rooms": 0,
            "skate_pairs": 8,
            "helmet_sets": 8,
            "glove_sets": 8,
            "suit_sets": 8,
            "neck_guard_sets": 8,
            "timing_chips": 0,
        },  # type: ignore[arg-type]
    )
    assert rink["rink_size"] == "training"
    assert rink["track_m"] == 85


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_standard(seeded)
    make_training(seeded)
    relay = {"format": "relay", "distance_m": 5000, "heats": 2, "skaters": 16}
    mixed = {
        "format": "mixed-relay",
        "distance_m": 2000,
        "heats": 2,
        "skaters": 16,
        "division": "mixed",
    }
    technique = {
        "format": "technique-practice",
        "purpose": "practice",
        "distance_m": 500,
        "heats": 1,
        "skaters": 4,
        "skates_used": 4,
        "helmets_used": 4,
        "gloves_used": 4,
        "suits_used": 0,
        "neck_guards_used": 4,
        "chips_used": 0,
    }
    for kwargs, code in [
        ({"format": "sprint"}, "invalid_choice"),
        ({"purpose": "match"}, "invalid_choice"),
        ({"division": "open"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"coach": "x" * 121}, "invalid_short_track_coach"),
        ({**technique, "purpose": "race"}, "short_track_technique_not_competitive"),
        ({"purpose": "coaching"}, "short_track_coaching_needs_coach"),
        ({"level": "advanced"}, "short_track_advanced_needs_coach"),
        ({"referee": ""}, "short_track_race_needs_referee"),
        ({"starter": ""}, "short_track_race_needs_starter"),
        ({"purpose": "championship"}, "short_track_championship_needs_timekeeper"),
        (
            {"purpose": "championship", "timekeeper": "rob referee"},
            "short_track_timekeeper_is_referee",
        ),
        (
            {"purpose": "championship", "timekeeper": "Sue Starter"},
            "short_track_timekeeper_is_starter",
        ),
        ({"starter": "rob referee"}, "short_track_starter_is_referee"),
        (
            {
                "purpose": "championship",
                "timekeeper": "Tim Timekeeper",
                "level": "beginner",
            },
            "short_track_beginner_championship",
        ),
        ({"skaters": 3}, "invalid_short_track_players"),
        ({**relay, "skaters": 7}, "invalid_short_track_players"),
        ({**mixed, "skaters": 7}, "invalid_short_track_players"),
        ({"youngest_age": 5}, "short_track_too_young"),
        ({"youngest_age": 10, "distance_m": 500}, "short_track_junior_needs_coach"),
        (
            {"division": "junior", "youngest_age": 18},
            "short_track_junior_division_age",
        ),
        ({"division": "masters", "youngest_age": 30}, "short_track_masters_division_age"),
        ({"distance_m": 499}, "invalid_short_track_distance_m"),
        ({"distance_m": 5001}, "invalid_short_track_distance_m"),
        ({"distance_m": 2000}, "invalid_short_track_distance_m"),
        ({**relay, "distance_m": 3000}, "invalid_short_track_distance_m"),
        ({**relay, "division": "women"}, "invalid_short_track_distance_m"),
        ({**mixed, "division": "men"}, "short_track_mixed_relay_needs_mixed"),
        (
            {"division": "junior", "youngest_age": 16, "distance_m": 3000},
            "invalid_short_track_distance_m",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "division": "mixed"},
            "invalid_short_track_distance_m",
        ),
        (
            {
                "youngest_age": 13,
                "coach": "Sam Coach",
                "division": "mixed",
                "distance_m": 1500,
            },
            "invalid_short_track_distance_m",
        ),
        ({"heats": 0}, "invalid_short_track_heats"),
        ({"heats": 25}, "invalid_short_track_heats"),
        ({"heats": 1}, "invalid_short_track_heats"),
        ({**relay, "heats": 1}, "invalid_short_track_heats"),
        ({"ice_resurfaced": 1}, "invalid_short_track_ice_resurfaced"),
        ({"ice_resurfaced": False}, "short_track_race_needs_resurfaced_ice"),
        ({"wind_knots": 61}, "invalid_short_track_wind_knots"),
        ({"skates_used": 13}, "invalid_short_track_skates_used"),
        ({"helmets_used": 13}, "invalid_short_track_helmets_used"),
        ({"gloves_used": 13}, "invalid_short_track_gloves_used"),
        ({"suits_used": 13}, "invalid_short_track_suits_used"),
        ({"neck_guards_used": 13}, "invalid_short_track_neck_guards_used"),
        ({"chips_used": 13}, "invalid_short_track_chips_used"),
        ({"skates_used": 11}, "short_track_race_needs_skates"),
        ({"helmets_used": 11}, "short_track_race_needs_helmets"),
        ({"gloves_used": 11}, "short_track_race_needs_gloves"),
        ({"neck_guards_used": 11}, "short_track_race_needs_neck_guards"),
        ({"chips_used": 11}, "short_track_race_needs_chips"),
        (
            {
                "purpose": "championship",
                "timekeeper": "Tim Timekeeper",
                "suits_used": 11,
            },
            "short_track_championship_needs_suits",
        ),
        (
            {
                "youngest_age": 17,
                "purpose": "practice",
                "referee": "",
                "starter": "",
                "helmets_used": 11,
            },
            "short_track_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert short_track.list_bookings(seeded) == []
    # Rink-shape gates, checked against the rink booked.
    relay16 = relay | {
        "skates_used": 16,
        "helmets_used": 16,
        "gloves_used": 16,
        "suits_used": 16,
        "neck_guards_used": 16,
        "chips_used": 16,
    }
    for rink_id, kwargs, code in [
        (3, relay16, "short_track_relay_needs_full_rink"),
        (
            3,
            mixed
            | {
                "skates_used": 16,
                "helmets_used": 16,
                "gloves_used": 16,
                "suits_used": 16,
                "neck_guards_used": 16,
                "chips_used": 16,
            },
            "short_track_relay_needs_full_rink",
        ),
        (
            2,
            {"purpose": "championship", "timekeeper": "Tim Timekeeper"},
            "short_track_championship_needs_championship_rink",
        ),
        (1, {"wind_knots": 1}, "short_track_indoor_wind"),
        (2, {"wind_knots": 21}, "short_track_wind_too_strong"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=rink_id, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Fittings: a race needs mats and a resurfacer; a
    # championship a scoreboard, timing and photo finish.
    for field, code in [
        ("safety_mats", "short_track_race_needs_safety_mats"),
        ("resurfacer", "short_track_race_needs_resurfacer"),
    ]:
        make_rink(seeded, code=f"ST-{field}", **{field: False})  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:30",
                rink_id=4 + ("safety_mats resurfacer".split().index(field)),
            )
        assert exc.value.code == code
    for field, code in [
        ("scoreboard", "short_track_championship_needs_scoreboard"),
        ("timing_system", "short_track_championship_needs_timing_system"),
        ("photo_finish", "short_track_championship_needs_photo_finish"),
    ]:
        extra = {"photo_finish": False} if field == "timing_system" else {}
        make_rink(seeded, code=f"ST-{field}", **{field: False, **extra})  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:30",
                rink_id=6 + ("scoreboard timing_system photo_finish".split().index(field)),
                purpose="championship",
                timekeeper="Tim Timekeeper",
            )
        assert exc.value.code == code
    # Inventory beyond what the rink holds is refused whole.
    make_rink(
        seeded,
        code="ST9",
        skate_pairs=10,
        helmet_sets=10,
        glove_sets=10,
        suit_sets=10,
        neck_guard_sets=10,
        timing_chips=10,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=9)
    assert exc.value.code == "short_track_skates_exceed_rink"
    # The window must hold the racing clock plus breaks: two
    # 1000-metre heats at four minutes plus twenty.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:27")
    assert exc.value.code == "short_track_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T17:37",
            purpose="championship",
            timekeeper="Tim Timekeeper",
        )
    assert exc.value.code == "short_track_window_too_short"
    assert short_track.list_bookings(seeded) == []
    # Boundaries skate: a championship in exactly the minimum
    # window, junior coaching, masters, a women's relay, a
    # mixed relay, outdoor wind at the limit, technique on
    # training.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T17:38",
        purpose="championship",
        timekeeper="Tim Timekeeper",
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
        distance_m=500,
    )
    book(seeded, "2027-03-03T17:00", "2027-03-03T18:30", division="masters", youngest_age=35)
    book(
        seeded,
        "2027-03-04T17:00",
        "2027-03-04T18:30",
        division="women",
        **(relay16 | {"distance_m": 3000}),
    )  # type: ignore[arg-type]
    book(
        seeded,
        "2027-03-05T17:00",
        "2027-03-05T18:30",
        **(
            mixed
            | {
                "skates_used": 16,
                "helmets_used": 16,
                "gloves_used": 16,
                "suits_used": 16,
                "neck_guards_used": 16,
                "chips_used": 16,
            }
        ),
    )  # type: ignore[arg-type]
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=2, wind_knots=20)
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        rink_id=3,
        referee="",
        starter="",
        ice_resurfaced=False,
        **technique,
    )  # type: ignore[arg-type]
    # An unlit outdoor rink closes at 19:00, exactly allowed.
    practice = technique | {"referee": "", "starter": "", "ice_resurfaced": False}
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T18:00", "2027-03-02T19:01", rink_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "short_track_rink_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T23:00", "2027-03-03T00:30", rink_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "short_track_rink_not_floodlit"
    book(seeded, "2027-03-02T18:00", "2027-03-02T19:00", rink_id=3, **practice)  # type: ignore[arg-type]


def test_overlap_adjacency_and_length(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30")
    assert exc.value.code == "short_track_rink_occupied"
    # Adjacent windows do not clash.
    book(seeded, "2027-03-01T18:30", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T14:00", "2027-03-02T18:01")
    assert exc.value.code == "short_track_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T14:00", "2027-03-02T18:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["skate_cents"] == 600
    assert booking["suit_cents"] == 800
    assert booking["neck_guard_cents"] == 100
    assert booking["chip_cents"] == 120
    short_track.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = short_track.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 5000, 12 skates at 600,
    # 12 helmets at 350, 12 gloves at 150, 12 suits at 800,
    # 12 neck guards at 100 and 12 timing chips at 120.
    assert invoice["total_cents"] == 10000 + 7200 + 4200 + 1800 + 9600 + 1200 + 1440
    with pytest.raises(MoorwiseError) as exc:
        short_track.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "short_track_booking_already_invoiced"
    short_track.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = short_track.short_track_report(seeded)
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
    assert report["scoreboard_rinks"] == 1
    assert report["timing_system_rinks"] == 1
    assert report["photo_finish_rinks"] == 1
    assert report["safety_mats_rinks"] == 1
    assert report["resurfacer_rinks"] == 1
    assert report["track_m"] == 111
    assert report["spectator_seats"] == 3000
    assert report["changing_rooms"] == 8
    assert report["skate_pairs"] == 36
    assert report["helmet_sets"] == 36
    assert report["glove_sets"] == 36
    assert report["suit_sets"] == 36
    assert report["neck_guard_sets"] == 36
    assert report["timing_chips"] == 72
    assert report["skaters"] == 12
    assert report["heats"] == 2
    assert report["skates_used"] == 12
    assert report["helmets_used"] == 12
    assert report["gloves_used"] == 12
    assert report["suits_used"] == 12
    assert report["neck_guards_used"] == 12
    assert report["chips_used"] == 12
    assert report["bookings_by_format"] == {
        "individual": 1,
        "relay": 0,
        "mixed-relay": 0,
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
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    short_track.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        short_track.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "short_track_deposit_forfeit_needs_completed"
    short_track.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        short_track.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "short_track_deposit_already_settled"
    # The cancelled window is free again; technique practice
    # with no hire invoices the hour alone.
    booking = short_track.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        skaters=2,
        format="technique-practice",
        purpose="practice",
        distance_m=500,
    )
    assert booking["id"] == 2
    short_track.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = short_track.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 5000


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        short_track.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "short_track_rink_has_future_bookings"
    short_track.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert short_track.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == ("maintenance")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "short_track_rink_not_available"
