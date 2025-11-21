"""Append-only migrations 138 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_14: tuple[tuple[int, str], ...] = (
    (
        138,
        """
CREATE TABLE dodgeball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('sprung-wood', 'synthetic', 'acrylic', 'asphalt')),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 500 AND 1200),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 300),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 10),
    knee_pads INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pads >= 0 AND knee_pads <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    knee_pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (knee_pad_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'indoor' AND surface IN ('sprung-wood', 'synthetic')
            AND ceiling_cm BETWEEN 500 AND 1200 AND floodlit = 0)
        OR (kind = 'outdoor' AND surface IN ('acrylic', 'asphalt')
            AND ceiling_cm = 0))
);
CREATE INDEX dodgeball_courts_kind_status
    ON dodgeball_courts (kind, status, code);
CREATE TABLE dodgeball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES dodgeball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'sixes'
        CHECK (format IN ('trios', 'quartets', 'sixes', 'eights')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    ball_type TEXT NOT NULL DEFAULT 'foam'
        CHECK (ball_type IN ('foam', 'cloth', 'rubber')),
    best_of INTEGER NOT NULL DEFAULT 5 CHECK (best_of IN (3, 5, 7)),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 15),
    balls_used INTEGER NOT NULL DEFAULT 5
        CHECK (balls_used BETWEEN 1 AND 10),
    knee_pads_used INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pads_used >= 0 AND knee_pads_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    knee_pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (knee_pad_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'trios' AND guests = 6)
        OR (format = 'quartets' AND guests = 8)
        OR (format = 'sixes' AND guests = 12)
        OR (format = 'eights' AND guests = 16)),
    CHECK (purpose NOT IN ('coaching', 'tournament') OR coach != ''),
    CHECK (purpose != 'tournament'
        OR (referee != '' AND format = 'sixes' AND level != 'beginner')),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (ball_type = 'foam' OR youngest_age = 0 OR youngest_age >= 14),
    CHECK (ball_type = 'foam' OR level != 'beginner'),
    CHECK (purpose NOT IN ('match', 'tournament') OR balls_used >= 3),
    CHECK (format NOT IN ('sixes', 'eights') OR balls_used >= 5)
);
CREATE INDEX dodgeball_bookings_court_window
    ON dodgeball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX dodgeball_bookings_customer
    ON dodgeball_bookings (customer_id, status);
        """,
    ),
    (
        139,
        """
CREATE TABLE pickleball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor')),
    surface TEXT NOT NULL DEFAULT 'acrylic'
        CHECK (surface IN ('synthetic', 'acrylic', 'concrete')),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 500 AND 1200),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 200),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    net_type TEXT NOT NULL DEFAULT 'portable'
        CHECK (net_type IN ('portable', 'permanent')),
    paddle_sets INTEGER NOT NULL DEFAULT 0
        CHECK (paddle_sets BETWEEN 0 AND 4),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs BETWEEN 0 AND 4),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    paddle_cents INTEGER NOT NULL DEFAULT 0 CHECK (paddle_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'indoor' AND surface IN ('synthetic', 'acrylic')
            AND ceiling_cm BETWEEN 500 AND 1200 AND floodlit = 0)
        OR (kind = 'outdoor' AND surface IN ('acrylic', 'concrete')
            AND ceiling_cm = 0))
);
CREATE INDEX pickleball_courts_kind_status
    ON pickleball_courts (kind, status, code);
CREATE TABLE pickleball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES pickleball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'doubles'
        CHECK (format IN ('singles', 'doubles', 'mixed-doubles')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    scoring TEXT NOT NULL DEFAULT 'rally-11'
        CHECK (scoring IN ('rally-11', 'rally-15', 'rally-21')),
    best_of INTEGER NOT NULL DEFAULT 3 CHECK (best_of IN (1, 3, 5)),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_type TEXT NOT NULL DEFAULT 'indoor'
        CHECK (ball_type IN ('indoor', 'outdoor')),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 15),
    paddles_used INTEGER NOT NULL DEFAULT 0
        CHECK (paddles_used >= 0 AND paddles_used <= guests),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 24),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    paddle_cents INTEGER NOT NULL DEFAULT 0 CHECK (paddle_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'singles' AND guests = 2)
        OR (format != 'singles' AND guests = 4)),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (purpose != 'tournament' OR (referee != '' AND level != 'beginner')),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK ((best_of = 1 AND scoring IN ('rally-15', 'rally-21'))
        OR (best_of > 1 AND scoring = 'rally-11')),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != '')
);
CREATE INDEX pickleball_bookings_court_window
    ON pickleball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX pickleball_bookings_customer
    ON pickleball_bookings (customer_id, status);
        """,
    ),
    (
        140,
        """
CREATE TABLE handball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'beach', 'outdoor')),
    court_size TEXT NOT NULL DEFAULT 'full'
        CHECK (court_size IN ('full', 'beach', 'half')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('wood', 'synthetic', 'sand', 'asphalt')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 1900 AND 4200),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 700 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 500),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    suspension_clock INTEGER NOT NULL DEFAULT 0
        CHECK (suspension_clock IN (0, 1)),
    resin_allowed INTEGER NOT NULL DEFAULT 0
        CHECK (resin_allowed IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs >= 0 AND glove_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((court_size = 'full' AND capacity BETWEEN 14 AND 30
            AND length_cm BETWEEN 3800 AND 4200 AND goals = 2)
        OR (court_size = 'beach' AND capacity BETWEEN 8 AND 16
            AND length_cm BETWEEN 2500 AND 2900 AND goals = 2)
        OR (court_size = 'half' AND capacity BETWEEN 8 AND 20
            AND length_cm BETWEEN 1900 AND 2200 AND goals = 1)),
    CHECK ((kind = 'indoor' AND court_size IN ('full', 'half')
            AND ceiling_cm BETWEEN 700 AND 1500 AND floodlit = 0
            AND surface IN ('wood', 'synthetic'))
        OR (kind = 'beach' AND court_size = 'beach' AND surface = 'sand'
            AND ceiling_cm = 0 AND shoe_pairs = 0 AND resin_allowed = 0)
        OR (kind = 'outdoor' AND court_size IN ('full', 'half')
            AND ceiling_cm = 0 AND resin_allowed = 0
            AND surface IN ('synthetic', 'asphalt'))),
    CHECK (suspension_clock = 0 OR scoreboard = 1)
);
CREATE INDEX handball_courts_kind_status
    ON handball_courts (kind, status, code);
CREATE TABLE handball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES handball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 30),
    format TEXT NOT NULL DEFAULT '7v7'
        CHECK (format IN ('7v7', '6v6', 'beach-4v4', 'goalkeeper-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    timekeeper TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'size-3'
        CHECK (ball_size IN ('size-0', 'size-1', 'size-2', 'size-3')),
    periods INTEGER NOT NULL DEFAULT 2 CHECK (periods BETWEEN 1 AND 4),
    period_minutes INTEGER NOT NULL DEFAULT 30
        CHECK (period_minutes IN (10, 15, 20, 25, 30)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    defense TEXT NOT NULL DEFAULT '6-0'
        CHECK (defense IN ('6-0', '5-1', '3-2-1', 'man-to-man', 'none')),
    resin_used INTEGER NOT NULL DEFAULT 0 CHECK (resin_used IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '7v7' AND guests >= 14 AND goals_used = 2)
        OR (format = '6v6' AND guests >= 12 AND goals_used IN (1, 2))
        OR (format = 'beach-4v4' AND guests >= 8 AND goals_used = 2
            AND period_minutes = 10 AND defense IN ('man-to-man', 'none'))
        OR (format = 'goalkeeper-practice' AND guests >= 2
            AND goals_used = 1 AND defense = 'none')),
    CHECK (format != 'goalkeeper-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (format = 'beach-4v4' OR period_minutes != 10),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (purpose != 'tournament'
        OR (referee != '' AND timekeeper != '' AND level != 'beginner')),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (defense != '3-2-1' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR periods = 2),
    CHECK (format = 'goalkeeper-practice' OR gloves_used <= 2),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (ball_size IN ('size-0', 'size-1')
            AND (purpose NOT IN ('match', 'tournament') OR coach != ''))),
    CHECK (youngest_age = 0 OR youngest_age >= 16 OR ball_size != 'size-3')
);
CREATE INDEX handball_bookings_court_window
    ON handball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX handball_bookings_customer
    ON handball_bookings (customer_id, status);
        """,
    ),
    (
        141,
        """
CREATE TABLE futsal_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor')),
    court_size TEXT NOT NULL DEFAULT 'standard'
        CHECK (court_size IN ('international', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('wood', 'synthetic', 'asphalt', 'concrete')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 2000 AND 4200),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1200 AND 2500),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 500),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    foul_board INTEGER NOT NULL DEFAULT 0 CHECK (foul_board IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs BETWEEN 0 AND 8 AND glove_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((court_size = 'international' AND capacity BETWEEN 14 AND 24
            AND length_cm BETWEEN 3800 AND 4200
            AND width_cm BETWEEN 2000 AND 2500 AND goals = 2)
        OR (court_size = 'standard' AND capacity BETWEEN 10 AND 20
            AND length_cm BETWEEN 3000 AND 3700
            AND width_cm BETWEEN 1600 AND 1950 AND goals = 2)
        OR (court_size = 'training' AND capacity BETWEEN 6 AND 14
            AND length_cm BETWEEN 2000 AND 2900
            AND width_cm BETWEEN 1200 AND 1550)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0 AND surface IN ('wood', 'synthetic'))
        OR (kind = 'outdoor' AND ceiling_cm = 0
            AND surface IN ('synthetic', 'asphalt', 'concrete'))),
    CHECK (foul_board = 0 OR scoreboard = 1)
);
CREATE INDEX futsal_courts_kind_status
    ON futsal_courts (kind, status, code);
CREATE TABLE futsal_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES futsal_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 24),
    format TEXT NOT NULL DEFAULT '5v5'
        CHECK (format IN ('5v5', '4v4', '3v3', 'shooting')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    second_referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'standard'
        CHECK (ball_size IN ('junior', 'standard')),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves BETWEEN 1 AND 4),
    half_minutes INTEGER NOT NULL DEFAULT 20
        CHECK (half_minutes IN (10, 15, 20)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    foul_limit INTEGER NOT NULL DEFAULT 5 CHECK (foul_limit IN (0, 5)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5, 10)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used BETWEEN 0 AND 4 AND gloves_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '5v5' AND guests >= 10 AND goals_used = 2)
        OR (format = '4v4' AND guests >= 8 AND goals_used = 2)
        OR (format = '3v3' AND guests >= 6 AND goals_used = 2)
        OR (format = 'shooting' AND goals_used = 1)),
    CHECK (format != 'shooting'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'tournament' OR format = '5v5'),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament' OR second_referee != ''),
    CHECK (second_referee = '' OR second_referee != referee),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR ball_size = 'junior'),
    CHECK (youngest_age < 14 OR ball_size = 'standard'),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR purpose NOT IN ('match', 'tournament') OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR halves = 2),
    CHECK (purpose NOT IN ('match', 'tournament') OR half_minutes IN (15, 20)),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR half_minutes <= 15),
    CHECK (purpose NOT IN ('match', 'tournament') OR foul_limit = 5),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament')
);
CREATE INDEX futsal_bookings_court_window
    ON futsal_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX futsal_bookings_customer
    ON futsal_bookings (customer_id, status);
        """,
    ),
)
