"""Append-only migrations 118 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_10: tuple[tuple[int, str], ...] = (
    (
        118,
        """
CREATE TABLE pilates_studios (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('mat', 'reformer', 'mixed')),
    reformers INTEGER NOT NULL DEFAULT 0
        CHECK (reformers >= 0 AND reformers <= capacity),
    chairs INTEGER NOT NULL DEFAULT 0
        CHECK (chairs >= 0 AND chairs <= capacity),
    barrels INTEGER NOT NULL DEFAULT 0
        CHECK (barrels >= 0 AND barrels <= capacity),
    reformer_cents INTEGER NOT NULL DEFAULT 0 CHECK (reformer_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'mat' AND reformers = 0 AND chairs = 0 AND barrels = 0)
        OR (kind = 'reformer' AND reformers >= 1)
        OR (kind = 'mixed' AND reformers >= 1 AND (chairs >= 1 OR barrels >= 1)))
);
CREATE INDEX pilates_studios_kind_status ON pilates_studios (kind, status, code);
CREATE TABLE pilates_bookings (
    id INTEGER PRIMARY KEY,
    studio_id INTEGER NOT NULL REFERENCES pilates_studios(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    focus TEXT NOT NULL DEFAULT 'mat'
        CHECK (focus IN ('mat', 'reformer', 'chair', 'barrel')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    instructor TEXT NOT NULL DEFAULT '',
    reformers_used INTEGER NOT NULL DEFAULT 0
        CHECK (reformers_used >= 0 AND reformers_used <= guests),
    chairs_used INTEGER NOT NULL DEFAULT 0
        CHECK (chairs_used >= 0 AND chairs_used <= guests),
    barrels_used INTEGER NOT NULL DEFAULT 0
        CHECK (barrels_used >= 0 AND barrels_used <= guests),
    reformer_cents INTEGER NOT NULL DEFAULT 0 CHECK (reformer_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((focus = 'mat' AND reformers_used = 0
            AND chairs_used = 0 AND barrels_used = 0)
        OR (focus = 'reformer' AND reformers_used = guests)
        OR (focus = 'chair' AND chairs_used = guests)
        OR (focus = 'barrel' AND barrels_used = guests)),
    CHECK (level != 'advanced' OR instructor != '')
);
CREATE INDEX pilates_bookings_studio_window
    ON pilates_bookings (studio_id, status, starts_at, ends_at);
CREATE INDEX pilates_bookings_customer
    ON pilates_bookings (customer_id, status);
        """,
    ),
    (
        119,
        """
CREATE TABLE escape_rooms (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('mystery', 'horror', 'adventure', 'family')),
    difficulty INTEGER NOT NULL CHECK (difficulty BETWEEN 1 AND 5),
    puzzles INTEGER NOT NULL CHECK (puzzles BETWEEN 1 AND 100),
    duration_minutes INTEGER NOT NULL DEFAULT 60
        CHECK (duration_minutes BETWEEN 30 AND 120),
    min_players INTEGER NOT NULL DEFAULT 2 CHECK (min_players > 0),
    minimum_age INTEGER NOT NULL DEFAULT 0 CHECK (minimum_age BETWEEN 0 AND 21),
    live_actor INTEGER NOT NULL DEFAULT 0 CHECK (live_actor IN (0, 1)),
    hint_cents INTEGER NOT NULL DEFAULT 0 CHECK (hint_cents >= 0),
    photo_cents INTEGER NOT NULL DEFAULT 0 CHECK (photo_cents >= 0),
    actor_cents INTEGER NOT NULL DEFAULT 0 CHECK (actor_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (min_players <= capacity)
);
CREATE INDEX escape_rooms_kind_status ON escape_rooms (kind, status, code);
CREATE TABLE escape_bookings (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES escape_rooms(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    youngest_age INTEGER NOT NULL DEFAULT 0 CHECK (youngest_age BETWEEN 0 AND 120),
    experience TEXT NOT NULL DEFAULT 'first-time'
        CHECK (experience IN ('first-time', 'casual', 'experienced')),
    hints_bought INTEGER NOT NULL DEFAULT 0 CHECK (hints_bought BETWEEN 0 AND 10),
    hint_cents INTEGER NOT NULL DEFAULT 0 CHECK (hint_cents >= 0),
    photo_packs INTEGER NOT NULL DEFAULT 0 CHECK (photo_packs >= 0),
    photo_cents INTEGER NOT NULL DEFAULT 0 CHECK (photo_cents >= 0),
    actor_requested INTEGER NOT NULL DEFAULT 0 CHECK (actor_requested IN (0, 1)),
    actor_cents INTEGER NOT NULL DEFAULT 0 CHECK (actor_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (photo_packs <= guests)
);
CREATE INDEX escape_bookings_room_window
    ON escape_bookings (room_id, status, starts_at, ends_at);
CREATE INDEX escape_bookings_customer
    ON escape_bookings (customer_id, status);
        """,
    ),
    (
        120,
        """
CREATE TABLE hot_tubs (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'acrylic'
        CHECK (kind IN ('cedar', 'acrylic', 'inflatable')),
    jet_seats INTEGER NOT NULL DEFAULT 0
        CHECK (jet_seats >= 0 AND jet_seats <= capacity),
    jets INTEGER NOT NULL DEFAULT 0
        CHECK (jets BETWEEN 0 AND 200 AND jets >= jet_seats),
    volume_litres INTEGER NOT NULL
        CHECK (volume_litres BETWEEN 200 AND 10000
            AND volume_litres >= capacity * 150),
    max_temperature_c INTEGER NOT NULL DEFAULT 38
        CHECK (max_temperature_c BETWEEN 32 AND 40),
    cover TEXT NOT NULL DEFAULT 'hard'
        CHECK (cover IN ('hard', 'soft', 'none')),
    towel_cents INTEGER NOT NULL DEFAULT 0 CHECK (towel_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX hot_tubs_kind_status ON hot_tubs (kind, status, code);
CREATE TABLE hot_tub_bookings (
    id INTEGER PRIMARY KEY,
    tub_id INTEGER NOT NULL REFERENCES hot_tubs(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    youngest_age INTEGER NOT NULL
        CHECK (youngest_age BETWEEN 5 AND 120),
    jets_used INTEGER NOT NULL DEFAULT 0
        CHECK (jets_used >= 0 AND jets_used <= guests),
    towels INTEGER NOT NULL DEFAULT 0
        CHECK (towels >= 0 AND towels <= guests),
    temperature_c INTEGER NOT NULL DEFAULT 38
        CHECK (temperature_c BETWEEN 32 AND 40),
    towel_cents INTEGER NOT NULL DEFAULT 0 CHECK (towel_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX hot_tub_bookings_tub_window
    ON hot_tub_bookings (tub_id, status, starts_at, ends_at);
CREATE INDEX hot_tub_bookings_customer
    ON hot_tub_bookings (customer_id, status);
        """,
    ),
    (
        121,
        """
CREATE TABLE recording_studios (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('live', 'vocal', 'podcast', 'production')),
    input_channels INTEGER NOT NULL CHECK (input_channels BETWEEN 1 AND 64),
    headphone_mixes INTEGER NOT NULL DEFAULT 0
        CHECK (headphone_mixes BETWEEN 0 AND 16),
    isolation_booths INTEGER NOT NULL DEFAULT 0
        CHECK (isolation_booths BETWEEN 0 AND 8),
    engineer_hourly_cents INTEGER NOT NULL DEFAULT 0
        CHECK (engineer_hourly_cents >= 0),
    mix_cents INTEGER NOT NULL DEFAULT 0 CHECK (mix_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (headphone_mixes <= capacity)
);
CREATE INDEX recording_studios_kind_status
    ON recording_studios (kind, status, code);
CREATE TABLE recording_bookings (
    id INTEGER PRIMARY KEY,
    studio_id INTEGER NOT NULL REFERENCES recording_studios(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    purpose TEXT NOT NULL DEFAULT 'tracking'
        CHECK (purpose IN ('tracking', 'overdub', 'mixing', 'mastering', 'podcast')),
    channels_used INTEGER NOT NULL DEFAULT 1
        CHECK (channels_used BETWEEN 1 AND 64),
    mixes_used INTEGER NOT NULL DEFAULT 0
        CHECK (mixes_used >= 0 AND mixes_used <= guests),
    booths_used INTEGER NOT NULL DEFAULT 0
        CHECK (booths_used >= 0 AND booths_used <= guests),
    engineer INTEGER NOT NULL DEFAULT 0 CHECK (engineer IN (0, 1)),
    tracks INTEGER NOT NULL DEFAULT 0 CHECK (tracks BETWEEN 0 AND 50),
    engineer_hourly_cents INTEGER NOT NULL DEFAULT 0
        CHECK (engineer_hourly_cents >= 0),
    mix_cents INTEGER NOT NULL DEFAULT 0 CHECK (mix_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (purpose NOT IN ('mixing', 'mastering')
        OR (engineer = 1 AND tracks >= 1)),
    CHECK (purpose IN ('mixing', 'mastering') OR tracks = 0)
);
CREATE INDEX recording_bookings_studio_window
    ON recording_bookings (studio_id, status, starts_at, ends_at);
CREATE INDEX recording_bookings_customer
    ON recording_bookings (customer_id, status);
        """,
    ),
)
