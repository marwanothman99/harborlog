"""Append-only migrations 142 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_15: tuple[tuple[int, str], ...] = (
    (
        142,
        """
CREATE TABLE lacrosse_fields (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('outdoor', 'indoor', 'box')),
    surface TEXT NOT NULL DEFAULT 'turf'
        CHECK (surface IN ('grass', 'turf', 'sport-court', 'concrete')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 5500 AND 11000),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 2400 AND 6000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 1000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    shot_clock INTEGER NOT NULL DEFAULT 0 CHECK (shot_clock IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    stick_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stick_sets >= 0 AND stick_sets <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs >= 0 AND glove_pairs <= capacity),
    goalie_sets INTEGER NOT NULL DEFAULT 0
        CHECK (goalie_sets BETWEEN 0 AND 2),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    goalie_cents INTEGER NOT NULL DEFAULT 0 CHECK (goalie_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'outdoor' AND capacity BETWEEN 20 AND 30
            AND length_cm BETWEEN 9000 AND 11000
            AND width_cm BETWEEN 5500 AND 6000
            AND ceiling_cm = 0 AND boards = 0
            AND surface IN ('grass', 'turf'))
        OR (kind = 'indoor' AND capacity BETWEEN 12 AND 24
            AND length_cm BETWEEN 6000 AND 8000
            AND width_cm BETWEEN 3000 AND 4000
            AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0 AND boards = 0
            AND surface IN ('turf', 'sport-court'))
        OR (kind = 'box' AND capacity BETWEEN 12 AND 20
            AND length_cm BETWEEN 5500 AND 6100
            AND width_cm BETWEEN 2400 AND 2600
            AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0 AND boards = 1
            AND surface IN ('sport-court', 'concrete'))),
    CHECK (shot_clock = 0 OR scoreboard = 1)
);
CREATE INDEX lacrosse_fields_kind_status
    ON lacrosse_fields (kind, status, code);
CREATE TABLE lacrosse_bookings (
    id INTEGER PRIMARY KEY,
    field_id INTEGER NOT NULL REFERENCES lacrosse_fields(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 30),
    format TEXT NOT NULL DEFAULT 'tens'
        CHECK (format IN ('tens', 'sevens', 'sixes', 'box')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    contact TEXT NOT NULL DEFAULT 'full'
        CHECK (contact IN ('full', 'limited', 'no-contact')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    periods INTEGER NOT NULL DEFAULT 4 CHECK (periods BETWEEN 1 AND 4),
    period_minutes INTEGER NOT NULL DEFAULT 12
        CHECK (period_minutes IN (8, 10, 12, 15)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    balls_used INTEGER NOT NULL DEFAULT 2
        CHECK (balls_used BETWEEN 1 AND 24),
    sticks_used INTEGER NOT NULL DEFAULT 0
        CHECK (sticks_used >= 0 AND sticks_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    goalie_sets_used INTEGER NOT NULL DEFAULT 0
        CHECK (goalie_sets_used BETWEEN 0 AND 2),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    goalie_cents INTEGER NOT NULL DEFAULT 0 CHECK (goalie_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'tens' AND guests = 20)
        OR (format = 'sevens' AND guests = 14)
        OR (format IN ('sixes', 'box') AND guests = 12)),
    CHECK (purpose != 'tournament' OR format IN ('tens', 'box')),
    CHECK (contact != 'full' OR division = 'men'),
    CHECK (purpose NOT IN ('coaching', 'tournament') OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (contact != 'full' OR youngest_age = 0 OR youngest_age >= 14),
    CHECK (purpose NOT IN ('match', 'tournament') OR periods = 4),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR period_minutes IN (10, 12, 15)),
    CHECK (purpose NOT IN ('match', 'tournament') OR goals_used = 2),
    CHECK (contact != 'full' OR helmets_used = guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR sticks_used = guests),
    CHECK (purpose != 'match' OR goalie_sets_used >= 1),
    CHECK (purpose != 'tournament' OR goalie_sets_used = 2)
);
CREATE INDEX lacrosse_bookings_field_window
    ON lacrosse_bookings (field_id, status, starts_at, ends_at);
CREATE INDEX lacrosse_bookings_customer
    ON lacrosse_bookings (customer_id, status);
        """,
    ),
    (
        143,
        """
CREATE TABLE softball_diamonds (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('slow-pitch', 'fast-pitch', 'youth')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'turf', 'clay')),
    base_distance_m INTEGER NOT NULL CHECK (base_distance_m BETWEEN 15 AND 22),
    fence_distance_m INTEGER NOT NULL CHECK (fence_distance_m BETWEEN 40 AND 90),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 1000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    backstop INTEGER NOT NULL DEFAULT 0 CHECK (backstop IN (0, 1)),
    dugouts INTEGER NOT NULL DEFAULT 2 CHECK (dugouts BETWEEN 0 AND 2),
    bat_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bat_sets >= 0 AND bat_sets <= capacity),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs >= 0 AND glove_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 36),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'youth' AND capacity BETWEEN 12 AND 24
            AND base_distance_m BETWEEN 15 AND 17
            AND fence_distance_m BETWEEN 40 AND 55)
        OR (kind = 'fast-pitch' AND capacity BETWEEN 18 AND 30
            AND base_distance_m BETWEEN 18 AND 19
            AND fence_distance_m BETWEEN 56 AND 70)
        OR (kind = 'slow-pitch' AND capacity BETWEEN 20 AND 36
            AND base_distance_m BETWEEN 20 AND 22
            AND fence_distance_m BETWEEN 71 AND 90))
);
CREATE INDEX softball_diamonds_kind_status
    ON softball_diamonds (kind, status, code);
CREATE TABLE softball_bookings (
    id INTEGER PRIMARY KEY,
    diamond_id INTEGER NOT NULL REFERENCES softball_diamonds(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'ten-a-side'
        CHECK (format IN ('ten-a-side', 'nine-a-side', 'batting-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    scorekeeper TEXT NOT NULL DEFAULT '',
    innings INTEGER NOT NULL DEFAULT 7 CHECK (innings IN (5, 7)),
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT '12-inch'
        CHECK (ball_size IN ('11-inch', '12-inch')),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    bats_used INTEGER NOT NULL DEFAULT 0
        CHECK (bats_used >= 0 AND bats_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 36),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'ten-a-side' AND guests >= 20)
        OR (format = 'nine-a-side' AND guests >= 18)
        OR (format = 'batting-practice' AND guests >= 2)),
    CHECK (format != 'batting-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR umpire != ''),
    CHECK (purpose != 'tournament'
        OR (scorekeeper != '' AND level != 'beginner')),
    CHECK (scorekeeper = '' OR scorekeeper != umpire),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 8),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (division != 'junior'
        OR (youngest_age >= 8 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR ball_size = '11-inch'),
    CHECK (youngest_age < 12 OR ball_size = '12-inch'),
    CHECK (purpose NOT IN ('match', 'tournament') OR balls_used >= 3),
    CHECK (purpose NOT IN ('match', 'tournament') OR helmets_used >= 2)
);
CREATE INDEX softball_bookings_diamond_window
    ON softball_bookings (diamond_id, status, starts_at, ends_at);
CREATE INDEX softball_bookings_customer
    ON softball_bookings (customer_id, status);
        """,
    ),
    (
        144,
        """
CREATE TABLE field_hockey_pitches (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'outdoor'
        CHECK (kind IN ('outdoor', 'indoor')),
    pitch_size TEXT NOT NULL DEFAULT 'full'
        CHECK (pitch_size IN ('full', 'half', 'training')),
    surface TEXT NOT NULL DEFAULT 'water-based'
        CHECK (surface IN ('water-based', 'sand-dressed', 'hybrid', 'synthetic')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 2500 AND 9200),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1800 AND 5600),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 500 AND 1200),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 1000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    video_umpire INTEGER NOT NULL DEFAULT 0 CHECK (video_umpire IN (0, 1)),
    watering_system INTEGER NOT NULL DEFAULT 0
        CHECK (watering_system IN (0, 1)),
    dugouts INTEGER NOT NULL DEFAULT 0 CHECK (dugouts BETWEEN 0 AND 4),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 36),
    stick_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stick_sets >= 0 AND stick_sets <= capacity),
    shin_guard_sets INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guard_sets >= 0 AND shin_guard_sets <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    keeper_kits INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits BETWEEN 0 AND 4),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    shin_guard_cents INTEGER NOT NULL DEFAULT 0 CHECK (shin_guard_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0 CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((pitch_size = 'full' AND capacity BETWEEN 22 AND 40
            AND length_cm BETWEEN 8500 AND 9200
            AND width_cm BETWEEN 5000 AND 5600 AND goals = 2)
        OR (pitch_size = 'half' AND capacity BETWEEN 14 AND 28
            AND length_cm BETWEEN 4500 AND 4700
            AND width_cm BETWEEN 4800 AND 5600 AND goals = 2)
        OR (pitch_size = 'training' AND capacity BETWEEN 10 AND 24
            AND length_cm BETWEEN 2500 AND 4400
            AND width_cm BETWEEN 1800 AND 4700)),
    CHECK ((kind = 'indoor' AND pitch_size = 'training'
            AND surface = 'synthetic'
            AND ceiling_cm BETWEEN 500 AND 1200 AND floodlit = 0
            AND watering_system = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (video_umpire = 0 OR scoreboard = 1),
    CHECK (watering_system = 0 OR surface IN ('water-based', 'hybrid'))
);
CREATE INDEX field_hockey_pitches_kind_status
    ON field_hockey_pitches (kind, status, code);
CREATE TABLE field_hockey_bookings (
    id INTEGER PRIMARY KEY,
    pitch_id INTEGER NOT NULL REFERENCES field_hockey_pitches(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 40),
    format TEXT NOT NULL DEFAULT '11v11'
        CHECK (format IN ('11v11', '7v7', '5v5', 'goalkeeper-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior', 'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    second_umpire TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    quarters INTEGER NOT NULL DEFAULT 4 CHECK (quarters BETWEEN 1 AND 4),
    quarter_minutes INTEGER NOT NULL DEFAULT 15
        CHECK (quarter_minutes IN (10, 12, 15)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5, 10)),
    pitch_watered INTEGER NOT NULL DEFAULT 0 CHECK (pitch_watered IN (0, 1)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 18),
    sticks_used INTEGER NOT NULL DEFAULT 0
        CHECK (sticks_used >= 0 AND sticks_used <= guests),
    shin_guards_used INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guards_used >= 0 AND shin_guards_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    keeper_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits_used >= 0 AND keeper_kits_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    shin_guard_cents INTEGER NOT NULL DEFAULT 0 CHECK (shin_guard_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0 CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '11v11' AND guests >= 22 AND goals_used = 2)
        OR (format = '7v7' AND guests >= 14 AND goals_used = 2)
        OR (format = '5v5' AND guests >= 10)
        OR (format = 'goalkeeper-practice' AND guests >= 2
            AND goals_used = 1)),
    CHECK (format != 'goalkeeper-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'tournament' OR format = '11v11'),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR umpire != ''),
    CHECK (purpose != 'tournament' OR second_umpire != ''),
    CHECK (second_umpire = '' OR second_umpire != umpire),
    CHECK (purpose != 'tournament' OR level != 'beginner'),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (division != 'masters' OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (quarter_minutes <= 12
            AND (purpose NOT IN ('match', 'tournament') OR coach != ''))),
    CHECK (purpose NOT IN ('match', 'tournament') OR quarters = 4),
    CHECK (purpose NOT IN ('match', 'tournament') OR format != '11v11'
        OR quarter_minutes = 15),
    CHECK (format = 'goalkeeper-practice' OR keeper_kits_used <= 2),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament')
);
CREATE INDEX field_hockey_bookings_pitch_window
    ON field_hockey_bookings (pitch_id, status, starts_at, ends_at);
CREATE INDEX field_hockey_bookings_customer
    ON field_hockey_bookings (customer_id, status);
        """,
    ),
)
