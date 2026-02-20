"""CLI handlers: tours, boat show, jet ski, parasailing, picnic and gym."""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import (
    arcade,
    archery,
    australian_football,
    badminton,
    baseball,
    basketball,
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
    cricket,
    dance,
    dodgeball,
    escape,
    fencing,
    field_hockey,
    futsal,
    gaelic_football,
    golf,
    gym,
    handball,
    handlers_archery,
    handlers_australian_football,
    handlers_badminton,
    handlers_baseball,
    handlers_basketball,
    handlers_cricket,
    handlers_dodgeball,
    handlers_fencing,
    handlers_field_hockey,
    handlers_futsal,
    handlers_gaelic_football,
    handlers_golf,
    handlers_handball,
    handlers_hurling,
    handlers_korfball,
    handlers_lacrosse,
    handlers_leisure_venues,
    handlers_netball,
    handlers_pickleball,
    handlers_rugby,
    handlers_shinty,
    handlers_softball,
    handlers_table_tennis,
    handlers_volleyball,
    hottubs,
    hurling,
    jetski,
    karaoke,
    korfball,
    lacrosse,
    library,
    martial_arts,
    massage,
    netball,
    observatory,
    parasailing,
    photo,
    pickleball,
    picnic,
    pilates,
    pool,
    ramp,
    recording,
    rowing,
    rugby,
    sauna,
    shinty,
    softball,
    spinning,
    squash,
    table_tennis,
    tours,
    volleyball,
    yoga,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import UNROUTED, dispatch_route, route, route_commands

_ROUTES = {
    ("tour", "add"): route(
        tours.create_tour, "@actor", same="code name duration_minutes capacity price_cents"
    ),
    ("tour", "list"): route(tours.list_tours, same="limit"),
    ("tour", "show"): route(tours.get_tour, "id"),
    ("tour", "schedule"): route(
        tours.schedule_departure, "@actor", same="tour_id:tour departs_at:departs"
    ),
    ("tour", "departures"): route(tours.list_departures, same="limit"),
    ("tour", "book"): route(
        tours.book_ticket, "@actor", same="departure_id:departure passenger_name:passenger seats"
    ),
    ("tour", "tickets"): route(tours.list_tickets, same="limit"),
    ("tour", "board"): route(tours.board_ticket, "@actor", "id"),
    ("tour", "depart"): route(tours.depart_departure, "@actor", "id"),
    ("tour", "report"): route(tours.tour_report),
    ("boat-show", "create"): route(
        boatshow.create_show, "@actor", same="name starts_on:starts ends_on:ends"
    ),
    ("boat-show", "list"): route(boatshow.list_shows, same="limit"),
    ("boat-show", "show"): route(boatshow.get_show, "id"),
    ("boat-show", "reserve"): route(
        boatshow.reserve_stand,
        "@actor",
        same="exhibitor area_m2 price_cents show_id:show stand_code:stand customer_id:customer",
    ),
    ("boat-show", "stands"): route(boatshow.list_stands, same="limit"),
    ("boat-show", "confirm"): route(boatshow.confirm_stand, "@actor", "id"),
    ("boat-show", "invoice"): route(
        boatshow.invoice_stand, "@actor", same="stand_id:id due_date:due"
    ),
    ("boat-show", "cancel-stand"): route(boatshow.cancel_stand, "@actor", "id"),
    ("boat-show", "report"): route(boatshow.boat_show_report),
    ("jetski", "add"): route(jetski.create_jetski, "@actor", same="code hourly_cents fuel_percent"),
    ("jetski", "list"): route(jetski.list_jetskis, same="limit"),
    ("jetski", "show"): route(jetski.get_jetski, "id"),
    ("jetski", "hire"): route(
        jetski.hire_jetski, "@actor", same="jetski_id:jetski customer_id:customer hired_at:at"
    ),
    ("jetski", "hires"): route(jetski.list_hires, same="limit"),
    ("jetski", "return"): route(
        jetski.return_jetski, "@actor", "id", same="fuel_in_percent returned_at:at"
    ),
    ("jetski", "refuel"): route(jetski.refuel_jetski, "@actor", "id", "fuel_percent"),
    ("jetski", "status"): route(jetski.set_jetski_status, "@actor", "id", "status"),
    ("jetski", "overdue"): route(jetski.overdue_hires),
    ("jetski", "report"): route(jetski.jetski_report),
    ("parasail", "schedule"): route(
        parasailing.schedule_slot, "@actor", same="capacity price_cents departs_at:departs"
    ),
    ("parasail", "list"): route(parasailing.list_slots, same="limit"),
    ("parasail", "show"): route(parasailing.get_slot, "id"),
    ("parasail", "book"): route(
        parasailing.book_seats, "@actor", same="slot_id:slot passenger_name:passenger seats"
    ),
    ("parasail", "bookings"): route(parasailing.list_bookings, same="limit"),
    ("parasail", "board"): route(parasailing.board_booking, "@actor", "id"),
    ("parasail", "depart"): route(parasailing.depart_slot, "@actor", "id"),
    ("parasail", "report"): route(parasailing.parasailing_report),
    **handlers_leisure_venues.ROUTES,
    ("ramp", "add"): route(ramp.create_lane, "@actor", same="code name max_length_cm fee_cents"),
    ("ramp", "list"): route(ramp.list_lanes, same="limit"),
    ("ramp", "show"): route(ramp.get_lane, "id"),
    ("ramp", "status"): route(ramp.set_lane_status, "@actor", "id", "status"),
    ("ramp", "schedule"): route(
        ramp.schedule_slot, "@actor", same="lane_id:lane starts_at:starts ends_at:ends capacity"
    ),
    ("ramp", "slots"): route(ramp.list_slots, same="limit"),
    ("ramp", "book"): route(
        ramp.book_permit, "@actor", same="plate boat_length_cm slot_id:slot customer_id:customer"
    ),
    ("ramp", "permits"): route(ramp.list_permits, same="limit"),
    ("ramp", "check-in"): route(ramp.check_in_permit, "@actor", "id"),
    ("ramp", "launch"): route(ramp.launch_permit, "@actor", "id"),
    ("ramp", "cancel"): route(ramp.cancel_permit, "@actor", "id"),
    ("ramp", "cancel-slot"): route(ramp.cancel_slot, "@actor", "id"),
    ("ramp", "invoice"): route(ramp.invoice_permit, "@actor", same="permit_id:id due_date:due"),
    ("ramp", "report"): route(ramp.ramp_report),
    ("gym", "add-equipment"): route(
        gym.add_equipment, "@actor", same="code name kind quantity room_id:room"
    ),
    ("gym", "equipment"): route(gym.list_equipment, same="room_id:room limit"),
    ("gym", "show-equipment"): route(gym.get_equipment, "id"),
    ("gym", "equipment-status"): route(gym.set_equipment_status, "@actor", "id", "status"),
    ("courtesy", "add"): route(
        courtesy.create_car, "@actor", same="code plate seats hourly_cents fuel_percent odometer_km"
    ),
    ("courtesy", "list"): route(courtesy.list_cars, same="limit"),
    ("courtesy", "show"): route(courtesy.get_car, "id"),
    ("courtesy", "status"): route(courtesy.set_car_status, "@actor", "id", "status"),
    ("courtesy", "refuel"): route(courtesy.refuel_car, "@actor", "id", "fuel_percent"),
    ("courtesy", "book"): route(
        courtesy.book_car,
        "@actor",
        same="car_id:car customer_id:customer starts_at:starts ends_at:ends licence "
        "licence_expires_on:licence_expires",
    ),
    ("courtesy", "bookings"): route(courtesy.list_bookings, same="limit"),
    ("courtesy", "show-booking"): route(courtesy.get_booking, "id"),
    ("courtesy", "check-out"): route(courtesy.check_out, "@actor", "id", same="at"),
    ("courtesy", "return"): route(
        courtesy.return_car, "@actor", "id", same="fuel_in_percent odometer_km at"
    ),
    ("courtesy", "cancel"): route(courtesy.cancel_booking, "@actor", "id"),
    ("courtesy", "invoice"): route(
        courtesy.invoice_booking, "@actor", same="booking_id:id due_date:due"
    ),
    ("courtesy", "overdue"): route(courtesy_reports.overdue_bookings),
    ("courtesy", "report"): route(courtesy_reports.courtesy_report),
    ("clubhouse", "add-catering-item"): route(
        catering.create_catering_item, "@actor", same="code name unit unit_cents"
    ),
    ("clubhouse", "catering-items"): route(catering.list_catering_items, same="limit"),
    ("clubhouse", "show-catering-item"): route(catering.get_catering_item, "id"),
    ("clubhouse", "catering-status"): route(catering.set_catering_status, "@actor", "id", "status"),
    ("clubhouse", "reprice-catering"): route(
        catering.reprice_catering_item, "@actor", "id", "unit_cents"
    ),
    ("clubhouse", "add-catering"): route(
        catering.add_catering, "@actor", same="booking_id:booking item_id:item quantity"
    ),
    ("clubhouse", "remove-catering"): route(
        catering.remove_catering, "@actor", same="booking_id:booking item_id:item"
    ),
    ("clubhouse", "catering-lines"): route(
        clubhouse.list_catering_lines, same="booking_id:booking limit"
    ),
    **handlers_fencing.ROUTES,
    **handlers_archery.ROUTES,
    **handlers_badminton.ROUTES,
    **handlers_basketball.ROUTES,
    **handlers_golf.ROUTES,
    **handlers_table_tennis.ROUTES,
    **handlers_volleyball.ROUTES,
    **handlers_dodgeball.ROUTES,
    **handlers_pickleball.ROUTES,
    **handlers_handball.ROUTES,
    **handlers_futsal.ROUTES,
    **handlers_lacrosse.ROUTES,
    **handlers_field_hockey.ROUTES,
    **handlers_rugby.ROUTES,
    **handlers_softball.ROUTES,
    **handlers_cricket.ROUTES,
    **handlers_baseball.ROUTES,
    **handlers_gaelic_football.ROUTES,
    **handlers_netball.ROUTES,
    **handlers_australian_football.ROUTES,
    **handlers_hurling.ROUTES,
    **handlers_korfball.ROUTES,
    **handlers_shinty.ROUTES,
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
    "basketball": basketball,
    "golf-sim": golf,
    "table-tennis": table_tennis,
    "volleyball": volleyball,
    "dodgeball": dodgeball,
    "pickleball": pickleball,
    "handball": handball,
    "futsal": futsal,
    "lacrosse": lacrosse,
    "field-hockey": field_hockey,
    "rugby": rugby,
    "softball": softball,
    "cricket": cricket,
    "baseball": baseball,
    "gaelic-football": gaelic_football,
    "netball": netball,
    "australian-football": australian_football,
    "hurling": hurling,
    "korfball": korfball,
    "shinty": shinty,
}
_DEPOSITS = {k: v for k, v in _TRANSITIONS.items() if k != "gym"}

COMMANDS = route_commands(_ROUTES)


def dispatch_leisure(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    payload = dispatch_route(_ROUTES, conn, actor, args)
    if payload is not UNROUTED:
        return payload
    if action in {"cancel", "complete"} and command in _TRANSITIONS:
        target = "completed" if action == "complete" else "cancelled"
        return _TRANSITIONS[command].transition_booking(conn, actor, args.id, target)
    if action in {"return-deposit", "forfeit-deposit"} and command in _DEPOSITS:
        outcome = "returned" if action == "return-deposit" else "forfeited"
        return _DEPOSITS[command].settle_deposit(conn, actor, args.id, outcome)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
