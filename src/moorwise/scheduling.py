"""Berth scheduling: half-open reservation intervals and physical fit.

A reservation occupies ``[start, end)``: the checkout day (``end``) is free
for the next vessel, so a booking ending on the day another begins does not
conflict with it.  All lengths are centimetres and all dates are plain
``datetime.date`` values.  Bad input raises
:class:`moorwise.errors.ValidationError` with a stable ``code``; nothing is
silently corrected or clamped.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from moorwise.errors import ValidationError

__all__ = [
    "Booking",
    "Dimensions",
    "FitResult",
    "berth_fits",
    "find_conflicts",
    "merge_busy",
    "next_available",
    "occupied_nights",
    "occupancy_basis_points",
    "overlaps",
]


def _validate_date(value: date, name: str) -> None:
    # datetime is a date subclass but does not compare with plain dates.
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ValidationError(
            "invalid_date", f"{name} must be a date, got {type(value).__name__}"
        )


def _validate_interval(start: date, end: date, label: str = "interval") -> None:
    _validate_date(start, f"{label} start")
    _validate_date(end, f"{label} end")
    if end <= start:
        raise ValidationError(
            "invalid_interval",
            f"{label} end {end.isoformat()} must be after start {start.isoformat()}",
        )


def _validate_int(value: int, name: str, code: str, minimum: int) -> None:
    # bool is an int subclass; True is not a measurement or a count here.
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValidationError(
            code, f"{name} must be an integer >= {minimum}, got {value!r}"
        )


def overlaps(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    """Return whether half-open intervals ``[a_start, a_end)`` and
    ``[b_start, b_end)`` share at least one night.

    Adjacent intervals (one ends the day the other starts) do not overlap.
    Both intervals must satisfy ``end > start``.
    """
    _validate_interval(a_start, a_end, "first interval")
    _validate_interval(b_start, b_end, "second interval")
    return a_start < b_end and b_start < a_end


@dataclass(frozen=True)
class Dimensions:
    """Physical size in centimetres; every dimension must be positive."""

    length_cm: int
    beam_cm: int
    draft_cm: int

    def __post_init__(self) -> None:
        for name, value in (
            ("length_cm", self.length_cm),
            ("beam_cm", self.beam_cm),
            ("draft_cm", self.draft_cm),
        ):
            _validate_int(value, name, "invalid_dimensions", 1)


@dataclass(frozen=True)
class FitResult:
    """Outcome of :func:`berth_fits`; ``reasons`` is empty iff ``fits``."""

    fits: bool
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.fits, bool) or not isinstance(self.reasons, tuple):
            raise ValidationError(
                "invalid_fit_result", "fits must be a bool and reasons a tuple of str"
            )
        if any(not isinstance(reason, str) or not reason for reason in self.reasons):
            raise ValidationError(
                "invalid_fit_result", "each reason must be a non-empty string"
            )
        if self.fits == bool(self.reasons):
            raise ValidationError(
                "invalid_fit_result",
                "reasons must be empty exactly when the vessel fits",
            )


def berth_fits(
    vessel: Dimensions, berth: Dimensions, clearance_cm: int = 50
) -> FitResult:
    """Check whether ``vessel`` fits in ``berth`` with ``clearance_cm`` spare.

    Length and beam need ``vessel + clearance <= berth``; draft needs no
    clearance but must not exceed the berth draft.  Each failing dimension
    contributes one reason naming the dimension and the numbers involved.
    """
    _validate_int(clearance_cm, "clearance_cm", "invalid_clearance", 0)
    reasons: list[str] = []
    for name, vessel_cm, berth_cm in (
        ("length", vessel.length_cm, berth.length_cm),
        ("beam", vessel.beam_cm, berth.beam_cm),
    ):
        required_cm = vessel_cm + clearance_cm
        if required_cm > berth_cm:
            reasons.append(
                f"{name}: vessel {vessel_cm}cm + clearance {clearance_cm}cm "
                f"= {required_cm}cm exceeds berth {berth_cm}cm"
            )
    if vessel.draft_cm > berth.draft_cm:
        reasons.append(
            f"draft: vessel {vessel.draft_cm}cm exceeds berth {berth.draft_cm}cm"
        )
    return FitResult(fits=not reasons, reasons=tuple(reasons))


@dataclass(frozen=True)
class Booking:
    """One berth reservation over the half-open interval ``[start, end)``."""

    booking_id: int
    berth_id: int
    start: date
    end: date

    def __post_init__(self) -> None:
        _validate_int(self.booking_id, "booking_id", "invalid_booking", 1)
        _validate_int(self.berth_id, "berth_id", "invalid_booking", 1)
        _validate_interval(self.start, self.end, "booking interval")


def find_conflicts(
    bookings: Iterable[Booking],
    berth_id: int,
    start: date,
    end: date,
    exclude_booking_id: int | None = None,
) -> list[Booking]:
    """Bookings on ``berth_id`` overlapping ``[start, end)``.

    ``exclude_booking_id`` omits one booking (e.g. the reservation being
    moved).  Results are sorted by start, then booking id.
    """
    _validate_int(berth_id, "berth_id", "invalid_berth_id", 1)
    if exclude_booking_id is not None:
        _validate_int(exclude_booking_id, "exclude_booking_id", "invalid_booking_id", 1)
    _validate_interval(start, end)
    conflicts = [
        booking
        for booking in bookings
        if booking.berth_id == berth_id
        and booking.booking_id != exclude_booking_id
        and overlaps(booking.start, booking.end, start, end)
    ]
    conflicts.sort(key=lambda booking: (booking.start, booking.booking_id))
    return conflicts


def merge_busy(bookings: Iterable[Booking], berth_id: int) -> list[tuple[date, date]]:
    """Merged busy intervals for one berth, sorted by start.

    Overlapping and merely adjacent intervals merge into one, since there
    is no free night between a checkout and a same-day checkin.
    """
    _validate_int(berth_id, "berth_id", "invalid_berth_id", 1)
    intervals = sorted(
        (booking.start, booking.end) for booking in bookings if booking.berth_id == berth_id
    )
    merged: list[tuple[date, date]] = []
    for start, end in intervals:
        _validate_interval(start, end, "booking interval")
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def next_available(
    bookings: Iterable[Booking],
    berth_id: int,
    earliest: date,
    nights: int,
    horizon_days: int = 365,
) -> date | None:
    """First start ``>= earliest`` with ``[start, start + nights)`` free.

    The whole stay must end by ``earliest + horizon_days``; returns ``None``
    when no start inside that horizon works.
    """
    _validate_int(berth_id, "berth_id", "invalid_berth_id", 1)
    _validate_date(earliest, "earliest")
    _validate_int(nights, "nights", "invalid_nights", 1)
    _validate_int(horizon_days, "horizon_days", "invalid_horizon", 1)
    deadline = earliest + timedelta(days=horizon_days)
    stay = timedelta(days=nights)
    candidate = earliest
    for busy_start, busy_end in merge_busy(bookings, berth_id):
        if busy_end <= candidate:
            continue
        if candidate + stay <= busy_start:
            break
        candidate = busy_end
    if candidate + stay <= deadline:
        return candidate
    return None


def occupied_nights(bookings: Iterable[Booking], start: date, end: date) -> int:
    """Total booked berth-nights clipped to the window ``[start, end)``.

    Each booking counts separately, so overlapping bookings on the same
    berth count once per booking; the caller passes active bookings only.
    """
    _validate_interval(start, end)
    total = 0
    for booking in bookings:
        _validate_interval(booking.start, booking.end, "booking interval")
        clipped_start = max(start, booking.start)
        clipped_end = min(end, booking.end)
        if clipped_end > clipped_start:
            total += (clipped_end - clipped_start).days
    return total


def occupancy_basis_points(
    bookings: Iterable[Booking], berth_count: int, start: date, end: date
) -> int:
    """Occupied share of ``berth_count`` berths over ``[start, end)``.

    Returns ``occupied / (berth_count * nights) * 10000`` floored to an
    integer (10000 = fully occupied).  The result is not clamped: it can
    exceed 10000 only if the caller passes overlapping bookings.
    """
    _validate_int(berth_count, "berth_count", "invalid_berth_count", 1)
    _validate_interval(start, end)
    occupied = occupied_nights(bookings, start, end)
    capacity_nights = berth_count * (end - start).days
    return occupied * 10000 // capacity_nights
