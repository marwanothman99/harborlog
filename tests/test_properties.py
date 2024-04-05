"""Seeded property and fuzz tests.

Every generator is driven by ``random.Random`` with a fixed seed, so a
failure reproduces exactly. Oracles are brute force (day sets, exact
fractions) rather than re-derivations of the production formulas.
"""

from __future__ import annotations

import calendar
import itertools
import random
import re
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

import pytest

from moorwise.cli import main
from moorwise.errors import ValidationError
from moorwise.pricing import format_money, parse_money, prorate_monthly, split_cents
from moorwise.scheduling import Booking, merge_busy, occupied_nights, overlaps

EPOCH = date(2026, 1, 1)
MONEY_SHAPE = re.compile(r"\$\d{1,3}(?:,\d{3})*\.\d{2}")


def _rng(seed: int) -> random.Random:
    # Seeded test data only; nothing here needs cryptographic randomness.
    return random.Random(seed)  # noqa: S311


def _random_interval(rng: random.Random, span_days: int = 90) -> tuple[date, date]:
    start = EPOCH + timedelta(days=rng.randrange(span_days))
    return start, start + timedelta(days=rng.randrange(1, 30))


def _day_set(start: date, end: date) -> set[date]:
    return {start + timedelta(days=offset) for offset in range((end - start).days)}


def _random_bookings(rng: random.Random, count: int) -> list[Booking]:
    bookings = []
    for booking_id in range(1, count + 1):
        start, end = _random_interval(rng)
        bookings.append(
            Booking(
                booking_id=booking_id,
                berth_id=rng.randrange(1, 4),
                start=start,
                end=end,
            )
        )
    rng.shuffle(bookings)
    return bookings


# --- split_cents ------------------------------------------------------------


@pytest.mark.parametrize("seed", range(8))
def test_split_cents_preserves_total_and_stays_within_a_cent(seed: int) -> None:
    rng = _rng(10_000 + seed)
    for _ in range(250):
        total = rng.choice(
            [
                rng.randrange(0, 20),
                rng.randrange(0, 100_000),
                rng.randrange(0, 10**12),
            ]
        )
        weights = [rng.randrange(1, 1_000) for _ in range(rng.randrange(1, 13))]

        parts = split_cents(total, weights)

        assert len(parts) == len(weights)
        assert sum(parts) == total
        assert all(part >= 0 for part in parts)
        weight_sum = sum(weights)
        for part, weight in zip(parts, weights, strict=True):
            exact_share = Fraction(total * weight, weight_sum)
            assert abs(part - exact_share) < 1
        # Deterministic: same inputs, same allocation, every time.
        assert split_cents(total, weights) == parts


def test_split_cents_equal_weights_differ_by_at_most_one() -> None:
    rng = _rng(10_100)
    for _ in range(200):
        total = rng.randrange(0, 100_000)
        count = rng.randrange(1, 25)
        parts = split_cents(total, [rng.randrange(1, 50)] * count)
        assert sum(parts) == total
        assert max(parts) - min(parts) <= 1


# --- parse_money / format_money ---------------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_money_round_trip(seed: int) -> None:
    rng = _rng(20_000 + seed)
    samples = [0, 1, 9, 10, 99, 100, 101, 999, 100_000, 123_456_789]
    samples += [
        rng.choice(
            [
                rng.randrange(0, 1_000),
                rng.randrange(0, 10**9),
                rng.randrange(0, 10**15),
            ]
        )
        for _ in range(250)
    ]
    for cents in samples:
        text = format_money(cents)
        assert MONEY_SHAPE.fullmatch(text), text
        assert parse_money(text) == cents
        # Surrounding whitespace and a dropped dollar sign parse the same.
        assert parse_money(f"  {text}  ") == cents
        assert parse_money(text.removeprefix("$")) == cents


@pytest.mark.parametrize("seed", range(6))
def test_parse_money_garbage_only_raises_validation_error(seed: int) -> None:
    rng = _rng(21_000 + seed)
    alphabet = "0123456789$.,-+/abcXYZ \t€£¥_eE\x00"
    for _ in range(400):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 25)))
        try:
            cents = parse_money(text)
        except ValidationError as exc:
            assert exc.code == "invalid_money", (text, exc.code)
        else:
            # Anything that does parse is a non-negative amount that
            # survives a format/parse round trip unchanged.
            assert cents >= 0, text
            assert parse_money(format_money(cents)) == cents


def test_parse_money_mutated_valid_amounts_never_crash() -> None:
    rng = _rng(21_100)
    for _ in range(400):
        text = list(format_money(rng.randrange(0, 10**9)))
        for _ in range(rng.randrange(1, 4)):
            if text:
                text[rng.randrange(len(text))] = rng.choice("$.,-abcXYZ 0123456789")
        mutated = "".join(text)
        try:
            cents = parse_money(mutated)
        except ValidationError as exc:
            assert exc.code == "invalid_money", (mutated, exc.code)
        else:
            assert parse_money(format_money(cents)) == cents


# --- scheduling vs brute-force day sets --------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_overlaps_matches_day_set_intersection(seed: int) -> None:
    rng = _rng(30_000 + seed)
    for _ in range(300):
        a_start, a_end = _random_interval(rng)
        b_start, b_end = _random_interval(rng)
        expected = bool(_day_set(a_start, a_end) & _day_set(b_start, b_end))
        assert overlaps(a_start, a_end, b_start, b_end) is expected
        assert overlaps(b_start, b_end, a_start, a_end) is expected


def test_overlaps_adjacent_intervals_never_overlap() -> None:
    rng = _rng(30_100)
    for _ in range(200):
        start, end = _random_interval(rng)
        after = end + timedelta(days=rng.randrange(1, 30))
        assert overlaps(start, end, end, after) is False
        before = start - timedelta(days=rng.randrange(1, 30))
        assert overlaps(before, start, start, end) is False


@pytest.mark.parametrize("seed", range(6))
def test_merge_busy_matches_occupied_day_set(seed: int) -> None:
    rng = _rng(31_000 + seed)
    for _ in range(120):
        bookings = _random_bookings(rng, rng.randrange(0, 15))
        berth_id = rng.randrange(1, 5)

        merged = merge_busy(bookings, berth_id)

        expected_days: set[date] = set()
        for booking in bookings:
            if booking.berth_id == berth_id:
                expected_days |= _day_set(booking.start, booking.end)
        merged_days: set[date] = set()
        for start, end in merged:
            assert start < end
            merged_days |= _day_set(start, end)
        assert merged_days == expected_days
        # Sorted, disjoint, and never merely adjacent (those would merge).
        for (_, prev_end), (next_start, _) in itertools.pairwise(merged):
            assert next_start > prev_end


@pytest.mark.parametrize("seed", range(6))
def test_occupied_nights_matches_clipped_day_sets(seed: int) -> None:
    rng = _rng(32_000 + seed)
    for _ in range(120):
        bookings = _random_bookings(rng, rng.randrange(0, 15))
        window_start, window_end = _random_interval(rng, span_days=60)
        window = _day_set(window_start, window_end)

        # Overlapping bookings count once per booking, not once per night.
        expected = sum(len(_day_set(booking.start, booking.end) & window) for booking in bookings)
        assert occupied_nights(bookings, window_start, window_end) == expected
        assert occupied_nights(iter(bookings), window_start, window_end) == expected


# --- prorate_monthly ----------------------------------------------------------


def _prorate_oracle(monthly_cents: int, start: date, end: date) -> int:
    """Brute force: sum one exact fraction per day, round half-up once."""
    total = Fraction(0)
    cursor = start
    while cursor < end:
        days_in_month = calendar.monthrange(cursor.year, cursor.month)[1]
        total += Fraction(monthly_cents, days_in_month)
        cursor += timedelta(days=1)
    return (2 * total.numerator + total.denominator) // (2 * total.denominator)


@pytest.mark.parametrize("seed", range(6))
def test_prorate_monthly_matches_per_day_oracle(seed: int) -> None:
    rng = _rng(40_000 + seed)
    for _ in range(150):
        monthly = rng.choice(
            [rng.randrange(0, 100), rng.randrange(0, 500_000), rng.randrange(0, 10**9)]
        )
        start = date(rng.randrange(2023, 2031), rng.randrange(1, 13), rng.randrange(1, 29))
        end = start + timedelta(days=rng.randrange(1, 400))
        result = prorate_monthly(monthly, start, end)
        assert result == _prorate_oracle(monthly, start, end)
        assert result >= 0


@pytest.mark.parametrize("seed", range(4))
def test_prorate_full_calendar_month_is_exactly_the_monthly_rate(seed: int) -> None:
    rng = _rng(41_000 + seed)
    for _ in range(100):
        year = rng.randrange(2020, 2035)
        month = rng.randrange(1, 13)
        monthly = rng.randrange(0, 10**9)
        first = date(year, month, 1)
        next_month = first + timedelta(days=calendar.monthrange(year, month)[1])
        assert prorate_monthly(monthly, first, next_month) == monthly


@pytest.mark.parametrize("seed", range(4))
def test_prorate_parts_of_a_month_sum_to_the_whole_within_a_cent(seed: int) -> None:
    rng = _rng(42_000 + seed)
    for _ in range(150):
        year = rng.randrange(2020, 2035)
        month = rng.randrange(1, 13)
        monthly = rng.randrange(0, 500_000)
        first = date(year, month, 1)
        days_in_month = calendar.monthrange(year, month)[1]
        next_month = first + timedelta(days=days_in_month)
        cut = first + timedelta(days=rng.randrange(1, days_in_month))
        parts = prorate_monthly(monthly, first, cut) + prorate_monthly(monthly, cut, next_month)
        # Each part rounds half-up once, so two parts drift by at most 1.
        assert abs(parts - monthly) <= 1


@pytest.mark.parametrize("seed", range(4))
def test_prorate_split_interval_additivity_and_monotonicity(seed: int) -> None:
    rng = _rng(43_000 + seed)
    for _ in range(150):
        monthly = rng.randrange(0, 500_000)
        start = date(rng.randrange(2023, 2031), rng.randrange(1, 13), rng.randrange(1, 29))
        cut = start + timedelta(days=rng.randrange(1, 90))
        end = cut + timedelta(days=rng.randrange(1, 90))
        whole = prorate_monthly(monthly, start, end)
        parts = prorate_monthly(monthly, start, cut) + prorate_monthly(monthly, cut, end)
        assert abs(parts - whole) <= 1
        # Longer stay or higher rate never charges less.
        assert prorate_monthly(monthly, start, end + timedelta(days=7)) >= whole
        assert prorate_monthly(monthly + rng.randrange(0, 10_000), start, end) >= whole


# --- CLI fuzz -----------------------------------------------------------------

_COMMANDS = [
    "init",
    "doctor",
    "customer",
    "vessel",
    "berth",
    "reservation",
    "contract",
    "invoice",
    "meter",
    "work",
    "waitlist",
    "fuel",
    "yard",
    "crew",
    "csv",
    "event",
    "pass",
    "tariff",
    "locker",
    "service",
    "mooring",
    "credit",
    "winter",
    "regatta",
    "deposit",
    "dunning",
    "stack",
    "document",
    "credit-limit",
    "pedestal",
    "brokerage",
    "plan",
    "waste",
    "key",
    "charter",
    "sublet",
    "storm",
    "membership",
    "bank",
    "incident",
    "tender",
    "visitor",
    "report",
    "export",
    "import",
    "backup",
    "restore",
    "audit",
]

_ACTIONS = [
    "add",
    "list",
    "show",
    "status",
    "book",
    "create",
    "cancel",
    "report",
    "invoice",
    "issue",
    "pay",
    "void",
    "check",
    "quote",
    "open",
    "overdue",
    "expire",
    "renew",
    "end",
    "activate",
    "terminate",
    "complete",
    "skip",
    "done",
    "generate",
    "readiness",
    "discount",
    "auto-match",
    "lines",
    "spots",
    "boats",
    "bookings",
    "events",
    "actions",
    "tiers",
    "assignments",
    "listings",
    "offers",
    "visits",
    "due",
    "containers",
    "deposits",
    "collections",
    "issues",
    "candidates",
    "moves",
    "entries",
    "results",
    "expiring",
    "expired",
    "compliance",
    "rentals",
    "stays",
    "queue",
    "sla",
    "recurring",
    "matches",
    "availability",
    "weekly",
    "payroll",
    "statement",
    "insurance",
    "occupancy",
    "arrears",
    "revenue",
    "customers",
]

_FLAGS = [
    "--json",
    "--verbose",
    "--actor",
    "--db",
    "--name",
    "--email",
    "--code",
    "--customer-id",
    "--vessel-id",
    "--berth-id",
    "--limit",
    "--status",
    "--search",
    "--start",
    "--end",
    "--due",
    "--date",
    "--amount-cents",
    "--amount",
    "--method",
    "--line",
    "--monthly-cents",
    "--nightly-cents",
    "--length-cm",
    "--beam-cm",
    "--draft-cm",
    "--registration",
    "--pontoon",
    "--reason",
    "--out",
    "--unknown-flag",
    "--nam",
    "-h",
    "--help",
    "--version",
    "--",
    "-",
]

_VALUES = [
    "0",
    "1",
    "2",
    "-1",
    "999",
    "1000000000000",
    "abc",
    "",
    "2027-01-01",
    "2027-12-31",
    "2027-13-40",
    "2027/01/01",
    "tomorrow",
    "2027-01-01T09:00",
    "12.34",
    "$1,234.56",
    "-5.00",
    "ada@example.com",
    "not-an-email",
    "Ada Lovelace",
    "A1",
    "REG-1",
    "active",
    "suspended",
    "closed",
    "available",
    "maintenance",
    "card",
    "cash",
    "Berthing:1:29925",
    "garbage:line",
    "x" * 200,
    "ünïcödé-🚤",
    "'; DROP TABLE customers; --",
    "../../etc/passwd",
]


def _date_token(rng: random.Random) -> str:
    if rng.random() < 0.7:
        day = date(2027, 1, 1) + timedelta(days=rng.randrange(0, 730))
        return day.isoformat()
    return rng.choice(["2027-13-40", "tomorrow", "", "2027/01/01", "0000-00-00"])


def _id_token(rng: random.Random) -> str:
    return rng.choice(["0", "1", "2", "3", "-1", "999", "abc", "1.5", ""])


def _structured_argv(rng: random.Random, tmp_path: Path) -> list[str]:
    kind = rng.randrange(10)
    if kind == 0:
        return rng.choice(
            [
                [
                    "customer",
                    "add",
                    "--name",
                    rng.choice(_VALUES),
                    "--email",
                    rng.choice(_VALUES),
                ],
                ["customer", "list", "--limit", _id_token(rng)],
                ["customer", "show", _id_token(rng)],
                [
                    "customer",
                    "status",
                    _id_token(rng),
                    rng.choice(["active", "suspended", "closed", "bogus"]),
                ],
            ]
        )
    if kind == 1:
        return rng.choice(
            [
                ["vessel", "list", "--customer-id", _id_token(rng)],
                ["vessel", "show", _id_token(rng)],
                ["berth", "list", "--status", rng.choice(_VALUES)],
                ["berth", "show", _id_token(rng)],
                [
                    "berth",
                    "availability",
                    _id_token(rng),
                    "--earliest",
                    _date_token(rng),
                    "--nights",
                    _id_token(rng),
                ],
            ]
        )
    if kind == 2:
        return rng.choice(
            [
                [
                    "reservation",
                    "book",
                    "--vessel-id",
                    _id_token(rng),
                    "--berth-id",
                    _id_token(rng),
                    "--start",
                    _date_token(rng),
                    "--end",
                    _date_token(rng),
                ],
                ["reservation", "list", "--status", rng.choice(_VALUES)],
                ["reservation", rng.choice(["show", "cancel", "check-in"]), _id_token(rng)],
            ]
        )
    if kind == 3:
        return rng.choice(
            [
                [
                    "contract",
                    "create",
                    "--vessel-id",
                    _id_token(rng),
                    "--berth-id",
                    _id_token(rng),
                    "--start",
                    _date_token(rng),
                    "--end",
                    _date_token(rng),
                    "--monthly-cents",
                    _id_token(rng),
                ],
                ["contract", "list"],
                [
                    "contract",
                    rng.choice(["show", "activate", "end", "terminate"]),
                    _id_token(rng),
                ],
            ]
        )
    if kind == 4:
        return rng.choice(
            [
                [
                    "invoice",
                    "create",
                    "--customer-id",
                    _id_token(rng),
                    "--due",
                    _date_token(rng),
                    "--line",
                    rng.choice(_VALUES),
                ],
                ["invoice", "list", "--overdue-as-of", _date_token(rng)],
                ["invoice", "show", _id_token(rng)],
                ["invoice", "issue", _id_token(rng), "--date", _date_token(rng)],
                [
                    "invoice",
                    "pay",
                    _id_token(rng),
                    "--amount",
                    rng.choice(_VALUES),
                    "--method",
                    rng.choice(["card", "cash", "transfer", "other", "bogus"]),
                    "--date",
                    _date_token(rng),
                ],
                ["invoice", "void", _id_token(rng), "--reason", rng.choice(_VALUES)],
                ["invoice", "late-fee", _id_token(rng)],
            ]
        )
    if kind == 5:
        return rng.choice(
            [
                [
                    "report",
                    "occupancy",
                    "--start",
                    _date_token(rng),
                    "--end",
                    _date_token(rng),
                ],
                ["report", rng.choice(["arrears", "revenue"])],
                ["report", "customers", "--limit", _id_token(rng)],
                ["report", "statement", "--customer-id", _id_token(rng)],
                ["report", "insurance", "--within-days", _id_token(rng)],
                ["audit", "list", "--limit", _id_token(rng)],
                ["doctor"],
            ]
        )
    if kind == 6:
        # File-touching commands, confined to the test's tmp directory.
        return rng.choice(
            [
                ["export", "--out", str(tmp_path / "export.json")],
                ["backup", str(tmp_path / "backup.db")],
                ["import", str(tmp_path / rng.choice(["missing.json", "export.json"]))],
                [
                    "restore",
                    str(tmp_path / rng.choice(["missing.db", "backup.db"])),
                    str(tmp_path / "restored.db"),
                ],
                ["init"],
            ]
        )
    if kind == 7:
        command, action = rng.choice(
            [
                ("fuel", "status"),
                ("fuel", "report"),
                ("fuel", "tank-list"),
                ("yard", "list"),
                ("yard", "report"),
                ("waste", "status"),
                ("waste", "containers"),
                ("event", "list"),
                ("event", "report"),
                ("pass", "list"),
                ("pass", "report"),
                ("tariff", "list"),
                ("locker", "list"),
                ("locker", "rentals"),
                ("service", "list"),
                ("service", "report"),
                ("mooring", "list"),
                ("mooring", "stays"),
                ("credit", "list"),
                ("credit", "report"),
                ("winter", "bookings"),
                ("winter", "report"),
                ("regatta", "list"),
                ("regatta", "entries"),
                ("deposit", "list"),
                ("deposit", "report"),
                ("dunning", "candidates"),
                ("dunning", "list"),
                ("stack", "bookings"),
                ("stack", "moves"),
                ("document", "list"),
                ("document", "expiring"),
                ("document", "expired"),
                ("credit-limit", "report"),
                ("pedestal", "list"),
                ("pedestal", "assignments"),
                ("brokerage", "listings"),
                ("brokerage", "offers"),
                ("plan", "list"),
                ("plan", "visits"),
                ("plan", "due"),
                ("key", "list"),
                ("key", "issues"),
                ("key", "overdue"),
                ("charter", "boats"),
                ("charter", "bookings"),
                ("charter", "report"),
                ("sublet", "list"),
                ("sublet", "report"),
                ("storm", "events"),
                ("storm", "actions"),
                ("storm", "report"),
                ("membership", "tiers"),
                ("membership", "list"),
                ("membership", "report"),
                ("bank", "lines"),
                ("bank", "report"),
                ("incident", "list"),
                ("incident", "open"),
                ("incident", "overdue"),
                ("incident", "report"),
                ("tender", "spots"),
                ("tender", "assignments"),
                ("visitor", "list"),
                ("visitor", "report"),
                ("work", "queue"),
                ("work", "sla"),
                ("work", "recurring"),
                ("crew", "staff-list"),
                ("crew", "shift-list"),
            ]
        )
        return [command, action]
    if kind == 8:
        command = rng.choice(_COMMANDS)
        action = rng.choice(_ACTIONS)
        argv = [command, action]
        if rng.random() < 0.7:
            argv.append(_id_token(rng))
        return argv
    # Pure token soup from the whole vocabulary.
    vocabulary = _COMMANDS + _ACTIONS + _FLAGS + _VALUES
    return [rng.choice(vocabulary) for _ in range(rng.randrange(0, 9))]


def test_cli_fuzz_never_tracebacks_and_exits_0_1_or_2(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Any stray relative path a fuzzed command writes lands in tmp_path.
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "fuzz.db"

    def run(argv: list[str]) -> int:
        try:
            code = main(argv)
        except SystemExit as exc:
            # Argparse exits directly on malformed flags / --help / --version.
            assert isinstance(exc.code, int), (argv, exc.code)
            code = exc.code
        captured = capsys.readouterr()
        assert "Traceback" not in captured.out, argv
        assert "Traceback" not in captured.err, argv
        assert code in (0, 1, 2), (argv, code)
        return code

    # Seed one customer, vessel, and berth so structured commands can
    # reach real domain logic instead of only bouncing off empty tables.
    assert run(["--db", str(db), "init"]) == 0
    assert (
        run(
            [
                "--db",
                str(db),
                "customer",
                "add",
                "--name",
                "Ada Lovelace",
                "--email",
                "ada@example.com",
            ]
        )
        == 0
    )
    assert (
        run(
            [
                "--db",
                str(db),
                "berth",
                "add",
                "--code",
                "A1",
                "--pontoon",
                "A",
                "--length-cm",
                "1200",
                "--beam-cm",
                "450",
                "--draft-cm",
                "250",
                "--nightly-cents",
                "4500",
            ]
        )
        == 0
    )
    assert (
        run(
            [
                "--db",
                str(db),
                "vessel",
                "add",
                "--customer-id",
                "1",
                "--name",
                "Analytical",
                "--registration",
                "REG-1",
                "--length-cm",
                "1000",
                "--beam-cm",
                "350",
                "--draft-cm",
                "180",
                "--insurance-expiry",
                "2027-12-31",
            ]
        )
        == 0
    )

    rng = _rng(50_000)
    exit_codes: set[int] = set()
    for _ in range(200):
        argv = ["--db", str(db)]
        if rng.random() < 0.3:
            argv.append("--json")
        if rng.random() < 0.2:
            argv += ["--actor", rng.choice(["fuzz-operator", "", "  ", "ünïcödé"])]
        argv += _structured_argv(rng, tmp_path)
        exit_codes.add(run(argv))

    # The fuzz corpus genuinely exercises success and refusal paths,
    # not just one trivial outcome.
    assert 0 in exit_codes
    assert exit_codes & {1, 2}
