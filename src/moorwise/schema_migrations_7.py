"""Append-only migrations 94 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_7: tuple[tuple[int, str], ...] = (
    (
        94,
        """
CREATE TABLE buoys (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN
        ('channel', 'port', 'starboard', 'cardinal', 'special', 'wreck')),
    latitude_e6 INTEGER NOT NULL
        CHECK (latitude_e6 BETWEEN -90000000 AND 90000000),
    longitude_e6 INTEGER NOT NULL
        CHECK (longitude_e6 BETWEEN -180000000 AND 180000000),
    light_characteristic TEXT NOT NULL DEFAULT '',
    inspection_interval_days INTEGER NOT NULL
        CHECK (inspection_interval_days > 0),
    installed_on TEXT NOT NULL
        CHECK (length(installed_on) = 10 AND date(installed_on) = installed_on),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'maintenance', 'removed')),
    created_at TEXT NOT NULL
);
CREATE INDEX buoys_status_kind ON buoys (status, kind, code);
CREATE TABLE buoy_inspections (
    id INTEGER PRIMARY KEY,
    buoy_id INTEGER NOT NULL REFERENCES buoys(id),
    inspected_on TEXT NOT NULL
        CHECK (length(inspected_on) = 10 AND date(inspected_on) = inspected_on),
    inspector TEXT NOT NULL,
    condition TEXT NOT NULL
        CHECK (condition IN ('good', 'fair', 'poor', 'critical')),
    light_working INTEGER NOT NULL CHECK (light_working IN (0, 1)),
    position_ok INTEGER NOT NULL CHECK (position_ok IN (0, 1)),
    notes TEXT NOT NULL DEFAULT '',
    next_due_on TEXT NOT NULL
        CHECK (length(next_due_on) = 10 AND date(next_due_on) = next_due_on
               AND next_due_on > inspected_on),
    created_at TEXT NOT NULL
);
CREATE INDEX buoy_inspections_buoy_date
    ON buoy_inspections (buoy_id, inspected_on, id);
CREATE INDEX buoy_inspections_due ON buoy_inspections (next_due_on);
CREATE TABLE buoy_defects (
    id INTEGER PRIMARY KEY,
    buoy_id INTEGER NOT NULL REFERENCES buoys(id),
    inspection_id INTEGER REFERENCES buoy_inspections(id),
    reported_on TEXT NOT NULL
        CHECK (length(reported_on) = 10 AND date(reported_on) = reported_on),
    severity TEXT NOT NULL
        CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'in_progress', 'resolved')),
    resolved_on TEXT
        CHECK (resolved_on IS NULL OR (length(resolved_on) = 10
               AND date(resolved_on) = resolved_on
               AND resolved_on >= reported_on)),
    resolution TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    CHECK ((status = 'resolved') = (resolved_on IS NOT NULL))
);
CREATE INDEX buoy_defects_buoy_status
    ON buoy_defects (buoy_id, status, severity, reported_on);
CREATE INDEX buoy_defects_open
    ON buoy_defects (status, severity, reported_on);
CREATE TABLE buoy_work (
    id INTEGER PRIMARY KEY,
    buoy_id INTEGER NOT NULL REFERENCES buoys(id),
    defect_id INTEGER REFERENCES buoy_defects(id),
    kind TEXT NOT NULL CHECK (kind IN
        ('inspection', 'repair', 'replacement', 'cleaning', 'battery')),
    scheduled_on TEXT NOT NULL
        CHECK (length(scheduled_on) = 10 AND date(scheduled_on) = scheduled_on),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'in_progress', 'completed', 'cancelled')),
    estimated_cents INTEGER NOT NULL DEFAULT 0 CHECK (estimated_cents >= 0),
    actual_cents INTEGER CHECK (actual_cents IS NULL OR actual_cents >= 0),
    completed_on TEXT
        CHECK (completed_on IS NULL OR (length(completed_on) = 10
               AND date(completed_on) = completed_on)),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    CHECK ((status = 'completed') = (completed_on IS NOT NULL)),
    CHECK (status = 'completed' OR actual_cents IS NULL)
);
CREATE INDEX buoy_work_buoy_status
    ON buoy_work (buoy_id, status, scheduled_on);
CREATE INDEX buoy_work_due ON buoy_work (status, scheduled_on);
CREATE INDEX buoy_work_defect ON buoy_work (defect_id);
""",
    ),
    (
        95,
        """
CREATE TABLE gym_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    members_only INTEGER NOT NULL DEFAULT 0 CHECK (members_only IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE gym_equipment (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES gym_rooms(id),
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE INDEX gym_equipment_room ON gym_equipment (room_id, status, code);
CREATE TABLE gym_bookings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES gym_rooms(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    people INTEGER NOT NULL CHECK (people > 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX gym_bookings_room_window
    ON gym_bookings (room_id, status, starts_at, ends_at);
CREATE INDEX gym_bookings_customer ON gym_bookings (customer_id, status);
CREATE TABLE gym_booking_equipment (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES gym_bookings(id),
    equipment_id INTEGER NOT NULL REFERENCES gym_equipment(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    created_at TEXT NOT NULL,
    UNIQUE (booking_id, equipment_id)
);
CREATE INDEX gym_booking_equipment_booking
    ON gym_booking_equipment (booking_id, id);
CREATE INDEX gym_booking_equipment_equipment
    ON gym_booking_equipment (equipment_id, booking_id);
        """,
    ),
    (
        96,
        """
CREATE TABLE clubhouse_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE clubhouse_bookings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES clubhouse_rooms(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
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
CREATE INDEX clubhouse_bookings_room_window
    ON clubhouse_bookings (room_id, status, starts_at, ends_at);
CREATE INDEX clubhouse_bookings_customer
    ON clubhouse_bookings (customer_id, status);
CREATE TABLE catering_items (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    unit TEXT NOT NULL,
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'discontinued')),
    created_at TEXT NOT NULL
);
CREATE TABLE clubhouse_catering_lines (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES clubhouse_bookings(id),
    item_id INTEGER NOT NULL REFERENCES catering_items(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (booking_id, item_id)
);
CREATE INDEX clubhouse_catering_lines_booking
    ON clubhouse_catering_lines (booking_id, id);
CREATE INDEX clubhouse_catering_lines_item
    ON clubhouse_catering_lines (item_id);
        """,
    ),
    (
        97,
        """
CREATE TABLE courtesy_cars (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    plate TEXT NOT NULL UNIQUE,
    seats INTEGER NOT NULL CHECK (seats > 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    fuel_percent INTEGER NOT NULL DEFAULT 100
        CHECK (fuel_percent BETWEEN 0 AND 100),
    odometer_km INTEGER NOT NULL DEFAULT 0 CHECK (odometer_km >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'out', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE INDEX courtesy_cars_status ON courtesy_cars (status, code);
CREATE TABLE courtesy_bookings (
    id INTEGER PRIMARY KEY,
    car_id INTEGER NOT NULL REFERENCES courtesy_cars(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    licence TEXT NOT NULL,
    licence_expires_on TEXT NOT NULL
        CHECK (length(licence_expires_on) = 10
               AND date(licence_expires_on) = licence_expires_on),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'out', 'returned', 'cancelled')),
    checked_out_at TEXT,
    returned_at TEXT,
    fuel_out_percent INTEGER CHECK (fuel_out_percent BETWEEN 0 AND 100),
    fuel_in_percent INTEGER CHECK (fuel_in_percent BETWEEN 0 AND 100),
    odometer_out_km INTEGER CHECK (odometer_out_km >= 0),
    odometer_in_km INTEGER
        CHECK (odometer_in_km >= 0 AND odometer_in_km >= odometer_out_km),
    charge_cents INTEGER CHECK (charge_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX courtesy_bookings_car_window
    ON courtesy_bookings (car_id, status, starts_at, ends_at);
CREATE INDEX courtesy_bookings_customer
    ON courtesy_bookings (customer_id, status, starts_at);
        """,
    ),
    (
        98,
        """
CREATE TABLE observatory_decks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    telescopes INTEGER NOT NULL DEFAULT 0 CHECK (telescopes >= 0),
    guide_hourly_cents INTEGER NOT NULL DEFAULT 0
        CHECK (guide_hourly_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE observatory_bookings (
    id INTEGER PRIMARY KEY,
    deck_id INTEGER NOT NULL REFERENCES observatory_decks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    purpose TEXT NOT NULL DEFAULT 'stargazing'
        CHECK (purpose IN ('stargazing', 'event', 'photography', 'private')),
    telescopes INTEGER NOT NULL DEFAULT 0 CHECK (telescopes >= 0),
    guide_requested INTEGER NOT NULL DEFAULT 0
        CHECK (guide_requested IN (0, 1)),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    guide_hourly_cents INTEGER NOT NULL DEFAULT 0
        CHECK (guide_hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX observatory_bookings_deck_window
    ON observatory_bookings (deck_id, status, starts_at, ends_at);
CREATE INDEX observatory_bookings_customer
    ON observatory_bookings (customer_id, status);
        """,
    ),
    (
        99,
        """
CREATE TABLE trailer_bays (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    max_axles INTEGER NOT NULL CHECK (max_axles > 0),
    base_monthly_cents INTEGER NOT NULL CHECK (base_monthly_cents >= 0),
    per_axle_monthly_cents INTEGER NOT NULL
        CHECK (per_axle_monthly_cents >= 0),
    per_metre_monthly_cents INTEGER NOT NULL
        CHECK (per_metre_monthly_cents >= 0),
    covered INTEGER NOT NULL DEFAULT 0 CHECK (covered IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX trailer_bays_status ON trailer_bays (status, covered, code);
CREATE TABLE trailer_bookings (
    id INTEGER PRIMARY KEY,
    bay_id INTEGER NOT NULL REFERENCES trailer_bays(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_id INTEGER REFERENCES vessels(id),
    plate TEXT NOT NULL,
    length_cm INTEGER NOT NULL CHECK (length_cm > 0),
    axles INTEGER NOT NULL CHECK (axles > 0),
    starts_on TEXT NOT NULL
        CHECK (length(starts_on) = 10 AND date(starts_on) = starts_on),
    ends_on TEXT NOT NULL
        CHECK (length(ends_on) = 10 AND date(ends_on) = ends_on
               AND ends_on > starts_on),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'stored', 'collected', 'cancelled')),
    base_cents INTEGER NOT NULL CHECK (base_cents >= 0),
    axle_cents INTEGER NOT NULL CHECK (axle_cents >= 0),
    length_cents INTEGER NOT NULL CHECK (length_cents >= 0),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (monthly_cents = base_cents + axle_cents + length_cents)
);
CREATE INDEX trailer_bookings_bay_window
    ON trailer_bookings (bay_id, status, starts_on, ends_on);
CREATE INDEX trailer_bookings_customer
    ON trailer_bookings (customer_id, status, starts_on);
CREATE INDEX trailer_bookings_plate
    ON trailer_bookings (plate, status, starts_on, ends_on);
        """,
    ),
    (
        100,
        """
CREATE TABLE sauna_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('sauna', 'steam')),
    temperature_c INTEGER NOT NULL CHECK (
        (kind = 'sauna' AND temperature_c BETWEEN 60 AND 110)
        OR (kind = 'steam' AND temperature_c BETWEEN 35 AND 55)
    ),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX sauna_rooms_kind_status ON sauna_rooms (kind, status, code);
CREATE TABLE sauna_bookings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES sauna_rooms(id),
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
CREATE INDEX sauna_bookings_room_window
    ON sauna_bookings (room_id, status, starts_at, ends_at);
CREATE INDEX sauna_bookings_customer
    ON sauna_bookings (customer_id, status);
        """,
    ),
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
)
