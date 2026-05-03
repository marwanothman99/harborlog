"""Append-only migrations 170 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_27: tuple[tuple[int, str], ...] = (
    (
        170,
        """
CREATE TABLE bobsleigh_tracks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'refrigerated'
        CHECK (kind IN ('refrigerated', 'natural')),
    track_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (track_size IN ('championship', 'standard', 'training')),
    length_m INTEGER NOT NULL CHECK (length_m BETWEEN 600 AND 1600),
    curves INTEGER NOT NULL CHECK (curves BETWEEN 6 AND 20),
    drop_m INTEGER NOT NULL CHECK (drop_m BETWEEN 30 AND 160),
    start_houses INTEGER NOT NULL DEFAULT 2
        CHECK (start_houses BETWEEN 1 AND 3),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 8000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 10),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    braking_straight INTEGER NOT NULL DEFAULT 0
        CHECK (braking_straight IN (0, 1)),
    timing_system INTEGER NOT NULL DEFAULT 0
        CHECK (timing_system IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    sleds INTEGER NOT NULL DEFAULT 0
        CHECK (sleds >= 0 AND sleds <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    suit_sets INTEGER NOT NULL DEFAULT 0
        CHECK (suit_sets >= 0 AND suit_sets <= capacity),
    spike_shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (spike_shoe_pairs >= 0 AND spike_shoe_pairs <= capacity),
    sled_cents INTEGER NOT NULL DEFAULT 0 CHECK (sled_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    spike_shoe_cents INTEGER NOT NULL DEFAULT 0
        CHECK (spike_shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (kind != 'natural' OR track_size != 'championship'),
    CHECK ((track_size = 'championship' AND capacity BETWEEN 48 AND 96
            AND length_m BETWEEN 1300 AND 1600
            AND curves BETWEEN 14 AND 20 AND drop_m BETWEEN 100 AND 160
            AND start_houses >= 2 AND braking_straight = 1)
        OR (track_size = 'standard' AND capacity BETWEEN 32 AND 64
            AND length_m BETWEEN 1000 AND 1299
            AND curves BETWEEN 10 AND 15 AND drop_m BETWEEN 70 AND 120
            AND braking_straight = 1)
        OR (track_size = 'training' AND capacity BETWEEN 12 AND 32
            AND length_m BETWEEN 600 AND 999
            AND curves BETWEEN 6 AND 11 AND drop_m BETWEEN 30 AND 80)),
    CHECK (scoreboard = 0 OR timing_system = 1)
);
CREATE INDEX bobsleigh_tracks_kind_status
    ON bobsleigh_tracks (kind, status, code);
CREATE TABLE bobsleigh_bookings (
    id INTEGER PRIMARY KEY,
    track_id INTEGER NOT NULL REFERENCES bobsleigh_tracks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 32),
    format TEXT NOT NULL DEFAULT 'four-man'
        CHECK (format IN ('two-man', 'two-woman', 'four-man',
            'monobob', 'driving-practice')),
    purpose TEXT NOT NULL DEFAULT 'race'
        CHECK (purpose IN ('race', 'practice', 'coaching',
            'championship')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    starter TEXT NOT NULL DEFAULT '',
    jury_president TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    runs INTEGER NOT NULL DEFAULT 2 CHECK (runs BETWEEN 1 AND 8),
    start_position TEXT NOT NULL DEFAULT 'top'
        CHECK (start_position IN ('top', 'middle', 'lower')),
    ice_prepared INTEGER NOT NULL DEFAULT 0
        CHECK (ice_prepared IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    sleds_used INTEGER NOT NULL DEFAULT 0
        CHECK (sleds_used >= 0 AND sleds_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    suits_used INTEGER NOT NULL DEFAULT 0
        CHECK (suits_used >= 0 AND suits_used <= guests),
    spike_shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (spike_shoes_used >= 0 AND spike_shoes_used <= guests),
    sled_cents INTEGER NOT NULL DEFAULT 0 CHECK (sled_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    spike_shoe_cents INTEGER NOT NULL DEFAULT 0
        CHECK (spike_shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format IN ('two-man', 'two-woman')
            AND guests BETWEEN 2 AND 32 AND guests % 2 = 0)
        OR (format = 'four-man' AND guests BETWEEN 4 AND 32
            AND guests % 4 = 0 AND division IN ('men', 'mixed', 'masters'))
        OR (format = 'monobob' AND guests BETWEEN 1 AND 24)
        OR (format = 'driving-practice' AND guests BETWEEN 1 AND 32
            AND runs <= 4)),
    CHECK (format NOT IN ('two-woman', 'monobob')
        OR division IN ('women', 'junior', 'masters')),
    CHECK (format != 'two-man' OR division != 'women'),
    CHECK (format != 'driving-practice'
        OR purpose NOT IN ('race', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (referee != '' AND starter != '' AND ice_prepared = 1
            AND helmets_used >= guests AND gloves_used >= guests
            AND suits_used >= guests AND spike_shoes_used >= guests)),
    CHECK (purpose != 'race' OR runs = 2),
    CHECK (purpose != 'championship'
        OR (jury_president != '' AND level != 'beginner' AND runs = 4
            AND start_position = 'top')),
    CHECK (format != 'four-man' OR purpose NOT IN ('race', 'championship')
        OR start_position = 'top'),
    CHECK (referee = '' OR starter = '' OR referee != starter),
    CHECK (referee = '' OR jury_president = ''
        OR referee != jury_president),
    CHECK (starter = '' OR jury_president = ''
        OR starter != jury_president),
    CHECK (division != 'junior'
        OR (youngest_age >= 14 AND youngest_age < 18
            AND start_position != 'top')),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 14),
    CHECK (youngest_age = 0 OR youngest_age >= 18 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (level != 'beginner' OR start_position != 'top'),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (format = 'monobob' AND sleds_used = guests)
        OR (format IN ('two-man', 'two-woman')
            AND sleds_used * 2 = guests)
        OR (format = 'four-man' AND sleds_used * 4 = guests))
);
CREATE INDEX bobsleigh_bookings_track_window
    ON bobsleigh_bookings (track_id, status, starts_at, ends_at);
CREATE INDEX bobsleigh_bookings_customer
    ON bobsleigh_bookings (customer_id, status);
        """,
    ),
    (
        171,
        """
CREATE TABLE luge_tracks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'refrigerated'
        CHECK (kind IN ('refrigerated', 'natural')),
    track_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (track_size IN ('championship', 'standard', 'training')),
    length_m INTEGER NOT NULL CHECK (length_m BETWEEN 400 AND 1400),
    curves INTEGER NOT NULL CHECK (curves BETWEEN 6 AND 18),
    drop_m INTEGER NOT NULL CHECK (drop_m BETWEEN 25 AND 140),
    start_ramps INTEGER NOT NULL DEFAULT 3
        CHECK (start_ramps BETWEEN 1 AND 3),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 6000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    start_handles INTEGER NOT NULL DEFAULT 0
        CHECK (start_handles IN (0, 1)),
    finish_outrun INTEGER NOT NULL DEFAULT 0
        CHECK (finish_outrun IN (0, 1)),
    timing_system INTEGER NOT NULL DEFAULT 0
        CHECK (timing_system IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    sleds INTEGER NOT NULL DEFAULT 0
        CHECK (sleds >= 0 AND sleds <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    suit_sets INTEGER NOT NULL DEFAULT 0
        CHECK (suit_sets >= 0 AND suit_sets <= capacity),
    boot_sets INTEGER NOT NULL DEFAULT 0
        CHECK (boot_sets >= 0 AND boot_sets <= capacity),
    sled_cents INTEGER NOT NULL DEFAULT 0 CHECK (sled_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (kind != 'natural' OR track_size != 'championship'),
    CHECK ((track_size = 'championship' AND capacity BETWEEN 40 AND 80
            AND length_m BETWEEN 1000 AND 1400
            AND curves BETWEEN 12 AND 18 AND drop_m BETWEEN 90 AND 140
            AND start_ramps = 3 AND start_handles = 1
            AND finish_outrun = 1)
        OR (track_size = 'standard' AND capacity BETWEEN 24 AND 48
            AND length_m BETWEEN 800 AND 1100
            AND curves BETWEEN 10 AND 15 AND drop_m BETWEEN 60 AND 110
            AND start_handles = 1 AND finish_outrun = 1)
        OR (track_size = 'training' AND capacity BETWEEN 10 AND 24
            AND length_m BETWEEN 400 AND 799
            AND curves BETWEEN 6 AND 11 AND drop_m BETWEEN 25 AND 75)),
    CHECK (scoreboard = 0 OR timing_system = 1)
);
CREATE INDEX luge_tracks_kind_status
    ON luge_tracks (kind, status, code);
CREATE TABLE luge_bookings (
    id INTEGER PRIMARY KEY,
    track_id INTEGER NOT NULL REFERENCES luge_tracks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 40),
    format TEXT NOT NULL DEFAULT 'singles'
        CHECK (format IN ('singles', 'doubles', 'team-relay',
            'start-practice')),
    purpose TEXT NOT NULL DEFAULT 'race'
        CHECK (purpose IN ('race', 'practice', 'coaching',
            'championship')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    starter TEXT NOT NULL DEFAULT '',
    technical_delegate TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    runs INTEGER NOT NULL DEFAULT 2 CHECK (runs BETWEEN 1 AND 8),
    start_position TEXT NOT NULL DEFAULT 'mens'
        CHECK (start_position IN ('mens', 'womens-doubles', 'junior')),
    ice_prepared INTEGER NOT NULL DEFAULT 0
        CHECK (ice_prepared IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 15),
    sleds_used INTEGER NOT NULL DEFAULT 0
        CHECK (sleds_used >= 0 AND sleds_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    suits_used INTEGER NOT NULL DEFAULT 0
        CHECK (suits_used >= 0 AND suits_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    sled_cents INTEGER NOT NULL DEFAULT 0 CHECK (sled_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'singles' AND guests BETWEEN 2 AND 40)
        OR (format = 'doubles' AND guests BETWEEN 2 AND 40
            AND guests % 2 = 0)
        OR (format = 'team-relay' AND guests BETWEEN 4 AND 40
            AND guests % 4 = 0 AND division = 'mixed')
        OR (format = 'start-practice' AND guests BETWEEN 1 AND 24
            AND runs <= 6)),
    CHECK (format != 'start-practice'
        OR purpose NOT IN ('race', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (referee != '' AND starter != '' AND ice_prepared = 1
            AND runs = 2 AND helmets_used >= guests
            AND gloves_used >= guests AND suits_used >= guests
            AND boots_used >= guests)),
    CHECK (purpose != 'championship'
        OR (technical_delegate != '' AND level != 'beginner'
            AND start_position != 'junior')),
    CHECK (referee = '' OR starter = '' OR referee != starter),
    CHECK (referee = '' OR technical_delegate = ''
        OR referee != technical_delegate),
    CHECK (starter = '' OR technical_delegate = ''
        OR starter != technical_delegate),
    CHECK (division != 'junior'
        OR (youngest_age >= 12 AND youngest_age < 18
            AND start_position = 'junior')),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 12),
    CHECK (youngest_age = 0 OR youngest_age >= 16 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 16
        OR helmets_used >= guests),
    CHECK (level != 'beginner' OR start_position = 'junior'),
    CHECK (purpose NOT IN ('race', 'championship') OR format != 'singles'
        OR division != 'men' OR start_position = 'mens'),
    CHECK (purpose NOT IN ('race', 'championship')
        OR format NOT IN ('singles', 'doubles')
        OR division NOT IN ('women', 'mixed', 'masters')
        OR start_position = 'womens-doubles'),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (format = 'singles' AND sleds_used = guests)
        OR (format = 'doubles' AND sleds_used * 2 = guests)
        OR (format = 'team-relay' AND sleds_used * 4 = guests * 3))
);
CREATE INDEX luge_bookings_track_window
    ON luge_bookings (track_id, status, starts_at, ends_at);
CREATE INDEX luge_bookings_customer
    ON luge_bookings (customer_id, status);
        """,
    ),
    (
        172,
        """
CREATE TABLE skeleton_tracks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'refrigerated'
        CHECK (kind IN ('refrigerated', 'natural')),
    track_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (track_size IN ('championship', 'standard', 'training')),
    length_m INTEGER NOT NULL CHECK (length_m BETWEEN 500 AND 1650),
    curves INTEGER NOT NULL CHECK (curves BETWEEN 7 AND 21),
    drop_m INTEGER NOT NULL CHECK (drop_m BETWEEN 30 AND 150),
    start_houses INTEGER NOT NULL DEFAULT 2
        CHECK (start_houses BETWEEN 1 AND 3),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 7000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 9),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    start_grooves INTEGER NOT NULL DEFAULT 0
        CHECK (start_grooves IN (0, 1)),
    braking_straight INTEGER NOT NULL DEFAULT 0
        CHECK (braking_straight IN (0, 1)),
    timing_system INTEGER NOT NULL DEFAULT 0
        CHECK (timing_system IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    sleds INTEGER NOT NULL DEFAULT 0
        CHECK (sleds >= 0 AND sleds <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    suit_sets INTEGER NOT NULL DEFAULT 0
        CHECK (suit_sets >= 0 AND suit_sets <= capacity),
    shoe_sets INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_sets >= 0 AND shoe_sets <= capacity),
    sled_cents INTEGER NOT NULL DEFAULT 0 CHECK (sled_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (kind != 'natural' OR track_size != 'championship'),
    CHECK ((track_size = 'championship' AND capacity BETWEEN 32 AND 64
            AND length_m BETWEEN 1200 AND 1650
            AND curves BETWEEN 15 AND 21 AND drop_m BETWEEN 100 AND 150
            AND start_houses >= 2 AND start_grooves = 1
            AND braking_straight = 1)
        OR (track_size = 'standard' AND capacity BETWEEN 20 AND 40
            AND length_m BETWEEN 900 AND 1250
            AND curves BETWEEN 12 AND 17 AND drop_m BETWEEN 70 AND 120
            AND start_grooves = 1 AND braking_straight = 1)
        OR (track_size = 'training' AND capacity BETWEEN 8 AND 20
            AND length_m BETWEEN 500 AND 899
            AND curves BETWEEN 7 AND 12 AND drop_m BETWEEN 30 AND 85)),
    CHECK (scoreboard = 0 OR timing_system = 1)
);
CREATE INDEX skeleton_tracks_kind_status
    ON skeleton_tracks (kind, status, code);
CREATE TABLE skeleton_bookings (
    id INTEGER PRIMARY KEY,
    track_id INTEGER NOT NULL REFERENCES skeleton_tracks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 32),
    format TEXT NOT NULL DEFAULT 'singles'
        CHECK (format IN ('singles', 'mixed-team', 'push-practice')),
    purpose TEXT NOT NULL DEFAULT 'race'
        CHECK (purpose IN ('race', 'practice', 'coaching',
            'championship')),
    division TEXT NOT NULL DEFAULT 'women'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    starter TEXT NOT NULL DEFAULT '',
    jury_president TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    runs INTEGER NOT NULL DEFAULT 2 CHECK (runs BETWEEN 1 AND 8),
    start_position TEXT NOT NULL DEFAULT 'top'
        CHECK (start_position IN ('top', 'lower')),
    ice_prepared INTEGER NOT NULL DEFAULT 0
        CHECK (ice_prepared IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    sleds_used INTEGER NOT NULL DEFAULT 0
        CHECK (sleds_used >= 0 AND sleds_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    suits_used INTEGER NOT NULL DEFAULT 0
        CHECK (suits_used >= 0 AND suits_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    sled_cents INTEGER NOT NULL DEFAULT 0 CHECK (sled_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'singles' AND guests BETWEEN 1 AND 32)
        OR (format = 'mixed-team' AND guests BETWEEN 2 AND 32
            AND guests % 2 = 0 AND division = 'mixed')
        OR (format = 'push-practice' AND guests BETWEEN 1 AND 24
            AND runs <= 6)),
    CHECK (format != 'push-practice'
        OR purpose NOT IN ('race', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (referee != '' AND starter != '' AND ice_prepared = 1
            AND sleds_used = guests AND helmets_used >= guests
            AND gloves_used >= guests AND suits_used >= guests
            AND shoes_used >= guests)),
    CHECK (purpose != 'race' OR runs = 2),
    CHECK (purpose != 'championship'
        OR (jury_president != '' AND level != 'beginner' AND runs = 4
            AND start_position = 'top')),
    CHECK (referee = '' OR starter = '' OR referee != starter),
    CHECK (referee = '' OR jury_president = ''
        OR referee != jury_president),
    CHECK (starter = '' OR jury_president = ''
        OR starter != jury_president),
    CHECK (division != 'junior'
        OR (youngest_age >= 14 AND youngest_age < 18
            AND start_position = 'lower')),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 14),
    CHECK (youngest_age = 0 OR youngest_age >= 18 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (level != 'beginner' OR start_position = 'lower')
);
CREATE INDEX skeleton_bookings_track_window
    ON skeleton_bookings (track_id, status, starts_at, ends_at);
CREATE INDEX skeleton_bookings_customer
    ON skeleton_bookings (customer_id, status);
        """,
    ),
    (
        173,
        """
CREATE TABLE ski_jumping_hills (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'snow'
        CHECK (kind IN ('snow', 'matting')),
    hill_size TEXT NOT NULL DEFAULT 'large'
        CHECK (hill_size IN ('flying', 'large', 'normal', 'training')),
    hill_size_m INTEGER NOT NULL CHECK (hill_size_m BETWEEN 20 AND 240),
    k_point_m INTEGER NOT NULL CHECK (k_point_m BETWEEN 15 AND 200),
    inrun_length_m INTEGER NOT NULL
        CHECK (inrun_length_m BETWEEN 30 AND 140),
    outrun_length_m INTEGER NOT NULL
        CHECK (outrun_length_m BETWEEN 30 AND 130),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 30000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 12),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    judge_tower INTEGER NOT NULL DEFAULT 0 CHECK (judge_tower IN (0, 1)),
    wind_measurement INTEGER NOT NULL DEFAULT 0
        CHECK (wind_measurement IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    chairlift INTEGER NOT NULL DEFAULT 0 CHECK (chairlift IN (0, 1)),
    snowmaking INTEGER NOT NULL DEFAULT 0 CHECK (snowmaking IN (0, 1)),
    inrun_refrigeration INTEGER NOT NULL DEFAULT 0
        CHECK (inrun_refrigeration IN (0, 1)),
    ski_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (ski_pairs >= 0 AND ski_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    suit_sets INTEGER NOT NULL DEFAULT 0
        CHECK (suit_sets >= 0 AND suit_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    boot_sets INTEGER NOT NULL DEFAULT 0
        CHECK (boot_sets >= 0 AND boot_sets <= capacity),
    ski_cents INTEGER NOT NULL DEFAULT 0 CHECK (ski_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (k_point_m < hill_size_m),
    CHECK (kind != 'matting' OR hill_size != 'flying'),
    CHECK (snowmaking = 0 OR kind = 'snow'),
    CHECK ((hill_size = 'flying' AND capacity BETWEEN 40 AND 80
            AND hill_size_m BETWEEN 185 AND 240
            AND k_point_m BETWEEN 165 AND 200
            AND inrun_length_m BETWEEN 110 AND 140
            AND outrun_length_m BETWEEN 90 AND 130
            AND judge_tower = 1 AND chairlift = 1
            AND wind_measurement = 1)
        OR (hill_size = 'large' AND capacity BETWEEN 32 AND 64
            AND hill_size_m BETWEEN 110 AND 184
            AND k_point_m BETWEEN 100 AND 130
            AND inrun_length_m BETWEEN 90 AND 115
            AND outrun_length_m BETWEEN 70 AND 105
            AND judge_tower = 1 AND chairlift = 1
            AND wind_measurement = 1)
        OR (hill_size = 'normal' AND capacity BETWEEN 20 AND 48
            AND hill_size_m BETWEEN 85 AND 109
            AND k_point_m BETWEEN 75 AND 100
            AND inrun_length_m BETWEEN 70 AND 95
            AND outrun_length_m BETWEEN 55 AND 85
            AND wind_measurement = 1)
        OR (hill_size = 'training' AND capacity BETWEEN 8 AND 24
            AND hill_size_m BETWEEN 20 AND 84
            AND k_point_m BETWEEN 15 AND 75
            AND inrun_length_m BETWEEN 30 AND 75
            AND outrun_length_m BETWEEN 30 AND 70)),
    CHECK (scoreboard = 0 OR wind_measurement = 1)
);
CREATE INDEX ski_jumping_hills_kind_status
    ON ski_jumping_hills (kind, status, code);
CREATE TABLE ski_jumping_bookings (
    id INTEGER PRIMARY KEY,
    hill_id INTEGER NOT NULL REFERENCES ski_jumping_hills(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 60),
    format TEXT NOT NULL DEFAULT 'individual'
        CHECK (format IN ('individual', 'team', 'mixed-team',
            'technique-practice')),
    purpose TEXT NOT NULL DEFAULT 'competition'
        CHECK (purpose IN ('competition', 'practice', 'coaching',
            'championship')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    judge TEXT NOT NULL DEFAULT '',
    technical_delegate TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    rounds INTEGER NOT NULL DEFAULT 2 CHECK (rounds BETWEEN 1 AND 4),
    gate_number INTEGER NOT NULL DEFAULT 20
        CHECK (gate_number BETWEEN 1 AND 40),
    wind_compensation INTEGER NOT NULL DEFAULT 0
        CHECK (wind_compensation IN (0, 1)),
    inrun_prepared INTEGER NOT NULL DEFAULT 0
        CHECK (inrun_prepared IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    skis_used INTEGER NOT NULL DEFAULT 0
        CHECK (skis_used >= 0 AND skis_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    suits_used INTEGER NOT NULL DEFAULT 0
        CHECK (suits_used >= 0 AND suits_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    ski_cents INTEGER NOT NULL DEFAULT 0 CHECK (ski_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'individual' AND guests BETWEEN 2 AND 60)
        OR (format IN ('team', 'mixed-team')
            AND guests BETWEEN 4 AND 40 AND guests % 4 = 0)
        OR (format = 'technique-practice'
            AND guests BETWEEN 1 AND 32 AND rounds <= 3)),
    CHECK (format != 'mixed-team' OR division = 'mixed'),
    CHECK (format != 'technique-practice'
        OR purpose NOT IN ('competition', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR (referee != '' AND judge != '' AND rounds = 2
            AND wind_compensation = 1 AND inrun_prepared = 1
            AND skis_used >= guests AND helmets_used >= guests
            AND suits_used >= guests AND gloves_used >= guests
            AND boots_used >= guests)),
    CHECK (purpose != 'championship'
        OR (technical_delegate != '' AND level != 'beginner'
            AND gate_number >= 10)),
    CHECK (referee = '' OR judge = '' OR referee != judge),
    CHECK (referee = '' OR technical_delegate = ''
        OR referee != technical_delegate),
    CHECK (judge = '' OR technical_delegate = ''
        OR judge != technical_delegate),
    CHECK (division != 'junior'
        OR (youngest_age >= 10 AND youngest_age < 18
            AND gate_number <= 25)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 10),
    CHECK (youngest_age = 0 OR youngest_age >= 16 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 16
        OR helmets_used >= guests),
    CHECK (level != 'beginner' OR gate_number <= 20)
);
CREATE INDEX ski_jumping_bookings_hill_window
    ON ski_jumping_bookings (hill_id, status, starts_at, ends_at);
CREATE INDEX ski_jumping_bookings_customer
    ON ski_jumping_bookings (customer_id, status);
        """,
    ),
)
