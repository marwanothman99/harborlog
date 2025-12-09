"""Booking gates shared by the venue families.

Each family refuses a booking whole when the party asks for more
equipment than the venue holds, more room than it has, or an
advanced class with no instructor named; the family's own error
codes and messages are derived from its ``VenueSpec`` so behaviour
is unchanged. Split out of ``venue_common``, which re-exports
these guards for the existing call sites.
"""

from __future__ import annotations

from datetime import time
from typing import TYPE_CHECKING

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

if TYPE_CHECKING:
    from moorwise.venue_common import VenueSpec


def require_used(family: str, guest_label: str, value: int, guests: int, field: str) -> None:
    """Equipment used by a party: whole, never more than the party.

    The family's error code and message name the field, so a party
    asking for more harnesses, barre places or reformers than it has
    people is refused whole rather than trimmed to fit.
    """
    validate.require_int_range(
        value,
        0,
        guests,
        f"invalid_{family}_{field}_used",
        f"{field}_used must be a whole number",
        f"{guests} {guest_label} use at most {guests} {field}, not {value}",
    )


def require_inventory(
    spec: VenueSpec,
    value: int,
    capacity: int,
    field: str,
    *,
    low: int = 0,
    noun: str = "",
) -> None:
    """Venue inventory held to the venue's capacity at creation.

    A studio cannot lend more glove pairs, reformers or fans than
    it has places, so the count is refused whole outside
    ``low..capacity`` under the family's own error code.
    """
    article = "an" if spec.label[:1] in "aeiou" else "a"
    validate.require_int_range(
        value,
        low,
        capacity,
        f"invalid_{spec.family}_{field}",
        f"{field} must be a whole number",
        f"{article} {spec.label} of capacity {capacity} takes "
        f"{low}..{capacity} {noun or field}, not {value}",
    )


HeldItem = tuple[int, str] | tuple[int, str, str]


def _held_items(
    items: dict[str, HeldItem],
) -> list[tuple[str, str, int, str]]:
    """Normalise ``field=(value, held column[, noun])`` asks; the
    noun defaults to the field name with spaces."""
    return [
        (field, item[2] if len(item) == 3 else field.replace("_", " "), item[0], item[1])
        for field, item in items.items()
    ]


def require_held(
    spec: VenueSpec,
    venue: dict[str, object],
    **items: HeldItem,
) -> None:
    """Equipment a booking asks for, held to what the venue carries.

    Each ask is ``field=(value, held column[, noun])``; asking for
    more than the venue holds is refused whole under the family's
    ``<family>_<field>_exceed_<unit>`` code, in ask order.
    """
    for field, noun, value, held in _held_items(items):
        if value > store.as_int(venue[held]):
            raise ValidationError(
                f"{spec.family}_{field}_exceed_{spec.unit}",
                f"{value} {noun} for {spec.label} {venue['code']} " f"with {venue[held]} {noun}",
            )


def require_asked(
    spec: VenueSpec,
    venue: dict[str, object],
    **items: HeldItem,
) -> None:
    """The ``not_enough`` spelling of :func:`require_held`, for the
    families whose codes and messages ask rather than exceed."""
    for field, noun, value, held in _held_items(items):
        if value > store.as_int(venue[held]):
            raise ValidationError(
                f"{spec.family}_not_enough_{field}",
                f"{value} {noun} asked of {spec.label} {venue['code']} " f"holding {venue[held]}",
            )


def require_room_for(spec: VenueSpec, venue: dict[str, object], guests: int, noun: str) -> None:
    """A party held to the venue's capacity, ``too_small`` style."""
    if guests > store.as_int(venue["capacity"]):
        raise ValidationError(
            f"{spec.family}_{spec.unit}_too_small",
            f"{guests} {noun} for {spec.label} {venue['code']} " f"holding {venue['capacity']}",
        )


def require_advanced_instructor(
    spec: VenueSpec, label: str, instructor: str, *, needed: bool
) -> None:
    """An advanced class names its instructor, never anonymous."""
    if needed and not instructor:
        raise ValidationError(
            f"{spec.family}_advanced_needs_instructor",
            f"an advanced {label} class must name its instructor",
        )


def require_range(spec: VenueSpec, value: int, low: int, high: int, field: str) -> None:
    """A whole number inside ``low..high``, refused whole outside it.

    The error code and both messages derive from the family, the
    venue label and the field, as in :func:`require_inventory`, so
    every family's range refusal reads the same way:
    ``arcade room machines: 1..12, not 13``.
    """
    validate.require_int_range(
        value,
        low,
        high,
        f"invalid_{spec.family}_{field}",
        f"{field} must be a whole number",
        f"{spec.label} {field.replace('_', ' ')}: {low}..{high}, not {value}",
    )


def require_flag(spec: VenueSpec, value: bool, field: str) -> bool:
    """A boolean flag, never a truthy stand-in dressed as one."""
    if not isinstance(value, bool):
        raise ValidationError(f"invalid_{spec.family}_{field}", f"{field} must be true or false")
    return value


def require_ceiling(spec: VenueSpec, kind: str, ceiling_cm: int, low: int, high: int) -> None:
    """An indoor venue's ceiling height, held to the hall built.

    Indoors the ceiling sits inside ``low..high`` centimetres;
    outdoors (or on the beach) there is no ceiling to record, so a
    declared height is a data error, refused whole.
    """
    if kind == "indoor":
        require_range(spec, ceiling_cm, low, high, "ceiling_cm")
    elif ceiling_cm != 0:
        article = "an" if kind[:1] in "aeiou" else "a"
        raise ValidationError(
            f"invalid_{spec.family}_ceiling_cm",
            f"{article} {kind} {spec.label} records no ceiling",
        )


def require_floodlit(spec: VenueSpec, kind: str, floodlit: bool) -> None:
    """Floodlights are an outdoor fitting, never an indoor one."""
    require_flag(spec, floodlit, "floodlit")
    if floodlit and kind == "indoor":
        raise ValidationError(
            f"{spec.family}_indoor_not_floodlit",
            f"an indoor {spec.label} carries no floodlights",
        )


def require_wind(spec: VenueSpec, venue: dict[str, object], wind_knots: int, limit: int) -> None:
    """Declared wind: none indoors, and play stops over the limit.

    Exactly at the limit still plays; one knot over is refused
    whole rather than played in unsafe conditions.
    """
    if venue["kind"] == "indoor" and wind_knots:
        raise ValidationError(
            f"{spec.family}_indoor_wind",
            f"{spec.unit} {venue['code']} is indoors; it declares no wind",
        )
    if wind_knots > limit:
        raise ValidationError(
            f"{spec.family}_wind_too_strong",
            f"{wind_knots} knots of wind is over the {limit}-knot limit",
        )


def require_daylight(
    spec: VenueSpec,
    venue: dict[str, object],
    starts_at: str,
    ends_at: str,
    close: time = time(19, 0),
) -> None:
    """An unlit outdoor venue closes at dusk, same day only.

    A booking ending exactly at the close is allowed; one running
    past it, or across midnight, needs floodlights and is refused
    whole rather than truncated.
    """
    if venue.get("kind") == "indoor" or store.as_int(venue["floodlit"]):
        return
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end.date() != start.date() or end.time() > close:
        prefix = spec.family if spec.family == spec.unit else f"{spec.family}_{spec.unit}"
        raise ValidationError(
            f"{prefix}_not_floodlit",
            f"{spec.unit} {venue['code']} has no floodlights and closes at "
            f"{close.strftime('%H:%M')}",
        )
