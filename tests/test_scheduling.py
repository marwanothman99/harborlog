"""Exact-value tests for harborlog.scheduling (half-open [start, end))."""

from datetime import date

import pytest

from harborlog.errors import ValidationError
from harborlog.scheduling import (
    Booking,
    Dimensions,
    FitResult,
    berth_fits,
    merge_busy,
    next_available,
    occupancy_basis_points,
    occupied_nights,
)


def d(day: int) -> date:
    return date(2026, 6, day)


def booking(booking_id: int, berth_id: int, start_day: int, end_day: int) -> Booking:
    return Booking(booking_id=booking_id, berth_id=berth_id, start=d(start_day), end=d(end_day))


# --- Dimensions / berth_fits --------------------------------------------------


@pytest.mark.parametrize(
    "dimensions",
    [(0, 400, 150), (1000, -1, 150), (1000, 400, 0)],
)
def test_dimensions_must_be_positive(dimensions: tuple[int, int, int]) -> None:
    with pytest.raises(ValidationError) as excinfo:
        Dimensions(*dimensions)
    assert excinfo.value.code == "invalid_dimensions"


def test_berth_fits_exactly_at_clearance_boundary() -> None:
    vessel = Dimensions(length_cm=1000, beam_cm=400, draft_cm=150)
    berth = Dimensions(length_cm=1050, beam_cm=450, draft_cm=150)
    # Length/beam exactly vessel + 50cm clearance; draft equal, no clearance.
    assert berth_fits(vessel, berth) == FitResult(fits=True, reasons=())
    assert berth_fits(vessel, berth, clearance_cm=50).fits is True


def test_berth_fits_one_cm_over_length() -> None:
    vessel = Dimensions(length_cm=1000, beam_cm=400, draft_cm=150)
    berth = Dimensions(length_cm=1049, beam_cm=450, draft_cm=150)
    assert berth_fits(vessel, berth) == FitResult(
        fits=False,
        reasons=("length: vessel 1000cm + clearance 50cm = 1050cm exceeds berth 1049cm",),
    )


def test_berth_fits_beam_and_draft_reasons_in_order() -> None:
    vessel = Dimensions(length_cm=1000, beam_cm=401, draft_cm=151)
    berth = Dimensions(length_cm=1050, beam_cm=450, draft_cm=150)
    assert berth_fits(vessel, berth).reasons == (
        "beam: vessel 401cm + clearance 50cm = 451cm exceeds berth 450cm",
        "draft: vessel 151cm exceeds berth 150cm",
    )


def test_berth_fits_zero_clearance_and_negative_clearance() -> None:
    vessel = Dimensions(length_cm=1000, beam_cm=400, draft_cm=150)
    assert berth_fits(vessel, vessel, clearance_cm=0) == FitResult(True, ())
    with pytest.raises(ValidationError) as excinfo:
        berth_fits(vessel, vessel, clearance_cm=-1)
    assert excinfo.value.code == "invalid_clearance"


def test_fit_result_reasons_empty_iff_fits() -> None:
    with pytest.raises(ValidationError) as excinfo:
        FitResult(fits=True, reasons=("length: too long",))
    assert excinfo.value.code == "invalid_fit_result"
    with pytest.raises(ValidationError):
        FitResult(fits=False, reasons=())


# --- merge_busy -----------------------------------------------------------------


def test_merge_busy_merges_adjacent_overlapping_and_nested() -> None:
    bookings = [
        booking(1, 7, 10, 12),
        booking(2, 7, 1, 5),
        booking(3, 7, 5, 8),  # adjacent to booking 2
        booking(4, 7, 7, 9),  # overlaps booking 3, adjacent-extends to 9
        booking(5, 7, 3, 4),  # nested inside booking 2
        booking(6, 8, 2, 20),  # other berth, ignored
    ]
    assert merge_busy(bookings, berth_id=7) == [(d(1), d(9)), (d(10), d(12))]
    assert merge_busy(bookings, berth_id=99) == []
    assert merge_busy([], berth_id=7) == []


# --- next_available -------------------------------------------------------------


def test_next_available_free_at_earliest_and_exact_fit_before_block() -> None:
    bookings = [booking(1, 7, 3, 6)]
    assert next_available(bookings, berth_id=7, earliest=d(1), nights=2) == d(1)
    assert next_available([], berth_id=7, earliest=d(1), nights=30) == d(1)


def test_next_available_jumps_over_a_block() -> None:
    bookings = [booking(1, 7, 3, 6), booking(2, 7, 6, 8), booking(3, 8, 8, 20)]
    # 3 nights from day 1 would hit the day-3 block; the merged block runs
    # to day 8 (other berth's booking does not matter).
    assert next_available(bookings, berth_id=7, earliest=d(1), nights=3) == d(8)
    # Starting inside a block jumps to its checkout day.
    assert next_available(bookings, berth_id=7, earliest=d(4), nights=1) == d(8)


def test_next_available_horizon_boundary_and_none_past_horizon() -> None:
    # Earliest day 1, horizon 10 days: stay must end by day 11.
    fits_exactly = [booking(1, 7, 1, 6)]
    assert next_available(fits_exactly, berth_id=7, earliest=d(1), nights=5, horizon_days=10) == d(
        6
    )
    blocked_too_long = [booking(1, 7, 1, 7)]
    assert (
        next_available(blocked_too_long, berth_id=7, earliest=d(1), nights=5, horizon_days=10)
        is None
    )
    # Stay longer than the whole horizon can never fit.
    assert next_available([], berth_id=7, earliest=d(1), nights=11, horizon_days=10) is None


@pytest.mark.parametrize(
    ("nights", "horizon_days", "code"),
    [(0, 365, "invalid_nights"), (-1, 365, "invalid_nights"), (1, 0, "invalid_horizon")],
)
def test_next_available_validates_nights_and_horizon(
    nights: int, horizon_days: int, code: str
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        next_available([], berth_id=7, earliest=d(1), nights=nights, horizon_days=horizon_days)
    assert excinfo.value.code == code


# --- occupied_nights / occupancy_basis_points -----------------------------------


def test_occupied_nights_clips_at_window_edges() -> None:
    bookings = [
        booking(1, 7, 5, 12),  # clipped to [10, 12): 2 nights
        booking(2, 7, 18, 25),  # clipped to [18, 20): 2 nights
        booking(3, 8, 12, 15),  # inside: 3 nights
        booking(4, 7, 1, 5),  # entirely before: 0
        booking(5, 7, 8, 10),  # ends at window start: 0
        booking(6, 7, 20, 22),  # starts at window end: 0
    ]
    assert occupied_nights(bookings, start=d(10), end=d(20)) == 7
    assert occupied_nights(iter(bookings), start=d(10), end=d(20)) == 7
    assert occupied_nights([], start=d(10), end=d(20)) == 0


def test_occupied_nights_counts_overlapping_bookings_per_booking() -> None:
    bookings = [booking(1, 7, 10, 15), booking(2, 7, 12, 17)]
    assert occupied_nights(bookings, start=d(10), end=d(20)) == 10


def test_occupancy_basis_points_exact_and_floored() -> None:
    bookings = [booking(1, 7, 10, 17)]  # 7 occupied nights
    # 7 / (2 berths * 10 nights) * 10000 = 3500 exactly.
    assert occupancy_basis_points(bookings, berth_count=2, start=d(10), end=d(20)) == 3500
    # 7 / (3 * 10) * 10000 = 2333.33..., floored.
    assert occupancy_basis_points(bookings, berth_count=3, start=d(10), end=d(20)) == 2333
    assert occupancy_basis_points([], berth_count=4, start=d(10), end=d(20)) == 0


def test_occupancy_basis_points_not_clamped_above_10000() -> None:
    bookings = [booking(1, 7, 10, 20), booking(2, 7, 10, 20)]
    assert occupancy_basis_points(bookings, berth_count=1, start=d(10), end=d(20)) == 20000


@pytest.mark.parametrize("berth_count", [0, -2])
def test_occupancy_basis_points_validates_berth_count(berth_count: int) -> None:
    with pytest.raises(ValidationError) as excinfo:
        occupancy_basis_points([], berth_count=berth_count, start=d(10), end=d(20))
    assert excinfo.value.code == "invalid_berth_count"


def test_occupied_and_occupancy_reject_bad_window() -> None:
    with pytest.raises(ValidationError) as excinfo:
        occupied_nights([], start=d(20), end=d(10))
    assert excinfo.value.code == "invalid_interval"
    with pytest.raises(ValidationError) as excinfo:
        occupancy_basis_points([], berth_count=1, start=d(10), end=d(10))
    assert excinfo.value.code == "invalid_interval"
