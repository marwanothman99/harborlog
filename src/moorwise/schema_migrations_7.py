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
)
