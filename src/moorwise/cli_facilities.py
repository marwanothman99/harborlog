"""Facilities and commerce: rentals, shop, laundry, budgets, and transport."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    booking_leaves,
    choice,
    flag,
    id_argument,
    id_leaf,
    list_action,
    optional,
    optional_int,
    required,
    required_choice,
    required_int,
    status_leaf,
    subcommand,
    venue_group,
)


def add_facilities_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    rental = actions(subcommand(commands, "rental", "equipment rentals"))
    add_equipment = rental.add_parser("equipment-add", help="add equipment")
    required(add_equipment, "--code", "--name", "--kind")
    required_int(add_equipment, "--daily-cents")
    optional_int(add_equipment, "--deposit-cents")
    list_action(rental, "equipment", "list equipment")
    status_leaf(
        rental, "equipment-status", "set equipment status", ["available", "maintenance", "retired"]
    )
    book_rental = rental.add_parser("book", help="book equipment")
    required_int(book_rental, "--equipment-id", "--customer-id")
    required(book_rental, "--starts", "--ends")
    list_action(rental, "list", "list rentals")
    id_leaf(rental, "show", "show one rental")
    for name in ("checkout", "return", "cancel"):
        item = rental.add_parser(name, help=f"{name} a rental")
        id_argument(item)
    bill_rental = id_leaf(rental, "invoice", "invoice a rental")
    required(bill_rental, "--due")
    rental.add_parser("overdue", help="overdue rentals")
    rental.add_parser("report", help="rental report")

    cleaning = actions(subcommand(commands, "cleaning", "boat cleaning"))
    add_plan = cleaning.add_parser("plan-add", help="add a cleaning plan")
    required_int(add_plan, "--vessel-id", "--frequency-days", "--price-cents")
    required(add_plan, "--starts")
    list_action(cleaning, "plans", "list plans")
    generate_jobs = cleaning.add_parser("generate", help="generate jobs")
    required(generate_jobs, "--horizon")
    list_action(cleaning, "jobs", "list jobs")
    id_leaf(cleaning, "show", "show one job")
    for name in ("complete", "skip", "cancel"):
        item = cleaning.add_parser(name, help=f"{name} a job")
        id_argument(item)
    bill_job = id_leaf(cleaning, "invoice", "invoice a job")
    required(bill_job, "--due")
    cleaning.add_parser("overdue", help="overdue jobs")
    cleaning.add_parser("report", help="cleaning report")

    patrol = actions(subcommand(commands, "patrol", "dock patrols"))
    add_route = patrol.add_parser("route-add", help="add a route")
    required(add_route, "--code", "--name")
    required_int(add_route, "--checkpoints")
    list_action(patrol, "routes", "list routes")
    start_patrol = patrol.add_parser("start", help="start a patrol")
    required_int(start_patrol, "--route-id", "--staff-id")
    optional(start_patrol, "--started")
    list_action(patrol, "list", "list patrols")
    id_leaf(patrol, "show", "show one patrol")
    check = id_leaf(patrol, "checkpoint", "check a checkpoint")
    required(check, "--checkpoint")
    optional(check, "--checked")
    checks = list_action(patrol, "checks", "list checks")
    id_argument(checks)
    for name in ("complete", "abandon"):
        item = patrol.add_parser(name, help=f"{name} a patrol")
        id_argument(item)
        optional(item, "--ended")
    patrol.add_parser("report", help="patrol report")

    shop = actions(subcommand(commands, "shop", "chandlery shop"))
    add_product = shop.add_parser("product-add", help="add a product")
    required(add_product, "--sku", "--name")
    required_int(add_product, "--price-cents")
    optional_int(add_product, "--stock", "--reorder-level")
    list_action(shop, "products", "list products")
    restock = id_leaf(shop, "restock", "restock a product")
    required_int(restock, "--quantity")
    shop.add_parser("low-stock", help="low stock products")
    sell = shop.add_parser("sell", help="sell products")
    optional_int(sell, "--customer-id")
    sell.add_argument("--line", action="append", required=True, help="product_id:quantity")
    list_action(shop, "sales", "list sales")
    id_leaf(shop, "show", "show one sale")
    id_leaf(shop, "refund", "refund a sale")
    shop.add_parser("report", help="sales report")

    ice_bait = actions(subcommand(commands, "ice-bait", "ice and bait sales"))
    add_item = ice_bait.add_parser("item-add", help="add an ice or bait item")
    required(add_item, "--code", "--name", "--unit")
    required_choice(add_item, "--kind", ["ice", "bait"])
    required_int(add_item, "--price-cents")
    optional_int(add_item, "--reorder-level")
    list_action(ice_bait, "items", "list ice and bait items")
    status_leaf(ice_bait, "item-status", "set item status", ["active", "discontinued"])
    item_price = id_leaf(ice_bait, "price", "set item price")
    required_int(item_price, "--price-cents")
    receive = ice_bait.add_parser("receive", help="receive a batch")
    required_int(receive, "--item-id", "--quantity")
    required(receive, "--batch-code", "--received", "--expires")
    optional_int(receive, "--cost-cents")
    list_action(ice_bait, "batches", "list batches")
    expire = ice_bait.add_parser("expire", help="expire stale batches")
    optional(expire, "--as-of")
    discard = id_leaf(ice_bait, "discard", "discard a batch")
    optional(discard, "--reason")
    sell_bait = ice_bait.add_parser("sell", help="sell ice and bait")
    optional_int(sell_bait, "--customer-id")
    optional(sell_bait, "--sold-on")
    sell_bait.add_argument("--line", action="append", required=True, help="item_id:quantity")
    list_action(ice_bait, "sales", "list ice and bait sales")
    id_leaf(ice_bait, "show", "show one ice and bait sale")
    id_leaf(ice_bait, "refund", "refund an ice and bait sale")
    bill_sale = id_leaf(ice_bait, "invoice", "invoice an ice and bait sale")
    required(bill_sale, "--due")
    ice_bait.add_parser("report", help="ice and bait report")

    laundry = actions(subcommand(commands, "laundry", "laundry"))
    add_machine = laundry.add_parser("machine-add", help="add a machine")
    required(add_machine, "--code")
    required_choice(add_machine, "--kind", ["washer", "dryer"])
    required_int(add_machine, "--price-cents", "--cycle-minutes")
    list_action(laundry, "machines", "list machines")
    status_leaf(
        laundry, "machine-status", "set machine status", ["available", "maintenance", "retired"]
    )
    start_cycle = laundry.add_parser("start", help="start a cycle")
    required_int(start_cycle, "--machine-id", "--customer-id")
    optional(start_cycle, "--started")
    list_action(laundry, "cycles", "list cycles")
    id_leaf(laundry, "show", "show one cycle")
    for name in ("complete", "cancel"):
        item = laundry.add_parser(name, help=f"{name} a cycle")
        id_argument(item)
    laundry.add_parser("complete-due", help="complete due cycles")
    bill_cycles = laundry.add_parser("invoice", help="invoice cycles")
    required_int(bill_cycles, "--customer-id")
    required(bill_cycles, "--due")
    laundry.add_parser("report", help="laundry report")

    fuel_price = actions(subcommand(commands, "fuel-price", "fuel prices"))
    set_price = fuel_price.add_parser("set", help="set a fuel price")
    required_choice(set_price, "--type", ["diesel", "petrol"])
    required_int(set_price, "--price-cents")
    required(set_price, "--effective")
    list_action(fuel_price, "list", "list fuel prices")
    price_on = fuel_price.add_parser("on", help="price on a date")
    required_choice(price_on, "--type", ["diesel", "petrol"])
    required(price_on, "--date")
    fuel_price.add_parser("report", help="price change report")

    tide = actions(subcommand(commands, "tide", "tide tables"))
    record_tide = tide.add_parser("record", help="record a tide event")
    required(record_tide, "--at")
    required_choice(record_tide, "--kind", ["high", "low"])
    required_int(record_tide, "--height-cm")
    list_action(tide, "list", "list tide events")
    next_tide = tide.add_parser("next", help="next tide")
    required(next_tide, "--after")
    tide_range = tide.add_parser("range", help="tidal range")
    required(tide_range, "--date")
    tide.add_parser("report", help="tide report")

    budget = actions(subcommand(commands, "budget", "operating budgets"))
    set_budget = budget.add_parser("set", help="set a budget")
    required(set_budget, "--category", "--month")
    required_int(set_budget, "--budgeted-cents")
    list_action(budget, "list", "list budgets")
    expense = budget.add_parser("expense", help="record an expense")
    required(expense, "--category", "--date")
    required_int(expense, "--amount-cents")
    optional(expense, "--description")
    list_action(budget, "expenses", "list expenses")
    actual = budget.add_parser("actual", help="budget vs actual")
    required(actual, "--month")
    overspent = budget.add_parser("overspent", help="overspent categories")
    required(overspent, "--month")
    yearly = budget.add_parser("yearly", help="yearly summary")
    required_int(yearly, "--year")

    asset = actions(subcommand(commands, "asset", "fixed assets"))
    register_asset = asset.add_parser("register", help="register an asset")
    required(register_asset, "--code", "--name", "--category", "--purchased")
    required_int(register_asset, "--cost-cents", "--life-months")
    optional_int(register_asset, "--salvage-cents")
    list_action(asset, "list", "list assets")
    id_leaf(asset, "show", "show one asset")
    book_value = id_leaf(asset, "book-value", "book value")
    required(book_value, "--date")
    id_leaf(asset, "schedule", "depreciation schedule")
    dispose = id_leaf(asset, "dispose", "dispose an asset")
    required(dispose, "--date")
    asset.add_parser("report", help="asset report")

    dredging = actions(subcommand(commands, "dredging", "dredging projects"))
    project_add = dredging.add_parser("project-add", help="add a project")
    required(project_add, "--name", "--area")
    required_int(project_add, "--planned-m3", "--budget-cents")
    required(project_add, "--starts")
    list_action(dredging, "list", "list projects")
    id_leaf(dredging, "show", "show one project")
    id_leaf(dredging, "start", "start a project")
    log_dredging = dredging.add_parser("log", help="log dredging")
    required_int(log_dredging, "--project")
    required(log_dredging, "--date")
    required_int(log_dredging, "--volume-m3")
    optional_int(log_dredging, "--cost-cents")
    list_action(dredging, "logs", "list logs")
    complete_project = id_leaf(dredging, "complete", "complete")
    flag(complete_project, "--force")
    id_leaf(dredging, "cancel", "cancel")
    dredging.add_parser("report", help="dredging report")

    water = actions(subcommand(commands, "water", "water quality"))
    record_sample = water.add_parser("record", help="record a sample")
    required(record_sample, "--at", "--location")
    required_int(record_sample, "--ph-x100", "--do-x10", "--turbidity-x10", "--ecoli", "--temp-x10")
    list_action(water, "list", "list samples")
    id_leaf(water, "show", "show one sample")
    monthly_water = water.add_parser("monthly", help="monthly report")
    required(monthly_water, "--month")
    water.add_parser("alerts", help="noncompliant alerts")

    buoy = actions(subcommand(commands, "buoy", "navigation buoys"))
    add_buoy = buoy.add_parser("add", help="add a buoy")
    required(add_buoy, "--code", "--name")
    required_choice(
        add_buoy, "--kind", ["channel", "port", "starboard", "cardinal", "special", "wreck"]
    )
    required_int(add_buoy, "--latitude-e6", "--longitude-e6")
    optional(add_buoy, "--light", "--installed")
    optional_int(add_buoy, "--interval-days", default=180)
    list_action(buoy, "list", "list buoys")
    id_leaf(buoy, "show", "show one buoy")
    status_leaf(buoy, "status", "set buoy status", ["active", "maintenance", "removed"])
    inspect_buoy = buoy.add_parser("inspect", help="record an inspection")
    required_int(inspect_buoy, "--buoy")
    required(inspect_buoy, "--date", "--inspector")
    required_choice(inspect_buoy, "--condition", ["good", "fair", "poor", "critical"])
    flag(inspect_buoy, "--light-out", "--off-position")
    optional(inspect_buoy, "--notes", "--defect")
    inspect_buoy.add_argument(
        "--defect-severity", choices=["low", "medium", "high", "critical"], default=""
    )
    list_action(buoy, "inspections", "list inspections")
    defect = buoy.add_parser("defect", help="report a defect")
    required_int(defect, "--buoy")
    required(defect, "--date", "--description")
    required_choice(defect, "--severity", ["low", "medium", "high", "critical"])
    list_action(buoy, "defects", "list defects")
    resolve = id_leaf(buoy, "resolve", "resolve a defect")
    optional(resolve, "--date", "--resolution")
    schedule = buoy.add_parser("schedule-work", help="schedule servicing work")
    required_int(schedule, "--buoy")
    required_choice(
        schedule, "--kind", ["inspection", "repair", "replacement", "cleaning", "battery"]
    )
    required(schedule, "--date")
    optional_int(schedule, "--defect", "--estimated-cents")
    optional(schedule, "--notes")
    list_action(buoy, "work-jobs", "list work jobs")
    id_leaf(buoy, "start-work", "start work")
    complete = id_leaf(buoy, "complete-work", "complete work")
    optional(complete, "--date")
    optional_int(complete, "--actual-cents")
    id_leaf(buoy, "cancel-work", "cancel work")
    buoy.add_parser("overdue", help="overdue inspections and work")
    buoy.add_parser("report", help="buoy report")

    cart = actions(subcommand(commands, "cart", "dock carts"))
    add_cart = cart.add_parser("add", help="add a cart")
    required(add_cart, "--code")
    list_action(cart, "list", "list carts")
    id_leaf(cart, "show", "show one cart")
    checkout_cart = cart.add_parser("checkout", help="check out a cart")
    required_int(checkout_cart, "--cart", "--customer")
    optional(checkout_cart, "--at")
    list_action(cart, "checkouts", "list checkouts")
    return_cart = id_leaf(cart, "return", "return a cart")
    optional(return_cart, "--at")
    id_leaf(cart, "lost", "mark lost")
    cart.add_parser("overdue", help="overdue checkouts")
    cart.add_parser("report", help="cart report")

    ferry = actions(subcommand(commands, "ferry", "harbour ferry"))
    route_add = ferry.add_parser("route-add", help="add a route")
    required(route_add, "--code", "--origin", "--destination")
    required_int(route_add, "--capacity", "--fare-cents")
    list_action(ferry, "routes", "list routes")
    schedule_trip = ferry.add_parser("schedule-trip", help="schedule")
    required_int(schedule_trip, "--route")
    required(schedule_trip, "--departs")
    list_action(ferry, "trips", "list trips")
    id_leaf(ferry, "show", "show one trip")
    book_ticket = ferry.add_parser("book", help="book tickets")
    required_int(book_ticket, "--trip")
    required(book_ticket, "--passenger")
    optional_int(book_ticket, "--seats", default=1)
    list_action(ferry, "tickets", "list tickets")
    id_leaf(ferry, "board", "board a ticket")
    id_leaf(ferry, "depart", "depart a trip")
    id_leaf(ferry, "complete", "complete a departed trip")
    id_leaf(ferry, "cancel", "cancel a scheduled trip")
    ferry.add_parser("report", help="ferry report")

    diving = actions(subcommand(commands, "diving", "diving services"))
    schedule_dive = diving.add_parser("schedule-job", help="schedule")
    required_int(schedule_dive, "--vessel", "--customer")
    required_choice(schedule_dive, "--kind", ["hull_clean", "propeller", "anode", "inspection"])
    required(schedule_dive, "--date")
    required_int(schedule_dive, "--price-cents")
    list_action(diving, "list", "list dive jobs")
    id_leaf(diving, "show", "show one job")
    id_leaf(diving, "complete", "complete")
    invoice_dive = id_leaf(diving, "invoice", "invoice")
    required(invoice_dive, "--due")
    diving.add_parser("overdue", help="overdue jobs")
    diving.add_parser("report", help="diving report")

    sail = actions(subcommand(commands, "sail-repair", "sail loft"))
    receive_sail = sail.add_parser("receive", help="receive a sail")
    required_int(receive_sail, "--customer")
    optional_int(receive_sail, "--vessel")
    required(receive_sail, "--type", "--date")
    required_int(receive_sail, "--quote-cents")
    list_action(sail, "list", "list sail jobs")
    id_leaf(sail, "show", "show one job")
    id_leaf(sail, "start", "start work")
    ready_sail = id_leaf(sail, "ready", "mark ready")
    required_int(ready_sail, "--final-cents")
    id_leaf(sail, "collect", "collect")
    invoice_sail = id_leaf(sail, "invoice", "invoice")
    required(invoice_sail, "--due")
    sail.add_parser("report", help="sail repair report")

    transport = actions(subcommand(commands, "transport", "boat transport"))
    book_transport = transport.add_parser("book", help="book transport")
    required_int(book_transport, "--vessel", "--customer")
    required(book_transport, "--origin", "--destination")
    required_int(book_transport, "--distance-km")
    required(book_transport, "--date")
    required_int(book_transport, "--rate-cents")
    list_action(transport, "list", "list transport jobs")
    id_leaf(transport, "show", "show one job")
    id_leaf(transport, "start", "start")
    id_leaf(transport, "deliver", "deliver")
    invoice_transport = id_leaf(transport, "invoice", "invoice")
    required(invoice_transport, "--due")
    transport.add_parser("report", help="transport report")

    wifi = actions(subcommand(commands, "wifi", "wifi vouchers"))
    plan_add = wifi.add_parser("plan-add", help="add a plan")
    required(plan_add, "--code")
    required_int(plan_add, "--days", "--price-cents", "--data-mb")
    list_action(wifi, "plans", "list plans")
    issue_voucher = wifi.add_parser("issue", help="issue a voucher")
    required_int(issue_voucher, "--plan")
    optional(issue_voucher, "--date")
    optional_int(issue_voucher, "--customer")
    optional(issue_voucher, "--code")
    list_action(wifi, "list", "list vouchers")
    id_leaf(wifi, "show", "show one voucher")
    check_voucher = wifi.add_parser("check-voucher", help="check")
    required(check_voucher, "--code")
    optional(check_voucher, "--date")
    usage = id_leaf(wifi, "usage", "record usage")
    required_int(usage, "--data-mb")
    optional(usage, "--date")
    id_leaf(wifi, "revoke", "revoke a voucher")
    expire_vouchers = wifi.add_parser("expire", help="expire vouchers past their end")
    optional(expire_vouchers, "--date")
    wifi.add_parser("report", help="wifi report")

    cinema = actions(subcommand(commands, "cinema", "marina cinema"))
    add_room = cinema.add_parser("add-room", help="add a screening room")
    required(add_room, "--code", "--name")
    required_int(add_room, "--capacity", "--ticket-cents")
    choice(add_room, "--format", ["standard", "3d", "imax"], default="standard")
    optional_int(add_room, "--accessible-seats", default=0)
    rooms = list_action(cinema, "rooms", "list screening rooms")
    optional(rooms, "--status", "--format")
    id_leaf(cinema, "show-room", "show one screening room")
    status_leaf(cinema, "room-status", "set screening room status")
    reprice = id_leaf(cinema, "reprice", "set ticket price")
    required_int(reprice, "--ticket-cents")
    schedule = cinema.add_parser("schedule", help="schedule a screening")
    required_int(schedule, "--room", "--runtime-minutes")
    required(schedule, "--film", "--starts")
    screenings = list_action(cinema, "screenings", "list screenings")
    optional_int(screenings, "--room", default=0)
    optional(screenings, "--status")
    id_leaf(cinema, "show-screening", "show one screening")
    book = cinema.add_parser("book", help="book seats")
    required_int(book, "--screening")
    required(book, "--guest")
    optional_int(book, "--seats", default=1)
    optional_int(book, "--accessible-seats", default=0)
    optional_int(book, "--customer", default=0)
    bookings = list_action(cinema, "bookings", "list bookings")
    optional_int(bookings, "--screening", "--customer", default=0)
    optional(bookings, "--status")
    id_leaf(cinema, "show-booking", "show one booking")
    id_leaf(cinema, "admit", "admit a guest")
    id_leaf(cinema, "cancel-booking", "cancel a booking")
    id_leaf(cinema, "start", "start a screening")
    id_leaf(cinema, "complete", "complete a screening")
    id_leaf(cinema, "cancel-screening", "cancel a screening")
    invoice = id_leaf(cinema, "invoice", "invoice a booking")
    required(invoice, "--due")
    cinema.add_parser("report", help="cinema report")

    library, add_library_room, book_library = venue_group(
        commands,
        "library",
        "library reading rooms",
        unit="room",
        label="library reading room",
        guests="readers",
        status_label="library room",
        list_filters=("--status", "--kind"),
        book_required_ints=("--desks-used",),
    )
    choice(add_library_room, "--kind", ["silent", "group", "children"], default="silent")
    required_int(
        add_library_room,
        "--capacity",
        "--desks",
        "--outlets",
        "--collection-items",
        "--hourly-cents",
        "--deposit-cents",
    )
    optional_int(add_library_room, "--printing-cents", default=0)
    choice(
        book_library,
        "--purpose",
        ["reading", "study", "research", "meeting"],
        default="reading",
    )
    optional_int(book_library, "--outlets-used", default=0)
    optional_int(book_library, "--reserved-items", default=0)
    optional_int(book_library, "--printing-pages", default=0)
    booking_leaves(library, "library")

    coworking, add_zone, book_zone = venue_group(
        commands,
        "coworking",
        "coworking desk zones",
        unit="zone",
        label="coworking desk zone",
        guests="workers",
        status_label="coworking zone",
        list_filters=("--status", "--kind"),
        book_required_ints=("--desks-used",),
    )
    choice(add_zone, "--kind", ["open", "focus", "team"], default="open")
    required_int(
        add_zone,
        "--capacity",
        "--desks",
        "--monitors",
        "--phone-booths",
        "--lockers",
        "--hourly-cents",
        "--deposit-cents",
    )
    optional_int(add_zone, "--monitor-cents", default=0)
    optional_int(add_zone, "--locker-cents", default=0)
    choice(book_zone, "--purpose", ["solo", "team", "calls"], default="solo")
    optional_int(book_zone, "--monitors-used", default=0)
    optional_int(book_zone, "--booths-used", default=0)
    optional_int(book_zone, "--lockers-used", default=0)
    booking_leaves(coworking, "coworking")
