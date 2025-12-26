"""Append-only migrations 145 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_16: tuple[tuple[int, str], ...] = (
    (
        145,
        """
CREATE TABLE rugby_pitches (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('union', 'league', 'sevens')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'hybrid', 'artificial')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 6000 AND 10000),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 4500 AND 7000),
    posts INTEGER NOT NULL DEFAULT 2 CHECK (posts IN (1, 2)),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    padded_posts INTEGER NOT NULL DEFAULT 0
        CHECK (padded_posts IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    headguards INTEGER NOT NULL DEFAULT 0
        CHECK (headguards >= 0 AND headguards <= capacity),
    mouthguards INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards >= 0 AND mouthguards <= capacity),
    boot_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (boot_pairs >= 0 AND boot_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    headguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (headguard_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'union' AND capacity BETWEEN 30 AND 46
            AND length_cm BETWEEN 9400 AND 10000
            AND width_cm BETWEEN 6800 AND 7000 AND posts = 2)
        OR (kind = 'league' AND capacity BETWEEN 26 AND 40
            AND length_cm BETWEEN 8800 AND 10000
            AND width_cm BETWEEN 6400 AND 6700 AND posts = 2)
        OR (kind = 'sevens' AND capacity BETWEEN 14 AND 28
            AND length_cm BETWEEN 6000 AND 8000
            AND width_cm BETWEEN 4500 AND 6000))
);
CREATE INDEX rugby_pitches_kind_status
    ON rugby_pitches (kind, status, code);
CREATE TABLE rugby_bookings (
    id INTEGER PRIMARY KEY,
    pitch_id INTEGER NOT NULL REFERENCES rugby_pitches(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 46),
    format TEXT NOT NULL DEFAULT '15s'
        CHECK (format IN ('15s', '13s', '10s', '7s', 'touch')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    touch_judge TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'size-5'
        CHECK (ball_size IN ('size-3', 'size-4', 'size-5')),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves BETWEEN 1 AND 4),
    half_minutes INTEGER NOT NULL DEFAULT 40
        CHECK (half_minutes IN (7, 10, 15, 20, 25, 30, 35, 40)),
    scrums TEXT NOT NULL DEFAULT 'contested'
        CHECK (scrums IN ('contested', 'uncontested', 'none')),
    lineouts_used INTEGER NOT NULL DEFAULT 1
        CHECK (lineouts_used IN (0, 1)),
    posts_used INTEGER NOT NULL DEFAULT 2
        CHECK (posts_used BETWEEN 0 AND 2),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 30),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    headguards_used INTEGER NOT NULL DEFAULT 0
        CHECK (headguards_used >= 0 AND headguards_used <= guests),
    mouthguards_used INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards_used >= 0 AND mouthguards_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    headguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (headguard_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '15s' AND guests >= 30
            AND half_minutes IN (30, 35, 40))
        OR (format = '13s' AND guests >= 26
            AND half_minutes IN (30, 35, 40) AND lineouts_used = 0)
        OR (format = '10s' AND guests >= 20
            AND half_minutes IN (10, 15))
        OR (format = '7s' AND guests >= 14
            AND half_minutes IN (7, 10))
        OR (format = 'touch' AND guests >= 10
            AND half_minutes IN (15, 20) AND scrums = 'none'
            AND lineouts_used = 0 AND posts_used = 0)),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (touch_judge != '' AND level != 'beginner')),
    CHECK (touch_judge = '' OR touch_judge != referee),
    CHECK (scrums != 'contested' OR level != 'beginner'),
    CHECK (scrums != 'contested' OR coach != '' OR referee != ''),
    CHECK (lineouts_used = 0 OR level != 'beginner'),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 10 OR ball_size = 'size-3'),
    CHECK (youngest_age < 10 OR youngest_age >= 15 OR ball_size = 'size-4'),
    CHECK (youngest_age < 15 OR ball_size = 'size-5'),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR purpose NOT IN ('match', 'tournament') OR coach != ''),
    CHECK (scrums != 'contested'
        OR youngest_age = 0 OR youngest_age >= 13),
    CHECK (purpose NOT IN ('match', 'tournament') OR halves = 2),
    CHECK (youngest_age = 0 OR youngest_age >= 16 OR half_minutes <= 30),
    CHECK (format = 'touch' OR purpose NOT IN ('match', 'tournament')
        OR posts_used = 2)
);
CREATE INDEX rugby_bookings_pitch_window
    ON rugby_bookings (pitch_id, status, starts_at, ends_at);
CREATE INDEX rugby_bookings_customer
    ON rugby_bookings (customer_id, status);
        """,
    ),
    (
        146,
        """
CREATE TABLE gaelic_football_pitches (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('full', 'reduced', 'training')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'hybrid', 'artificial')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 7000 AND 14500),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 4500 AND 9000),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 3000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    goal_nets INTEGER NOT NULL DEFAULT 0 CHECK (goal_nets IN (0, 1)),
    dugouts INTEGER NOT NULL DEFAULT 0 CHECK (dugouts BETWEEN 0 AND 4),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    mouthguards INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards >= 0 AND mouthguards <= capacity),
    boot_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (boot_pairs >= 0 AND boot_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'full' AND capacity BETWEEN 30 AND 44
            AND length_cm BETWEEN 13000 AND 14500
            AND width_cm BETWEEN 8000 AND 9000 AND goals = 2)
        OR (kind = 'reduced' AND capacity BETWEEN 22 AND 36
            AND length_cm BETWEEN 10000 AND 12900
            AND width_cm BETWEEN 6500 AND 7900 AND goals = 2)
        OR (kind = 'training' AND capacity BETWEEN 14 AND 28
            AND length_cm BETWEEN 7000 AND 9900
            AND width_cm BETWEEN 4500 AND 6400))
);
CREATE INDEX gaelic_football_pitches_kind_status
    ON gaelic_football_pitches (kind, status, code);
CREATE TABLE gaelic_football_bookings (
    id INTEGER PRIMARY KEY,
    pitch_id INTEGER NOT NULL REFERENCES gaelic_football_pitches(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 44),
    format TEXT NOT NULL DEFAULT '15-a-side'
        CHECK (format IN ('15-a-side', '13-a-side', '11-a-side', '7-a-side')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    linesman TEXT NOT NULL DEFAULT '',
    timekeeper TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'size-5'
        CHECK (ball_size IN ('size-3', 'size-4', 'size-5')),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves BETWEEN 1 AND 4),
    half_minutes INTEGER NOT NULL DEFAULT 30
        CHECK (half_minutes IN (10, 15, 20, 25, 30, 35)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 10, 20)),
    advanced_mark INTEGER NOT NULL DEFAULT 0
        CHECK (advanced_mark IN (0, 1)),
    sin_bin INTEGER NOT NULL DEFAULT 0 CHECK (sin_bin IN (0, 1)),
    goals_used INTEGER NOT NULL DEFAULT 2
        CHECK (goals_used BETWEEN 0 AND 2),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    mouthguards_used INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards_used >= 0 AND mouthguards_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '15-a-side' AND guests >= 30
            AND half_minutes IN (30, 35))
        OR (format = '13-a-side' AND guests >= 26
            AND half_minutes IN (25, 30))
        OR (format = '11-a-side' AND guests >= 22
            AND half_minutes IN (20, 25))
        OR (format = '7-a-side' AND guests >= 14
            AND half_minutes IN (10, 15))),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (linesman != '' AND level != 'beginner'
            AND format IN ('15-a-side', '13-a-side'))),
    CHECK (linesman = '' OR linesman != referee),
    CHECK (advanced_mark = 0
        OR (format = '15-a-side'
            AND purpose IN ('match', 'tournament')
            AND level != 'beginner')),
    CHECK (sin_bin = 0
        OR (purpose IN ('match', 'tournament') AND timekeeper != '')),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR ball_size = 'size-3'),
    CHECK (youngest_age < 12 OR youngest_age >= 16 OR ball_size = 'size-4'),
    CHECK (division != 'women' OR ball_size = 'size-4'),
    CHECK (division = 'women' OR youngest_age < 16 OR ball_size = 'size-5'),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR purpose NOT IN ('match', 'tournament') OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR halves = 2),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR half_minutes <= 25),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR half_minutes <= 20),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (purpose NOT IN ('match', 'tournament') OR goals_used = 2),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR mouthguards_used = guests)
);
CREATE INDEX gaelic_football_bookings_pitch_window
    ON gaelic_football_bookings (pitch_id, status, starts_at, ends_at);
CREATE INDEX gaelic_football_bookings_customer
    ON gaelic_football_bookings (customer_id, status);
        """,
    ),
    (
        147,
        """
CREATE TABLE baseball_diamonds (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('regulation', 'intermediate', 'youth')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'turf', 'clay')),
    base_distance_m INTEGER NOT NULL
        CHECK (base_distance_m BETWEEN 18 AND 28),
    mound_distance_m INTEGER NOT NULL
        CHECK (mound_distance_m BETWEEN 13 AND 19),
    fence_distance_m INTEGER NOT NULL
        CHECK (fence_distance_m BETWEEN 55 AND 125),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    backstop INTEGER NOT NULL DEFAULT 0 CHECK (backstop IN (0, 1)),
    dugouts INTEGER NOT NULL DEFAULT 2 CHECK (dugouts BETWEEN 0 AND 2),
    bullpens INTEGER NOT NULL DEFAULT 0 CHECK (bullpens BETWEEN 0 AND 2),
    batting_cages INTEGER NOT NULL DEFAULT 0
        CHECK (batting_cages BETWEEN 0 AND 4),
    bat_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bat_sets >= 0 AND bat_sets <= capacity),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs >= 0 AND glove_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    catcher_kits INTEGER NOT NULL DEFAULT 0
        CHECK (catcher_kits BETWEEN 0 AND 4),
    pitching_machines INTEGER NOT NULL DEFAULT 0
        CHECK (pitching_machines BETWEEN 0 AND 2),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 48),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    catcher_cents INTEGER NOT NULL DEFAULT 0 CHECK (catcher_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    machine_cents INTEGER NOT NULL DEFAULT 0 CHECK (machine_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'youth' AND capacity BETWEEN 18 AND 24
            AND base_distance_m BETWEEN 18 AND 19
            AND mound_distance_m BETWEEN 13 AND 14
            AND fence_distance_m BETWEEN 55 AND 70)
        OR (kind = 'intermediate' AND capacity BETWEEN 25 AND 32
            AND base_distance_m BETWEEN 21 AND 23
            AND mound_distance_m BETWEEN 15 AND 17
            AND fence_distance_m BETWEEN 71 AND 90)
        OR (kind = 'regulation' AND capacity BETWEEN 33 AND 44
            AND base_distance_m BETWEEN 27 AND 28
            AND mound_distance_m BETWEEN 18 AND 19
            AND fence_distance_m BETWEEN 91 AND 125))
);
CREATE INDEX baseball_diamonds_kind_status
    ON baseball_diamonds (kind, status, code);
CREATE TABLE baseball_bookings (
    id INTEGER PRIMARY KEY,
    diamond_id INTEGER NOT NULL REFERENCES baseball_diamonds(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 44),
    format TEXT NOT NULL DEFAULT 'nine-a-side'
        CHECK (format IN ('nine-a-side', 'batting-practice',
            'pitching-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    base_umpire TEXT NOT NULL DEFAULT '',
    innings INTEGER NOT NULL DEFAULT 9 CHECK (innings IN (6, 7, 9)),
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    pitch_limit INTEGER NOT NULL DEFAULT 0
        CHECK (pitch_limit BETWEEN 0 AND 120),
    bat_material TEXT NOT NULL DEFAULT 'wood'
        CHECK (bat_material IN ('wood', 'composite', 'aluminium')),
    designated_hitter INTEGER NOT NULL DEFAULT 0
        CHECK (designated_hitter IN (0, 1)),
    mercy_rule_runs INTEGER NOT NULL DEFAULT 0
        CHECK (mercy_rule_runs IN (0, 8, 10, 12, 15)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    bats_used INTEGER NOT NULL DEFAULT 0
        CHECK (bats_used >= 0 AND bats_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    catcher_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (catcher_kits_used BETWEEN 0 AND 4
            AND catcher_kits_used <= guests),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 48),
    machines_used INTEGER NOT NULL DEFAULT 0
        CHECK (machines_used BETWEEN 0 AND 2),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    catcher_cents INTEGER NOT NULL DEFAULT 0 CHECK (catcher_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    machine_cents INTEGER NOT NULL DEFAULT 0 CHECK (machine_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'nine-a-side' AND guests >= 18)
        OR (format IN ('batting-practice', 'pitching-practice')
            AND guests >= 2
            AND purpose NOT IN ('match', 'tournament'))),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR umpire != ''),
    CHECK (purpose != 'tournament'
        OR (base_umpire != '' AND level != 'beginner')),
    CHECK (base_umpire = '' OR lower(base_umpire) != lower(umpire)),
    CHECK (division != 'junior'
        OR (youngest_age >= 8 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 8),
    CHECK (youngest_age = 0 OR youngest_age >= 13 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 13
        OR pitch_limit BETWEEN 1 AND 75),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR pitch_limit BETWEEN 1 AND 95),
    CHECK (designated_hitter = 0
        OR purpose IN ('match', 'tournament')),
    CHECK (mercy_rule_runs = 0
        OR purpose IN ('match', 'tournament')),
    CHECK (machines_used = 0 OR format = 'batting-practice'),
    CHECK (purpose != 'match' OR balls_used >= 6),
    CHECK (purpose != 'tournament' OR balls_used >= 12),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (helmets_used >= 2 AND catcher_kits_used >= 2))
);
CREATE INDEX baseball_bookings_diamond_window
    ON baseball_bookings (diamond_id, status, starts_at, ends_at);
CREATE INDEX baseball_bookings_customer
    ON baseball_bookings (customer_id, status);
        """,
    ),
)
