"""Leisure hire and activities: shuttle, bikes, kayaks, tours, and shows."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    booking_leaves,
    choice,
    flag,
    id_leaf,
    list_action,
    optional,
    optional_int,
    required,
    required_int,
    status_leaf,
    subcommand,
    venue_group,
)


def add_leisure_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    shuttle = actions(subcommand(commands, "shuttle", "marina shuttle"))
    schedule_run = shuttle.add_parser("schedule-run", help="schedule")
    required(schedule_run, "--route", "--departs")
    required_int(schedule_run, "--capacity")
    list_action(shuttle, "list", "list runs")
    id_leaf(shuttle, "show", "show one run")
    book_seats = shuttle.add_parser("book", help="book seats")
    required_int(book_seats, "--run")
    required(book_seats, "--passenger")
    optional_int(book_seats, "--seats", default=1)
    list_action(shuttle, "bookings", "list bookings")
    id_leaf(shuttle, "board", "board")
    id_leaf(shuttle, "depart", "depart")
    shuttle.add_parser("report", help="shuttle report")

    taxi = actions(subcommand(commands, "water-taxi", "marina water taxi"))
    add_boat = taxi.add_parser("add-boat", help="add a taxi boat")
    required(add_boat, "--code", "--name")
    required_int(add_boat, "--capacity", "--fare-cents")
    list_action(taxi, "boats", "list taxi boats")
    id_leaf(taxi, "show-boat", "show one taxi boat")
    status_leaf(
        taxi, "boat-status", "set taxi boat status", ["available", "maintenance", "retired"]
    )
    reprice = id_leaf(taxi, "reprice", "set fare per seat")
    required_int(reprice, "--fare-cents")
    schedule = taxi.add_parser("schedule", help="schedule a trip")
    required_int(schedule, "--boat", "--duration-minutes")
    required(schedule, "--from-pier", "--to-pier", "--departs")
    list_action(taxi, "trips", "list trips")
    id_leaf(taxi, "show-trip", "show one trip")
    book = taxi.add_parser("book", help="book seats")
    required_int(book, "--trip")
    required(book, "--passenger")
    optional_int(book, "--seats", default=1)
    optional_int(book, "--customer", default=0)
    list_action(taxi, "bookings", "list bookings")
    id_leaf(taxi, "show-booking", "show one booking")
    id_leaf(taxi, "board", "board")
    id_leaf(taxi, "cancel-booking", "cancel a booking")
    id_leaf(taxi, "depart", "depart")
    id_leaf(taxi, "complete", "complete")
    id_leaf(taxi, "cancel-trip", "cancel a trip")
    invoice = id_leaf(taxi, "invoice", "invoice a booking")
    required(invoice, "--due")
    taxi.add_parser("report", help="water taxi report")

    bike = actions(subcommand(commands, "bike", "bike hire"))
    add_bike = bike.add_parser("add", help="add a bike")
    required(add_bike, "--code", "--kind")
    required_int(add_bike, "--hourly-cents")
    list_action(bike, "list", "list bikes")
    id_leaf(bike, "show", "show one bike")
    hire_bike = bike.add_parser("hire", help="hire a bike")
    required_int(hire_bike, "--bike", "--customer")
    optional(hire_bike, "--at")
    list_action(bike, "hires", "list hires")
    return_bike = id_leaf(bike, "return", "return a bike")
    optional(return_bike, "--at")
    status_leaf(bike, "status", "set bike status", ["available", "maintenance", "retired"])
    bike.add_parser("overdue", help="overdue hires")
    bike.add_parser("report", help="bike hire report")

    kayak = actions(subcommand(commands, "kayak", "kayak hire"))
    add_kayak = kayak.add_parser("add", help="add a kayak")
    required(add_kayak, "--code")
    required_int(add_kayak, "--seats", "--hourly-cents")
    list_action(kayak, "list", "list kayaks")
    id_leaf(kayak, "show", "show one kayak")
    hire_kayak = kayak.add_parser("hire", help="hire a kayak")
    required_int(hire_kayak, "--kayak", "--customer", "--lifejackets")
    optional(hire_kayak, "--at")
    list_action(kayak, "hires", "list hires")
    return_kayak = id_leaf(kayak, "return", "return a kayak")
    optional(return_kayak, "--at")
    status_leaf(kayak, "status", "set kayak status", ["available", "maintenance", "retired"])
    kayak.add_parser("report", help="kayak report")

    fishing = actions(subcommand(commands, "fishing", "fishing permits"))
    issue_permit = fishing.add_parser("issue", help="issue a permit")
    required_int(issue_permit, "--customer")
    required(issue_permit, "--type")
    optional(issue_permit, "--starts")
    list_action(fishing, "list", "list permits")
    id_leaf(fishing, "show", "show one permit")
    check_permit = id_leaf(fishing, "check-permit", "check")
    optional(check_permit, "--date")
    log_catch = fishing.add_parser("log-catch", help="log a catch")
    required_int(log_catch, "--permit")
    required(log_catch, "--species")
    required_int(log_catch, "--weight-grams")
    optional(log_catch, "--date")
    flag(log_catch, "--released")
    list_action(fishing, "catches", "list catches")
    id_leaf(fishing, "revoke", "revoke a permit")
    expire_permits = fishing.add_parser("expire", help="expire permits past their end")
    optional(expire_permits, "--date")
    fishing.add_parser("report", help="fishing report")

    paddleboard = actions(subcommand(commands, "paddleboard", "paddleboard hire"))
    add_board = paddleboard.add_parser("add", help="add a board")
    required(add_board, "--code")
    required_int(add_board, "--hourly-cents")
    list_action(paddleboard, "list", "list boards")
    id_leaf(paddleboard, "show", "show one board")
    hire_board = paddleboard.add_parser("hire", help="hire a board")
    required_int(hire_board, "--board", "--customer")
    optional(hire_board, "--at")
    list_action(paddleboard, "hires", "list hires")
    return_board = id_leaf(paddleboard, "return", "return")
    optional(return_board, "--at")
    status_leaf(paddleboard, "status", "set board status", ["available", "maintenance", "retired"])
    paddleboard.add_parser("overdue", help="overdue hires")
    paddleboard.add_parser("report", help="report")

    dinghy = actions(subcommand(commands, "dinghy", "dinghy hire"))
    add_dinghy = dinghy.add_parser("add", help="add a dinghy")
    required(add_dinghy, "--code")
    required_int(add_dinghy, "--seats", "--daily-cents")
    list_action(dinghy, "list", "list dinghies")
    id_leaf(dinghy, "show", "show one dinghy")
    book_dinghy = dinghy.add_parser("book", help="book a dinghy")
    required_int(book_dinghy, "--dinghy", "--customer")
    required(book_dinghy, "--starts", "--ends")
    list_action(dinghy, "hires", "list hires")
    id_leaf(dinghy, "pickup", "pick up")
    id_leaf(dinghy, "return", "return")
    id_leaf(dinghy, "cancel-hire", "cancel a booked hire")
    status_leaf(dinghy, "status", "set dinghy status", ["available", "maintenance", "retired"])
    dinghy.add_parser("overdue", help="overdue hires")
    dinghy.add_parser("report", help="report")

    tour = actions(subcommand(commands, "tour", "harbour tours"))
    add_tour = tour.add_parser("add", help="add a tour")
    required(add_tour, "--code", "--name")
    required_int(add_tour, "--duration-minutes", "--capacity", "--price-cents")
    list_action(tour, "list", "list tours")
    id_leaf(tour, "show", "show one tour")
    schedule_tour = tour.add_parser("schedule", help="schedule")
    required_int(schedule_tour, "--tour")
    required(schedule_tour, "--departs")
    list_action(tour, "departures", "list departures")
    book_tour = tour.add_parser("book", help="book tickets")
    required_int(book_tour, "--departure")
    required(book_tour, "--passenger")
    optional_int(book_tour, "--seats", default=1)
    list_action(tour, "tickets", "list tickets")
    id_leaf(tour, "board", "board")
    id_leaf(tour, "depart", "depart")
    tour.add_parser("report", help="tour report")

    boat_show = actions(subcommand(commands, "boat-show", "boat show"))
    create_show = boat_show.add_parser("create", help="create a show")
    required(create_show, "--name", "--starts", "--ends")
    list_action(boat_show, "list", "list shows")
    id_leaf(boat_show, "show", "show one show")
    reserve_stand = boat_show.add_parser("reserve", help="reserve stand")
    required_int(reserve_stand, "--show")
    required(reserve_stand, "--exhibitor", "--stand")
    required_int(reserve_stand, "--area-m2", "--price-cents")
    optional_int(reserve_stand, "--customer")
    list_action(boat_show, "stands", "list stands")
    id_leaf(boat_show, "confirm", "confirm")
    invoice_stand = id_leaf(boat_show, "invoice", "invoice")
    required(invoice_stand, "--due")
    id_leaf(boat_show, "cancel-stand", "cancel a stand")
    boat_show.add_parser("report", help="boat show report")

    jetski = actions(subcommand(commands, "jetski", "jet ski hire"))
    add_jetski = jetski.add_parser("add", help="add a jet ski")
    required(add_jetski, "--code")
    required_int(add_jetski, "--hourly-cents")
    optional_int(add_jetski, "--fuel-percent", default=100)
    list_action(jetski, "list", "list jet skis")
    id_leaf(jetski, "show", "show one jet ski")
    hire_jetski = jetski.add_parser("hire", help="hire a jet ski")
    required_int(hire_jetski, "--jetski", "--customer")
    optional(hire_jetski, "--at")
    list_action(jetski, "hires", "list hires")
    return_jetski = id_leaf(jetski, "return", "return")
    required_int(return_jetski, "--fuel-in-percent")
    optional(return_jetski, "--at")
    refuel_jetski = id_leaf(jetski, "refuel", "record refuelling")
    required_int(refuel_jetski, "--fuel-percent")
    status_leaf(jetski, "status", "set jet ski status", ["available", "maintenance", "retired"])
    jetski.add_parser("overdue", help="overdue hires")
    jetski.add_parser("report", help="report")

    parasail = actions(subcommand(commands, "parasail", "parasailing"))
    schedule_slot = parasail.add_parser("schedule", help="schedule")
    required(schedule_slot, "--departs")
    required_int(schedule_slot, "--capacity", "--price-cents")
    list_action(parasail, "list", "list slots")
    id_leaf(parasail, "show", "show one slot")
    book_parasail = parasail.add_parser("book", help="book seats")
    required_int(book_parasail, "--slot")
    required(book_parasail, "--passenger")
    optional_int(book_parasail, "--seats", default=1)
    list_action(parasail, "bookings", "list bookings")
    id_leaf(parasail, "board", "board")
    id_leaf(parasail, "depart", "depart")
    parasail.add_parser("report", help="parasailing report")

    picnic, add_area, book_picnic = venue_group(
        commands,
        "picnic",
        "barbecue and picnic areas",
        unit="area",
        label="picnic area",
        guests="guests",
    )
    required_int(add_area, "--capacity", "--hourly-cents", "--deposit-cents")
    optional_int(add_area, "--grills", default=0)
    booking_leaves(picnic, "picnic")

    ramp = actions(subcommand(commands, "ramp", "boat ramp launch permits"))
    add_lane = ramp.add_parser("add", help="add a ramp lane")
    required(add_lane, "--code", "--name")
    required_int(add_lane, "--max-length-cm", "--fee-cents")
    list_action(ramp, "list", "list ramp lanes")
    id_leaf(ramp, "show", "show one ramp lane")
    status_leaf(ramp, "status", "set ramp lane status")
    schedule_ramp = ramp.add_parser("schedule", help="schedule a launch slot")
    required_int(schedule_ramp, "--lane", "--capacity")
    required(schedule_ramp, "--starts", "--ends")
    list_action(ramp, "slots", "list launch slots")
    book_ramp = ramp.add_parser("book", help="book a launch permit")
    required_int(book_ramp, "--slot", "--customer", "--boat-length-cm")
    required(book_ramp, "--plate")
    list_action(ramp, "permits", "list launch permits")
    id_leaf(ramp, "check-in", "check in a permit")
    id_leaf(ramp, "launch", "record a launch")
    id_leaf(ramp, "cancel", "cancel a booked permit")
    id_leaf(ramp, "cancel-slot", "cancel a launch slot")
    invoice_ramp = id_leaf(ramp, "invoice", "invoice a launched permit")
    required(invoice_ramp, "--due")
    ramp.add_parser("report", help="boat ramp report")

    gym, add_room, book_gym = venue_group(
        commands, "gym", "gym and fitness rooms", unit="room", label="gym room", guests="people"
    )
    required_int(add_room, "--capacity", "--hourly-cents")
    flag(add_room, "--members-only")
    add_equipment = gym.add_parser("add-equipment", help="add gym equipment")
    required_int(add_equipment, "--room", "--quantity")
    required(add_equipment, "--code", "--name", "--kind")
    equipment_list = list_action(gym, "equipment", "list gym equipment")
    optional_int(equipment_list, "--room", default=0)
    id_leaf(gym, "show-equipment", "show one gym equipment item")
    status_leaf(
        gym, "equipment-status", "set gym equipment status", ["available", "maintenance", "retired"]
    )
    book_gym.add_argument(
        "--equipment",
        action="append",
        default=[],
        metavar="CODE:QUANTITY",
        help="reserve equipment units, repeatable",
    )
    booking_leaves(gym, "gym", deposit=False)

    courtesy = actions(subcommand(commands, "courtesy", "marina courtesy cars"))
    add_car = courtesy.add_parser("add", help="add a courtesy car")
    required(add_car, "--code", "--plate")
    required_int(add_car, "--seats", "--hourly-cents")
    optional_int(add_car, "--fuel-percent", default=100)
    optional_int(add_car, "--odometer-km", default=0)
    list_action(courtesy, "list", "list courtesy cars")
    id_leaf(courtesy, "show", "show one courtesy car")
    status_leaf(
        courtesy, "status", "set courtesy car status", ["available", "maintenance", "retired"]
    )
    refuel_car = id_leaf(courtesy, "refuel", "record refuelling")
    required_int(refuel_car, "--fuel-percent")
    book_car = courtesy.add_parser("book", help="book a courtesy car")
    required_int(book_car, "--car", "--customer")
    required(book_car, "--starts", "--ends", "--licence", "--licence-expires")
    list_action(courtesy, "bookings", "list courtesy car bookings")
    id_leaf(courtesy, "show-booking", "show one courtesy car booking")
    check_out = id_leaf(courtesy, "check-out", "check out a courtesy car")
    optional(check_out, "--at")
    return_car = id_leaf(courtesy, "return", "return a courtesy car")
    required_int(return_car, "--fuel-in-percent", "--odometer-km")
    optional(return_car, "--at")
    id_leaf(courtesy, "cancel", "cancel a courtesy car booking")
    invoice_car = id_leaf(courtesy, "invoice", "invoice a courtesy car booking")
    required(invoice_car, "--due")
    courtesy.add_parser("overdue", help="overdue courtesy car bookings")
    courtesy.add_parser("report", help="courtesy car report")

    clubhouse, add_room, book_clubhouse = venue_group(
        commands,
        "clubhouse",
        "clubhouse room hire",
        unit="room",
        label="clubhouse room",
        guests="guests",
    )
    required_int(add_room, "--capacity", "--hourly-cents", "--deposit-cents")
    list_action(clubhouse, "list", "list clubhouse bookings")
    id_leaf(clubhouse, "show", "show one clubhouse booking")
    id_leaf(clubhouse, "cancel", "cancel a clubhouse booking")
    id_leaf(clubhouse, "complete", "complete a clubhouse booking")
    id_leaf(clubhouse, "return-deposit", "return a clubhouse deposit")
    id_leaf(clubhouse, "forfeit-deposit", "forfeit a clubhouse deposit")
    add_item = clubhouse.add_parser("add-catering-item", help="add a catering item")
    required(add_item, "--code", "--name", "--unit")
    required_int(add_item, "--unit-cents")
    list_action(clubhouse, "catering-items", "list catering items")
    id_leaf(clubhouse, "show-catering-item", "show one catering item")
    status_leaf(
        clubhouse, "catering-status", "set catering item status", ["active", "discontinued"]
    )
    reprice = id_leaf(clubhouse, "reprice-catering", "reprice a catering item")
    required_int(reprice, "--unit-cents")
    add_catering = clubhouse.add_parser("add-catering", help="add catering to a booking")
    required_int(add_catering, "--booking", "--item", "--quantity")
    remove_catering = clubhouse.add_parser("remove-catering", help="remove catering from a booking")
    required_int(remove_catering, "--booking", "--item")
    catering_lines = list_action(clubhouse, "catering-lines", "list booking catering lines")
    required_int(catering_lines, "--booking")
    invoice_clubhouse = id_leaf(clubhouse, "invoice", "invoice a clubhouse booking")
    required(invoice_clubhouse, "--due")
    clubhouse.add_parser("report", help="clubhouse report")

    observatory, add_deck, book_deck = venue_group(
        commands,
        "observatory",
        "observatory deck hire",
        unit="deck",
        label="observatory deck",
        guests="guests",
    )
    required_int(
        add_deck, "--capacity", "--hourly-cents", "--guide-hourly-cents", "--deposit-cents"
    )
    optional_int(add_deck, "--telescopes", default=0)
    choice(
        book_deck,
        "--purpose",
        ["stargazing", "event", "photography", "private"],
        default="stargazing",
    )
    optional_int(book_deck, "--telescopes", default=0)
    flag(book_deck, "--guide")
    booking_leaves(observatory, "observatory", article="an")

    sauna, add_sauna_room, book_sauna = venue_group(
        commands,
        "sauna",
        "sauna and steam rooms",
        unit="room",
        label="sauna or steam room",
        guests="guests",
        plural_label="sauna and steam rooms",
        status_label="sauna room",
        list_filters=("--status", "--kind"),
    )
    choice(add_sauna_room, "--kind", ["sauna", "steam"], default="sauna")
    required_int(
        add_sauna_room, "--temperature-c", "--capacity", "--hourly-cents", "--deposit-cents"
    )
    booking_leaves(sauna, "sauna")

    pool, add_pool_lane, book_pool = venue_group(
        commands,
        "pool",
        "swimming pool lanes",
        unit="lane",
        label="swimming pool lane",
        guests="guests",
        status_label="pool lane",
        list_filters=("--status",),
    )
    required_int(
        add_pool_lane,
        "--length-m",
        "--depth-cm",
        "--temperature-c",
        "--capacity",
        "--hourly-cents",
        "--deposit-cents",
    )
    booking_leaves(pool, "pool lane", deposit_label="pool", report_label="pool")

    court, add_court, book_court = venue_group(
        commands,
        "court",
        "tennis and padel courts",
        unit="court",
        label="tennis or padel court",
        guests="players",
        plural_label="tennis and padel courts",
        status_label="court",
        list_filters=("--status", "--kind", "--surface"),
    )
    choice(add_court, "--kind", ["tennis", "padel"], default="tennis")
    choice(
        add_court,
        "--surface",
        ["hard", "clay", "grass", "artificial"],
        default="hard",
    )
    flag(add_court, "--floodlit")
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--racket-cents", default=0)
    optional_int(add_court, "--ball-cents", default=0)
    optional_int(book_court, "--rackets", default=0)
    optional_int(book_court, "--ball-tubes", default=0)
    booking_leaves(court, "court")

    bowling, add_bowling_lane, book_bowling = venue_group(
        commands,
        "bowling",
        "bowling lanes",
        unit="lane",
        label="bowling lane",
        guests="players",
        list_filters=("--status", "--kind", "--pinsetter"),
    )
    choice(add_bowling_lane, "--kind", ["tenpin", "duckpin"], default="tenpin")
    choice(add_bowling_lane, "--pinsetter", ["freefall", "string"], default="freefall")
    flag(add_bowling_lane, "--bumpers")
    required_int(add_bowling_lane, "--hourly-cents", "--deposit-cents")
    optional_int(add_bowling_lane, "--shoe-cents", default=0)
    optional_int(book_bowling, "--games", default=1)
    optional_int(book_bowling, "--shoes", default=0)
    flag(book_bowling, "--bumpers")
    booking_leaves(bowling, "bowling")

    arcade, add_arcade_room, book_arcade = venue_group(
        commands,
        "arcade",
        "arcade and game rooms",
        unit="room",
        label="arcade or game room",
        guests="players",
        plural_label="arcade and game rooms",
        status_label="arcade room",
        list_filters=("--status", "--kind"),
        book_required_ints=("--youngest-age",),
    )
    choice(add_arcade_room, "--kind", ["arcade", "games", "vr"], default="arcade")
    required_int(add_arcade_room, "--capacity", "--machines", "--hourly-cents", "--deposit-cents")
    optional_int(add_arcade_room, "--minimum-age", default=0)
    optional_int(add_arcade_room, "--token-pack-cents", default=0)
    optional_int(book_arcade, "--token-packs", default=0)
    booking_leaves(arcade, "arcade")

    karaoke, add_karaoke_room, book_karaoke = venue_group(
        commands,
        "karaoke",
        "karaoke rooms",
        unit="room",
        label="karaoke room",
        guests="singers",
        list_filters=("--status", "--kind"),
    )
    choice(add_karaoke_room, "--kind", ["standard", "party", "vip"], default="standard")
    required_int(add_karaoke_room, "--capacity", "--microphones")
    required_int(add_karaoke_room, "--hourly-cents", "--deposit-cents")
    optional_int(add_karaoke_room, "--screens", default=1)
    optional_int(add_karaoke_room, "--songs", "--refreshment-cents", default=0)
    flag(add_karaoke_room, "--soundproof")
    optional_int(book_karaoke, "--microphones-used", default=1)
    optional_int(book_karaoke, "--song-requests", "--refreshment-packs", default=0)
    booking_leaves(karaoke, "karaoke")
