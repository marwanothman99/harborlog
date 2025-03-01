"""CLI handlers: tours, boat show, jet ski, parasailing and picnic areas."""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import (
    boatshow,
    jetski,
    parasailing,
    picnic,
    ramp,
    tours,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route

COMMANDS = frozenset({"tour", "boat-show", "jetski", "parasail", "picnic", "ramp"})


_ROUTES = {
    ("tour", "add"): route(
        tours.create_tour,
        "@actor",
        code="code",
        name="name",
        duration_minutes="duration_minutes",
        capacity="capacity",
        price_cents="price_cents",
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
        show_id="show",
        exhibitor="exhibitor",
        stand_code="stand",
        area_m2="area_m2",
        price_cents="price_cents",
        customer_id="customer",
    ),
    ("boat-show", "stands"): route(boatshow.list_stands, limit="limit"),
    ("boat-show", "confirm"): route(boatshow.confirm_stand, "@actor", "id"),
    ("boat-show", "invoice"): route(
        boatshow.invoice_stand, "@actor", stand_id="id", due_date="due"
    ),
    ("boat-show", "cancel-stand"): route(boatshow.cancel_stand, "@actor", "id"),
    ("boat-show", "report"): route(boatshow.boat_show_report),
    ("jetski", "add"): route(
        jetski.create_jetski,
        "@actor",
        code="code",
        hourly_cents="hourly_cents",
        fuel_percent="fuel_percent",
    ),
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
        parasailing.schedule_slot,
        "@actor",
        departs_at="departs",
        capacity="capacity",
        price_cents="price_cents",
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
        picnic.create_area,
        "@actor",
        code="code",
        name="name",
        capacity="capacity",
        grills="grills",
        hourly_cents="hourly_cents",
        deposit_cents="deposit_cents",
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
    ("ramp", "add"): route(
        ramp.create_lane,
        "@actor",
        code="code",
        name="name",
        max_length_cm="max_length_cm",
        fee_cents="fee_cents",
    ),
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
        slot_id="slot",
        customer_id="customer",
        plate="plate",
        boat_length_cm="boat_length_cm",
    ),
    ("ramp", "permits"): route(ramp.list_permits, limit="limit"),
    ("ramp", "check-in"): route(ramp.check_in_permit, "@actor", "id"),
    ("ramp", "launch"): route(ramp.launch_permit, "@actor", "id"),
    ("ramp", "cancel"): route(ramp.cancel_permit, "@actor", "id"),
    ("ramp", "cancel-slot"): route(ramp.cancel_slot, "@actor", "id"),
    ("ramp", "invoice"): route(ramp.invoice_permit, "@actor", permit_id="id", due_date="due"),
    ("ramp", "report"): route(ramp.ramp_report),
}


def dispatch_leisure(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload
    if command == "picnic" and action in {"cancel", "complete"}:
        target = "completed" if action == "complete" else "cancelled"
        return picnic.transition_booking(conn, actor, args.id, target)
    if command == "picnic" and action in {"return-deposit", "forfeit-deposit"}:
        outcome = "returned" if action == "return-deposit" else "forfeited"
        return picnic.settle_deposit(conn, actor, args.id, outcome)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
