"""Append-only migrations 166 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_25: tuple[tuple[int, str], ...] = (
    (
        166,
        """
CREATE TABLE synchronized_skating_rinks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    rink_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (rink_size IN ('championship', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('artificial-ice', 'natural-ice',
            'synthetic-ice')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 3000 AND 6100),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1500 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 3000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    music_system INTEGER NOT NULL DEFAULT 0
        CHECK (music_system IN (0, 1)),
    judges_stand INTEGER NOT NULL DEFAULT 0
        CHECK (judges_stand IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    skate_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (skate_pairs >= 0 AND skate_pairs <= capacity),
    costume_sets INTEGER NOT NULL DEFAULT 0
        CHECK (costume_sets >= 0 AND costume_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    costume_cents INTEGER NOT NULL DEFAULT 0 CHECK (costume_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR rink_size != 'championship'),
    CHECK ((rink_size = 'championship' AND capacity BETWEEN 24 AND 32
            AND length_cm BETWEEN 5600 AND 6100
            AND width_cm BETWEEN 2600 AND 3000)
        OR (rink_size = 'standard' AND capacity BETWEEN 16 AND 24
            AND length_cm BETWEEN 4500 AND 5500
            AND width_cm BETWEEN 2200 AND 2500)
        OR (rink_size = 'training' AND capacity BETWEEN 8 AND 16
            AND length_cm BETWEEN 3000 AND 4400
            AND width_cm BETWEEN 1500 AND 2100)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (judges_stand = 0 OR music_system = 1)
);
CREATE INDEX synchronized_skating_rinks_kind_status
    ON synchronized_skating_rinks (kind, status, code);
CREATE TABLE synchronized_skating_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES synchronized_skating_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 4 AND 24),
    format TEXT NOT NULL DEFAULT 'free-skate'
        CHECK (format IN ('free-skate', 'short-program', 'exhibition',
            'elements-practice')),
    purpose TEXT NOT NULL DEFAULT 'competition'
        CHECK (purpose IN ('competition', 'practice', 'coaching',
            'championship')),
    division TEXT NOT NULL DEFAULT 'senior'
        CHECK (division IN ('senior', 'junior', 'novice', 'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    technical_controller TEXT NOT NULL DEFAULT '',
    music_operator TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    elements INTEGER NOT NULL DEFAULT 10
        CHECK (elements BETWEEN 1 AND 12),
    lifts INTEGER NOT NULL DEFAULT 0 CHECK (lifts BETWEEN 0 AND 4),
    program_minutes INTEGER NOT NULL DEFAULT 4
        CHECK (program_minutes BETWEEN 1 AND 5),
    program_runs INTEGER NOT NULL DEFAULT 1
        CHECK (program_runs BETWEEN 1 AND 12),
    music_declared INTEGER NOT NULL DEFAULT 0
        CHECK (music_declared IN (0, 1)),
    ice_resurfaced INTEGER NOT NULL DEFAULT 0
        CHECK (ice_resurfaced IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 15),
    skates_used INTEGER NOT NULL DEFAULT 0
        CHECK (skates_used >= 0 AND skates_used <= guests),
    costumes_used INTEGER NOT NULL DEFAULT 0
        CHECK (costumes_used >= 0 AND costumes_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    costume_cents INTEGER NOT NULL DEFAULT 0 CHECK (costume_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'free-skate' AND guests BETWEEN 12 AND 16
            AND elements BETWEEN 8 AND 12
            AND program_minutes BETWEEN 4 AND 5)
        OR (format = 'short-program' AND guests BETWEEN 12 AND 16
            AND elements BETWEEN 5 AND 7
            AND program_minutes BETWEEN 2 AND 3 AND lifts = 0)
        OR (format = 'exhibition' AND guests BETWEEN 8 AND 24
            AND elements BETWEEN 1 AND 12
            AND program_minutes BETWEEN 2 AND 5)
        OR (format = 'elements-practice' AND guests BETWEEN 4 AND 24
            AND elements BETWEEN 1 AND 8
            AND program_minutes BETWEEN 1 AND 5 AND lifts = 0)),
    CHECK (format != 'elements-practice'
        OR purpose NOT IN ('competition', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR (referee != '' AND technical_controller != '')),
    CHECK (purpose != 'championship'
        OR (music_operator != '' AND level != 'beginner'
            AND program_runs >= 2)),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR level != 'beginner' OR division = 'novice'),
    CHECK (referee = '' OR technical_controller = ''
        OR referee != technical_controller),
    CHECK (referee = '' OR music_operator = ''
        OR referee != music_operator),
    CHECK (technical_controller = '' OR music_operator = ''
        OR technical_controller != music_operator),
    CHECK (division != 'junior'
        OR (youngest_age >= 8 AND youngest_age < 18)),
    CHECK (division != 'novice' OR youngest_age < 18),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (division != 'senior'
        OR purpose NOT IN ('competition', 'championship')
        OR youngest_age = 0 OR youngest_age >= 15),
    CHECK (youngest_age = 0 OR youngest_age >= 8),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (lifts = 0 OR division IN ('senior', 'junior')),
    CHECK (lifts = 0 OR youngest_age = 0 OR youngest_age >= 13),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR (music_declared = 1 AND ice_resurfaced = 1
            AND skates_used >= guests AND costumes_used >= guests)),
    CHECK (purpose != 'championship' OR gloves_used >= guests)
);
CREATE INDEX synchronized_skating_bookings_rink_window
    ON synchronized_skating_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX synchronized_skating_bookings_customer
    ON synchronized_skating_bookings (customer_id, status);
        """,
    ),
    (
        167,
        """
CREATE TABLE ice_dance_rinks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    rink_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (rink_size IN ('championship', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('artificial-ice', 'natural-ice',
            'synthetic-ice')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 3000 AND 6100),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1500 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 3000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    sound_system INTEGER NOT NULL DEFAULT 0
        CHECK (sound_system IN (0, 1)),
    judges_stand INTEGER NOT NULL DEFAULT 0
        CHECK (judges_stand IN (0, 1)),
    kiss_and_cry INTEGER NOT NULL DEFAULT 0
        CHECK (kiss_and_cry IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    skate_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (skate_pairs >= 0 AND skate_pairs <= capacity),
    costume_sets INTEGER NOT NULL DEFAULT 0
        CHECK (costume_sets >= 0 AND costume_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    costume_cents INTEGER NOT NULL DEFAULT 0 CHECK (costume_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR rink_size != 'championship'),
    CHECK ((rink_size = 'championship' AND capacity BETWEEN 12 AND 24
            AND length_cm BETWEEN 5600 AND 6100
            AND width_cm BETWEEN 2600 AND 3000 AND boards = 1)
        OR (rink_size = 'standard' AND capacity BETWEEN 8 AND 16
            AND length_cm BETWEEN 4500 AND 5500
            AND width_cm BETWEEN 2200 AND 2500 AND boards = 1)
        OR (rink_size = 'training' AND capacity BETWEEN 4 AND 12
            AND length_cm BETWEEN 3000 AND 4400
            AND width_cm BETWEEN 1500 AND 2100)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (kiss_and_cry = 0 OR judges_stand = 1)
);
CREATE INDEX ice_dance_rinks_kind_status
    ON ice_dance_rinks (kind, status, code);
CREATE TABLE ice_dance_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES ice_dance_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 24),
    format TEXT NOT NULL DEFAULT 'free-dance'
        CHECK (format IN ('rhythm-dance', 'free-dance',
            'pattern-dance', 'solo-dance', 'technique-practice')),
    purpose TEXT NOT NULL DEFAULT 'competition'
        CHECK (purpose IN ('competition', 'practice', 'coaching',
            'championship')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('mixed', 'women', 'men', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    technical_controller TEXT NOT NULL DEFAULT '',
    technical_specialist TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    program_minutes INTEGER NOT NULL DEFAULT 4
        CHECK (program_minutes BETWEEN 2 AND 4),
    performances INTEGER NOT NULL DEFAULT 1
        CHECK (performances BETWEEN 1 AND 24),
    lifts INTEGER NOT NULL DEFAULT 0 CHECK (lifts BETWEEN 0 AND 5),
    music_declared INTEGER NOT NULL DEFAULT 0
        CHECK (music_declared IN (0, 1)),
    ice_resurfaced INTEGER NOT NULL DEFAULT 0
        CHECK (ice_resurfaced IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 15),
    skates_used INTEGER NOT NULL DEFAULT 0
        CHECK (skates_used >= 0 AND skates_used <= guests),
    costumes_used INTEGER NOT NULL DEFAULT 0
        CHECK (costumes_used >= 0 AND costumes_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    costume_cents INTEGER NOT NULL DEFAULT 0 CHECK (costume_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'rhythm-dance' AND guests >= 2
            AND guests % 2 = 0 AND program_minutes = 3 AND lifts <= 1)
        OR (format = 'free-dance' AND guests >= 2 AND guests % 2 = 0
            AND program_minutes BETWEEN 3 AND 4 AND lifts <= 3)
        OR (format = 'pattern-dance' AND guests >= 2
            AND guests % 2 = 0 AND program_minutes = 2 AND lifts = 0)
        OR (format = 'solo-dance' AND guests >= 1
            AND program_minutes BETWEEN 2 AND 3 AND lifts = 0)
        OR (format = 'technique-practice' AND guests >= 1
            AND program_minutes BETWEEN 2 AND 4 AND lifts <= 3)),
    CHECK (format NOT IN ('rhythm-dance', 'free-dance',
            'pattern-dance')
        OR division NOT IN ('men', 'women')),
    CHECK (format != 'technique-practice'
        OR purpose NOT IN ('competition', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR (referee != '' AND technical_specialist != '')),
    CHECK (purpose != 'championship'
        OR (technical_controller != '' AND level != 'beginner')),
    CHECK (referee = '' OR technical_specialist = ''
        OR referee != technical_specialist),
    CHECK (referee = '' OR technical_controller = ''
        OR referee != technical_controller),
    CHECK (technical_specialist = '' OR technical_controller = ''
        OR technical_specialist != technical_controller),
    CHECK (division != 'junior'
        OR (youngest_age >= 5 AND youngest_age < 18)),
    CHECK (format != 'free-dance' OR division != 'junior'
        OR program_minutes <= 3),
    CHECK (format != 'free-dance'
        OR purpose NOT IN ('competition', 'championship')
        OR division = 'junior' OR program_minutes = 4),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 5),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR lifts = 0),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR (music_declared = 1 AND ice_resurfaced = 1
            AND skates_used >= guests AND costumes_used >= guests)),
    CHECK (purpose != 'championship' OR gloves_used >= guests),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR format NOT IN ('rhythm-dance', 'free-dance',
            'pattern-dance')
        OR performances * 2 >= guests),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR format != 'solo-dance' OR performances >= guests),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR format != 'rhythm-dance' OR lifts = 1),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR format != 'free-dance' OR lifts >= 2)
);
CREATE INDEX ice_dance_bookings_rink_window
    ON ice_dance_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX ice_dance_bookings_customer
    ON ice_dance_bookings (customer_id, status);
        """,
    ),
)
