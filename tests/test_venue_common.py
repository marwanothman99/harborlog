"""Direct tests for the shared venue/window helpers.

The picnic, clubhouse, gym, ramp, crane and courtesy suites cover
the happy paths through their own modules; these pin the allowlist
guards and the generic writers' refusal behaviour.
"""

import sqlite3
from datetime import datetime, timedelta

import pytest

from harborlog import arcade, picnic, validate, venue_bookings, venue_common, window_common
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_unknown_tables_are_refused(seeded: sqlite3.Connection) -> None:
    calls = [
        lambda: window_common.list_by_status(seeded, "customers", ("active",)),
        lambda: window_common.require_code_free(
            seeded, "customers", "code", "X", "dup", "dup {clash}"
        ),
        lambda: window_common.require_no_overlap(
            seeded,
            table="customers",
            parent_key="id",
            parent_id=1,
            starts_at="2027-01-01T10:00",
            ends_at="2027-01-01T11:00",
            statuses=("booked",),
            code="clash",
            message="clash {clash}",
        ),
        lambda: window_common.require_no_overlap(
            seeded,
            table="ramp_slots",
            parent_key="lane_id",
            parent_id=1,
            starts_at="2027-01-01T10:00",
            ends_at="2027-01-01T11:00",
            statuses=("cancelled",),
            code="clash",
            message="clash {clash}",
        ),
        lambda: window_common.update_status(seeded, ACTOR, "customers", 1, "active"),
        lambda: window_common.invoice_fixed_charge(
            seeded,
            ACTOR,
            table="customers",
            entity="customer",
            record_id=1,
            get=lambda conn, record_id: {},
            due_date="2027-01-01",
            ready_status="active",
            not_ready_code="not_ready",
            label="customer",
            invoice_column="invoice_id",
            already_invoiced_code="already",
            already_invoiced_message="already {invoice_id}",
            charge_of=lambda record: 100,
            describe=lambda record: "charge",
            zero_code="zero",
            zero_message="zero",
            zero_error=MoorwiseError,
            audit_detail=lambda record, invoice_id, charge: "invoice",
            return_record=True,
        ),
    ]
    for call in calls:
        with pytest.raises(MoorwiseError) as exc:
            call()
        assert exc.value.code == "unknown_table"


def test_create_venue_rejects_unknown_extra(seeded: sqlite3.Connection) -> None:
    spec = venue_common.VenueSpec(
        venue_table="picnic_areas",
        booking_table="picnic_bookings",
        parent_key="area_id",
        venue_entity="picnic_area",
        booking_entity="picnic_booking",
        id_field="area_id",
        code_alias="area_code",
        label="picnic area",
        booking_label="picnic booking",
        duplicate_code="duplicate_picnic_code",
        not_available_code="picnic_area_not_available",
        occupied_code="picnic_area_occupied",
        has_future_code="picnic_area_has_future_bookings",
        invalid_transition_code="invalid_picnic_transition",
        interval_code="invalid_picnic_interval",
        too_long_code="picnic_booking_too_long",
        max_booking=timedelta(hours=8),
        invoice_label="Picnic area",
    )
    for extra in ((("sauna", 1, "flag"),), (("grills", 1, "positive"),)):
        with pytest.raises(MoorwiseError) as exc:
            venue_common.create_venue(
                seeded,
                ACTOR,
                spec,
                venue_common.VenueShell("BBQ9", "Far lawn", 10, 1000, 1000),
                extra=extra,
            )
        assert exc.value.code == "unknown_table"


def test_deposit_totals_start_at_zero(seeded: sqlite3.Connection) -> None:
    picnic.create_area(
        seeded,
        ACTOR,
        code="BBQ1",
        name="North lawn",
        capacity=20,
        grills=2,
        hourly_cents=1500,
        deposit_cents=5000,
    )
    assert picnic.picnic_report(seeded)["deposits_held_cents"] == 0
    picnic.book_area(
        seeded,
        ACTOR,
        area_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T12:00",
        guests=5,
    )
    assert picnic.picnic_report(seeded)["deposits_held_cents"] == 5000


def test_bound_venue_refuses_unknown_table_and_shapes_report(
    seeded: sqlite3.Connection,
) -> None:
    spec = venue_common.VenueSpec(
        venue_table="customers",
        booking_table="picnic_bookings",
        parent_key="area_id",
        venue_entity="picnic_area",
        booking_entity="picnic_booking",
        id_field="area_id",
        code_alias="area_code",
        label="picnic area",
        booking_label="picnic booking",
        duplicate_code="duplicate_picnic_code",
        not_available_code="picnic_area_not_available",
        occupied_code="picnic_area_occupied",
        has_future_code="picnic_area_has_future_bookings",
        invalid_transition_code="invalid_picnic_transition",
        interval_code="invalid_picnic_interval",
        too_long_code="picnic_booking_too_long",
        max_booking=timedelta(hours=8),
        invoice_label="Picnic area",
    )
    bound = venue_bookings.VenueBookings(spec)
    with pytest.raises(MoorwiseError) as exc:
        bound.list_venues(seeded)
    assert exc.value.code == "unknown_table"
    report = bound.report(seeded, {"areas": 0}, deposits=False)
    assert report == {
        "areas": 0,
        "booked": 0,
        "completed": 0,
        "cancelled": 0,
        "revenue_by_month": [],
    }


def test_venue_spec_derives_family_names_and_codes() -> None:
    spec = venue_bookings.venue_spec("arcade", "room", timedelta(hours=4))
    assert spec.venue_table == "arcade_rooms"
    assert spec.booking_table == "arcade_bookings"
    assert spec.venue_entity == "arcade_room"
    assert spec.occupied_code == "arcade_room_occupied"
    assert spec.invoice_label == "Arcade room"
    court = venue_bookings.venue_spec(
        "court",
        "court",
        timedelta(hours=4),
        venue_table="courts",
        booking_table="court_bookings",
        label="court",
    )
    assert court.venue_entity == "court"
    assert court.occupied_code == "court_occupied"
    gym = venue_bookings.venue_spec(
        "gym",
        "room",
        timedelta(hours=4),
        duplicate_code="duplicate_gym_room_code",
        occupied_code="gym_room_full",
        deposits=False,
    )
    assert gym.not_finished_code == ""
    assert gym.not_completed_code == "gym_booking_not_completed"


def test_quantity_lines_skip_zero_quantities(seeded: sqlite3.Connection) -> None:
    lines = venue_bookings.quantity_lines(
        ("Racket hire", "rackets", "racket_cents"),
        ("Balls (tube)", "ball_tubes", "ball_cents"),
    )
    booking = {"rackets": 2, "racket_cents": 500, "ball_tubes": 0, "ball_cents": 700}
    assert lines(seeded, booking) == [("Racket hire", 2, 500)]


def test_bound_venue_refuses_unknown_booking_column_and_filter(
    seeded: sqlite3.Connection,
) -> None:
    venue = venue_bookings.VenueBookings(
        venue_bookings.venue_spec("picnic", "area", timedelta(hours=8)),
        venue_filters=(("bogus", ("x",)),),
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.list_venues(seeded, bogus="x")
    assert exc.value.code == "unknown_table"
    with pytest.raises(TypeError):
        venue.list_venues(seeded, kind="x")
    with pytest.raises(MoorwiseError) as exc:
        venue.insert_booking(
            seeded,
            ACTOR,
            {"code": "P1", "hourly_cents": 100, "deposit_cents": 0},
            venue_common.BookingShell(1, 1, "2027-01-01T10:00", "2027-01-01T11:00", 2),
            bogus=1,
        )
    assert exc.value.code == "unknown_table"


def test_bound_methods_reexport_in_order(seeded: sqlite3.Connection) -> None:
    venue = venue_bookings.VenueBookings(
        venue_bookings.venue_spec("arcade", "room", timedelta(hours=4)),
        venue_filters=(("kind", ("arcade", "games", "vr")),),
    )
    get_room, list_rooms, set_room_status = venue.venues()
    assert list_rooms(seeded) == []
    assert list_rooms(seeded, kind="arcade") == []
    get_booking, list_bookings, transition, settle, invoice = venue.bookings()
    assert list_bookings(seeded) == []
    # The re-exported order is exercised, not just inspected: a room
    # created through the arcade facade is read, listed, booked,
    # completed, invoiced and settled through the bound methods.
    created = arcade.create_room(
        seeded,
        ACTOR,
        code="ARC1",
        name="Bound arcade",
        kind="vr",
        capacity=8,
        machines=6,
        hourly_cents=3000,
        deposit_cents=5000,
        token_pack_cents=600,
    )
    room_id = int(created["id"])
    room = get_room(seeded, room_id)
    assert (room["code"], room["kind"], room["status"]) == ("ARC1", "vr", "available")
    with pytest.raises(MoorwiseError) as exc:
        get_room(seeded, 999)
    assert exc.value.code == "arcade_room_not_found"
    assert [row["code"] for row in list_rooms(seeded, kind="vr")] == ["ARC1"]
    assert list_rooms(seeded, kind="arcade") == []
    booked = arcade.book_room(
        seeded,
        ACTOR,
        room_id=room_id,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T12:00",
        players=2,
        youngest_age=20,
        token_packs=3,
    )
    booking_id = int(booked["id"])
    booking = get_booking(seeded, booking_id)
    assert (booking["room_code"], booking["status"], booking["deposit_status"]) == (
        "ARC1",
        "booked",
        "held",
    )
    assert (booking["guests"], booking["hourly_cents"], booking["deposit_cents"]) == (
        2,
        3000,
        5000,
    )
    with pytest.raises(MoorwiseError) as exc:
        get_booking(seeded, 999)
    assert exc.value.code == "arcade_booking_not_found"
    assert [row["id"] for row in list_bookings(seeded, status="booked")] == [booking_id]
    assert list_bookings(seeded, status="completed") == []
    refusals = [
        (lambda: settle(seeded, ACTOR, booking_id, "returned"), "arcade_booking_not_finished"),
        (
            lambda: invoice(seeded, ACTOR, booking_id=booking_id, due_date="2027-03-15"),
            "arcade_booking_not_completed",
        ),
        (
            lambda: set_room_status(seeded, ACTOR, room_id, "maintenance", datetime(2027, 2, 1)),
            "arcade_room_has_future_bookings",
        ),
    ]
    for call, code in refusals:
        with pytest.raises(MoorwiseError) as exc:
            call()
        assert exc.value.code == code
    assert transition(seeded, ACTOR, booking_id, "completed")["status"] == "completed"
    with pytest.raises(MoorwiseError) as exc:
        transition(seeded, ACTOR, booking_id, "cancelled")
    assert exc.value.code == "invalid_arcade_transition"
    # This bound venue declares no priced lines, so its invoice is
    # the two started hours at the snapshotted rate alone.
    assert (
        invoice(seeded, ACTOR, booking_id=booking_id, due_date="2027-03-15")["total_cents"] == 6000
    )
    with pytest.raises(MoorwiseError) as exc:
        invoice(seeded, ACTOR, booking_id=booking_id, due_date="2027-03-15")
    assert exc.value.code == "arcade_booking_already_invoiced"
    assert settle(seeded, ACTOR, booking_id, "returned")["deposit_status"] == "returned"
    with pytest.raises(MoorwiseError) as exc:
        settle(seeded, ACTOR, booking_id, "forfeited")
    assert exc.value.code == "arcade_deposit_already_settled"
    assert set_room_status(seeded, ACTOR, room_id, "maintenance")["status"] == "maintenance"
    assert [row["code"] for row in list_rooms(seeded, status="maintenance", kind="vr")] == ["ARC1"]
    assert set_room_status(seeded, ACTOR, room_id, "available")["status"] == "available"


def test_report_helpers_refuse_unknown_columns(seeded: sqlite3.Connection) -> None:
    venue = venue_bookings.VenueBookings(
        venue_bookings.venue_spec("picnic", "area", timedelta(hours=8))
    )
    calls = [
        lambda: venue.venues_flagged(seeded, "bogus"),
        lambda: venue.venue_sum(seeded, "bogus"),
        lambda: venue.venues_by(seeded, "bogus", ("x",)),
        lambda: venue.bookings_by(seeded, "bogus", ("x",)),
        lambda: venue.venue_sums(seeded, bogus="bogus"),
        lambda: venue.booking_sums(seeded, bogus="bogus"),
    ]
    for call in calls:
        with pytest.raises(MoorwiseError) as exc:
            call()
        assert exc.value.code == "unknown_table"
    assert venue.venue_count(seeded) == 0
    assert venue.booking_sums(seeded, guests="guests") == {"guests": 0}


def test_optional_name_and_used_guards() -> None:
    assert validate.require_optional_name("  Ada  ", "invalid_x", "instructor") == "Ada"
    assert validate.require_optional_name("", "invalid_x", "instructor") == ""
    for bad in (7, "x" * 121):
        with pytest.raises(MoorwiseError) as exc:
            validate.require_optional_name(bad, "invalid_x", "instructor")  # type: ignore[arg-type]
        assert exc.value.code == "invalid_x"
    venue_common.require_used("dance", "dancers", 2, 2, "barre")
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_used("dance", "dancers", 3, 2, "barre")
    assert exc.value.code == "invalid_dance_barre_used"


def test_inventory_guard_codes_articles_and_bounds() -> None:
    arcade = venue_bookings.venue_spec("arcade", "room", timedelta(hours=4), label="arcade room")
    venue_common.require_inventory(arcade, 4, 4, "machines")
    venue_common.require_inventory(arcade, 1, 4, "machines", low=1)
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_inventory(arcade, 5, 4, "machines")
    assert exc.value.code == "invalid_arcade_machines"
    assert exc.value.message == "an arcade room of capacity 4 takes 0..4 machines, not 5"
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_inventory(arcade, 0, 4, "machines", low=1, noun="game machines")
    assert exc.value.message == "an arcade room of capacity 4 takes 1..4 game machines, not 0"
    boxing = venue_bookings.venue_spec("boxing", "ring", timedelta(hours=3), label="boxing ring")
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_inventory(boxing, True, 4, "glove_pairs")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_boxing_glove_pairs"
    assert "must be a whole number" in exc.value.message


def test_held_asked_room_and_instructor_guards() -> None:
    spec = venue_bookings.venue_spec("boxing", "ring", timedelta(hours=3), label="boxing ring")
    venue: dict[str, object] = {"code": "R1", "capacity": 8, "glove_pairs": 2, "headgear_sets": 1}
    venue_common.require_held(spec, venue, gloves=(2, "glove_pairs"))
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_held(
            spec,
            venue,
            gloves=(2, "glove_pairs"),
            headgear=(2, "headgear_sets", "headgear sets"),
        )
    assert exc.value.code == "boxing_headgear_exceed_ring"
    assert exc.value.message == "2 headgear sets for boxing ring R1 with 1 headgear sets"
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_asked(spec, venue, gloves=(3, "glove_pairs"))
    assert exc.value.code == "boxing_not_enough_gloves"
    assert exc.value.message == "3 gloves asked of boxing ring R1 holding 2"
    venue_common.require_room_for(spec, venue, 8, "boxers")
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_room_for(spec, venue, 9, "boxers")
    assert exc.value.code == "boxing_ring_too_small"
    assert exc.value.message == "9 boxers for boxing ring R1 holding 8"
    venue_common.require_advanced_instructor(spec, "boxing", "", needed=False)
    venue_common.require_advanced_instructor(spec, "boxing", "Ada", needed=True)
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_advanced_instructor(spec, "boxing", "", needed=True)
    assert exc.value.code == "boxing_advanced_needs_instructor"
    assert exc.value.message == "an advanced boxing class must name its instructor"


def test_range_and_flag_guards() -> None:
    spec = venue_bookings.venue_spec("arcade", "room", timedelta(hours=4), label="arcade room")
    venue_common.require_range(spec, 1, 1, 12, "machines")
    venue_common.require_range(spec, 12, 1, 12, "machines")
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_range(spec, 13, 1, 12, "machines")
    assert exc.value.code == "invalid_arcade_machines"
    assert exc.value.message == "arcade room machines: 1..12, not 13"
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_range(spec, True, 1, 12, "machines")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_arcade_machines"
    assert exc.value.message == "machines must be a whole number"
    assert venue_common.require_flag(spec, True, "floodlit") is True
    with pytest.raises(MoorwiseError) as exc:
        venue_common.require_flag(spec, 1, "floodlit")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_arcade_floodlit"
    assert exc.value.message == "floodlit must be true or false"


def test_bound_guards_and_quantity_price_snapshot(seeded: sqlite3.Connection) -> None:
    arcade.create_room(
        seeded,
        ACTOR,
        code="ARC9",
        name="Snapshot arcade",
        kind="vr",
        capacity=8,
        machines=6,
        minimum_age=0,
        hourly_cents=3000,
        deposit_cents=5000,
        token_pack_cents=600,
    )
    booking = arcade.book_room(
        seeded,
        ACTOR,
        room_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        players=2,
        youngest_age=20,
        token_packs=3,
    )
    # The token-pack price rides on the booking row without the
    # booking site repeating the snapshot.
    assert booking["token_pack_cents"] == 600
    assert booking["token_packs"] == 3


def test_bind_venue_derives_spec_filters_and_priced_lines(
    seeded: sqlite3.Connection,
) -> None:
    venue = venue_bookings.bind_venue(
        "arcade",
        "room",
        4,
        kinds=("arcade", "games", "vr"),
        priced_lines=(("Token packs", "token_packs", "token_pack_cents"),),
    )
    assert venue.spec.venue_table == "arcade_rooms"
    assert venue.spec.max_booking == timedelta(hours=4)
    assert venue.list_venues(seeded, kind="vr") == []
    with pytest.raises(MoorwiseError) as exc:
        venue.create(
            seeded,
            ACTOR,
            venue_common.VenueShell("ARC1", "Arcade", 8, 1000, 1000),
            prices={"bogus_cents": 1},
            kind="vr",
        )
    assert exc.value.code == "unknown_table"
    room = venue.create(
        seeded,
        ACTOR,
        venue_common.VenueShell("ARC1", "Arcade", 8, 1000, 1000),
        prices={"token_pack_cents": 250},
        kind="vr",
        machines=4,
        minimum_age=0,
    )
    assert room["token_pack_cents"] == 250
    with pytest.raises(MoorwiseError) as exc:
        venue.create(
            seeded,
            ACTOR,
            venue_common.VenueShell("ARC3", "Arcade", 8, 1000, 1000),
            prices={"machines": 1},
            kind="vr",
            machines=4,
            minimum_age=0,
        )
    assert exc.value.code == "unknown_table"
    with pytest.raises(MoorwiseError) as exc:
        venue.create(
            seeded,
            ACTOR,
            venue_common.VenueShell("ARC2", "Arcade", 8, 1000, 1000),
            prices={"token_pack_cents": -1},
            kind="vr",
            machines=4,
            minimum_age=0,
        )
    assert exc.value.code == "negative_value"


def test_bound_used_and_optional_name_guards() -> None:
    venue = venue_bookings.bind_venue("basketball", "court", 4)
    venue.require_used(4, "players", bibs=4, shoes=2)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_used(4, "players", bibs=5)
    assert exc.value.code == "invalid_basketball_bibs_used"
    assert venue.optional_name("  Ada  ", "coach") == "Ada"
    with pytest.raises(MoorwiseError) as exc:
        venue.optional_name("x" * 121, "coach")
    assert exc.value.code == "invalid_basketball_coach"


def test_weather_ceiling_and_floodlit_guards() -> None:
    venue = venue_bookings.bind_venue("pickleball", "court", 3)
    venue.require_ceiling("indoor", 500, 500, 1200)
    venue.require_ceiling("outdoor", 0, 500, 1200)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_ceiling("outdoor", 800, 500, 1200)
    assert exc.value.code == "invalid_pickleball_ceiling_cm"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_ceiling("indoor", 499, 500, 1200)
    assert exc.value.code == "invalid_pickleball_ceiling_cm"
    venue.require_floodlit("outdoor", True)
    venue.require_floodlit("indoor", False)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_floodlit("indoor", True)
    assert exc.value.code == "pickleball_indoor_not_floodlit"
    indoor = {"kind": "indoor", "code": "PB1", "floodlit": 0}
    outdoor = {"kind": "outdoor", "code": "PB2", "floodlit": 0}
    venue.require_wind(outdoor, 15, 15)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_wind(indoor, 1, 15)
    assert exc.value.code == "pickleball_indoor_wind"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_wind(outdoor, 16, 15)
    assert exc.value.code == "pickleball_wind_too_strong"
    venue.require_daylight(indoor, "2027-01-01T18:00", "2027-01-01T20:00")
    venue.require_daylight(outdoor, "2027-01-01T18:00", "2027-01-01T19:00")
    venue.require_daylight({**outdoor, "floodlit": 1}, "2027-01-01T18:00", "2027-01-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_daylight(outdoor, "2027-01-01T18:00", "2027-01-01T19:01")
    assert exc.value.code == "pickleball_court_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_daylight(outdoor, "2027-01-01T18:00", "2027-01-02T01:00")
    assert exc.value.code == "pickleball_court_not_floodlit"
    court = venue_bookings.bind_venue("court", "court", 4)
    with pytest.raises(MoorwiseError) as exc:
        court.require_daylight(
            {"kind": "tennis", "code": "T1", "floodlit": 0},
            "2027-01-01T18:00",
            "2027-01-01T20:00",
        )
    assert exc.value.code == "court_not_floodlit"


def test_report_declared_head(seeded: sqlite3.Connection) -> None:
    venue = venue_bookings.bind_venue("pickleball", "court", 3)
    report = venue.report(
        seeded,
        count="courts",
        venue_by={"kind": ("indoor", "outdoor")},
        flagged={"floodlit_courts": "floodlit"},
        venue_sums=("spectator_seats",),
        booking_sums=(("players", "guests"), "paddles_used"),
        booking_by={"level": venue_common.LEVELS},
    )
    assert report["courts"] == 0
    assert report["courts_by_kind"] == {"indoor": 0, "outdoor": 0}
    assert report["floodlit_courts"] == 0
    assert report["spectator_seats"] == 0
    assert report["players"] == 0
    assert report["paddles_used"] == 0
    assert list(report)[:7] == [
        "courts",
        "courts_by_kind",
        "floodlit_courts",
        "spectator_seats",
        "players",
        "paddles_used",
        "bookings_by_level",
    ]


def test_sport_guards_coach_official_and_level() -> None:
    venue = venue_bookings.bind_venue("softball", "diamond", 4)
    venue.require_coaching_coach("practice", "")
    venue.require_coaching_coach("coaching", "Ada")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_coaching_coach("coaching", "")
    assert exc.value.code == "softball_coaching_needs_coach"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_coaching_coach("tournament", "", ("coaching", "tournament"))
    assert exc.value.code == "softball_tournament_needs_coach"
    venue.require_advanced_coach("beginner", "")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_advanced_coach("advanced", "")
    assert exc.value.code == "softball_advanced_needs_coach"
    venue.require_official("practice", "", "umpire")
    venue.require_official("match", "Ada", "umpire")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_official("tournament", "", "umpire")
    assert exc.value.code == "softball_match_needs_umpire"
    assert exc.value.message == "a softball tournament must name its umpire"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_official("tournament", "", "scorekeeper", ("tournament",))
    assert exc.value.code == "softball_tournament_needs_scorekeeper"
    lacrosse = venue_bookings.bind_venue("lacrosse", "field", 4)
    with pytest.raises(MoorwiseError) as exc:
        lacrosse.require_official("tournament", "", "referee", code_purpose="tournament")
    assert exc.value.code == "lacrosse_tournament_needs_referee"
    venue.require_distinct_officials("", "Ada", "scorekeeper", "umpire")
    venue.require_distinct_officials("Bea", "Ada", "scorekeeper", "umpire")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_distinct_officials("ada", "Ada", "scorekeeper", "umpire")
    assert exc.value.code == "softball_scorekeeper_is_umpire"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_distinct_officials(
            "Ada", "Ada", "second_umpire", "umpire", code="umpires_must_differ"
        )
    assert exc.value.code == "softball_umpires_must_differ"
    venue.require_tournament_level("match", "beginner")
    venue.require_tournament_level("tournament", "advanced")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_tournament_level("tournament", "beginner")
    assert exc.value.code == "softball_beginner_tournament"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_tournament_level("tournament", "beginner", code="tournament_not_beginner")
    assert exc.value.code == "softball_tournament_not_beginner"


def test_sport_guards_players_youngest_and_junior() -> None:
    venue = venue_bookings.bind_venue("softball", "diamond", 4)
    venue.require_players(18, "fastpitch", exact=18)
    venue.require_players(10, "slowpitch", minimum=9, maximum=20)
    venue.require_players(30, "slowpitch", minimum=9)
    for kwargs, players in [
        ({"exact": 18}, 17),
        ({"minimum": 9, "maximum": 20}, 21),
        ({"minimum": 9}, 8),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            venue.require_players(players, "slowpitch", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == "invalid_softball_players"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_players(True, "slowpitch", minimum=9)  # type: ignore[arg-type]
    assert exc.value.code == "invalid_softball_players"
    venue.require_youngest(0, 8)
    venue.require_youngest(8, 8)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_youngest(7, 8)
    assert exc.value.code == "softball_too_young"
    assert exc.value.message == "nobody under 8 plays softball here"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_youngest(7, 8, code="player_too_young")
    assert exc.value.code == "softball_player_too_young"
    venue.require_junior_coach(0, 14, "")
    venue.require_junior_coach(14, 14, "")
    venue.require_junior_coach(10, 14, "Ada")
    venue.require_junior_coach(10, 14, "", "practice", ("match", "tournament"))
    with pytest.raises(MoorwiseError) as exc:
        venue.require_junior_coach(10, 14, "")
    assert exc.value.code == "softball_junior_needs_coach"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_junior_coach(10, 14, "", "match", ("match", "tournament"))
    assert exc.value.code == "softball_junior_needs_coach"
    venue.require_junior_division("men", 0, 8)
    venue.require_junior_division("junior", 17, 8)
    venue.require_junior_division("junior", 5, 1)
    for age, minimum in [(0, 8), (7, 8), (18, 8), (18, 1)]:
        with pytest.raises(MoorwiseError) as exc:
            venue.require_junior_division("junior", age, minimum)
        assert exc.value.code == "softball_junior_division_age"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_junior_division("junior", 0, 8, code="junior_needs_youngest_age")
    assert exc.value.code == "softball_junior_needs_youngest_age"


def test_sport_guards_fitting_and_windows() -> None:
    venue = venue_bookings.bind_venue("softball", "diamond", 4)
    diamond: dict[str, object] = {"code": "D1", "scoreboard": 0}
    venue.require_fitting(diamond, "practice", "scoreboard")
    venue.require_fitting({"code": "D1", "scoreboard": 1}, "match", "scoreboard")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_fitting(diamond, "match", "scoreboard")
    assert exc.value.code == "softball_match_needs_scoreboard"
    assert exc.value.message == "diamond D1 has no scoreboard for a match"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_fitting(diamond, "tournament", "scoreboard", ("tournament",))
    assert exc.value.code == "softball_tournament_needs_scoreboard"
    breaks = timedelta(minutes=15)
    venue.require_competitive_window(
        "2027-01-01T10:00", "2027-01-01T10:30", "practice", 120, breaks, breaks, "7-inning softball"
    )
    venue.require_competitive_window(
        "2027-01-01T10:00", "2027-01-01T12:15", "match", 120, breaks, breaks, "7-inning softball"
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.require_competitive_window(
            "2027-01-01T10:00",
            "2027-01-01T12:14",
            "tournament",
            120,
            breaks,
            timedelta(minutes=25),
            "7-inning softball",
        )
    assert exc.value.code == "softball_window_too_short"
    assert "needs at least 145 minutes on diamond" in exc.value.message
    court = venue_bookings.bind_venue("badminton", "court", 4)
    court.require_best_of_window(
        "2027-01-01T10:00", "2027-01-01T10:30", 3, 5, timedelta(minutes=60)
    )
    court.require_best_of_window(
        "2027-01-01T10:00", "2027-01-01T11:00", 5, 5, timedelta(minutes=60)
    )
    with pytest.raises(MoorwiseError) as exc:
        court.require_best_of_window(
            "2027-01-01T10:00", "2027-01-01T10:59", 5, 5, timedelta(minutes=60)
        )
    assert exc.value.code == "badminton_best_of_five_too_short"
    assert exc.value.message.endswith("60 minutes on court")
    hall = venue_bookings.bind_venue("table_tennis", "hall", 4)
    with pytest.raises(MoorwiseError) as exc:
        hall.require_best_of_window(
            "2027-01-01T10:00", "2027-01-01T11:29", 7, 7, timedelta(minutes=90)
        )
    assert exc.value.code == "table_tennis_best_of_seven_too_short"
    assert exc.value.message.endswith("90 minutes in the hall")


def test_plural_bound_guards_and_choices() -> None:
    venue = venue_bookings.bind_venue("softball", "diamond", 4)
    venue.require_flags(floodlit=True, scoreboard=False)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_flags(floodlit=1)  # type: ignore[arg-type]
    assert exc.value.code == "invalid_softball_floodlit"
    venue.require_inventories(20, bat_sets=4, glove_pairs=20)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_inventories(20, bat_sets=21)
    assert exc.value.code == "invalid_softball_bat_sets"
    assert "takes 0..20 bat sets, not 21" in exc.value.message
    venue.require_kind_range("fastpitch", "capacity", 20, {"fastpitch": (10, 30)})
    with pytest.raises(MoorwiseError) as exc:
        venue.require_kind_range("fastpitch", "capacity", 31, {"fastpitch": (10, 30)})
    assert exc.value.code == "invalid_softball_capacity"
    venue.require_ranges(wind_knots=(10, 0, 60), innings=(7, 5, 7))
    with pytest.raises(MoorwiseError) as exc:
        venue.require_ranges(innings=(8, 5, 7))
    assert exc.value.code == "invalid_softball_innings"
    assert venue.optional_names(coach=" Ada ", umpire="") == ("Ada", "")
    with pytest.raises(MoorwiseError) as exc:
        venue.optional_names(coach="x" * 121)
    assert exc.value.code == "invalid_softball_coach"
    assert validate.require_choices(
        format=("fastpitch", ("fastpitch", "slowpitch")),
        purpose=("match", ("match", "practice")),
    ) == ("fastpitch", "match")
    with pytest.raises(MoorwiseError) as exc:
        validate.require_choices(format=("bogus", ("fastpitch",)))
    assert exc.value.code == "invalid_choice"


def test_fields_forwarding_and_age_guard() -> None:
    venue = venue_bookings.bind_venue("softball", "diamond", 4)
    clean_kind = "fastpitch"
    dugouts = 2
    picked = venue.fields(locals(), "kind:clean_kind dugouts")
    assert picked == {"kind": "fastpitch", "dugouts": 2}
    assert list(picked) == ["kind", "dugouts"]
    with pytest.raises(TypeError, match="no local value"):
        venue.fields(locals(), "backstop")
    with pytest.raises(TypeError, match="no local value"):
        venue.fields(locals(), "kind:clean_surface")
    venue.require_age(0, 8)
    venue.require_age(120, 8, supervised_age=14, coach="")
    venue.require_age(10, 8, supervised_age=14, coach="Ada")
    for age, code in [
        (121, "invalid_softball_youngest_age"),
        (-1, "invalid_softball_youngest_age"),
        (7, "softball_too_young"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            venue.require_age(age, 8, supervised_age=14, coach="")
        assert exc.value.code == code
    with pytest.raises(MoorwiseError) as exc:
        venue.require_age(7, 8, code="player_too_young")
    assert exc.value.code == "softball_player_too_young"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_age(10, 8, supervised_age=14, coach="")
    assert exc.value.code == "softball_junior_needs_coach"


def test_report_declared_head_string_specs(seeded: sqlite3.Connection) -> None:
    venue = venue_bookings.bind_venue("pickleball", "court", 3)
    report = venue.report(
        seeded,
        count="courts",
        venue_by={"kind": ("indoor", "outdoor")},
        flagged="floodlit lit_courts:floodlit",
        venue_sums="spectator_seats seats:spectator_seats",
        booking_sums="players:guests paddles_used",
        booking_by={"level": venue_common.LEVELS},
    )
    assert report["floodlit_courts"] == 0
    assert report["lit_courts"] == 0
    assert report["spectator_seats"] == 0
    assert report["seats"] == 0
    assert report["players"] == 0
    assert list(report)[:8] == [
        "courts",
        "courts_by_kind",
        "floodlit_courts",
        "lit_courts",
        "spectator_seats",
        "seats",
        "players",
        "paddles_used",
    ]


def test_hire_lines_derive_labels_quantities_and_prices() -> None:
    assert venue_bookings.hire_lines(
        "ball shin_guard harness headgear eyewear ball=Balls "
        "keeper_kit=Goalkeeper_kit_hire monitor=Heart-rate_monitor_hire"
    ) == (
        ("Ball hire", "balls_used", "ball_cents"),
        ("Shin guard hire", "shin_guards_used", "shin_guard_cents"),
        ("Harness hire", "harnesses_used", "harness_cents"),
        ("Headgear hire", "headgear_used", "headgear_cents"),
        ("Eyewear hire", "eyewear_used", "eyewear_cents"),
        ("Balls", "balls_used", "ball_cents"),
        ("Goalkeeper kit hire", "keeper_kits_used", "keeper_kit_cents"),
        ("Heart-rate monitor hire", "monitors_used", "monitor_cents"),
    )
    assert venue_bookings.hire_lines("") == ()


def test_require_officials_bundle_order_and_exceptions() -> None:
    venue = venue_bookings.bind_venue("cricket", "ground", 8)
    venue.require_officials("practice", umpire="", second_umpire=("", ("tournament",)))
    venue.require_officials(
        "tournament",
        umpire="Ada",
        second_umpire=("Bea", ("tournament",)),
        scorer=("Cid", ("tournament",)),
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.require_officials("match", umpire="", second_umpire=("", ("tournament",)))
    assert exc.value.code == "cricket_match_needs_umpire"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_officials("tournament", umpire="Ada", second_umpire=("ada", ("tournament",)))
    assert exc.value.code == "cricket_second_umpire_is_umpire"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_officials(
            "tournament",
            distinct_code="umpires_must_differ",
            umpire="Ada",
            second_umpire=("Ada", ("tournament",)),
        )
    assert exc.value.code == "cricket_umpires_must_differ"
    # Handball's referee and timekeeper may be one person.
    handball = venue_bookings.bind_venue("handball", "court", 4)
    handball.require_officials(
        "tournament",
        distinct=False,
        referee=("Ada", ("tournament",)),
        timekeeper=("Ada", ("tournament",)),
    )


def test_create_and_book_from_locals(seeded: sqlite3.Connection) -> None:
    venue = venue_bookings.bind_venue(
        "korfball", "court", 4, hire="ball bib shoe", kinds=("indoor", "outdoor", "beach")
    )
    conn = seeded
    actor = ACTOR
    code = "K1"
    name = "Korfball court"
    capacity = 32
    hourly_cents = 4000
    deposit_cents = 5000
    ball_cents = 150
    bib_cents = 200
    shoe_cents = 300
    clean_kind = "indoor"
    court_size = "full"
    surface = "synthetic"
    length_cm = 4000
    width_cm = 2000
    ceiling_cm = 900
    korfs = 2
    korf_height_cm = 350
    spectator_seats = 100
    floodlit = False
    scoreboard = True
    shot_clock = True
    post_padding = True
    balls_available = 12
    bib_sets = 32
    shoe_pairs = 32
    court = venue.create_from(
        locals(),
        "kind:clean_kind court_size surface length_cm width_cm ceiling_cm "
        "korfs korf_height_cm spectator_seats floodlit scoreboard shot_clock "
        "post_padding balls_available bib_sets shoe_pairs",
    )
    assert court["code"] == "K1"
    assert court["ball_cents"] == 150
    customer_id = 1
    starts_at = "2027-01-01T10:00"
    ends_at = "2027-01-01T11:00"
    players = 16
    balls_used = 2
    bibs_used = 16
    shoes_used = 4
    format = "eight-a-side"
    purpose = "match"
    division = "mixed"
    level = "all-levels"
    coach = ""
    referee = "Ada"
    second_referee = ""
    youngest_age = 0
    ball_size = "size-5"
    halves = 2
    half_minutes = 25
    extra_time_minutes = 0
    korfs_used = 2
    shot_clock_seconds = 0
    wind_knots = 0
    booking = venue.book_from(
        locals(),
        court,
        players,
        "format purpose division level coach referee second_referee "
        "youngest_age ball_size halves half_minutes extra_time_minutes "
        "korfs_used shot_clock_seconds wind_knots balls_used bibs_used shoes_used",
    )
    assert booking["guests"] == 16
    assert booking["ball_cents"] == 150
    assert booking["deposit_cents"] == 5000


def test_report_groupings_resolve_bound_choices(seeded: sqlite3.Connection) -> None:
    venue = venue_bookings.bind_venue(
        "korfball",
        "court",
        4,
        kinds=("indoor", "outdoor", "beach"),
        choices={"format": ("eight-a-side", "four-a-side")},
    )
    report = venue.report(seeded, count="courts", venue_by="kind", booking_by="format level")
    assert report["courts_by_kind"] == {"indoor": 0, "outdoor": 0, "beach": 0}
    assert report["bookings_by_format"] == {"eight-a-side": 0, "four-a-side": 0}
    assert list(report["bookings_by_level"]) == list(venue_common.LEVELS)
    with pytest.raises(TypeError, match="no bound choices"):
        venue.report(seeded, count="courts", booking_by="purpose")


def test_clean_choices_from_locals_against_bound_choices() -> None:
    venue = venue_bookings.bind_venue(
        "bandy",
        "rink",
        5,
        kinds=("outdoor", "indoor", "rink"),
        choices={"surface": ("natural-ice", "artificial-ice"), "shuttle_type": ("feather",)},
    )
    kind = "indoor"
    surface = "artificial-ice"
    level = "advanced"
    shuttle = "feather"
    assert venue.clean_choices(locals(), "kind surface level shuttle_type:shuttle") == (
        "indoor",
        "artificial-ice",
        "advanced",
        "feather",
    )
    surface = "bogus"
    with pytest.raises(MoorwiseError) as exc:
        venue.clean_choices(locals(), "kind surface")
    assert exc.value.code == "invalid_choice"
    assert exc.value.message == "surface must be one of: natural-ice, artificial-ice"
    with pytest.raises(TypeError, match="no bound choices"):
        venue.clean_choices(locals(), "purpose")
    with pytest.raises(TypeError, match="no local value"):
        venue.clean_choices(locals(), "kind:clean_kind")


def test_kind_ranges_coach_fittings_and_outdoor_bundles() -> None:
    venue = venue_bookings.bind_venue("bandy", "rink", 5)
    capacity = 22
    length_cm = 9500
    venue.require_kind_ranges(
        "outdoor",
        locals(),
        capacity={"outdoor": (22, 36)},
        length_cm={"outdoor": (9500, 11000)},
    )
    capacity = 21
    with pytest.raises(MoorwiseError) as exc:
        venue.require_kind_ranges("outdoor", locals(), capacity={"outdoor": (22, 36)})
    assert exc.value.code == "invalid_bandy_capacity"
    with pytest.raises(TypeError, match="no local value"):
        venue.require_kind_ranges("outdoor", locals(), width_cm={"outdoor": (6000, 6500)})
    venue.require_coach("practice", "beginner", "")
    venue.require_coach("coaching", "advanced", "Ada")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_coach("coaching", "advanced", "")
    assert exc.value.code == "bandy_coaching_needs_coach"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_coach("match", "advanced", "")
    assert exc.value.code == "bandy_advanced_needs_coach"
    rink: dict[str, object] = {
        "code": "R1",
        "kind": "outdoor",
        "floodlit": 0,
        "scoreboard": 1,
        "goal_nets": 0,
        "siren": 0,
    }
    venue.require_fittings(rink, "practice", "scoreboard goal_nets", tournament="siren")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_fittings(rink, "match", "scoreboard goal_nets", tournament="siren")
    assert exc.value.code == "bandy_match_needs_goal_nets"
    rink["goal_nets"] = 1
    with pytest.raises(MoorwiseError) as exc:
        venue.require_fittings(rink, "tournament", "scoreboard goal_nets", tournament="siren")
    assert exc.value.code == "bandy_tournament_needs_siren"
    wind_knots = 25
    starts_at = "2027-01-01T16:00"
    ends_at = "2027-01-01T19:00"
    venue.require_outdoor(rink, locals(), 25)
    wind_knots = 26
    with pytest.raises(MoorwiseError) as exc:
        venue.require_outdoor(rink, locals(), 25)
    assert exc.value.code == "bandy_wind_too_strong"
    wind_knots = 0
    ends_at = "2027-01-01T19:01"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_outdoor(rink, locals(), 25)
    assert exc.value.code == "bandy_rink_not_floodlit"


def test_game_window_bookable_and_report_count_derivation(
    seeded: sqlite3.Connection,
) -> None:
    from harborlog import bandy

    venue = bandy._VENUE
    starts_at = "2027-01-01T10:00"
    ends_at = "2027-01-01T12:20"
    breaks = timedelta(minutes=20)
    venue.require_game_window(locals(), "match", 120, "2x60-minute bandy")
    ends_at = "2027-01-01T12:19"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_game_window(locals(), "match", 120, "2x60-minute bandy")
    assert exc.value.code == "bandy_window_too_short"
    ends_at = "2027-01-01T16:00"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_game_window(
            locals(),
            "practice",
            120,
            "2x60-minute bandy",
            match_breaks=breaks,
            tournament_breaks=breaks,
        )
    assert exc.value.code == "bandy_booking_too_long"
    created = bandy.create_rink(
        seeded,
        ACTOR,
        code="R1",
        name="North rink",
        kind="outdoor",
        capacity=22,
        length_cm=9500,
        width_cm=6000,
        hourly_cents=5000,
        deposit_cents=10000,
    )
    with venue.bookable(seeded, int(created["id"]), 1, 22, "players") as rink:
        assert rink["code"] == "R1"
    with (
        pytest.raises(MoorwiseError) as exc,
        venue.bookable(seeded, int(created["id"]), 1, 23, "players"),
    ):
        pass
    assert exc.value.code == "guests_exceed_capacity"
    report = venue.report(seeded)
    assert report["rinks"] == 1
    assert next(iter(report)) == "rinks"
    from harborlog import rugby

    assert rugby._VENUE.report(seeded)["pitches"] == 0


def test_venue_routes_derive_forwarding_from_signatures() -> None:
    from harborlog import bandy, handlers_common

    routes = handlers_common.venue_routes("bandy", bandy, "rink")
    create = routes[("bandy", "add-rink")]
    assert [key for key, _name in create.keywords][:4] == ["code", "name", "kind", "surface"]
    assert create.keywords[-1] == ("keeper_kit_cents", "keeper_kit_cents")
    book = routes[("bandy", "book")]
    assert [key for key, _name in book.keywords][:3] == ["players", "format", "purpose"]
    assert book.keywords[-4:] == (
        ("rink_id", "rink"),
        ("customer_id", "customer"),
        ("starts_at", "starts"),
        ("ends_at", "ends"),
    )
    assert routes[("bandy", "rinks")].keywords == (
        ("status", "status"),
        ("kind", "kind"),
        ("limit", "limit"),
    )


def test_venue_routes_carry_transitions_and_deposits() -> None:
    from harborlog import bandy, gym, handlers_common

    routes = handlers_common.venue_routes("bandy", bandy, "rink")
    assert routes[("bandy", "cancel")].positional == ("@actor", "id", "=cancelled")
    assert routes[("bandy", "complete")].positional == ("@actor", "id", "=completed")
    assert routes[("bandy", "return-deposit")].positional == ("@actor", "id", "=returned")
    assert routes[("bandy", "forfeit-deposit")].positional == ("@actor", "id", "=forfeited")
    gym_routes = handlers_common.venue_routes("gym", gym, "room", deposits=False)
    assert ("gym", "cancel") in gym_routes
    assert ("gym", "return-deposit") not in gym_routes


def test_locals_string_guard_variants() -> None:
    venue = venue_bookings.bind_venue("ice_hockey", "rink", 5)
    floodlit, scoreboard = True, False
    venue.require_flags_from(locals(), "floodlit scoreboard")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_flags_from({"floodlit": 1}, "floodlit")
    assert exc.value.code == "invalid_ice_hockey_floodlit"
    with pytest.raises(TypeError):
        venue.require_flags_from(locals(), "glass")
    stick_sets, helmet_sets = 4, 20
    venue.require_inventories_from(20, locals(), "stick_sets helmet_sets")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_inventories_from(20, {"stick_sets": 21}, "stick_sets")
    assert exc.value.code == "invalid_ice_hockey_stick_sets"
    coach, referee = " Ada ", ""
    assert venue.optional_names_from(locals(), "coach referee") == ("Ada", "")
    spectator_seats, penalty_boxes = 500, 2
    venue.require_capped(locals(), spectator_seats=5000, penalty_boxes=2)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_capped(locals(), penalty_boxes=1)
    assert exc.value.code == "invalid_ice_hockey_penalty_boxes"
    goals_used, wind_knots = 2, 25
    venue.require_ranges_from(locals(), goals_used=(1, 2), wind_knots=(0, 60))
    with pytest.raises(MoorwiseError) as exc:
        venue.require_ranges_from(locals(), wind_knots=(0, 20))
    assert exc.value.code == "invalid_ice_hockey_wind_knots"
    sticks_used, helmets_used = 12, 13
    venue.require_used_from(12, "players", locals(), "sticks")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_used_from(12, "players", locals(), "sticks helmets")
    assert exc.value.code == "invalid_ice_hockey_helmets_used"
    rink = {"code": "R1", "stick_sets": 12, "resurfacer": 0}
    venue.require_held_from(rink, locals(), "sticks:stick_sets")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_held_from(rink, {"sticks_used": 13}, "sticks:stick_sets")
    assert exc.value.code == "ice_hockey_sticks_exceed_rink"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_asked_from(rink, {"sticks_used": 13}, "sticks:stick_sets")
    assert exc.value.code == "ice_hockey_not_enough_sticks"
    venue.require_declared_fitting(rink, False, "resurfacer", "resurfaced_needs_resurfacer", "x")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_declared_fitting(
            rink, True, "resurfacer", "resurfaced_needs_resurfacer", "ice resurfacer"
        )
    assert exc.value.code == "ice_hockey_resurfaced_needs_resurfacer"
    assert exc.value.message == "rink R1 has no ice resurfacer"


def test_match_shape_guards() -> None:
    venue = venue_bookings.bind_venue("ice_hockey", "rink", 5)
    venue.require_masters_division("masters", 0, 35)
    venue.require_masters_division("mixed", 20, 35)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_masters_division("masters", 20, 35)
    assert exc.value.code == "ice_hockey_masters_division_age"
    venue.require_segments("practice", 2, "periods", 3)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_segments("match", 2, "periods", 3)
    assert exc.value.code == "invalid_ice_hockey_periods"
    assert "an ice hockey match is three periods, not 2" in exc.value.message
    with pytest.raises(MoorwiseError) as exc:
        venue.require_segments("practice", 5, "halves", 2, maximum=4)
    assert exc.value.code == "invalid_ice_hockey_halves"
    venue.require_segment_minutes(15, "period", (12, 15, 20))
    with pytest.raises(MoorwiseError) as exc:
        venue.require_segment_minutes(13, "period", (12, 15, 20))
    assert exc.value.code == "invalid_ice_hockey_period_minutes"
    assert "12, 15 or 20 minutes, not 13" in exc.value.message
    with pytest.raises(MoorwiseError) as exc:
        venue.require_segment_minutes(
            13, "half", {10, 15}, low=10, high=35, format_name="fifteen-a-side"
        )
    assert "fifteen-a-side half is 10, 15 minutes, not 13" in exc.value.message
    venue.require_extra_time("tournament", 5, (0, 5, 10), kind="overtime")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_extra_time("match", 5, (0, 5, 10), kind="overtime")
    assert exc.value.code == "ice_hockey_overtime_needs_tournament"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_extra_time("tournament", 7, (0, 5, 10), kind="overtime")
    assert exc.value.code == "invalid_ice_hockey_overtime_minutes"
    venue.require_shootout("tournament", True, 5, kind="overtime")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_shootout("tournament", True, 0, kind="overtime")
    assert exc.value.code == "ice_hockey_shootout_needs_overtime"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_shootout("match", True, 5)
    assert exc.value.code == "ice_hockey_shootout_needs_tournament"
    venue.require_goals_used("six-a-side", 2, 2)
    venue.require_goals_used("skills-practice", 1, None)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_goals_used("six-a-side", 1, 2)
    assert exc.value.code == "invalid_ice_hockey_goals_used"
    venue.require_keeper_kits("match", "six-a-side", 2, "goalie-practice")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_keeper_kits("match", "six-a-side", 1, "goalie-practice")
    assert exc.value.code == "ice_hockey_match_needs_keeper_kits"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_keeper_kits("practice", "goalie-practice", 3, "goalie-practice")
    assert exc.value.code == "invalid_ice_hockey_keeper_kits_used"
    sticks_used, skates_used = 12, 11
    venue.require_player_equipment(
        "practice", 12, locals(), sticks="carries a stick", skates="wears skates"
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.require_player_equipment(
            "match", 12, locals(), sticks="carries a stick", skates="wears skates"
        )
    assert exc.value.code == "ice_hockey_match_needs_skates"
    venue.require_junior_helmets(16, 18, 12, 12)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_junior_helmets(16, 18, 11, 12)
    assert exc.value.code == "ice_hockey_junior_needs_helmets"
    venue.require_match_balls("match", {"wind_knots": 10, "pucks_used": 3}, 3, 3, item="pucks")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_match_balls("match", {"wind_knots": 10, "pucks_used": 2}, 3, 3, item="pucks")
    assert exc.value.code == "ice_hockey_match_needs_pucks"
    venue.require_resurfaced_ice("practice", False)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_resurfaced_ice("match", False)
    assert exc.value.code == "ice_hockey_match_needs_resurfaced_ice"


def test_match_guard_programming_errors_are_loud() -> None:
    venue = venue_bookings.bind_venue("ice_hockey", "rink", 5)
    with pytest.raises(TypeError):
        venue.require_player_equipment("match", 12, {}, sticks="carries a stick")
    with pytest.raises(TypeError):
        venue.require_inventories_from(20, {}, "stick_sets")
    with pytest.raises(TypeError):
        venue.optional_names_from({}, "coach")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_segment_minutes(12, "period", (15,), low=10, high=20)
    assert "is 15 minutes, not 12" in exc.value.message


def test_bind_venue_standard_choice_kwargs_merge_with_choices() -> None:
    venue = venue_bookings.bind_venue(
        "bandy",
        "rink",
        4,
        kinds=("outdoor", "indoor"),
        choices={"rink_size": ("full", "small")},
        surfaces=("natural-ice", "artificial-ice"),
        formats=("eleven-a-side",),
        purposes=("match", "practice"),
        divisions=("men", "women"),
    )
    assert venue._choices == {
        "kind": ("outdoor", "indoor"),
        "rink_size": ("full", "small"),
        "surface": ("natural-ice", "artificial-ice"),
        "format": ("eleven-a-side",),
        "purpose": ("match", "practice"),
        "division": ("men", "women"),
    }
    bare = venue_bookings.bind_venue("bandy", "rink", 4)
    assert bare._choices == {}


def test_age_divisions_bundle_order_and_masters_gate() -> None:
    from harborlog import bandy

    venue = bandy._VENUE
    venue.require_age_divisions(
        {"youngest_age": 20, "clean_division": "masters", "clean_coach": ""}, 5
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.require_age_divisions(
            {"youngest_age": 20, "clean_division": "masters", "clean_coach": ""},
            5,
            masters_age=35,
        )
    assert exc.value.code == "bandy_masters_division_age"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_age_divisions(
            {"youngest_age": 3, "clean_division": "junior", "clean_coach": ""}, 5
        )
    assert exc.value.code == "bandy_too_young"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_age_divisions(
            {"youngest_age": 0, "clean_division": "junior", "clean_coach": ""}, 5
        )
    assert exc.value.code == "bandy_junior_division_age"
    with pytest.raises(TypeError):
        venue.require_age_divisions({}, 5)


def test_venue_shell_bundle_order() -> None:
    from harborlog import bandy

    venue = bandy._VENUE
    venue.require_venue_shell(
        {"clean_kind": "outdoor", "ceiling_cm": 0, "floodlit": True, "spectator_seats": 10},
        (500, 1500),
        100,
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.require_venue_shell(
            {"clean_kind": "indoor", "ceiling_cm": 100, "floodlit": False, "spectator_seats": 101},
            (500, 1500),
            100,
        )
    assert exc.value.code == "invalid_bandy_ceiling_cm"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_venue_shell(
            {"clean_kind": "indoor", "ceiling_cm": 800, "floodlit": False, "spectator_seats": 101},
            (500, 1500),
            100,
        )
    assert exc.value.code == "invalid_bandy_spectator_seats"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_venue_shell(
            {"clean_kind": "indoor", "ceiling_cm": 800, "floodlit": True, "spectator_seats": 0},
            (500, 1500),
            100,
        )
    assert exc.value.code == "bandy_indoor_not_floodlit"


def test_match_opening_bundle_order_and_player_bounds() -> None:
    from harborlog import bandy

    venue = bandy._VENUE
    base = {
        "clean_purpose": "match",
        "clean_level": "club",
        "clean_coach": "",
        "players": 22,
        "clean_format": "eleven-a-side",
    }
    venue.require_match_opening(base, {"eleven-a-side": 22}, {"eleven-a-side": 26}, referee="R")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_match_opening(base, {"eleven-a-side": 22}, referee="")
    assert exc.value.code == "bandy_match_needs_referee"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_match_opening({**base, "clean_purpose": "coaching"}, {"eleven-a-side": 22})
    assert exc.value.code == "bandy_coaching_needs_coach"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_match_opening(
            {**base, "clean_purpose": "tournament", "clean_level": "beginner"},
            {"eleven-a-side": 22},
            referee="R",
        )
    assert exc.value.code == "bandy_beginner_tournament"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_match_opening(
            {**base, "players": 30}, {"eleven-a-side": 22}, {"eleven-a-side": 26}, referee="R"
        )
    assert exc.value.code == "invalid_bandy_players"


def test_segment_shape_and_extra_time_shootout_bundles() -> None:
    from harborlog import bandy

    venue = bandy._VENUE
    venue.require_segment_shape("practice", 1, "halves", 2, 45, (45,), maximum=4)
    with pytest.raises(MoorwiseError) as exc:
        venue.require_segment_shape("match", 1, "halves", 2, 45, (45,))
    assert exc.value.code == "invalid_bandy_halves"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_segment_shape("match", 2, "game_ends", 2, 12, (15,))
    assert exc.value.code == "invalid_bandy_end_minutes"
    venue.require_extra_time_shootout(
        {"clean_purpose": "tournament", "penalty_shootout": True, "extra_time_minutes": 10},
        (0, 10),
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.require_extra_time_shootout(
            {"clean_purpose": "tournament", "penalty_shootout": True, "extra_time_minutes": 0},
            (0, 10),
        )
    assert exc.value.code == "bandy_shootout_needs_extra_time"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_extra_time_shootout(
            {"clean_purpose": "match", "penalty_shootout": False, "overtime_minutes": 5},
            (0, 5, 10),
            minutes="overtime_minutes",
            kind="overtime",
            flags="",
        )
    assert exc.value.code == "bandy_overtime_needs_tournament"
