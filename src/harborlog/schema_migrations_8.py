"""Append-only migrations 101 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_8: tuple[tuple[int, str], ...] = (
    (
        101,
        """
CREATE TABLE helipads (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    max_weight_kg INTEGER NOT NULL CHECK (max_weight_kg > 0),
    landing_cents INTEGER NOT NULL CHECK (landing_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    max_wind_knots INTEGER NOT NULL CHECK (max_wind_knots >= 0),
    max_gust_knots INTEGER NOT NULL CHECK (max_gust_knots >= max_wind_knots),
    min_visibility_m INTEGER NOT NULL CHECK (min_visibility_m >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX helipads_status ON helipads (status, code);
CREATE TABLE helipad_bookings (
    id INTEGER PRIMARY KEY,
    pad_id INTEGER NOT NULL REFERENCES helipads(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    aircraft_registration TEXT NOT NULL,
    aircraft_weight_kg INTEGER NOT NULL CHECK (aircraft_weight_kg > 0),
    passengers INTEGER NOT NULL CHECK (passengers BETWEEN 1 AND 30),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'landed', 'departed', 'cancelled')),
    landing_cents INTEGER NOT NULL CHECK (landing_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    landed_at TEXT,
    departed_at TEXT CHECK (departed_at >= landed_at),
    wind_knots INTEGER CHECK (wind_knots >= 0),
    gust_knots INTEGER CHECK (gust_knots >= wind_knots),
    visibility_m INTEGER CHECK (visibility_m >= 0),
    parked_hours INTEGER CHECK (parked_hours > 0),
    overstay_minutes INTEGER CHECK (overstay_minutes >= 0),
    charge_cents INTEGER CHECK (charge_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX helipad_bookings_pad_window
    ON helipad_bookings (pad_id, status, starts_at, ends_at);
CREATE INDEX helipad_bookings_aircraft
    ON helipad_bookings (aircraft_registration, status, starts_at);
CREATE INDEX helipad_bookings_customer
    ON helipad_bookings (customer_id, status, starts_at);
        """,
    ),
    (
        102,
        """
CREATE TABLE pool_lanes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    length_m INTEGER NOT NULL CHECK (length_m BETWEEN 10 AND 100),
    depth_cm INTEGER NOT NULL CHECK (depth_cm BETWEEN 80 AND 500),
    temperature_c INTEGER NOT NULL CHECK (temperature_c BETWEEN 20 AND 34),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX pool_lanes_status ON pool_lanes (status, code);
CREATE TABLE pool_bookings (
    id INTEGER PRIMARY KEY,
    lane_id INTEGER NOT NULL REFERENCES pool_lanes(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX pool_bookings_lane_window
    ON pool_bookings (lane_id, status, starts_at, ends_at);
CREATE INDEX pool_bookings_customer
    ON pool_bookings (customer_id, status);
        """,
    ),
    (
        103,
        """
CREATE TABLE taxi_boats (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE INDEX taxi_boats_status ON taxi_boats (status, code);
CREATE TABLE taxi_trips (
    id INTEGER PRIMARY KEY,
    boat_id INTEGER NOT NULL REFERENCES taxi_boats(id),
    from_pier TEXT NOT NULL,
    to_pier TEXT NOT NULL,
    departs_at TEXT NOT NULL,
    arrives_at TEXT NOT NULL CHECK (arrives_at > departs_at),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 240),
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'completed', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX taxi_trips_boat_window
    ON taxi_trips (boat_id, status, departs_at, arrives_at);
CREATE TABLE taxi_bookings (
    id INTEGER PRIMARY KEY,
    trip_id INTEGER NOT NULL REFERENCES taxi_trips(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX taxi_bookings_trip ON taxi_bookings (trip_id, status);
CREATE INDEX taxi_bookings_customer ON taxi_bookings (customer_id, status);
        """,
    ),
    (
        104,
        """
CREATE TABLE outboard_motors (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    serial_number TEXT NOT NULL UNIQUE,
    make TEXT NOT NULL,
    model TEXT NOT NULL,
    model_year INTEGER NOT NULL CHECK (model_year BETWEEN 1950 AND 2100),
    horsepower_x10 INTEGER NOT NULL CHECK (horsepower_x10 BETWEEN 1 AND 5000),
    shaft_length_cm INTEGER NOT NULL CHECK (shaft_length_cm BETWEEN 25 AND 100),
    fuel_type TEXT NOT NULL CHECK (fuel_type IN
        ('petrol_two_stroke', 'petrol_four_stroke', 'diesel', 'electric')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'retired')),
    created_at TEXT NOT NULL
);
CREATE INDEX outboard_motors_customer
    ON outboard_motors (customer_id, status, serial_number);
CREATE INDEX outboard_motors_fuel_status
    ON outboard_motors (fuel_type, status);
CREATE TABLE outboard_jobs (
    id INTEGER PRIMARY KEY,
    motor_id INTEGER NOT NULL REFERENCES outboard_motors(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL CHECK (kind IN
        ('annual_service', 'diagnostic', 'impeller', 'gear_oil',
         'spark_plugs', 'winterisation', 'repair')),
    scheduled_on TEXT NOT NULL
        CHECK (length(scheduled_on) = 10 AND date(scheduled_on) = scheduled_on),
    promised_on TEXT NOT NULL
        CHECK (length(promised_on) = 10 AND date(promised_on) = promised_on
               AND promised_on >= scheduled_on),
    engine_hours INTEGER NOT NULL CHECK (engine_hours >= 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'received', 'in_progress', 'ready',
                          'collected', 'cancelled')),
    labour_cents INTEGER NOT NULL CHECK (labour_cents >= 0),
    parts_cents INTEGER NOT NULL CHECK (parts_cents >= 0),
    consumables_cents INTEGER NOT NULL CHECK (consumables_cents >= 0),
    disposal_cents INTEGER NOT NULL CHECK (disposal_cents >= 0),
    received_on TEXT
        CHECK (received_on IS NULL OR (length(received_on) = 10
               AND date(received_on) = received_on)),
    started_on TEXT
        CHECK (started_on IS NULL OR (length(started_on) = 10
               AND date(started_on) = started_on
               AND started_on >= received_on)),
    ready_on TEXT
        CHECK (ready_on IS NULL OR (length(ready_on) = 10
               AND date(ready_on) = ready_on AND ready_on >= started_on)),
    collected_on TEXT
        CHECK (collected_on IS NULL OR (length(collected_on) = 10
               AND date(collected_on) = collected_on
               AND collected_on >= ready_on)),
    next_service_due_hours INTEGER
        CHECK (next_service_due_hours IS NULL
               OR next_service_due_hours > engine_hours),
    next_service_due_on TEXT
        CHECK (next_service_due_on IS NULL
               OR (length(next_service_due_on) = 10
                   AND date(next_service_due_on) = next_service_due_on
                   AND next_service_due_on > ready_on)),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (status NOT IN ('received', 'in_progress', 'ready', 'collected')
           OR received_on IS NOT NULL),
    CHECK (status NOT IN ('in_progress', 'ready', 'collected')
           OR started_on IS NOT NULL),
    CHECK (status NOT IN ('ready', 'collected') OR ready_on IS NOT NULL),
    CHECK ((status = 'collected') = (collected_on IS NOT NULL)),
    CHECK (kind = 'annual_service'
           OR (next_service_due_hours IS NULL
               AND next_service_due_on IS NULL)),
    CHECK (status NOT IN ('ready', 'collected')
           OR kind <> 'annual_service'
           OR (next_service_due_hours IS NOT NULL
               AND next_service_due_on IS NOT NULL))
);
CREATE INDEX outboard_jobs_motor_status
    ON outboard_jobs (motor_id, status, scheduled_on);
CREATE INDEX outboard_jobs_customer_status
    ON outboard_jobs (customer_id, status, scheduled_on);
CREATE INDEX outboard_jobs_promised
    ON outboard_jobs (status, promised_on, id);
CREATE INDEX outboard_jobs_kind_status
    ON outboard_jobs (kind, status, scheduled_on);
        """,
    ),
    (
        105,
        """
CREATE TABLE courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity = 4),
    kind TEXT NOT NULL CHECK (kind IN ('tennis', 'padel')),
    surface TEXT NOT NULL
        CHECK (surface IN ('hard', 'clay', 'grass', 'artificial')),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    racket_cents INTEGER NOT NULL DEFAULT 0 CHECK (racket_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (kind = 'tennis' OR surface = 'artificial')
);
CREATE INDEX courts_kind_status ON courts (kind, status, code);
CREATE TABLE court_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 2 AND 4),
    rackets INTEGER NOT NULL DEFAULT 0 CHECK (rackets >= 0),
    ball_tubes INTEGER NOT NULL DEFAULT 0 CHECK (ball_tubes BETWEEN 0 AND 4),
    racket_cents INTEGER NOT NULL DEFAULT 0 CHECK (racket_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (rackets <= guests)
);
CREATE INDEX court_bookings_court_window
    ON court_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX court_bookings_customer
    ON court_bookings (customer_id, status);
        """,
    ),
    (
        106,
        """
CREATE TABLE bowling_lanes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity = 6),
    kind TEXT NOT NULL CHECK (kind IN ('tenpin', 'duckpin')),
    pinsetter TEXT NOT NULL CHECK (pinsetter IN ('freefall', 'string')),
    bumpers INTEGER NOT NULL DEFAULT 0 CHECK (bumpers IN (0, 1)),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX bowling_lanes_kind_status ON bowling_lanes (kind, status, code);
CREATE TABLE bowling_bookings (
    id INTEGER PRIMARY KEY,
    lane_id INTEGER NOT NULL REFERENCES bowling_lanes(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 6),
    games INTEGER NOT NULL DEFAULT 1 CHECK (games BETWEEN 1 AND 10),
    shoes INTEGER NOT NULL DEFAULT 0 CHECK (shoes >= 0),
    bumpers INTEGER NOT NULL DEFAULT 0 CHECK (bumpers IN (0, 1)),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (shoes <= guests)
);
CREATE INDEX bowling_bookings_lane_window
    ON bowling_bookings (lane_id, status, starts_at, ends_at);
CREATE INDEX bowling_bookings_customer
    ON bowling_bookings (customer_id, status);
        """,
    ),
    (
        107,
        """
CREATE TABLE pressure_units (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    max_pressure_bar INTEGER NOT NULL CHECK (max_pressure_bar BETWEEN 20 AND 500),
    flow_litres_per_minute INTEGER NOT NULL
        CHECK (flow_litres_per_minute BETWEEN 1 AND 100),
    setup_cents INTEGER NOT NULL CHECK (setup_cents >= 0),
    detergent_cents_per_litre INTEGER NOT NULL
        CHECK (detergent_cents_per_litre >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE INDEX pressure_units_status ON pressure_units (status, code);
CREATE TABLE pressure_jobs (
    id INTEGER PRIMARY KEY,
    unit_id INTEGER NOT NULL REFERENCES pressure_units(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    surface TEXT NOT NULL CHECK (surface IN ('hull', 'deck', 'pontoon', 'canopy')),
    area_m2_x10 INTEGER NOT NULL CHECK (area_m2_x10 BETWEEN 1 AND 100000),
    pressure_bar INTEGER NOT NULL CHECK (pressure_bar BETWEEN 1 AND 500),
    detergent_litres_x10 INTEGER NOT NULL
        CHECK (detergent_litres_x10 BETWEEN 0 AND 10000),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'in_progress', 'done', 'cancelled')),
    rate_cents_per_m2 INTEGER NOT NULL CHECK (rate_cents_per_m2 >= 0),
    wash_cents INTEGER NOT NULL CHECK (wash_cents >= 0),
    setup_cents INTEGER NOT NULL CHECK (setup_cents >= 0),
    detergent_cents_per_litre INTEGER NOT NULL
        CHECK (detergent_cents_per_litre >= 0),
    detergent_cents INTEGER NOT NULL CHECK (detergent_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    water_litres INTEGER CHECK (water_litres BETWEEN 0 AND 1000000),
    detergent_used_litres_x10 INTEGER
        CHECK (detergent_used_litres_x10 BETWEEN 0 AND 10000),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (total_cents = wash_cents + setup_cents + detergent_cents),
    CHECK ((status = 'done') = (water_litres IS NOT NULL)),
    CHECK (surface <> 'hull' OR pressure_bar <= 250),
    CHECK (surface <> 'deck' OR pressure_bar <= 180),
    CHECK (surface <> 'pontoon' OR pressure_bar <= 150),
    CHECK (surface <> 'canopy' OR pressure_bar <= 80)
);
CREATE INDEX pressure_jobs_unit_window
    ON pressure_jobs (unit_id, status, starts_at, ends_at);
CREATE INDEX pressure_jobs_vessel_window
    ON pressure_jobs (vessel_id, status, starts_at, ends_at);
CREATE INDEX pressure_jobs_customer
    ON pressure_jobs (customer_id, status, starts_at);
        """,
    ),
    (
        108,
        """
CREATE TABLE bait_freezer_lockers (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    location TEXT NOT NULL,
    capacity_kg INTEGER NOT NULL CHECK (capacity_kg BETWEEN 1 AND 500),
    setpoint_c_x10 INTEGER NOT NULL CHECK (setpoint_c_x10 BETWEEN -300 AND -50),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX bait_freezer_lockers_status ON bait_freezer_lockers (status, code);
CREATE TABLE bait_freezer_rentals (
    id INTEGER PRIMARY KEY,
    locker_id INTEGER NOT NULL REFERENCES bait_freezer_lockers(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    contents TEXT NOT NULL,
    declared_kg INTEGER NOT NULL CHECK (declared_kg > 0),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL CHECK (ends_on > starts_on),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'ended', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX bait_freezer_rentals_locker_window
    ON bait_freezer_rentals (locker_id, status, starts_on, ends_on);
CREATE INDEX bait_freezer_rentals_customer
    ON bait_freezer_rentals (customer_id, status);
CREATE TABLE bait_freezer_readings (
    id INTEGER PRIMARY KEY,
    locker_id INTEGER NOT NULL REFERENCES bait_freezer_lockers(id),
    recorded_at TEXT NOT NULL,
    temperature_c_x10 INTEGER NOT NULL
        CHECK (temperature_c_x10 BETWEEN -400 AND 100),
    excursion INTEGER NOT NULL DEFAULT 0 CHECK (excursion IN (0, 1)),
    created_at TEXT NOT NULL,
    UNIQUE (locker_id, recorded_at)
);
CREATE INDEX bait_freezer_readings_locker_time
    ON bait_freezer_readings (locker_id, recorded_at);
CREATE INDEX bait_freezer_readings_excursion
    ON bait_freezer_readings (excursion, recorded_at);
        """,
    ),
    (
        109,
        """
CREATE TABLE cinema_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    accessible_seats INTEGER NOT NULL DEFAULT 0
        CHECK (accessible_seats >= 0 AND accessible_seats <= capacity),
    format TEXT NOT NULL DEFAULT 'standard'
        CHECK (format IN ('standard', '3d', 'imax')),
    ticket_cents INTEGER NOT NULL CHECK (ticket_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX cinema_rooms_status ON cinema_rooms (status, code);
CREATE TABLE cinema_screenings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES cinema_rooms(id),
    film_title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    runtime_minutes INTEGER NOT NULL CHECK (runtime_minutes BETWEEN 1 AND 360),
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    accessible_seats INTEGER NOT NULL DEFAULT 0
        CHECK (accessible_seats >= 0 AND accessible_seats <= capacity),
    format TEXT NOT NULL CHECK (format IN ('standard', '3d', 'imax')),
    ticket_cents INTEGER NOT NULL CHECK (ticket_cents >= 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'started', 'completed', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX cinema_screenings_room_window
    ON cinema_screenings (room_id, status, starts_at, ends_at);
CREATE TABLE cinema_bookings (
    id INTEGER PRIMARY KEY,
    screening_id INTEGER NOT NULL REFERENCES cinema_screenings(id),
    customer_id INTEGER REFERENCES customers(id),
    guest_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    accessible_seats INTEGER NOT NULL DEFAULT 0
        CHECK (accessible_seats >= 0 AND accessible_seats <= seats),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'admitted', 'cancelled')),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX cinema_bookings_screening ON cinema_bookings (screening_id, status);
CREATE INDEX cinema_bookings_customer ON cinema_bookings (customer_id, status);
        """,
    ),
)
