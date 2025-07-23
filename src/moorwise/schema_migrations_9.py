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
    (
        114,
        """
CREATE TABLE coworking_zones (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('open', 'focus', 'team')),
    desks INTEGER NOT NULL CHECK (desks >= 1 AND desks <= capacity),
    monitors INTEGER NOT NULL DEFAULT 0 CHECK (monitors >= 0 AND monitors <= desks),
    phone_booths INTEGER NOT NULL DEFAULT 0
        CHECK (phone_booths >= 0 AND phone_booths <= capacity),
    lockers INTEGER NOT NULL DEFAULT 0 CHECK (lockers >= 0 AND lockers <= capacity),
    monitor_cents INTEGER NOT NULL DEFAULT 0 CHECK (monitor_cents >= 0),
    locker_cents INTEGER NOT NULL DEFAULT 0 CHECK (locker_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX coworking_zones_kind_status ON coworking_zones (kind, status, code);
CREATE TABLE coworking_bookings (
    id INTEGER PRIMARY KEY,
    zone_id INTEGER NOT NULL REFERENCES coworking_zones(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    purpose TEXT NOT NULL DEFAULT 'solo'
        CHECK (purpose IN ('solo', 'team', 'calls')),
    desks_used INTEGER NOT NULL CHECK (desks_used >= 1 AND desks_used <= guests),
    monitors_used INTEGER NOT NULL DEFAULT 0
        CHECK (monitors_used >= 0 AND monitors_used <= desks_used),
    booths_used INTEGER NOT NULL DEFAULT 0
        CHECK (booths_used >= 0 AND booths_used <= guests),
    lockers_used INTEGER NOT NULL DEFAULT 0
        CHECK (lockers_used >= 0 AND lockers_used <= guests),
    monitor_cents INTEGER NOT NULL DEFAULT 0 CHECK (monitor_cents >= 0),
    locker_cents INTEGER NOT NULL DEFAULT 0 CHECK (locker_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (purpose <> 'team' OR guests >= 2),
    CHECK (purpose <> 'calls' OR booths_used >= 1)
);
CREATE INDEX coworking_bookings_zone_window
    ON coworking_bookings (zone_id, status, starts_at, ends_at);
CREATE INDEX coworking_bookings_customer
    ON coworking_bookings (customer_id, status);
        """,
    ),
    (
        115,
        """
CREATE TABLE karaoke_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('standard', 'party', 'vip')),
    microphones INTEGER NOT NULL CHECK (microphones BETWEEN 1 AND 12),
    screens INTEGER NOT NULL DEFAULT 1 CHECK (screens BETWEEN 1 AND 4),
    songs INTEGER NOT NULL DEFAULT 0 CHECK (songs BETWEEN 0 AND 100000),
    soundproof INTEGER NOT NULL DEFAULT 0 CHECK (soundproof IN (0, 1)),
    refreshment_cents INTEGER NOT NULL DEFAULT 0 CHECK (refreshment_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (microphones <= capacity)
);
CREATE INDEX karaoke_rooms_kind_status ON karaoke_rooms (kind, status, code);
CREATE TABLE karaoke_bookings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES karaoke_rooms(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    microphones_used INTEGER NOT NULL DEFAULT 1
        CHECK (microphones_used BETWEEN 1 AND 12),
    song_requests INTEGER NOT NULL DEFAULT 0
        CHECK (song_requests BETWEEN 0 AND 100),
    refreshment_packs INTEGER NOT NULL DEFAULT 0 CHECK (refreshment_packs >= 0),
    refreshment_cents INTEGER NOT NULL DEFAULT 0 CHECK (refreshment_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (microphones_used <= guests),
    CHECK (refreshment_packs <= guests)
);
CREATE INDEX karaoke_bookings_room_window
    ON karaoke_bookings (room_id, status, starts_at, ends_at);
CREATE INDEX karaoke_bookings_customer
    ON karaoke_bookings (customer_id, status);
        """,
    ),
    (
        116,
        """
CREATE TABLE yoga_studios (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor', 'rooftop')),
    mats INTEGER NOT NULL DEFAULT 0 CHECK (mats BETWEEN 0 AND 200),
    props INTEGER NOT NULL DEFAULT 0 CHECK (props >= 0 AND props <= capacity),
    heated INTEGER NOT NULL DEFAULT 0 CHECK (heated IN (0, 1)),
    temperature_c INTEGER NOT NULL DEFAULT 21
        CHECK ((heated = 1 AND temperature_c BETWEEN 30 AND 42)
            OR (heated = 0 AND temperature_c BETWEEN 10 AND 29)),
    mat_cents INTEGER NOT NULL DEFAULT 0 CHECK (mat_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX yoga_studios_kind_status ON yoga_studios (kind, status, code);
CREATE TABLE yoga_bookings (
    id INTEGER PRIMARY KEY,
    studio_id INTEGER NOT NULL REFERENCES yoga_studios(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    style TEXT NOT NULL DEFAULT 'hatha'
        CHECK (style IN ('hatha', 'vinyasa', 'yin', 'restorative', 'hot', 'prenatal')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    instructor TEXT NOT NULL DEFAULT '',
    mats_used INTEGER NOT NULL DEFAULT 0
        CHECK (mats_used >= 0 AND mats_used <= guests),
    props_used INTEGER NOT NULL DEFAULT 0
        CHECK (props_used >= 0 AND props_used <= guests),
    mat_cents INTEGER NOT NULL DEFAULT 0 CHECK (mat_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX yoga_bookings_studio_window
    ON yoga_bookings (studio_id, status, starts_at, ends_at);
CREATE INDEX yoga_bookings_customer
    ON yoga_bookings (customer_id, status);
        """,
    ),
    (
        117,
        """
CREATE TABLE battery_lockers (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    location TEXT NOT NULL,
    connector TEXT NOT NULL
        CHECK (connector IN ('usb_c', 'barrel', 'xt60', 'anderson', 'mains')),
    max_watts INTEGER NOT NULL CHECK (max_watts BETWEEN 1 AND 10000),
    max_battery_wh INTEGER NOT NULL
        CHECK (max_battery_wh BETWEEN 1 AND 100000),
    session_cents INTEGER NOT NULL CHECK (session_cents >= 0),
    energy_cents_per_kwh INTEGER NOT NULL CHECK (energy_cents_per_kwh >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX battery_lockers_connector_status
    ON battery_lockers (connector, status, code);
CREATE TABLE battery_sessions (
    id INTEGER PRIMARY KEY,
    locker_id INTEGER NOT NULL REFERENCES battery_lockers(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    battery_serial TEXT NOT NULL,
    connector TEXT NOT NULL
        CHECK (connector IN ('usb_c', 'barrel', 'xt60', 'anderson', 'mains')),
    battery_wh INTEGER NOT NULL CHECK (battery_wh BETWEEN 1 AND 100000),
    start_percent INTEGER NOT NULL CHECK (start_percent BETWEEN 0 AND 100),
    target_percent INTEGER NOT NULL
        CHECK (target_percent BETWEEN 0 AND 100 AND target_percent > start_percent),
    estimated_wh INTEGER NOT NULL CHECK (estimated_wh > 0),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'charging', 'completed', 'cancelled')),
    session_cents INTEGER NOT NULL CHECK (session_cents >= 0),
    energy_cents_per_kwh INTEGER NOT NULL CHECK (energy_cents_per_kwh >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    actual_wh INTEGER CHECK (actual_wh >= 0 AND actual_wh <= battery_wh),
    final_percent INTEGER
        CHECK (final_percent BETWEEN 0 AND 100 AND final_percent >= start_percent),
    energy_cents INTEGER CHECK (energy_cents >= 0),
    total_cents INTEGER CHECK (total_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((status = 'completed') = (actual_wh IS NOT NULL)),
    CHECK ((status = 'completed') = (final_percent IS NOT NULL)),
    CHECK ((status = 'completed') = (energy_cents IS NOT NULL)),
    CHECK ((status = 'completed') = (total_cents IS NOT NULL)),
    CHECK (total_cents IS NULL OR total_cents = session_cents + energy_cents)
);
CREATE INDEX battery_sessions_locker_window
    ON battery_sessions (locker_id, status, starts_at, ends_at);
CREATE INDEX battery_sessions_serial_window
    ON battery_sessions (battery_serial, status, starts_at, ends_at);
CREATE INDEX battery_sessions_customer
    ON battery_sessions (customer_id, status);
CREATE TABLE battery_readings (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES battery_sessions(id),
    recorded_at TEXT NOT NULL,
    percent INTEGER NOT NULL CHECK (percent BETWEEN 0 AND 100),
    temperature_c_x10 INTEGER NOT NULL
        CHECK (temperature_c_x10 BETWEEN -200 AND 800),
    voltage_mv INTEGER NOT NULL DEFAULT 0
        CHECK (voltage_mv BETWEEN 0 AND 100000),
    alert INTEGER NOT NULL DEFAULT 0 CHECK (alert IN (0, 1)),
    created_at TEXT NOT NULL,
    UNIQUE (session_id, recorded_at)
);
CREATE INDEX battery_readings_session
    ON battery_readings (session_id, recorded_at);
CREATE INDEX battery_readings_alert ON battery_readings (alert, recorded_at);
        """,
    ),
)
