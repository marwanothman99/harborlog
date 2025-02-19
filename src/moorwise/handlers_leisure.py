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

MAX_CSV_BYTES = 64 * 1024 * 1024


COMMANDS = frozenset({"tour", "boat-show", "jetski", "parasail"})


def dispatch_leisure(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action

    if command == "tour":
        if action == "add":
            return tours.create_tour(
                conn,
                actor,
                code=args.code,
                name=args.name,
                duration_minutes=args.duration_minutes,
                capacity=args.capacity,
                price_cents=args.price_cents,
            )
        if action == "list":
            return tours.list_tours(conn, limit=args.limit)
        if action == "show":
            return tours.get_tour(conn, args.id)
        if action == "schedule":
            return tours.schedule_departure(
                conn,
                actor,
                tour_id=args.tour,
                departs_at=args.departs,
            )
        if action == "departures":
            return tours.list_departures(conn, limit=args.limit)
        if action == "book":
            return tours.book_ticket(
                conn,
                actor,
                departure_id=args.departure,
                passenger_name=args.passenger,
                seats=args.seats,
            )
        if action == "tickets":
            return tours.list_tickets(conn, limit=args.limit)
        if action == "board":
            return tours.board_ticket(conn, actor, args.id)
        if action == "depart":
            return tours.depart_departure(conn, actor, args.id)
        if action == "report":
            return tours.tour_report(conn)

    if command == "boat-show":
        if action == "create":
            return boatshow.create_show(
                conn,
                actor,
                name=args.name,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "list":
            return boatshow.list_shows(conn, limit=args.limit)
        if action == "show":
            return boatshow.get_show(conn, args.id)
        if action == "reserve":
            return boatshow.reserve_stand(
                conn,
                actor,
                show_id=args.show,
                exhibitor=args.exhibitor,
                stand_code=args.stand,
                area_m2=args.area_m2,
                price_cents=args.price_cents,
                customer_id=args.customer,
            )
        if action == "stands":
            return boatshow.list_stands(conn, limit=args.limit)
        if action == "confirm":
            return boatshow.confirm_stand(conn, actor, args.id)
        if action == "invoice":
            return boatshow.invoice_stand(conn, actor, stand_id=args.id, due_date=args.due)
        if action == "cancel-stand":
            return boatshow.cancel_stand(conn, actor, args.id)
        if action == "report":
            return boatshow.boat_show_report(conn)

    if command == "jetski":
        if action == "add":
            return jetski.create_jetski(
                conn,
                actor,
                code=args.code,
                hourly_cents=args.hourly_cents,
                fuel_percent=args.fuel_percent,
            )
        if action == "list":
            return jetski.list_jetskis(conn, limit=args.limit)
        if action == "show":
            return jetski.get_jetski(conn, args.id)
        if action == "hire":
            return jetski.hire_jetski(
                conn,
                actor,
                jetski_id=args.jetski,
                customer_id=args.customer,
                hired_at=args.at,
            )
        if action == "hires":
            return jetski.list_hires(conn, limit=args.limit)
        if action == "return":
            return jetski.return_jetski(
                conn,
                actor,
                args.id,
                fuel_in_percent=args.fuel_in_percent,
                returned_at=args.at,
            )
        if action == "refuel":
            return jetski.refuel_jetski(conn, actor, args.id, args.fuel_percent)
        if action == "status":
            return jetski.set_jetski_status(conn, actor, args.id, args.status)
        if action == "overdue":
            return jetski.overdue_hires(conn)
        if action == "report":
            return jetski.jetski_report(conn)

    if command == "parasail":
        if action == "schedule":
            return parasailing.schedule_slot(
                conn,
                actor,
                departs_at=args.departs,
                capacity=args.capacity,
                price_cents=args.price_cents,
            )
        if action == "list":
            return parasailing.list_slots(conn, limit=args.limit)
        if action == "show":
            return parasailing.get_slot(conn, args.id)
        if action == "book":
            return parasailing.book_seats(
                conn,
                actor,
                slot_id=args.slot,
                passenger_name=args.passenger,
                seats=args.seats,
            )
        if action == "bookings":
            return parasailing.list_bookings(conn, limit=args.limit)
        if action == "board":
            return parasailing.board_booking(conn, actor, args.id)
        if action == "depart":
            return parasailing.depart_slot(conn, actor, args.id)
        if action == "report":
            return parasailing.parasailing_report(conn)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
