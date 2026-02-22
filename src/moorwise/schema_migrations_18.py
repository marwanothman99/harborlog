"""Append-only migrations 151 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_18: tuple[tuple[int, str], ...] = (
    (
        151,
        """
CREATE TABLE hurling_pitches (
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
    hurley_sets INTEGER NOT NULL DEFAULT 0
        CHECK (hurley_sets >= 0 AND hurley_sets <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    boot_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (boot_pairs >= 0 AND boot_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hurley_cents INTEGER NOT NULL DEFAULT 0 CHECK (hurley_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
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
CREATE INDEX hurling_pitches_kind_status
    ON hurling_pitches (kind, status, code);
CREATE TABLE hurling_bookings (
    id INTEGER PRIMARY KEY,
    pitch_id INTEGER NOT NULL REFERENCES hurling_pitches(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 44),
    format TEXT NOT NULL DEFAULT '15-a-side'
        CHECK (format IN ('15-a-side', '13-a-side',
            '11-a-side', '7-a-side')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'camogie', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    linesman TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    timekeeper TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    sliotar_type TEXT NOT NULL DEFAULT 'size-5'
        CHECK (sliotar_type IN ('first-touch', 'quick-touch',
            'smart-touch', 'size-4', 'size-5')),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves BETWEEN 1 AND 4),
    half_minutes INTEGER NOT NULL DEFAULT 30
        CHECK (half_minutes BETWEEN 10 AND 35),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 10, 20)),
    sin_bin INTEGER NOT NULL DEFAULT 0 CHECK (sin_bin IN (0, 1)),
    penalty_competition INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_competition IN (0, 1)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used BETWEEN 0 AND 2),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 60),
    balls_used INTEGER NOT NULL DEFAULT 6
        CHECK (balls_used BETWEEN 1 AND 24),
    hurleys_used INTEGER NOT NULL DEFAULT 0
        CHECK (hurleys_used >= 0 AND hurleys_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    hurley_cents INTEGER NOT NULL DEFAULT 0 CHECK (hurley_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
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
        OR (linesman != '' AND umpire != '' AND level != 'beginner'
            AND format IN ('15-a-side', '13-a-side'))),
    CHECK (linesman = '' OR linesman != referee),
    CHECK (umpire = '' OR (umpire != referee AND umpire != linesman)),
    CHECK (sin_bin = 0 OR (purpose IN ('match', 'tournament')
        AND timekeeper != '')),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR purpose NOT IN ('match', 'tournament') OR coach != ''),
    CHECK ((youngest_age BETWEEN 6 AND 7 AND sliotar_type = 'first-touch')
        OR (youngest_age BETWEEN 8 AND 9 AND sliotar_type = 'quick-touch')
        OR (youngest_age BETWEEN 10 AND 11 AND sliotar_type = 'smart-touch')
        OR (youngest_age BETWEEN 12 AND 15 AND sliotar_type = 'size-4')
        OR ((youngest_age = 0 OR youngest_age >= 16)
            AND ((division = 'camogie' OR level = 'beginner')
                AND sliotar_type = 'size-4'
                OR division != 'camogie' AND level != 'beginner'
                AND sliotar_type = 'size-5'))),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR half_minutes <= 25),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR half_minutes <= 20),
    CHECK (purpose NOT IN ('match', 'tournament') OR halves = 2),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (penalty_competition = 0
        OR (purpose = 'tournament' AND extra_time_minutes = 20)),
    CHECK (purpose NOT IN ('match', 'tournament') OR goals_used = 2),
    CHECK (purpose NOT IN ('match', 'tournament') OR balls_used >= 6),
    CHECK (purpose != 'tournament' OR balls_used >= 12),
    CHECK (helmets_used = guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR hurleys_used = guests)
);
CREATE INDEX hurling_bookings_pitch_window
    ON hurling_bookings (pitch_id, status, starts_at, ends_at);
CREATE INDEX hurling_bookings_customer
    ON hurling_bookings (customer_id, status);
        """,
    ),
    (
        152,
        """
CREATE TABLE korfball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor', 'beach')),
    court_size TEXT NOT NULL DEFAULT 'full'
        CHECK (court_size IN ('full', 'half')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('maple', 'synthetic', 'artificial-grass',
            'acrylic', 'sand')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 1800 AND 4000),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1800 AND 2100),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 700 AND 1500),
    korfs INTEGER NOT NULL DEFAULT 2 CHECK (korfs IN (1, 2)),
    korf_height_cm INTEGER NOT NULL DEFAULT 350
        CHECK (korf_height_cm IN (250, 300, 350)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 500),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    shot_clock INTEGER NOT NULL DEFAULT 0 CHECK (shot_clock IN (0, 1)),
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
    CHECK ((court_size = 'full' AND capacity BETWEEN 16 AND 32
            AND length_cm BETWEEN 3800 AND 4000 AND korfs = 2)
        OR (court_size = 'half' AND capacity BETWEEN 8 AND 20
            AND length_cm BETWEEN 1800 AND 2100 AND korfs = 1)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 700 AND 1500
            AND floodlit = 0 AND surface IN ('maple', 'synthetic'))
        OR (kind = 'outdoor' AND ceiling_cm = 0
            AND surface IN ('synthetic', 'artificial-grass', 'acrylic'))
        OR (kind = 'beach' AND ceiling_cm = 0 AND floodlit = 0
            AND court_size = 'half' AND surface = 'sand')),
    CHECK (shot_clock = 0 OR scoreboard = 1)
);
CREATE INDEX korfball_courts_kind_status
    ON korfball_courts (kind, status, code);
CREATE TABLE korfball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES korfball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 32),
    format TEXT NOT NULL DEFAULT 'eight-a-side'
        CHECK (format IN ('eight-a-side', 'four-a-side',
            'mono-korfball', 'shooting-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('mixed', 'junior', 'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    second_referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'size-5'
        CHECK (ball_size IN ('size-4', 'size-5')),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves BETWEEN 1 AND 2),
    half_minutes INTEGER NOT NULL DEFAULT 25
        CHECK (half_minutes IN (15, 20, 25, 30)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5)),
    korfs_used INTEGER NOT NULL DEFAULT 2 CHECK (korfs_used IN (1, 2)),
    shot_clock_seconds INTEGER NOT NULL DEFAULT 0
        CHECK (shot_clock_seconds IN (0, 25)),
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
    CHECK ((format = 'eight-a-side' AND guests >= 16 AND korfs_used = 2
            AND half_minutes IN (25, 30))
        OR (format = 'four-a-side' AND guests >= 8 AND korfs_used = 1
            AND half_minutes IN (15, 20))
        OR (format = 'mono-korfball' AND guests >= 8 AND korfs_used = 1
            AND half_minutes IN (15, 20))
        OR (format = 'shooting-practice' AND guests >= 1
            AND korfs_used = 1)),
    CHECK (format != 'shooting-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (second_referee != '' AND level != 'beginner'
            AND shot_clock_seconds = 25)),
    CHECK (second_referee = '' OR second_referee != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (ball_size = 'size-4' AND half_minutes <= 20)),
    CHECK (youngest_age < 12 OR ball_size = 'size-5'),
    CHECK (purpose NOT IN ('match', 'tournament') OR halves = 2),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (purpose NOT IN ('match', 'tournament') OR balls_used >= 2)
);
CREATE INDEX korfball_bookings_court_window
    ON korfball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX korfball_bookings_customer
    ON korfball_bookings (customer_id, status);
        """,
    ),
    (
        153,
        """
CREATE TABLE shinty_pitches (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'full'
        CHECK (kind IN ('full', 'training', 'indoor')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'hybrid', 'artificial',
            'synthetic', 'sport-court')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 3000 AND 15500),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1800 AND 7300),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 500 AND 1200),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 1000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    goal_nets INTEGER NOT NULL DEFAULT 0 CHECK (goal_nets IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    caman_sets INTEGER NOT NULL DEFAULT 0
        CHECK (caman_sets >= 0 AND caman_sets <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    boot_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (boot_pairs >= 0 AND boot_pairs <= capacity),
    keeper_kits INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits BETWEEN 0 AND 4),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    caman_cents INTEGER NOT NULL DEFAULT 0 CHECK (caman_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'full' AND capacity BETWEEN 24 AND 40
            AND length_cm BETWEEN 12800 AND 15500
            AND width_cm BETWEEN 6400 AND 7300 AND goals = 2
            AND ceiling_cm = 0 AND boards = 0
            AND surface IN ('grass', 'hybrid', 'artificial'))
        OR (kind = 'training' AND capacity BETWEEN 12 AND 24
            AND length_cm BETWEEN 6000 AND 9000
            AND width_cm BETWEEN 3500 AND 5000
            AND ceiling_cm = 0 AND boards = 0)
        OR (kind = 'indoor' AND capacity BETWEEN 12 AND 20
            AND length_cm BETWEEN 3000 AND 4500
            AND width_cm BETWEEN 1800 AND 2500 AND goals = 2
            AND ceiling_cm BETWEEN 500 AND 1200 AND floodlit = 0
            AND surface IN ('synthetic', 'sport-court')))
);
CREATE INDEX shinty_pitches_kind_status
    ON shinty_pitches (kind, status, code);
CREATE TABLE shinty_bookings (
    id INTEGER PRIMARY KEY,
    pitch_id INTEGER NOT NULL REFERENCES shinty_pitches(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 40),
    format TEXT NOT NULL DEFAULT 'twelve-a-side'
        CHECK (format IN ('twelve-a-side', 'six-a-side',
            'skills-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching',
            'tournament')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'all-levels', 'advanced')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    goal_judge TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves IN (1, 2)),
    half_minutes INTEGER NOT NULL DEFAULT 45
        CHECK (half_minutes IN (20, 25, 30, 35, 40, 45)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 10, 20)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 30),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    camans_used INTEGER NOT NULL DEFAULT 0
        CHECK (camans_used >= 0 AND camans_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    keeper_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits_used BETWEEN 0 AND 4),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    caman_cents INTEGER NOT NULL DEFAULT 0 CHECK (caman_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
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
    CHECK ((format = 'twelve-a-side' AND guests >= 24
            AND goals_used = 2)
        OR (format = 'six-a-side' AND guests >= 12
            AND goals_used = 2 AND half_minutes <= 30)
        OR (format = 'skills-practice' AND guests >= 1
            AND keeper_kits_used <= 2)),
    CHECK (format != 'skills-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (goal_judge != '' AND level != 'beginner')),
    CHECK (goal_judge = '' OR goal_judge != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 7 AND youngest_age < 18
            AND half_minutes <= 30)),
    CHECK (youngest_age = 0 OR youngest_age >= 7),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR half_minutes <= 25),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (halves = 2 AND balls_used >= 2
            AND keeper_kits_used >= 2 AND camans_used >= guests)),
    CHECK (format != 'twelve-a-side'
        OR purpose NOT IN ('match', 'tournament')
        OR half_minutes >= 40),
    CHECK (division != 'women'
        OR purpose NOT IN ('match', 'tournament')
        OR half_minutes <= 40),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament')
);
CREATE INDEX shinty_bookings_pitch_window
    ON shinty_bookings (pitch_id, status, starts_at, ends_at);
CREATE INDEX shinty_bookings_customer
    ON shinty_bookings (customer_id, status);
        """,
    ),
)
