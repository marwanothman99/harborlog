"""Append-only migrations 168 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_26: tuple[tuple[int, str], ...] = (
    (
        168,
        """
CREATE TABLE short_track_rinks (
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
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 3500 AND 6100),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1800 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 500 AND 1500),
    track_m INTEGER NOT NULL DEFAULT 111 CHECK (track_m BETWEEN 85 AND 111),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 3000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    timing_system INTEGER NOT NULL DEFAULT 0
        CHECK (timing_system IN (0, 1)),
    photo_finish INTEGER NOT NULL DEFAULT 0
        CHECK (photo_finish IN (0, 1)),
    safety_mats INTEGER NOT NULL DEFAULT 0 CHECK (safety_mats IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    skate_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (skate_pairs >= 0 AND skate_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    suit_sets INTEGER NOT NULL DEFAULT 0
        CHECK (suit_sets >= 0 AND suit_sets <= capacity),
    neck_guard_sets INTEGER NOT NULL DEFAULT 0
        CHECK (neck_guard_sets >= 0 AND neck_guard_sets <= capacity),
    timing_chips INTEGER NOT NULL DEFAULT 0
        CHECK (timing_chips BETWEEN 0 AND 72),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    neck_guard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (neck_guard_cents >= 0),
    chip_cents INTEGER NOT NULL DEFAULT 0 CHECK (chip_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR rink_size != 'championship'),
    CHECK ((rink_size = 'championship' AND capacity BETWEEN 24 AND 36
            AND length_cm BETWEEN 5800 AND 6100
            AND width_cm BETWEEN 2800 AND 3000
            AND track_m = 111)
        OR (rink_size = 'standard' AND capacity BETWEEN 16 AND 28
            AND length_cm BETWEEN 5000 AND 5700
            AND width_cm BETWEEN 2400 AND 2700
            AND track_m BETWEEN 100 AND 111)
        OR (rink_size = 'training' AND capacity BETWEEN 8 AND 20
            AND length_cm BETWEEN 3500 AND 4900
            AND width_cm BETWEEN 1800 AND 2300
            AND track_m BETWEEN 85 AND 100)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 500 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (photo_finish = 0 OR timing_system = 1)
);
CREATE INDEX short_track_rinks_kind_status
    ON short_track_rinks (kind, status, code);
CREATE TABLE short_track_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES short_track_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 36),
    format TEXT NOT NULL DEFAULT 'individual'
        CHECK (format IN ('individual', 'relay', 'mixed-relay',
            'technique-practice')),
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
    timekeeper TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    distance_m INTEGER NOT NULL DEFAULT 1000
        CHECK (distance_m IN (500, 1000, 1500, 2000, 3000, 5000)),
    heats INTEGER NOT NULL DEFAULT 1 CHECK (heats BETWEEN 1 AND 24),
    ice_resurfaced INTEGER NOT NULL DEFAULT 0
        CHECK (ice_resurfaced IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    skates_used INTEGER NOT NULL DEFAULT 0
        CHECK (skates_used >= 0 AND skates_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    suits_used INTEGER NOT NULL DEFAULT 0
        CHECK (suits_used >= 0 AND suits_used <= guests),
    neck_guards_used INTEGER NOT NULL DEFAULT 0
        CHECK (neck_guards_used >= 0 AND neck_guards_used <= guests),
    chips_used INTEGER NOT NULL DEFAULT 0
        CHECK (chips_used >= 0 AND chips_used <= guests),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    neck_guard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (neck_guard_cents >= 0),
    chip_cents INTEGER NOT NULL DEFAULT 0 CHECK (chip_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'individual' AND guests >= 4
            AND distance_m IN (500, 1000, 1500, 3000))
        OR (format = 'relay' AND guests >= 8
            AND distance_m IN (3000, 5000))
        OR (format = 'mixed-relay' AND guests >= 8
            AND distance_m = 2000 AND division = 'mixed')
        OR (format = 'technique-practice' AND guests >= 1
            AND distance_m IN (500, 1000, 1500))),
    CHECK (format != 'technique-practice'
        OR purpose NOT IN ('race', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (referee != '' AND starter != '')),
    CHECK (purpose != 'championship'
        OR (timekeeper != '' AND level != 'beginner')),
    CHECK (referee = '' OR starter = '' OR referee != starter),
    CHECK (referee = '' OR timekeeper = '' OR referee != timekeeper),
    CHECK (starter = '' OR timekeeper = '' OR starter != timekeeper),
    CHECK (format != 'relay' OR division != 'women' OR distance_m = 3000),
    CHECK (format != 'relay' OR division != 'men' OR distance_m = 5000),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18
            AND distance_m <= 1500)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR distance_m <= 500),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR distance_m <= 1000),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (ice_resurfaced = 1 AND skates_used >= guests
            AND helmets_used >= guests AND gloves_used >= guests
            AND neck_guards_used >= guests AND chips_used >= guests)),
    CHECK (purpose != 'championship' OR suits_used >= guests),
    CHECK (purpose NOT IN ('race', 'championship')
        OR format != 'individual' OR heats * 6 >= guests),
    CHECK (purpose NOT IN ('race', 'championship')
        OR format NOT IN ('relay', 'mixed-relay')
        OR heats * 8 >= guests)
);
CREATE INDEX short_track_bookings_rink_window
    ON short_track_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX short_track_bookings_customer
    ON short_track_bookings (customer_id, status);
        """,
    ),
    (
        169,
        """
CREATE TABLE figure_skating_rinks (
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
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 3600 AND 6100),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1800 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 5000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    music_system INTEGER NOT NULL DEFAULT 0
        CHECK (music_system IN (0, 1)),
    judging_stand INTEGER NOT NULL DEFAULT 0
        CHECK (judging_stand IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    skate_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (skate_pairs >= 0 AND skate_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    costume_sets INTEGER NOT NULL DEFAULT 0
        CHECK (costume_sets >= 0 AND costume_sets <= capacity),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    costume_cents INTEGER NOT NULL DEFAULT 0 CHECK (costume_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR rink_size != 'championship'),
    CHECK ((rink_size = 'championship' AND capacity BETWEEN 24 AND 40
            AND length_cm BETWEEN 5800 AND 6100
            AND width_cm BETWEEN 2800 AND 3000 AND boards = 1)
        OR (rink_size = 'standard' AND capacity BETWEEN 16 AND 32
            AND length_cm BETWEEN 5000 AND 5700
            AND width_cm BETWEEN 2400 AND 2700 AND boards = 1)
        OR (rink_size = 'training' AND capacity BETWEEN 8 AND 20
            AND length_cm BETWEEN 3600 AND 4900
            AND width_cm BETWEEN 1800 AND 2300)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (judging_stand = 0 OR music_system = 1)
);
CREATE INDEX figure_skating_rinks_kind_status
    ON figure_skating_rinks (kind, status, code);
CREATE TABLE figure_skating_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES figure_skating_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 24),
    format TEXT NOT NULL DEFAULT 'singles'
        CHECK (format IN ('singles', 'pairs', 'ice-dance',
            'synchronized', 'technique-practice')),
    purpose TEXT NOT NULL DEFAULT 'competition'
        CHECK (purpose IN ('competition', 'practice', 'coaching',
            'championship')),
    division TEXT NOT NULL DEFAULT 'women'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    judge TEXT NOT NULL DEFAULT '',
    technical_specialist TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    segment TEXT NOT NULL DEFAULT 'free-skate'
        CHECK (segment IN ('short-program', 'free-skate',
            'rhythm-dance', 'free-dance', 'exhibition')),
    routines INTEGER NOT NULL DEFAULT 1
        CHECK (routines BETWEEN 1 AND 24),
    program_minutes INTEGER NOT NULL DEFAULT 4
        CHECK (program_minutes BETWEEN 2 AND 5),
    ice_resurfaced INTEGER NOT NULL DEFAULT 0
        CHECK (ice_resurfaced IN (0, 1)),
    music_cleared INTEGER NOT NULL DEFAULT 0
        CHECK (music_cleared IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 15),
    skates_used INTEGER NOT NULL DEFAULT 0
        CHECK (skates_used >= 0 AND skates_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    costumes_used INTEGER NOT NULL DEFAULT 0
        CHECK (costumes_used >= 0 AND costumes_used <= guests),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    costume_cents INTEGER NOT NULL DEFAULT 0 CHECK (costume_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'singles' AND guests BETWEEN 1 AND 24)
        OR (format IN ('pairs', 'ice-dance')
            AND guests BETWEEN 2 AND 24 AND guests % 2 = 0
            AND division IN ('mixed', 'junior', 'masters'))
        OR (format = 'synchronized' AND guests BETWEEN 8 AND 20
            AND division != 'men' AND routines <= 2)
        OR (format = 'technique-practice'
            AND guests BETWEEN 1 AND 24)),
    CHECK (format != 'technique-practice'
        OR purpose NOT IN ('competition', 'championship')),
    CHECK ((format = 'ice-dance'
            AND segment IN ('rhythm-dance', 'free-dance', 'exhibition'))
        OR (format != 'ice-dance'
            AND segment IN ('short-program', 'free-skate', 'exhibition'))),
    CHECK (segment != 'exhibition'
        OR purpose NOT IN ('competition', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR (referee != '' AND judge != '' AND music_cleared = 1
            AND ice_resurfaced = 1 AND skates_used >= guests
            AND costumes_used >= guests)),
    CHECK (purpose != 'championship'
        OR (technical_specialist != '' AND level != 'beginner')),
    CHECK (referee = '' OR judge = '' OR referee != judge),
    CHECK (referee = '' OR technical_specialist = ''
        OR referee != technical_specialist),
    CHECK (judge = '' OR technical_specialist = ''
        OR judge != technical_specialist),
    CHECK (division != 'junior'
        OR (youngest_age >= 5 AND youngest_age < 18
            AND program_minutes <= 4)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 5),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR helmets_used >= guests),
    CHECK (segment NOT IN ('short-program', 'rhythm-dance')
        OR program_minutes <= 3),
    CHECK (segment NOT IN ('free-skate', 'free-dance')
        OR program_minutes >= 3),
    CHECK (segment != 'exhibition' OR program_minutes <= 4),
    CHECK (format != 'synchronized' OR segment != 'free-skate'
        OR program_minutes >= 4),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR segment NOT IN ('free-skate', 'free-dance')
        OR division = 'junior' OR format = 'synchronized'
        OR program_minutes = 4),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR format != 'singles' OR routines >= guests),
    CHECK (purpose NOT IN ('competition', 'championship')
        OR format NOT IN ('pairs', 'ice-dance')
        OR routines * 2 >= guests)
);
CREATE INDEX figure_skating_bookings_rink_window
    ON figure_skating_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX figure_skating_bookings_customer
    ON figure_skating_bookings (customer_id, status);
        """,
    ),
)
