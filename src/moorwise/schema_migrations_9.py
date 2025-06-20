"""Append-only migrations 110 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_9: tuple[tuple[int, str], ...] = (
    (
        110,
        """
CREATE TABLE arcade_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('arcade', 'games', 'vr')),
    machines INTEGER NOT NULL CHECK (machines BETWEEN 1 AND 200),
    minimum_age INTEGER NOT NULL DEFAULT 0 CHECK (minimum_age BETWEEN 0 AND 21),
    token_pack_cents INTEGER NOT NULL DEFAULT 0 CHECK (token_pack_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX arcade_rooms_kind_status ON arcade_rooms (kind, status, code);
CREATE TABLE arcade_bookings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES arcade_rooms(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    youngest_age INTEGER NOT NULL CHECK (youngest_age BETWEEN 0 AND 120),
    token_packs INTEGER NOT NULL DEFAULT 0 CHECK (token_packs BETWEEN 0 AND 100),
    token_pack_cents INTEGER NOT NULL DEFAULT 0 CHECK (token_pack_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX arcade_bookings_room_window
    ON arcade_bookings (room_id, status, starts_at, ends_at);
CREATE INDEX arcade_bookings_customer
    ON arcade_bookings (customer_id, status);
        """,
    ),
    (
        111,
        """
CREATE TABLE solar_arrays (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_id INTEGER REFERENCES vessels(id),
    name TEXT NOT NULL,
    location TEXT NOT NULL,
    mounting TEXT NOT NULL
        CHECK (mounting IN ('vessel', 'roof', 'canopy', 'ground')),
    panel_count INTEGER NOT NULL CHECK (panel_count BETWEEN 1 AND 10000),
    capacity_watts INTEGER NOT NULL
        CHECK (capacity_watts BETWEEN 1 AND 10000000),
    tilt_degrees INTEGER NOT NULL CHECK (tilt_degrees BETWEEN 0 AND 90),
    clean_cents_per_panel INTEGER NOT NULL CHECK (clean_cents_per_panel >= 0),
    setup_cents INTEGER NOT NULL CHECK (setup_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL,
    CHECK ((mounting = 'vessel') = (vessel_id IS NOT NULL))
);
CREATE INDEX solar_arrays_customer ON solar_arrays (customer_id, status, code);
CREATE INDEX solar_arrays_vessel ON solar_arrays (vessel_id, status);
CREATE TABLE solar_cleaning_jobs (
    id INTEGER PRIMARY KEY,
    array_id INTEGER NOT NULL REFERENCES solar_arrays(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    method TEXT NOT NULL CHECK (method IN ('dry', 'wet', 'deionised')),
    panels INTEGER NOT NULL CHECK (panels > 0),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'in_progress', 'done', 'cancelled')),
    clean_cents_per_panel INTEGER NOT NULL CHECK (clean_cents_per_panel >= 0),
    cleaning_cents INTEGER NOT NULL CHECK (cleaning_cents >= 0),
    setup_cents INTEGER NOT NULL CHECK (setup_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents = cleaning_cents + setup_cents),
    panels_cleaned INTEGER CHECK (panels_cleaned > 0 AND panels_cleaned <= panels),
    water_litres INTEGER CHECK (water_litres >= 0),
    output_before_watts INTEGER CHECK (output_before_watts >= 0),
    output_after_watts INTEGER CHECK (output_after_watts >= 0),
    output_gain_watts INTEGER,
    output_gain_basis_points INTEGER,
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((status = 'done') = (panels_cleaned IS NOT NULL)),
    CHECK ((status = 'done') = (water_litres IS NOT NULL)),
    CHECK ((status = 'done') = (output_before_watts IS NOT NULL)),
    CHECK ((status = 'done') = (output_after_watts IS NOT NULL)),
    CHECK (method <> 'dry' OR water_litres IS NULL OR water_litres = 0)
);
CREATE INDEX solar_cleaning_jobs_array_window
    ON solar_cleaning_jobs (array_id, status, starts_at, ends_at);
CREATE INDEX solar_cleaning_jobs_customer
    ON solar_cleaning_jobs (customer_id, status, starts_at);
        """,
    ),
    (
        112,
        """
CREATE TABLE library_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('silent', 'group', 'children')),
    desks INTEGER NOT NULL CHECK (desks >= 1 AND desks <= capacity),
    outlets INTEGER NOT NULL DEFAULT 0 CHECK (outlets >= 0 AND outlets <= desks),
    collection_items INTEGER NOT NULL DEFAULT 0 CHECK (collection_items >= 0),
    printing_cents INTEGER NOT NULL DEFAULT 0 CHECK (printing_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX library_rooms_kind_status ON library_rooms (kind, status, code);
CREATE TABLE library_bookings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES library_rooms(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    purpose TEXT NOT NULL DEFAULT 'reading'
        CHECK (purpose IN ('reading', 'study', 'research', 'meeting')),
    desks_used INTEGER NOT NULL CHECK (desks_used >= 1 AND desks_used <= guests),
    outlets_used INTEGER NOT NULL DEFAULT 0
        CHECK (outlets_used >= 0 AND outlets_used <= desks_used),
    reserved_items INTEGER NOT NULL DEFAULT 0
        CHECK (reserved_items BETWEEN 0 AND 50),
    printing_pages INTEGER NOT NULL DEFAULT 0
        CHECK (printing_pages BETWEEN 0 AND 500),
    printing_cents INTEGER NOT NULL DEFAULT 0 CHECK (printing_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX library_bookings_room_window
    ON library_bookings (room_id, status, starts_at, ends_at);
CREATE INDEX library_bookings_customer
    ON library_bookings (customer_id, status);
        """,
    ),
    (
        113,
        """
CREATE TABLE kennel_runs (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    species TEXT NOT NULL CHECK (species IN ('dog', 'cat', 'mixed')),
    size TEXT NOT NULL CHECK (size IN ('small', 'medium', 'large')),
    max_weight_kg INTEGER NOT NULL CHECK (max_weight_kg BETWEEN 1 AND 100),
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    walk_cents INTEGER NOT NULL DEFAULT 0 CHECK (walk_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX kennel_runs_species_status ON kennel_runs (species, status, code);
CREATE TABLE kennel_bookings (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES kennel_runs(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    pet_name TEXT NOT NULL,
    species TEXT NOT NULL CHECK (species IN ('dog', 'cat')),
    weight_kg INTEGER NOT NULL CHECK (weight_kg BETWEEN 1 AND 100),
    vaccination_expires_on TEXT NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL CHECK (ends_on > starts_on),
    walks_per_day INTEGER NOT NULL DEFAULT 0
        CHECK (walks_per_day BETWEEN 0 AND 4),
    care_notes TEXT NOT NULL DEFAULT '',
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    walk_cents INTEGER NOT NULL DEFAULT 0 CHECK (walk_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'checked_in', 'checked_out', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (vaccination_expires_on >= ends_on)
);
CREATE INDEX kennel_bookings_run_window
    ON kennel_bookings (run_id, status, starts_on, ends_on);
CREATE INDEX kennel_bookings_customer
    ON kennel_bookings (customer_id, status);
CREATE TABLE kennel_care_logs (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES kennel_bookings(id),
    kind TEXT NOT NULL CHECK (kind IN ('feeding', 'walk', 'medication', 'vet')),
    recorded_at TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX kennel_care_logs_booking
    ON kennel_care_logs (booking_id, recorded_at);
CREATE INDEX kennel_care_logs_kind ON kennel_care_logs (kind, recorded_at);
        """,
    ),
)
