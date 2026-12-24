"""Append-only migrations 164 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_24: tuple[tuple[int, str], ...] = (
    (
        164,
        """
CREATE TABLE ice_stock_lanes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    lane_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (lane_size IN ('championship', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('natural-ice', 'artificial-ice',
            'synthetic-ice', 'asphalt')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 1800 AND 3400),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 200 AND 400),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 500 AND 1500),
    targets INTEGER NOT NULL DEFAULT 2 CHECK (targets IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 1000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    target_markings INTEGER NOT NULL DEFAULT 0
        CHECK (target_markings IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    stocks_available INTEGER NOT NULL DEFAULT 0
        CHECK (stocks_available BETWEEN 0 AND 36),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    measuring_kits INTEGER NOT NULL DEFAULT 0
        CHECK (measuring_kits BETWEEN 0 AND 4),
    stock_cents INTEGER NOT NULL DEFAULT 0 CHECK (stock_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    measuring_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (measuring_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface NOT IN ('synthetic-ice', 'asphalt')
        OR lane_size != 'championship'),
    CHECK (surface != 'asphalt' OR resurfacer = 0),
    CHECK ((lane_size = 'championship' AND capacity BETWEEN 16 AND 24
            AND length_cm BETWEEN 3000 AND 3400
            AND width_cm BETWEEN 300 AND 400 AND targets = 2
            AND boards = 1)
        OR (lane_size = 'standard' AND capacity BETWEEN 12 AND 16
            AND length_cm BETWEEN 2600 AND 2900
            AND width_cm BETWEEN 250 AND 290 AND targets = 2
            AND boards = 1)
        OR (lane_size = 'training' AND capacity BETWEEN 6 AND 12
            AND length_cm BETWEEN 1800 AND 2500
            AND width_cm BETWEEN 200 AND 240)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 500 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0))
);
CREATE INDEX ice_stock_lanes_kind_status
    ON ice_stock_lanes (kind, status, code);
CREATE TABLE ice_stock_bookings (
    id INTEGER PRIMARY KEY,
    lane_id INTEGER NOT NULL REFERENCES ice_stock_lanes(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 24),
    format TEXT NOT NULL DEFAULT 'team-game'
        CHECK (format IN ('team-game', 'duo-game', 'target-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching',
            'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced',
            'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    second_referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    game_ends INTEGER NOT NULL DEFAULT 6 CHECK (game_ends BETWEEN 1 AND 6),
    end_minutes INTEGER NOT NULL DEFAULT 12
        CHECK (end_minutes IN (8, 10, 12, 15)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 10)),
    tiebreak_end INTEGER NOT NULL DEFAULT 0
        CHECK (tiebreak_end IN (0, 1)),
    throwing_distance_cm INTEGER NOT NULL DEFAULT 2450
        CHECK (throwing_distance_cm IN (1500, 2000, 2450)),
    lane_prepared INTEGER NOT NULL DEFAULT 0
        CHECK (lane_prepared IN (0, 1)),
    targets_used INTEGER NOT NULL DEFAULT 2
        CHECK (targets_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    stocks_used INTEGER NOT NULL DEFAULT 0
        CHECK (stocks_used >= 0 AND stocks_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    measuring_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (measuring_kits_used BETWEEN 0 AND 4),
    stock_cents INTEGER NOT NULL DEFAULT 0 CHECK (stock_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    measuring_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (measuring_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'team-game' AND guests >= 8 AND targets_used = 2)
        OR (format = 'duo-game' AND guests >= 4 AND targets_used = 2
            AND end_minutes <= 10 AND throwing_distance_cm <= 2000)
        OR (format = 'target-practice' AND guests >= 1
            AND targets_used = 1 AND end_minutes <= 8)),
    CHECK (format != 'target-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (second_referee != '' AND level != 'beginner')),
    CHECK (second_referee = '' OR second_referee != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 8 AND youngest_age < 18
            AND end_minutes <= 10 AND throwing_distance_cm <= 2000)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 8),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (end_minutes <= 8 AND throwing_distance_cm = 1500)),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (game_ends = 6 AND lane_prepared = 1
            AND measuring_kits_used >= 1 AND stocks_used >= guests
            AND shoes_used >= guests)),
    CHECK (format != 'team-game'
        OR purpose NOT IN ('match', 'tournament')
        OR (end_minutes >= 12 AND throwing_distance_cm = 2450)),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (tiebreak_end = 0
        OR (purpose = 'tournament' AND extra_time_minutes > 0))
);
CREATE INDEX ice_stock_bookings_lane_window
    ON ice_stock_bookings (lane_id, status, starts_at, ends_at);
CREATE INDEX ice_stock_bookings_customer
    ON ice_stock_bookings (customer_id, status);
        """,
    ),
    (
        165,
        """
CREATE TABLE speed_skating_ovals (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    oval_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (oval_size IN ('championship', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('artificial-ice', 'natural-ice',
            'synthetic-ice')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 8000 AND 16000),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 3000 AND 7000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 800 AND 2000),
    lanes INTEGER NOT NULL DEFAULT 2 CHECK (lanes BETWEEN 1 AND 3),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 5000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    timing_system INTEGER NOT NULL DEFAULT 0
        CHECK (timing_system IN (0, 1)),
    photo_finish INTEGER NOT NULL DEFAULT 0
        CHECK (photo_finish IN (0, 1)),
    safety_padding INTEGER NOT NULL DEFAULT 0
        CHECK (safety_padding IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    skate_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (skate_pairs >= 0 AND skate_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    suit_sets INTEGER NOT NULL DEFAULT 0
        CHECK (suit_sets >= 0 AND suit_sets <= capacity),
    timing_chips INTEGER NOT NULL DEFAULT 0
        CHECK (timing_chips BETWEEN 0 AND 96),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    chip_cents INTEGER NOT NULL DEFAULT 0 CHECK (chip_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR oval_size != 'championship'),
    CHECK ((oval_size = 'championship' AND capacity BETWEEN 24 AND 48
            AND length_cm BETWEEN 14500 AND 16000
            AND width_cm BETWEEN 5500 AND 7000
            AND lanes BETWEEN 2 AND 3)
        OR (oval_size = 'standard' AND capacity BETWEEN 16 AND 36
            AND length_cm BETWEEN 12000 AND 14400
            AND width_cm BETWEEN 4500 AND 5400
            AND lanes BETWEEN 2 AND 3)
        OR (oval_size = 'training' AND capacity BETWEEN 8 AND 24
            AND length_cm BETWEEN 8000 AND 11900
            AND width_cm BETWEEN 3000 AND 4400
            AND lanes BETWEEN 1 AND 2)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 800 AND 2000
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (photo_finish = 0 OR timing_system = 1)
);
CREATE INDEX speed_skating_ovals_kind_status
    ON speed_skating_ovals (kind, status, code);
CREATE TABLE speed_skating_bookings (
    id INTEGER PRIMARY KEY,
    oval_id INTEGER NOT NULL REFERENCES speed_skating_ovals(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 48),
    format TEXT NOT NULL DEFAULT 'long-track'
        CHECK (format IN ('long-track', 'short-track', 'mass-start',
            'team-pursuit', 'technique-practice')),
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
    timekeeper TEXT NOT NULL DEFAULT '',
    starter TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    distance_m INTEGER NOT NULL DEFAULT 1500
        CHECK (distance_m IN (500, 1000, 1500, 1600, 2400, 3000,
            3200, 5000, 10000)),
    heats INTEGER NOT NULL DEFAULT 1 CHECK (heats BETWEEN 1 AND 24),
    lanes_used INTEGER NOT NULL DEFAULT 2
        CHECK (lanes_used BETWEEN 1 AND 3),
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
    chips_used INTEGER NOT NULL DEFAULT 0
        CHECK (chips_used >= 0 AND chips_used <= guests),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    suit_cents INTEGER NOT NULL DEFAULT 0 CHECK (suit_cents >= 0),
    chip_cents INTEGER NOT NULL DEFAULT 0 CHECK (chip_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'long-track' AND guests >= 2 AND lanes_used = 2
            AND distance_m IN (500, 1000, 1500, 3000, 5000, 10000))
        OR (format = 'short-track' AND guests >= 4 AND lanes_used = 1
            AND distance_m IN (500, 1000, 1500, 3000))
        OR (format = 'mass-start' AND guests >= 6 AND lanes_used = 2
            AND distance_m = 1600 AND heats = 1)
        OR (format = 'team-pursuit' AND guests >= 6 AND lanes_used = 2
            AND distance_m IN (2400, 3200))
        OR (format = 'technique-practice' AND guests >= 1
            AND distance_m IN (500, 1000, 1500, 3000, 5000))),
    CHECK (format != 'technique-practice'
        OR purpose NOT IN ('race', 'championship')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (referee != '' AND timekeeper != '')),
    CHECK (purpose != 'championship'
        OR (starter != '' AND level != 'beginner')),
    CHECK (referee = '' OR timekeeper = '' OR referee != timekeeper),
    CHECK (referee = '' OR starter = '' OR referee != starter),
    CHECK (timekeeper = '' OR starter = '' OR timekeeper != starter),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18
            AND distance_m <= 3000)),
    CHECK (division NOT IN ('women', 'masters')
        OR distance_m <= 5000),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR distance_m <= 1000),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR distance_m <= 1500),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('race', 'championship')
        OR (ice_resurfaced = 1 AND skates_used >= guests
            AND helmets_used >= guests AND gloves_used >= guests
            AND chips_used >= guests)),
    CHECK (purpose != 'championship' OR suits_used >= guests),
    CHECK (purpose NOT IN ('race', 'championship')
        OR format != 'long-track' OR heats * 2 >= guests),
    CHECK (purpose NOT IN ('race', 'championship')
        OR format NOT IN ('short-track', 'team-pursuit')
        OR heats * 6 >= guests)
);
CREATE INDEX speed_skating_bookings_oval_window
    ON speed_skating_bookings (oval_id, status, starts_at, ends_at);
CREATE INDEX speed_skating_bookings_customer
    ON speed_skating_bookings (customer_id, status);
        """,
    ),
)
