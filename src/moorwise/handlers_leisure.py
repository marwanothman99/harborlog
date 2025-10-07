"""CLI handlers: tours, boat show, jet ski, parasailing, picnic and gym."""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import (
    arcade,
    archery,
    badminton,
    boatshow,
    bowling,
    boxing,
    catering,
    climbing,
    clubhouse,
    courtesy,
    courtesy_reports,
    courts,
    coworking,
    dance,
    escape,
    fencing,
    gym,
    handlers_archery,
    handlers_badminton,
    handlers_fencing,
    hottubs,
    jetski,
    karaoke,
    library,
    martial_arts,
    massage,
    observatory,
    parasailing,
    photo,
    picnic,
    pilates,
    pool,
    ramp,
    recording,
    rowing,
    sauna,
    spinning,
    squash,
    tours,
    yoga,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route, venue_routes

COMMANDS = frozenset(
    "courtesy tour boat-show jetski parasail picnic ramp gym clubhouse observatory "
    "sauna pool court bowling arcade library coworking karaoke yoga pilates escape-room "
    "recording hot-tub dance photo-studio massage climbing squash spinning martial-arts "
    "boxing rowing fencing archery badminton".split()
)


_ROUTES = {
    ("tour", "add"): route(
        tours.create_tour, "@actor", same="code name duration_minutes capacity price_cents"
    ),
    ("tour", "list"): route(tours.list_tours, limit="limit"),
    ("tour", "show"): route(tours.get_tour, "id"),
    ("tour", "schedule"): route(
        tours.schedule_departure, "@actor", tour_id="tour", departs_at="departs"
    ),
    ("tour", "departures"): route(tours.list_departures, limit="limit"),
    ("tour", "book"): route(
        tours.book_ticket,
        "@actor",
        departure_id="departure",
        passenger_name="passenger",
        seats="seats",
    ),
    ("tour", "tickets"): route(tours.list_tickets, limit="limit"),
    ("tour", "board"): route(tours.board_ticket, "@actor", "id"),
    ("tour", "depart"): route(tours.depart_departure, "@actor", "id"),
    ("tour", "report"): route(tours.tour_report),
    ("boat-show", "create"): route(
        boatshow.create_show, "@actor", name="name", starts_on="starts", ends_on="ends"
    ),
    ("boat-show", "list"): route(boatshow.list_shows, limit="limit"),
    ("boat-show", "show"): route(boatshow.get_show, "id"),
    ("boat-show", "reserve"): route(
        boatshow.reserve_stand,
        "@actor",
        same="exhibitor area_m2 price_cents",
        show_id="show",
        stand_code="stand",
        customer_id="customer",
    ),
    ("boat-show", "stands"): route(boatshow.list_stands, limit="limit"),
    ("boat-show", "confirm"): route(boatshow.confirm_stand, "@actor", "id"),
    ("boat-show", "invoice"): route(
        boatshow.invoice_stand, "@actor", stand_id="id", due_date="due"
    ),
    ("boat-show", "cancel-stand"): route(boatshow.cancel_stand, "@actor", "id"),
    ("boat-show", "report"): route(boatshow.boat_show_report),
    ("jetski", "add"): route(jetski.create_jetski, "@actor", same="code hourly_cents fuel_percent"),
    ("jetski", "list"): route(jetski.list_jetskis, limit="limit"),
    ("jetski", "show"): route(jetski.get_jetski, "id"),
    ("jetski", "hire"): route(
        jetski.hire_jetski, "@actor", jetski_id="jetski", customer_id="customer", hired_at="at"
    ),
    ("jetski", "hires"): route(jetski.list_hires, limit="limit"),
    ("jetski", "return"): route(
        jetski.return_jetski, "@actor", "id", fuel_in_percent="fuel_in_percent", returned_at="at"
    ),
    ("jetski", "refuel"): route(jetski.refuel_jetski, "@actor", "id", "fuel_percent"),
    ("jetski", "status"): route(jetski.set_jetski_status, "@actor", "id", "status"),
    ("jetski", "overdue"): route(jetski.overdue_hires),
    ("jetski", "report"): route(jetski.jetski_report),
    ("parasail", "schedule"): route(
        parasailing.schedule_slot, "@actor", same="capacity price_cents", departs_at="departs"
    ),
    ("parasail", "list"): route(parasailing.list_slots, limit="limit"),
    ("parasail", "show"): route(parasailing.get_slot, "id"),
    ("parasail", "book"): route(
        parasailing.book_seats, "@actor", slot_id="slot", passenger_name="passenger", seats="seats"
    ),
    ("parasail", "bookings"): route(parasailing.list_bookings, limit="limit"),
    ("parasail", "board"): route(parasailing.board_booking, "@actor", "id"),
    ("parasail", "depart"): route(parasailing.depart_slot, "@actor", "id"),
    ("parasail", "report"): route(parasailing.parasailing_report),
    **venue_routes(
        "picnic",
        picnic,
        "area",
        create_same="code name capacity grills hourly_cents deposit_cents",
        book_same="guests",
    ),
    **venue_routes(
        "gym",
        gym,
        "room",
        create_same="code name capacity hourly_cents members_only",
        book_same="people equipment",
    ),
    **venue_routes(
        "clubhouse",
        clubhouse,
        "room",
        create_same="code name capacity hourly_cents deposit_cents",
        book_same="guests",
    ),
    **venue_routes(
        "observatory",
        observatory,
        "deck",
        create_same="code name capacity telescopes hourly_cents guide_hourly_cents deposit_cents",
        book_same="guests purpose telescopes guide",
    ),
    **venue_routes(
        "sauna",
        sauna,
        "room",
        create_same="code name kind temperature_c capacity hourly_cents deposit_cents",
        book_same="guests",
        list_same="status kind limit",
    ),
    **venue_routes(
        "pool",
        pool,
        "lane",
        create_same="code name length_m depth_cm temperature_c capacity hourly_cents deposit_cents",
        book_same="guests",
        list_same="status limit",
    ),
    **venue_routes(
        "court",
        courts,
        "court",
        create_same="code name kind surface floodlit hourly_cents deposit_cents "
        "racket_cents ball_cents",
        book_same="players rackets ball_tubes",
        list_same="status kind surface limit",
    ),
    **venue_routes(
        "bowling",
        bowling,
        "lane",
        create_same="code name kind pinsetter bumpers hourly_cents deposit_cents shoe_cents",
        book_same="players games shoes bumpers",
        list_same="status kind pinsetter limit",
    ),
    **venue_routes(
        "arcade",
        arcade,
        "room",
        create_same="code name kind capacity machines minimum_age hourly_cents deposit_cents "
        "token_pack_cents",
        book_same="players youngest_age token_packs",
        list_same="status kind limit",
    ),
    **venue_routes(
        "library",
        library,
        "room",
        create_same="code name kind capacity desks outlets collection_items hourly_cents "
        "deposit_cents printing_cents",
        book_same="readers desks_used purpose outlets_used reserved_items printing_pages",
        list_same="status kind limit",
    ),
    **venue_routes(
        "yoga",
        yoga,
        "studio",
        create_same="code name kind capacity mats props heated temperature_c hourly_cents "
        "deposit_cents mat_cents",
        book_same="participants style level instructor mats_used props_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "coworking",
        coworking,
        "zone",
        create_same="code name kind capacity desks monitors phone_booths lockers hourly_cents "
        "deposit_cents monitor_cents locker_cents",
        book_same="workers desks_used purpose monitors_used booths_used lockers_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "karaoke",
        karaoke,
        "room",
        create_same="code name kind capacity microphones screens songs soundproof "
        "hourly_cents deposit_cents refreshment_cents",
        book_same="singers microphones_used song_requests refreshment_packs",
        list_same="status kind limit",
    ),
    **venue_routes(
        "recording",
        recording,
        "studio",
        create_same="code name kind capacity input_channels headphone_mixes "
        "isolation_booths hourly_cents deposit_cents engineer_hourly_cents mix_cents",
        book_same="musicians purpose channels_used mixes_used booths_used engineer tracks",
        list_same="status kind limit",
    ),
    **venue_routes(
        "pilates",
        pilates,
        "studio",
        create_same="code name kind capacity reformers chairs barrels hourly_cents "
        "deposit_cents reformer_cents",
        book_same="participants focus level instructor reformers_used chairs_used " "barrels_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "spinning",
        spinning,
        "studio",
        create_same="code name kind capacity bikes screens fans heart_monitors shoe_pairs "
        "hourly_cents deposit_cents monitor_cents shoe_cents",
        book_same="riders style level instructor bikes_used monitors_used shoes_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "martial-arts",
        martial_arts,
        "studio",
        create_same="code name kind capacity mat_area_sqm heavy_bags glove_pairs "
        "shin_guard_sets allows_sparring hourly_cents deposit_cents glove_cents "
        "shin_guard_cents",
        book_same="students discipline level instructor youngest_age sparring bags_used "
        "gloves_used shin_guards_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "escape-room",
        escape,
        "room",
        create_same="code name kind capacity difficulty puzzles duration_minutes min_players "
        "minimum_age live_actor hourly_cents deposit_cents hint_cents photo_cents actor_cents",
        book_same="players youngest_age experience hints_bought photo_packs actor_requested",
        list_same="status kind limit",
    ),
    **venue_routes(
        "dance",
        dance,
        "studio",
        create_same="code name kind capacity floor barre_places mirrors hourly_cents "
        "deposit_cents shoe_cents",
        book_same="dancers style level instructor barre_used shoes_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "hot-tub",
        hottubs,
        "tub",
        create_same="code name kind capacity volume_litres hourly_cents deposit_cents "
        "jet_seats jets towel_cents max_temperature_c cover",
        book_same="guests youngest_age jets_used towels temperature_c",
        list_same="status kind limit",
    ),
    **venue_routes(
        "photo-studio",
        photo,
        "studio",
        create_same="code name kind capacity backdrops strobes changing_rooms hourly_cents "
        "deposit_cents photographer_hourly_cents retouch_cents",
        book_same="subjects purpose backdrops_used strobes_used changing_rooms_used "
        "photographer retouches",
        list_same="status kind limit",
    ),
    **venue_routes(
        "massage",
        massage,
        "room",
        create_same="code name kind capacity tables showers heated_tables aromatherapy "
        "temperature_c hourly_cents deposit_cents aromatherapy_cents",
        book_same="guests treatment pressure therapist tables_used showers_used "
        "aromatherapy_packs",
        list_same="status kind limit",
    ),
    **venue_routes(
        "squash",
        squash,
        "court",
        create_same="code name kind width_cm back_wall floor spectator_seats "
        "air_conditioned racket_sets eyewear_sets balls_available hourly_cents "
        "deposit_cents racket_cents ball_cents eyewear_cents",
        book_same="players format purpose scoring best_of coach youngest_age "
        "rackets_used balls_used eyewear_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "climbing",
        climbing,
        "wall",
        create_same="code name kind capacity height_cm routes auto_belays harness_sets "
        "shoe_pairs hourly_cents deposit_cents harness_cents shoe_cents",
        book_same="climbers discipline level instructor youngest_age routes_used "
        "auto_belays_used harnesses_used shoes_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "boxing",
        boxing,
        "ring",
        create_same="code name kind capacity size_cm ropes glove_pairs headgear_sets "
        "hourly_cents deposit_cents glove_cents headgear_cents",
        book_same="boxers format level coach youngest_age rounds gloves_used headgear_used",
        list_same="status kind limit",
    ),
    ("ramp", "add"): route(ramp.create_lane, "@actor", same="code name max_length_cm fee_cents"),
    ("ramp", "list"): route(ramp.list_lanes, limit="limit"),
    ("ramp", "show"): route(ramp.get_lane, "id"),
    ("ramp", "status"): route(ramp.set_lane_status, "@actor", "id", "status"),
    ("ramp", "schedule"): route(
        ramp.schedule_slot,
        "@actor",
        lane_id="lane",
        starts_at="starts",
        ends_at="ends",
        capacity="capacity",
    ),
    ("ramp", "slots"): route(ramp.list_slots, limit="limit"),
    ("ramp", "book"): route(
        ramp.book_permit,
        "@actor",
        same="plate boat_length_cm",
        slot_id="slot",
        customer_id="customer",
    ),
    ("ramp", "permits"): route(ramp.list_permits, limit="limit"),
    ("ramp", "check-in"): route(ramp.check_in_permit, "@actor", "id"),
    ("ramp", "launch"): route(ramp.launch_permit, "@actor", "id"),
    ("ramp", "cancel"): route(ramp.cancel_permit, "@actor", "id"),
    ("ramp", "cancel-slot"): route(ramp.cancel_slot, "@actor", "id"),
    ("ramp", "invoice"): route(ramp.invoice_permit, "@actor", permit_id="id", due_date="due"),
    ("ramp", "report"): route(ramp.ramp_report),
    ("gym", "add-equipment"): route(
        gym.add_equipment, "@actor", same="code name kind quantity", room_id="room"
    ),
    ("gym", "equipment"): route(gym.list_equipment, room_id="room", limit="limit"),
    ("gym", "show-equipment"): route(gym.get_equipment, "id"),
    ("gym", "equipment-status"): route(gym.set_equipment_status, "@actor", "id", "status"),
    ("courtesy", "add"): route(
        courtesy.create_car, "@actor", same="code plate seats hourly_cents fuel_percent odometer_km"
    ),
    ("courtesy", "list"): route(courtesy.list_cars, limit="limit"),
    ("courtesy", "show"): route(courtesy.get_car, "id"),
    ("courtesy", "status"): route(courtesy.set_car_status, "@actor", "id", "status"),
    ("courtesy", "refuel"): route(courtesy.refuel_car, "@actor", "id", "fuel_percent"),
    ("courtesy", "book"): route(
        courtesy.book_car,
        "@actor",
        car_id="car",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
        licence="licence",
        licence_expires_on="licence_expires",
    ),
    ("courtesy", "bookings"): route(courtesy.list_bookings, limit="limit"),
    ("courtesy", "show-booking"): route(courtesy.get_booking, "id"),
    ("courtesy", "check-out"): route(courtesy.check_out, "@actor", "id", at="at"),
    ("courtesy", "return"): route(
        courtesy.return_car, "@actor", "id", same="fuel_in_percent odometer_km at"
    ),
    ("courtesy", "cancel"): route(courtesy.cancel_booking, "@actor", "id"),
    ("courtesy", "invoice"): route(
        courtesy.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("courtesy", "overdue"): route(courtesy_reports.overdue_bookings),
    ("courtesy", "report"): route(courtesy_reports.courtesy_report),
    ("clubhouse", "add-catering-item"): route(
        catering.create_catering_item, "@actor", same="code name unit unit_cents"
    ),
    ("clubhouse", "catering-items"): route(catering.list_catering_items, limit="limit"),
    ("clubhouse", "show-catering-item"): route(catering.get_catering_item, "id"),
    ("clubhouse", "catering-status"): route(catering.set_catering_status, "@actor", "id", "status"),
    ("clubhouse", "reprice-catering"): route(
        catering.reprice_catering_item, "@actor", "id", "unit_cents"
    ),
    ("clubhouse", "add-catering"): route(
        catering.add_catering,
        "@actor",
        booking_id="booking",
        item_id="item",
        quantity="quantity",
    ),
    ("clubhouse", "remove-catering"): route(
        catering.remove_catering, "@actor", booking_id="booking", item_id="item"
    ),
    ("clubhouse", "catering-lines"): route(
        clubhouse.list_catering_lines, booking_id="booking", limit="limit"
    ),
    **venue_routes(
        "rowing",
        rowing,
        "studio",
        create_same="code name kind capacity air_ergs water_ergs sliders screens "
        "heart_monitors seat_pads hourly_cents deposit_cents monitor_cents seat_pad_cents",
        book_same="rowers format level coach youngest_age target_rate_spm "
        "target_split_seconds ergs_used sliders_used monitors_used seat_pads_used",
        list_same="status kind limit",
    ),
    **handlers_fencing.ROUTES,
    **handlers_archery.ROUTES,
    **handlers_badminton.ROUTES,
}


# Venue families whose cancel/complete and deposit leaves share the
# same shape; gym has transitions but no deposit.
_TRANSITIONS = {
    "picnic": picnic,
    "gym": gym,
    "clubhouse": clubhouse,
    "observatory": observatory,
    "sauna": sauna,
    "pool": pool,
    "court": courts,
    "bowling": bowling,
    "arcade": arcade,
    "library": library,
    "yoga": yoga,
    "coworking": coworking,
    "karaoke": karaoke,
    "hot-tub": hottubs,
    "recording": recording,
    "pilates": pilates,
    "escape-room": escape,
    "dance": dance,
    "photo-studio": photo,
    "massage": massage,
    "climbing": climbing,
    "squash": squash,
    "spinning": spinning,
    "martial-arts": martial_arts,
    "boxing": boxing,
    "rowing": rowing,
    "fencing": fencing,
    "archery": archery,
    "badminton": badminton,
}
_DEPOSITS = {k: v for k, v in _TRANSITIONS.items() if k != "gym"}


def dispatch_leisure(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload
    if action in {"cancel", "complete"} and command in _TRANSITIONS:
        target = "completed" if action == "complete" else "cancelled"
        return _TRANSITIONS[command].transition_booking(conn, actor, args.id, target)
    if action in {"return-deposit", "forfeit-deposit"} and command in _DEPOSITS:
        outcome = "returned" if action == "return-deposit" else "forfeited"
        return _DEPOSITS[command].settle_deposit(conn, actor, args.id, outcome)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
