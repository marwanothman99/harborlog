"""Append-only migrations 148 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_17: tuple[tuple[int, str], ...] = (
    (
        148,
        """
CREATE TABLE cricket_grounds (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('oval', 'junior', 'indoor')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'hybrid', 'artificial', 'synthetic')),
    boundary_m INTEGER NOT NULL CHECK (boundary_m BETWEEN 10 AND 90),
    pitch_length_cm INTEGER NOT NULL
        CHECK (pitch_length_cm BETWEEN 1000 AND 2100),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    pitch_covers INTEGER NOT NULL DEFAULT 0
        CHECK (pitch_covers IN (0, 1)),
    sightscreens INTEGER NOT NULL DEFAULT 0
        CHECK (sightscreens BETWEEN 0 AND 2),
    nets INTEGER NOT NULL DEFAULT 0 CHECK (nets BETWEEN 0 AND 6),
    bat_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bat_sets >= 0 AND bat_sets <= capacity),
    pad_sets INTEGER NOT NULL DEFAULT 0
        CHECK (pad_sets >= 0 AND pad_sets <= capacity),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs >= 0 AND glove_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    stump_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stump_sets BETWEEN 0 AND 4),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 36),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (pad_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    stump_cents INTEGER NOT NULL DEFAULT 0 CHECK (stump_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'indoor' AND capacity BETWEEN 6 AND 24
            AND boundary_m BETWEEN 10 AND 34
            AND pitch_length_cm BETWEEN 1000 AND 1399
            AND surface = 'synthetic'
            AND ceiling_cm BETWEEN 600 AND 1500
            AND spectator_seats <= 500 AND floodlit = 0
            AND pitch_covers = 0 AND sightscreens = 0 AND nets >= 1)
        OR (kind = 'junior' AND capacity BETWEEN 12 AND 28
            AND boundary_m BETWEEN 35 AND 54
            AND pitch_length_cm BETWEEN 1400 AND 1899
            AND surface != 'synthetic' AND ceiling_cm = 0)
        OR (kind = 'oval' AND capacity BETWEEN 22 AND 40
            AND boundary_m BETWEEN 55 AND 90
            AND pitch_length_cm BETWEEN 1900 AND 2100
            AND surface != 'synthetic' AND ceiling_cm = 0))
);
CREATE INDEX cricket_grounds_kind_status
    ON cricket_grounds (kind, status, code);
CREATE TABLE cricket_bookings (
    id INTEGER PRIMARY KEY,
    ground_id INTEGER NOT NULL REFERENCES cricket_grounds(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'eleven-a-side'
        CHECK (format IN ('eleven-a-side', 'eight-a-side',
            'six-a-side', 'nets-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    second_umpire TEXT NOT NULL DEFAULT '',
    scorer TEXT NOT NULL DEFAULT '',
    overs INTEGER NOT NULL DEFAULT 20 CHECK (overs IN (10, 20, 40, 50)),
    innings INTEGER NOT NULL DEFAULT 2 CHECK (innings IN (1, 2)),
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_type TEXT NOT NULL DEFAULT 'leather'
        CHECK (ball_type IN ('leather', 'synthetic', 'tennis')),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 30),
    nets_used INTEGER NOT NULL DEFAULT 0
        CHECK (nets_used BETWEEN 0 AND 6),
    bats_used INTEGER NOT NULL DEFAULT 0
        CHECK (bats_used >= 0 AND bats_used <= guests),
    pads_used INTEGER NOT NULL DEFAULT 0
        CHECK (pads_used >= 0 AND pads_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    stumps_used INTEGER NOT NULL DEFAULT 0
        CHECK (stumps_used BETWEEN 0 AND 2),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 36),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (pad_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    stump_cents INTEGER NOT NULL DEFAULT 0 CHECK (stump_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'eleven-a-side' AND guests >= 22
            AND overs IN (20, 40, 50))
        OR (format = 'eight-a-side' AND guests >= 16
            AND overs IN (10, 20))
        OR (format = 'six-a-side' AND guests >= 12
            AND overs IN (10, 20))
        OR (format = 'nets-practice' AND guests >= 2
            AND overs = 10 AND innings = 1 AND nets_used >= 1
            AND stumps_used <= 1)),
    CHECK (format != 'nets-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR umpire != ''),
    CHECK (purpose != 'tournament'
        OR (second_umpire != '' AND scorer != ''
            AND level != 'beginner')),
    CHECK (second_umpire = '' OR second_umpire != umpire),
    CHECK (scorer = '' OR (scorer != umpire AND scorer != second_umpire)),
    CHECK (purpose NOT IN ('match', 'tournament') OR innings = 2),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 10 OR ball_type = 'tennis'),
    CHECK (youngest_age < 10 OR youngest_age >= 14
        OR ball_type = 'synthetic'),
    CHECK (youngest_age < 14 OR ball_type = 'leather'),
    CHECK (level != 'beginner' OR ball_type != 'leather'),
    CHECK (purpose NOT IN ('match', 'tournament') OR nets_used = 0),
    CHECK (purpose NOT IN ('match', 'tournament') OR stumps_used = 2),
    CHECK (purpose NOT IN ('match', 'tournament') OR balls_used >= 2),
    CHECK (purpose != 'tournament' OR balls_used >= 4),
    CHECK (ball_type != 'leather' OR helmets_used >= 2),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (bats_used >= 2 AND pads_used >= 2))
);
CREATE INDEX cricket_bookings_ground_window
    ON cricket_bookings (ground_id, status, starts_at, ends_at);
CREATE INDEX cricket_bookings_customer
    ON cricket_bookings (customer_id, status);
        """,
    ),
    (
        149,
        """
CREATE TABLE netball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    court_size TEXT NOT NULL DEFAULT 'full'
        CHECK (court_size IN ('full', 'half')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('maple', 'synthetic', 'acrylic', 'asphalt')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 1400 AND 3100),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1400 AND 1600),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 700 AND 1500),
    goal_posts INTEGER NOT NULL DEFAULT 2 CHECK (goal_posts IN (1, 2)),
    ring_height_cm INTEGER NOT NULL DEFAULT 305
        CHECK (ring_height_cm IN (260, 305)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 500),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    post_padding INTEGER NOT NULL DEFAULT 0
        CHECK (post_padding IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((court_size = 'full' AND capacity BETWEEN 14 AND 28
            AND length_cm BETWEEN 2900 AND 3100 AND goal_posts = 2)
        OR (court_size = 'half' AND capacity BETWEEN 8 AND 20
            AND length_cm BETWEEN 1400 AND 1600 AND goal_posts = 1)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 700 AND 1500
            AND floodlit = 0 AND surface IN ('maple', 'synthetic'))
        OR (kind = 'outdoor' AND ceiling_cm = 0
            AND surface IN ('synthetic', 'acrylic', 'asphalt')))
);
CREATE INDEX netball_courts_kind_status
    ON netball_courts (kind, status, code);
CREATE TABLE netball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES netball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 28),
    format TEXT NOT NULL DEFAULT 'seven-a-side'
        CHECK (format IN ('seven-a-side', 'fast5', 'shooting-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'women'
        CHECK (division IN ('women', 'men', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    second_umpire TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'size-5'
        CHECK (ball_size IN ('size-4', 'size-5')),
    quarters INTEGER NOT NULL DEFAULT 4 CHECK (quarters BETWEEN 1 AND 4),
    quarter_minutes INTEGER NOT NULL DEFAULT 15
        CHECK (quarter_minutes IN (6, 10, 12, 15)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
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
    CHECK ((format = 'seven-a-side' AND guests >= 14 AND goals_used = 2
            AND quarter_minutes IN (10, 12, 15))
        OR (format = 'fast5' AND guests >= 10 AND goals_used = 2
            AND quarter_minutes = 6)
        OR (format = 'shooting-practice' AND guests >= 1
            AND goals_used = 1)),
    CHECK (format != 'shooting-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR umpire != ''),
    CHECK (purpose != 'tournament'
        OR (second_umpire != '' AND level != 'beginner')),
    CHECK (second_umpire = '' OR second_umpire != umpire),
    CHECK (division != 'junior'
        OR (youngest_age >= 7 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 7),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (ball_size = 'size-4' AND quarter_minutes <= 12)),
    CHECK (youngest_age < 12 OR ball_size = 'size-5'),
    CHECK (purpose NOT IN ('match', 'tournament') OR quarters = 4),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (purpose NOT IN ('match', 'tournament') OR balls_used >= 2)
);
CREATE INDEX netball_bookings_court_window
    ON netball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX netball_bookings_customer
    ON netball_bookings (customer_id, status);
        """,
    ),
    (
        150,
        """
CREATE TABLE australian_football_ovals (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('full', 'reduced', 'training')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'hybrid', 'artificial')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 8000 AND 18500),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 6000 AND 15500),
    post_sets INTEGER NOT NULL DEFAULT 2 CHECK (post_sets IN (1, 2)),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 5000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    padded_posts INTEGER NOT NULL DEFAULT 0
        CHECK (padded_posts IN (0, 1)),
    siren INTEGER NOT NULL DEFAULT 0 CHECK (siren IN (0, 1)),
    interchange_benches INTEGER NOT NULL DEFAULT 0
        CHECK (interchange_benches BETWEEN 0 AND 2),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    mouthguards INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards >= 0 AND mouthguards <= capacity),
    boot_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (boot_pairs >= 0 AND boot_pairs <= capacity),
    headgear_sets INTEGER NOT NULL DEFAULT 0
        CHECK (headgear_sets >= 0 AND headgear_sets <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    headgear_cents INTEGER NOT NULL DEFAULT 0
        CHECK (headgear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'full' AND capacity BETWEEN 36 AND 48
            AND length_cm BETWEEN 13500 AND 18500
            AND width_cm BETWEEN 11000 AND 15500 AND post_sets = 2)
        OR (kind = 'reduced' AND capacity BETWEEN 28 AND 40
            AND length_cm BETWEEN 11000 AND 13400
            AND width_cm BETWEEN 8500 AND 10900 AND post_sets = 2)
        OR (kind = 'training' AND capacity BETWEEN 18 AND 30
            AND length_cm BETWEEN 8000 AND 10900
            AND width_cm BETWEEN 6000 AND 8400))
);
CREATE INDEX australian_football_ovals_kind_status
    ON australian_football_ovals (kind, status, code);
CREATE TABLE australian_football_bookings (
    id INTEGER PRIMARY KEY,
    oval_id INTEGER NOT NULL REFERENCES australian_football_ovals(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 48),
    format TEXT NOT NULL DEFAULT '18-a-side'
        CHECK (format IN ('18-a-side', '16-a-side',
            '12-a-side', '9-a-side')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate',
            'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    field_umpire TEXT NOT NULL DEFAULT '',
    boundary_umpire TEXT NOT NULL DEFAULT '',
    goal_umpire TEXT NOT NULL DEFAULT '',
    timekeeper TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    contact TEXT NOT NULL DEFAULT 'modified'
        CHECK (contact IN ('full-contact', 'modified', 'non-contact')),
    restart TEXT NOT NULL DEFAULT 'centre-bounce'
        CHECK (restart IN ('centre-bounce', 'throw-up', 'ball-up')),
    ball_size TEXT NOT NULL DEFAULT 'size-5'
        CHECK (ball_size IN ('size-2', 'size-3', 'size-4', 'size-5')),
    quarters INTEGER NOT NULL DEFAULT 4 CHECK (quarters BETWEEN 1 AND 4),
    quarter_minutes INTEGER NOT NULL DEFAULT 20
        CHECK (quarter_minutes BETWEEN 10 AND 20),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5, 10)),
    send_off INTEGER NOT NULL DEFAULT 0 CHECK (send_off IN (0, 1)),
    mercy_rule_points INTEGER NOT NULL DEFAULT 0
        CHECK (mercy_rule_points IN (0, 60, 90, 120)),
    post_sets_used INTEGER NOT NULL DEFAULT 2
        CHECK (post_sets_used BETWEEN 0 AND 2),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 30),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    mouthguards_used INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards_used >= 0 AND mouthguards_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    headgear_used INTEGER NOT NULL DEFAULT 0
        CHECK (headgear_used >= 0 AND headgear_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    headgear_cents INTEGER NOT NULL DEFAULT 0
        CHECK (headgear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '18-a-side' AND guests >= 36
            AND quarter_minutes IN (18, 20))
        OR (format = '16-a-side' AND guests >= 32
            AND quarter_minutes IN (15, 18))
        OR (format = '12-a-side' AND guests >= 24
            AND quarter_minutes IN (12, 15))
        OR (format = '9-a-side' AND guests >= 18
            AND quarter_minutes IN (10, 12)
            AND contact != 'full-contact')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR field_umpire != ''),
    CHECK (purpose != 'tournament'
        OR (format IN ('18-a-side', '16-a-side')
            AND boundary_umpire != '' AND goal_umpire != ''
            AND level != 'beginner')),
    CHECK (boundary_umpire = '' OR boundary_umpire != field_umpire),
    CHECK (goal_umpire = ''
        OR (goal_umpire != field_umpire
            AND goal_umpire != boundary_umpire)),
    CHECK (contact != 'full-contact' OR level != 'beginner'),
    CHECK (restart != 'centre-bounce'
        OR purpose IN ('match', 'tournament')),
    CHECK (send_off = 0
        OR (purpose IN ('match', 'tournament') AND timekeeper != '')),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (quarters = 4 AND post_sets_used = 2
            AND mouthguards_used = guests)),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (mercy_rule_points = 0
        OR (division = 'junior'
            AND purpose IN ('match', 'tournament'))),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (contact != 'full-contact'
        OR youngest_age = 0 OR youngest_age >= 14),
    CHECK (youngest_age = 0 OR youngest_age >= 9
        OR ball_size = 'size-2'),
    CHECK (youngest_age < 9 OR youngest_age >= 12
        OR ball_size = 'size-3'),
    CHECK (youngest_age < 12 OR youngest_age >= 16
        OR ball_size = 'size-4'),
    CHECK (division != 'women' OR ball_size = 'size-4'),
    CHECK (division = 'women' OR youngest_age < 16
        OR ball_size = 'size-5'),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR purpose NOT IN ('match', 'tournament') OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR quarter_minutes <= 15),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR quarter_minutes <= 12)
);
CREATE INDEX australian_football_bookings_oval_window
    ON australian_football_bookings (oval_id, status, starts_at, ends_at);
CREATE INDEX australian_football_bookings_customer
    ON australian_football_bookings (customer_id, status);
        """,
    ),
)
