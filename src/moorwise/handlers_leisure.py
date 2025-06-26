"""CLI handlers: tours, boat show, jet ski, parasailing, picnic and gym."""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import (
    arcade,
    boatshow,
    bowling,
    catering,
    clubhouse,
    courtesy,
    courtesy_reports,
    courts,
    gym,
    jetski,
    library,
    observatory,
    parasailing,
    picnic,
    pool,
    ramp,
    sauna,
    tours,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route

COMMANDS = frozenset(
    "courtesy tour boat-show jetski parasail picnic ramp gym clubhouse observatory "
    "sauna pool court bowling arcade library".split()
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
    ("picnic", "add-area"): route(
        picnic.create_area, "@actor", same="code name capacity grills hourly_cents deposit_cents"
    ),
    ("picnic", "areas"): route(picnic.list_areas, limit="limit"),
    ("picnic", "show-area"): route(picnic.get_area, "id"),
    ("picnic", "area-status"): route(picnic.set_area_status, "@actor", "id", "status"),
    ("picnic", "book"): route(
        picnic.book_area,
        "@actor",
        area_id="area",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
        guests="guests",
    ),
    ("picnic", "list"): route(picnic.list_bookings, limit="limit"),
    ("picnic", "show"): route(picnic.get_booking, "id"),
    ("picnic", "invoice"): route(picnic.invoice_booking, "@actor", booking_id="id", due_date="due"),
    ("picnic", "report"): route(picnic.picnic_report),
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
    ("gym", "add-room"): route(
        gym.create_room, "@actor", same="code name capacity hourly_cents members_only"
    ),
    ("gym", "rooms"): route(gym.list_rooms, limit="limit"),
    ("gym", "show-room"): route(gym.get_room, "id"),
    ("gym", "room-status"): route(gym.set_room_status, "@actor", "id", "status"),
    ("gym", "add-equipment"): route(
        gym.add_equipment, "@actor", same="code name kind quantity", room_id="room"
    ),
    ("gym", "equipment"): route(gym.list_equipment, room_id="room", limit="limit"),
    ("gym", "show-equipment"): route(gym.get_equipment, "id"),
    ("gym", "equipment-status"): route(gym.set_equipment_status, "@actor", "id", "status"),
    ("gym", "book"): route(
        gym.book_room,
        "@actor",
        same="people equipment",
        room_id="room",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
    ),
    ("gym", "list"): route(gym.list_bookings, limit="limit"),
    ("gym", "show"): route(gym.get_booking, "id"),
    ("gym", "invoice"): route(gym.invoice_booking, "@actor", booking_id="id", due_date="due"),
    ("gym", "report"): route(gym.gym_report),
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
    ("clubhouse", "add-room"): route(
        clubhouse.create_room, "@actor", same="code name capacity hourly_cents deposit_cents"
    ),
    ("clubhouse", "rooms"): route(clubhouse.list_rooms, limit="limit"),
    ("clubhouse", "show-room"): route(clubhouse.get_room, "id"),
    ("clubhouse", "room-status"): route(clubhouse.set_room_status, "@actor", "id", "status"),
    ("clubhouse", "book"): route(
        clubhouse.book_room,
        "@actor",
        room_id="room",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
        guests="guests",
    ),
    ("clubhouse", "list"): route(clubhouse.list_bookings, limit="limit"),
    ("clubhouse", "show"): route(clubhouse.get_booking, "id"),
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
    ("clubhouse", "invoice"): route(
        clubhouse.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("clubhouse", "report"): route(clubhouse.clubhouse_report),
    ("observatory", "add-deck"): route(
        observatory.create_deck,
        "@actor",
        same="code name capacity telescopes hourly_cents guide_hourly_cents deposit_cents",
    ),
    ("observatory", "decks"): route(observatory.list_decks, limit="limit"),
    ("observatory", "show-deck"): route(observatory.get_deck, "id"),
    ("observatory", "deck-status"): route(observatory.set_deck_status, "@actor", "id", "status"),
    ("observatory", "book"): route(
        observatory.book_deck,
        "@actor",
        same="guests purpose telescopes guide",
        deck_id="deck",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
    ),
    ("observatory", "list"): route(observatory.list_bookings, limit="limit"),
    ("observatory", "show"): route(observatory.get_booking, "id"),
    ("observatory", "invoice"): route(
        observatory.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("observatory", "report"): route(observatory.observatory_report),
    ("sauna", "add-room"): route(
        sauna.create_room,
        "@actor",
        same="code name kind temperature_c capacity hourly_cents deposit_cents",
    ),
    ("sauna", "rooms"): route(sauna.list_rooms, same="status kind limit"),
    ("sauna", "show-room"): route(sauna.get_room, "id"),
    ("sauna", "room-status"): route(sauna.set_room_status, "@actor", "id", "status"),
    ("sauna", "book"): route(
        sauna.book_room,
        "@actor",
        room_id="room",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
        guests="guests",
    ),
    ("sauna", "list"): route(sauna.list_bookings, limit="limit"),
    ("sauna", "show"): route(sauna.get_booking, "id"),
    ("sauna", "invoice"): route(sauna.invoice_booking, "@actor", booking_id="id", due_date="due"),
    ("sauna", "report"): route(sauna.sauna_report),
    ("pool", "add-lane"): route(
        pool.create_lane,
        "@actor",
        same="code name length_m depth_cm temperature_c capacity hourly_cents deposit_cents",
    ),
    ("pool", "lanes"): route(pool.list_lanes, same="status limit"),
    ("pool", "show-lane"): route(pool.get_lane, "id"),
    ("pool", "lane-status"): route(pool.set_lane_status, "@actor", "id", "status"),
    ("pool", "book"): route(
        pool.book_lane,
        "@actor",
        lane_id="lane",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
        guests="guests",
    ),
    ("pool", "list"): route(pool.list_bookings, limit="limit"),
    ("pool", "show"): route(pool.get_booking, "id"),
    ("pool", "invoice"): route(pool.invoice_booking, "@actor", booking_id="id", due_date="due"),
    ("pool", "report"): route(pool.pool_report),
    ("court", "add-court"): route(
        courts.create_court,
        "@actor",
        same="code name kind surface floodlit hourly_cents deposit_cents racket_cents ball_cents",
    ),
    ("court", "courts"): route(courts.list_courts, same="status kind surface limit"),
    ("court", "show-court"): route(courts.get_court, "id"),
    ("court", "court-status"): route(courts.set_court_status, "@actor", "id", "status"),
    ("court", "book"): route(
        courts.book_court,
        "@actor",
        same="players rackets ball_tubes",
        court_id="court",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
    ),
    ("court", "list"): route(courts.list_bookings, limit="limit"),
    ("court", "show"): route(courts.get_booking, "id"),
    ("court", "invoice"): route(courts.invoice_booking, "@actor", booking_id="id", due_date="due"),
    ("court", "report"): route(courts.court_report),
    ("bowling", "add-lane"): route(
        bowling.create_lane,
        "@actor",
        same="code name kind pinsetter bumpers hourly_cents deposit_cents shoe_cents",
    ),
    ("bowling", "lanes"): route(bowling.list_lanes, same="status kind pinsetter limit"),
    ("bowling", "show-lane"): route(bowling.get_lane, "id"),
    ("bowling", "lane-status"): route(bowling.set_lane_status, "@actor", "id", "status"),
    ("bowling", "book"): route(
        bowling.book_lane,
        "@actor",
        same="players games shoes bumpers",
        lane_id="lane",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
    ),
    ("bowling", "list"): route(bowling.list_bookings, limit="limit"),
    ("bowling", "show"): route(bowling.get_booking, "id"),
    ("bowling", "invoice"): route(
        bowling.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("bowling", "report"): route(bowling.bowling_report),
    ("arcade", "add-room"): route(
        arcade.create_room,
        "@actor",
        same="code name kind capacity machines minimum_age hourly_cents deposit_cents "
        "token_pack_cents",
    ),
    ("arcade", "rooms"): route(arcade.list_rooms, same="status kind limit"),
    ("arcade", "show-room"): route(arcade.get_room, "id"),
    ("arcade", "room-status"): route(arcade.set_room_status, "@actor", "id", "status"),
    ("arcade", "book"): route(
        arcade.book_room,
        "@actor",
        same="players youngest_age token_packs",
        room_id="room",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
    ),
    ("arcade", "list"): route(arcade.list_bookings, limit="limit"),
    ("arcade", "show"): route(arcade.get_booking, "id"),
    ("arcade", "invoice"): route(arcade.invoice_booking, "@actor", booking_id="id", due_date="due"),
    ("arcade", "report"): route(arcade.arcade_report),
    ("library", "add-room"): route(
        library.create_room,
        "@actor",
        same="code name kind capacity desks outlets collection_items hourly_cents "
        "deposit_cents printing_cents",
    ),
    ("library", "rooms"): route(library.list_rooms, same="status kind limit"),
    ("library", "show-room"): route(library.get_room, "id"),
    ("library", "room-status"): route(library.set_room_status, "@actor", "id", "status"),
    ("library", "book"): route(
        library.book_room,
        "@actor",
        same="readers desks_used purpose outlets_used reserved_items printing_pages",
        room_id="room",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
    ),
    ("library", "list"): route(library.list_bookings, limit="limit"),
    ("library", "show"): route(library.get_booking, "id"),
    ("library", "invoice"): route(
        library.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("library", "report"): route(library.library_report),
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
}
_DEPOSITS = {
    "picnic": picnic,
    "clubhouse": clubhouse,
    "observatory": observatory,
    "sauna": sauna,
    "pool": pool,
    "court": courts,
    "bowling": bowling,
    "arcade": arcade,
    "library": library,
}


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
