"""Append-only migrations 80-89.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_6: tuple[tuple[int, str], ...] = (
    (
        80,
        """
CREATE TABLE fishing_permits (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    permit_type TEXT NOT NULL
        CHECK (permit_type IN ('day', 'week', 'season')),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked', 'expired')),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE TABLE catch_logs (
    id INTEGER PRIMARY KEY,
    permit_id INTEGER NOT NULL REFERENCES fishing_permits(id),
    caught_on TEXT NOT NULL,
    species TEXT NOT NULL,
    weight_grams INTEGER NOT NULL CHECK (weight_grams > 0),
    released INTEGER NOT NULL DEFAULT 0 CHECK (released IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE INDEX fishing_permits_customer_status
    ON fishing_permits (customer_id, status, starts_on);
CREATE INDEX fishing_permits_status_ends
    ON fishing_permits (status, ends_on);
CREATE INDEX catch_logs_permit_date
    ON catch_logs (permit_id, caught_on);
CREATE INDEX catch_logs_species
    ON catch_logs (species, caught_on);
        """,
    ),
    (
        81,
        """
CREATE TABLE paddleboards (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE paddleboard_hires (
    id INTEGER PRIMARY KEY,
    board_id INTEGER NOT NULL REFERENCES paddleboards(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at)
);
CREATE UNIQUE INDEX paddleboard_hires_one_out_per_board
    ON paddleboard_hires (board_id) WHERE status = 'out';
CREATE INDEX paddleboard_hires_status_hired
    ON paddleboard_hires (status, hired_at);
CREATE INDEX paddleboard_hires_customer_status
    ON paddleboard_hires (customer_id, status, hired_at);
        """,
    ),
    (
        82,
        """
CREATE TABLE dinghies (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    seats INTEGER NOT NULL CHECK (seats > 0),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE dinghy_hires (
    id INTEGER PRIMARY KEY,
    dinghy_id INTEGER NOT NULL REFERENCES dinghies(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'out', 'returned', 'cancelled')),
    charge_cents INTEGER NOT NULL CHECK (charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX dinghies_status
    ON dinghies (status);
CREATE INDEX dinghy_hires_dinghy_window
    ON dinghy_hires (dinghy_id, status, starts_on, ends_on);
CREATE INDEX dinghy_hires_customer_status
    ON dinghy_hires (customer_id, status, starts_on);
        """,
    ),
    (
        83,
        """
CREATE TABLE tours (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE tour_departures (
    id INTEGER PRIMARY KEY,
    tour_id INTEGER NOT NULL REFERENCES tours(id),
    departs_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX tour_departures_live_slot
    ON tour_departures (tour_id, departs_at) WHERE status != 'cancelled';
CREATE TABLE tour_tickets (
    id INTEGER PRIMARY KEY,
    departure_id INTEGER NOT NULL REFERENCES tour_departures(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX tour_departures_tour_time
    ON tour_departures (tour_id, status, departs_at);
CREATE INDEX tour_tickets_departure_status
    ON tour_tickets (departure_id, status);
CREATE INDEX tour_tickets_customer
    ON tour_tickets (customer_id, status);
        """,
    ),
    (
        84,
        """
CREATE TABLE boat_shows (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (ends_on >= starts_on)
);
CREATE TABLE exhibitor_stands (
    id INTEGER PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES boat_shows(id),
    exhibitor TEXT NOT NULL,
    stand_code TEXT NOT NULL,
    area_m2 INTEGER NOT NULL CHECK (area_m2 > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'reserved'
        CHECK (status IN ('reserved', 'confirmed', 'cancelled')),
    invoice_id INTEGER REFERENCES invoices(id),
    customer_id INTEGER REFERENCES customers(id),
    created_at TEXT NOT NULL,
    UNIQUE (show_id, stand_code),
    CHECK (invoice_id IS NULL OR status = 'confirmed')
);
CREATE INDEX exhibitor_stands_show_status
    ON exhibitor_stands (show_id, status);
CREATE INDEX exhibitor_stands_customer_status
    ON exhibitor_stands (customer_id, status);
CREATE INDEX boat_shows_starts_on
    ON boat_shows (starts_on);
        """,
    ),
    (
        85,
        """
CREATE TABLE jetskis (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    fuel_percent INTEGER NOT NULL DEFAULT 100
        CHECK (fuel_percent BETWEEN 0 AND 100),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE jetski_hires (
    id INTEGER PRIMARY KEY,
    jetski_id INTEGER NOT NULL REFERENCES jetskis(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    fuel_out_percent INTEGER NOT NULL
        CHECK (fuel_out_percent BETWEEN 0 AND 100),
    fuel_in_percent INTEGER
        CHECK (fuel_in_percent IS NULL OR fuel_in_percent BETWEEN 0 AND 100),
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK ((status = 'returned') = (fuel_in_percent IS NOT NULL)),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at)
);
CREATE UNIQUE INDEX jetski_hires_one_out_per_jetski
    ON jetski_hires (jetski_id) WHERE status = 'out';
CREATE INDEX jetski_hires_status_hired
    ON jetski_hires (status, hired_at);
CREATE INDEX jetski_hires_customer_status
    ON jetski_hires (customer_id, status, hired_at);
CREATE INDEX jetskis_status_fuel
    ON jetskis (status, fuel_percent);
        """,
    ),
    (
        86,
        """
CREATE TABLE parasail_slots (
    id INTEGER PRIMARY KEY,
    departs_at TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    wind_knots INTEGER CHECK (wind_knots IS NULL OR wind_knots >= 0),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX parasail_slots_live_departure
    ON parasail_slots (departs_at) WHERE status != 'cancelled';
CREATE INDEX parasail_slots_status_departure
    ON parasail_slots (status, departs_at);
CREATE TABLE parasail_bookings (
    id INTEGER PRIMARY KEY,
    slot_id INTEGER NOT NULL REFERENCES parasail_slots(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX parasail_bookings_slot_status
    ON parasail_bookings (slot_id, status);
CREATE INDEX parasail_bookings_customer
    ON parasail_bookings (customer_id, status);
        """,
    ),
    (
        87,
        """
ALTER TABLE actors ADD COLUMN token_hash TEXT
    CHECK (token_hash IS NULL OR length(token_hash) = 64);
        """,
    ),
    (
        88,
        """
ALTER TABLE audit_log ADD COLUMN prev_hash TEXT
    CHECK (prev_hash IS NULL OR length(prev_hash) = 64);
ALTER TABLE audit_log ADD COLUMN entry_hash TEXT
    CHECK (entry_hash IS NULL OR length(entry_hash) = 64);
        """,
    ),
    (
        89,
        """
ALTER TABLE actors ADD COLUMN token_expires_on TEXT
    CHECK (
        token_expires_on IS NULL
        OR (
            token_hash IS NOT NULL
            AND length(token_expires_on) = 10
            AND date(token_expires_on) = token_expires_on
        )
    );
        """,
    ),
)
