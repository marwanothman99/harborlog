"""CLI handlers: Harbour tours, boat show, jet ski hire and parasailing."""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import (
    boatshow,
    jetski,
    parasailing,
    tours,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route

COMMANDS = frozenset({"tour", "boat-show", "jetski", "parasail"})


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
}


def dispatch_leisure(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
