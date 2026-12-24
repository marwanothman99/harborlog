"""Append-only migrations 154 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_19: tuple[tuple[int, str], ...] = (
    (
        154,
        """
CREATE TABLE floorball_rinks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'full'
        CHECK (kind IN ('full', 'small', 'training')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('synthetic', 'parquet', 'sport-court')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 1600 AND 4400),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 800 AND 2200),
    ceiling_cm INTEGER NOT NULL DEFAULT 800
        CHECK (ceiling_cm BETWEEN 500 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    board_height_cm INTEGER NOT NULL DEFAULT 50
        CHECK (board_height_cm = 50),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 1000),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    penalty_benches INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_benches IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 36),
    stick_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stick_sets >= 0 AND stick_sets <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    keeper_kits INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits BETWEEN 0 AND 4),
    eyewear_sets INTEGER NOT NULL DEFAULT 0
        CHECK (eyewear_sets >= 0 AND eyewear_sets <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    eyewear_cents INTEGER NOT NULL DEFAULT 0 CHECK (eyewear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'full' AND capacity BETWEEN 12 AND 30
            AND length_cm BETWEEN 3600 AND 4400
            AND width_cm BETWEEN 1800 AND 2200 AND goals = 2)
        OR (kind = 'small' AND capacity BETWEEN 6 AND 18
            AND length_cm BETWEEN 2400 AND 3000
            AND width_cm BETWEEN 1200 AND 1500 AND goals = 2)
        OR (kind = 'training' AND capacity BETWEEN 4 AND 12
            AND length_cm BETWEEN 1600 AND 2200
            AND width_cm BETWEEN 800 AND 1100
            AND surface != 'parquet'))
);
CREATE INDEX floorball_rinks_kind_status
    ON floorball_rinks (kind, status, code);
CREATE TABLE floorball_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES floorball_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 30),
    format TEXT NOT NULL DEFAULT 'six-a-side'
        CHECK (format IN ('six-a-side', 'three-a-side',
            'skills-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior', 'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    second_referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_type TEXT NOT NULL DEFAULT 'standard'
        CHECK (ball_type IN ('standard', 'soft')),
    periods INTEGER NOT NULL DEFAULT 3 CHECK (periods BETWEEN 1 AND 3),
    period_minutes INTEGER NOT NULL DEFAULT 20
        CHECK (period_minutes IN (10, 15, 20)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5, 10)),
    penalty_shootout INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_shootout IN (0, 1)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    sticks_used INTEGER NOT NULL DEFAULT 0
        CHECK (sticks_used >= 0 AND sticks_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    keeper_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits_used BETWEEN 0 AND 4),
    eyewear_used INTEGER NOT NULL DEFAULT 0
        CHECK (eyewear_used >= 0 AND eyewear_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    eyewear_cents INTEGER NOT NULL DEFAULT 0 CHECK (eyewear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'six-a-side' AND guests >= 12 AND goals_used = 2)
        OR (format = 'three-a-side' AND guests >= 6 AND goals_used = 2
            AND period_minutes <= 15)
        OR (format = 'skills-practice' AND guests >= 1
            AND goals_used = 1 AND keeper_kits_used <= 2)),
    CHECK (format != 'skills-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (second_referee != '' AND level != 'beginner')),
    CHECK (second_referee = '' OR second_referee != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (ball_type = 'soft' AND period_minutes <= 15)),
    CHECK (youngest_age < 12 OR ball_type = 'standard'),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR eyewear_used >= guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (periods = 3 AND balls_used >= 2
            AND keeper_kits_used >= 2 AND sticks_used <= guests - 2)),
    CHECK (format != 'six-a-side'
        OR purpose NOT IN ('match', 'tournament')
        OR (youngest_age BETWEEN 6 AND 11) OR period_minutes = 20),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (penalty_shootout = 0
        OR (purpose = 'tournament' AND extra_time_minutes > 0))
);
CREATE INDEX floorball_bookings_rink_window
    ON floorball_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX floorball_bookings_customer
    ON floorball_bookings (customer_id, status);
        """,
    ),
    (
        155,
        """
CREATE TABLE tchoukball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor', 'beach')),
    court_size TEXT NOT NULL DEFAULT 'full'
        CHECK (court_size IN ('full', 'reduced')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('maple', 'synthetic', 'artificial-grass',
            'acrylic', 'sand')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 2400 AND 4200),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1400 AND 2200),
    ceiling_cm INTEGER NOT NULL DEFAULT 0 CHECK (ceiling_cm >= 0),
    rebound_frames INTEGER NOT NULL DEFAULT 2
        CHECK (rebound_frames IN (1, 2)),
    forbidden_zone_cm INTEGER NOT NULL DEFAULT 300
        CHECK (forbidden_zone_cm IN (200, 250, 300)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 500),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    landing_mats INTEGER NOT NULL DEFAULT 0
        CHECK (landing_mats IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    knee_pads INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pads >= 0 AND knee_pads <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    knee_pad_cents INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pad_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((court_size = 'full' AND capacity BETWEEN 14 AND 28
            AND length_cm BETWEEN 3800 AND 4200
            AND width_cm BETWEEN 1800 AND 2200
            AND rebound_frames = 2)
        OR (court_size = 'reduced' AND capacity BETWEEN 10 AND 20
            AND length_cm BETWEEN 2400 AND 3400
            AND width_cm BETWEEN 1400 AND 1800)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0
            AND surface IN ('maple', 'synthetic'))
        OR (kind = 'outdoor' AND ceiling_cm = 0
            AND surface IN ('synthetic', 'artificial-grass', 'acrylic'))
        OR (kind = 'beach' AND ceiling_cm = 0 AND floodlit = 0
            AND court_size = 'reduced' AND surface = 'sand'))
);
CREATE INDEX tchoukball_courts_kind_status
    ON tchoukball_courts (kind, status, code);
CREATE TABLE tchoukball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES tchoukball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 28),
    format TEXT NOT NULL DEFAULT 'seven-a-side'
        CHECK (format IN ('seven-a-side', 'five-a-side',
            'frame-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching',
            'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('mixed', 'junior', 'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'all-levels', 'advanced')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    second_referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'size-2'
        CHECK (ball_size IN ('size-0', 'size-1', 'size-2')),
    periods INTEGER NOT NULL DEFAULT 3 CHECK (periods BETWEEN 1 AND 3),
    period_minutes INTEGER NOT NULL DEFAULT 15
        CHECK (period_minutes IN (10, 12, 15)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5)),
    frames_used INTEGER NOT NULL DEFAULT 2
        CHECK (frames_used IN (1, 2)),
    max_passes INTEGER NOT NULL DEFAULT 3
        CHECK (max_passes BETWEEN 1 AND 3),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    knee_pads_used INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pads_used >= 0 AND knee_pads_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    knee_pad_cents INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pad_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'seven-a-side' AND guests >= 14
            AND frames_used = 2)
        OR (format = 'five-a-side' AND guests >= 10
            AND frames_used = 2 AND period_minutes <= 12)
        OR (format = 'frame-practice' AND guests >= 1
            AND frames_used = 1)),
    CHECK (format != 'frame-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (second_referee != '' AND level != 'beginner')),
    CHECK (second_referee = '' OR second_referee != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR period_minutes <= 12),
    CHECK ((youngest_age = 0 OR youngest_age >= 12)
        OR (youngest_age < 9 AND ball_size = 'size-0')
        OR (youngest_age >= 9 AND ball_size = 'size-1')),
    CHECK (youngest_age < 12 OR ball_size = 'size-2'),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (periods = 3 AND balls_used >= 2 AND max_passes = 3)),
    CHECK (format != 'seven-a-side'
        OR purpose NOT IN ('match', 'tournament')
        OR period_minutes = 15),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament')
);
CREATE INDEX tchoukball_bookings_court_window
    ON tchoukball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX tchoukball_bookings_customer
    ON tchoukball_bookings (customer_id, status);
        """,
    ),
    (
        156,
        """
CREATE TABLE bandy_rinks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'outdoor'
        CHECK (kind IN ('outdoor', 'indoor', 'rink')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('natural-ice', 'artificial-ice',
            'synthetic-ice')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 4000 AND 11000),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 2500 AND 6500),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    penalty_boxes INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_boxes BETWEEN 0 AND 2),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    goal_nets INTEGER NOT NULL DEFAULT 0 CHECK (goal_nets IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 36),
    stick_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stick_sets >= 0 AND stick_sets <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    skate_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (skate_pairs >= 0 AND skate_pairs <= capacity),
    keeper_kits INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits BETWEEN 0 AND 4),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'outdoor' AND capacity BETWEEN 22 AND 36
            AND length_cm BETWEEN 9500 AND 11000
            AND width_cm BETWEEN 6000 AND 6500 AND goals = 2
            AND ceiling_cm = 0
            AND surface IN ('natural-ice', 'artificial-ice'))
        OR (kind = 'indoor' AND capacity BETWEEN 22 AND 32
            AND length_cm BETWEEN 7500 AND 9400
            AND width_cm BETWEEN 4500 AND 5900 AND goals = 2
            AND ceiling_cm BETWEEN 600 AND 1500 AND floodlit = 0
            AND surface IN ('artificial-ice', 'synthetic-ice'))
        OR (kind = 'rink' AND capacity BETWEEN 12 AND 20
            AND length_cm BETWEEN 4000 AND 6500
            AND width_cm BETWEEN 2500 AND 4400
            AND ceiling_cm = 0 AND boards = 1))
);
CREATE INDEX bandy_rinks_kind_status
    ON bandy_rinks (kind, status, code);
CREATE TABLE bandy_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES bandy_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 36),
    format TEXT NOT NULL DEFAULT 'eleven-a-side'
        CHECK (format IN ('eleven-a-side', 'seven-a-side',
            'rink-bandy', 'skills-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching',
            'tournament')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'all-levels', 'advanced')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    linesman TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves IN (1, 2)),
    half_minutes INTEGER NOT NULL DEFAULT 45
        CHECK (half_minutes IN (20, 25, 30, 35, 40, 45)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 10, 20)),
    penalty_strokes INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_strokes IN (0, 1)),
    sin_bin INTEGER NOT NULL DEFAULT 0 CHECK (sin_bin IN (0, 1)),
    ice_resurfaced INTEGER NOT NULL DEFAULT 0
        CHECK (ice_resurfaced IN (0, 1)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    sticks_used INTEGER NOT NULL DEFAULT 0
        CHECK (sticks_used >= 0 AND sticks_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    skates_used INTEGER NOT NULL DEFAULT 0
        CHECK (skates_used >= 0 AND skates_used <= guests),
    keeper_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits_used BETWEEN 0 AND 4),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'eleven-a-side' AND guests >= 22
            AND goals_used = 2)
        OR (format = 'seven-a-side' AND guests >= 14
            AND goals_used = 2 AND half_minutes <= 30)
        OR (format = 'rink-bandy' AND guests BETWEEN 12 AND 16
            AND goals_used = 2 AND half_minutes <= 30)
        OR (format = 'skills-practice' AND guests >= 1
            AND keeper_kits_used <= 2)),
    CHECK (format != 'skills-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (linesman != '' AND level != 'beginner')),
    CHECK (linesman = '' OR linesman != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 8 AND youngest_age < 18
            AND half_minutes <= 30)),
    CHECK (youngest_age = 0 OR youngest_age >= 8),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR half_minutes <= 25),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (halves = 2 AND balls_used >= 2 AND ice_resurfaced = 1
            AND keeper_kits_used >= 2 AND sticks_used = guests - 2
            AND helmets_used >= guests)),
    CHECK (format != 'eleven-a-side'
        OR purpose NOT IN ('match', 'tournament')
        OR half_minutes >= 40),
    CHECK (division != 'women'
        OR purpose NOT IN ('match', 'tournament')
        OR half_minutes <= 40),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (penalty_strokes = 0
        OR (purpose = 'tournament' AND extra_time_minutes > 0)),
    CHECK (sin_bin = 0 OR purpose IN ('match', 'tournament'))
);
CREATE INDEX bandy_bookings_rink_window
    ON bandy_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX bandy_bookings_customer
    ON bandy_bookings (customer_id, status);
        """,
    ),
)
