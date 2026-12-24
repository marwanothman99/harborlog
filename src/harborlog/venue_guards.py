"""Booking gates shared by the venue families.

Each family refuses a booking whole when the party asks for more
equipment than the venue holds, more room than it has, or an
advanced class with no instructor named; the family's own error
codes and messages are derived from its ``VenueSpec`` so behaviour
is unchanged. Split out of ``venue_common``, which re-exports
these guards for the existing call sites. The bound
match-sport mixin lives in ``venue_sport_guards``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time
from typing import TYPE_CHECKING, cast

from harborlog import store, validate
from harborlog.crew import parse_datetime
from harborlog.errors import ValidationError

if TYPE_CHECKING:
    from harborlog.venue_common import VenueSpec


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
        f"{low}..{capacity} {noun or field.replace('_', ' ')}, not {value}",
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


class BoundGuards:
    """The unbound venue guards bound to one family's spec.

    ``VenueBookings`` inherits these beside the match-sport
    gates; the spec arrives on ``self`` from the facade
    constructor, so a family calls ``_VENUE.require_range(...)``
    instead of passing its spec to every guard.
    """

    spec: VenueSpec

    def require_range(self, value: int, low: int, high: int, field: str) -> None:
        """Refuse a whole number outside ``low..high`` for this family."""
        require_range(self.spec, value, low, high, field)

    def require_flag(self, value: bool, field: str) -> bool:
        """Refuse a non-boolean flag for this family."""
        return require_flag(self.spec, value, field)

    def require_ceiling(self, kind: str, ceiling_cm: int, low: int, high: int) -> None:
        """Indoor ceiling held to the hall; none recorded outdoors."""
        require_ceiling(self.spec, kind, ceiling_cm, low, high)

    def require_floodlit(self, kind: str, floodlit: bool) -> None:
        """Floodlights only outdoors, as a real boolean flag."""
        require_floodlit(self.spec, kind, floodlit)

    def require_wind(self, venue: dict[str, object], wind_knots: int, limit: int) -> None:
        """No declared wind indoors; play stops over the limit."""
        require_wind(self.spec, venue, wind_knots, limit)

    def require_daylight(self, venue: dict[str, object], starts_at: str, ends_at: str) -> None:
        """An unlit outdoor venue closes at dusk, same day only."""
        require_daylight(self.spec, venue, starts_at, ends_at)

    def require_outdoor(
        self,
        venue: dict[str, object],
        values: Mapping[str, object],
        wind_limit: int,
        held: str = "",
    ) -> None:
        """The outdoor gates together, in the usual order.

        Declared wind is held to the family's limit (and refused
        indoors), then an unlit outdoor venue closes at dusk;
        the wind and window ride in the book leaf's own locals
        under ``wind_knots``/``starts_at``/``ends_at``. The
        equipment asks a family declares as ``held`` tokens are
        held to what the venue carries, after the outdoor gates.
        """
        self.require_wind(venue, cast(int, values["wind_knots"]), wind_limit)
        self.require_daylight(venue, cast(str, values["starts_at"]), cast(str, values["ends_at"]))
        if held:
            self.require_held_from(venue, values, held)

    def require_inventory(
        self, value: int, capacity: int, field: str, *, low: int = 0, noun: str = ""
    ) -> None:
        """Refuse inventory outside this venue's capacity."""
        require_inventory(self.spec, value, capacity, field, low=low, noun=noun)

    def require_held(self, venue: dict[str, object], **items: HeldItem) -> None:
        """Refuse equipment asks beyond what this venue holds."""
        require_held(self.spec, venue, **items)

    def require_asked(self, venue: dict[str, object], **items: HeldItem) -> None:
        """Refuse equipment asks beyond what this venue holds."""
        require_asked(self.spec, venue, **items)

    def _held_from(self, values: Mapping[str, object], pairs: str) -> dict[str, HeldItem]:
        """Pick equipment asks out of a book leaf's own locals.

        Each ``item:held_column`` token names the ask and the
        venue column holding it; the count rides in ``values``
        under ``<item>_used``, and an ``=noun`` suffix (spaces
        as underscores) carries the noun where the item name
        alone does not read as one, as in :meth:`fields`. A
        count the caller does not hold is a programming error,
        refused loudly rather than asked as zero.
        """
        items: dict[str, HeldItem] = {}
        for token in pairs.split():
            item, _, rest = token.partition(":")
            column, _, noun = rest.partition("=")
            if f"{item}_used" not in values:
                raise TypeError(f"held asks got no local value for {token!r}")
            items[item] = (
                cast(int, values[f"{item}_used"]),
                column,
                noun.replace("_", " ") if noun else item.replace("_", " "),
            )
        return items

    def require_held_from(
        self, venue: dict[str, object], values: Mapping[str, object], pairs: str
    ) -> None:
        """Refuse equipment asks beyond what this venue holds,
        the asks declared as ``item:held_column`` tokens picked
        out of the book leaf's own locals."""
        require_held(self.spec, venue, **self._held_from(values, pairs))

    def require_asked_from(
        self, venue: dict[str, object], values: Mapping[str, object], pairs: str
    ) -> None:
        """The ``not_enough`` spelling of :meth:`require_held_from`."""
        require_asked(self.spec, venue, **self._held_from(values, pairs))

    def require_declared_fitting(
        self, venue: dict[str, object], needed: bool, column: str, code: str, tail: str
    ) -> None:
        """A declared fitting the venue must carry: resurfaced
        ice needs a resurfacer, body checking needs boards.
        ``code`` is the family's suffix and ``tail`` completes
        ``<unit> <code> has no ...``."""
        if needed and not store.as_int(venue[column]):
            raise ValidationError(
                f"{self.spec.family}_{code}",
                f"{self.spec.unit} {venue['code']} has no {tail}",
            )

    def require_used(self, guests: int, guest_label: str, **fields: int) -> None:
        """Refuse equipment counts beyond the party asking for them,
        each ``field=value`` in order."""
        for field, value in fields.items():
            require_used(self.spec.family, guest_label, value, guests, field)

    def require_used_from(
        self,
        guests: int,
        guest_label: str,
        values: Mapping[str, object],
        names: str,
        **ranges: tuple[int, int],
    ) -> None:
        """Refuse equipment counts beyond the party asking for
        them, the items declared as a space-separated string
        and their counts picked out of the book leaf's own
        locals under ``<item>_used``. Declared ``field=(low,
        high)`` ranges (the wind, the balls in play) are held
        first, in declaration order."""
        for field, (low, high) in ranges.items():
            if field not in values:
                raise TypeError(f"require_used_from() got no local value for {field!r}")
            require_range(self.spec, cast(int, values[field]), low, high, field)
        for item in names.split():
            if f"{item}_used" not in values:
                raise TypeError(f"require_used_from() got no local value for {item!r}")
            require_used(
                self.spec.family, guest_label, cast(int, values[f"{item}_used"]), guests, item
            )

    def optional_name(self, value: str, field: str) -> str:
        """An optional coach/instructor name under this family's
        ``invalid_<family>_<field>`` code."""
        return validate.require_optional_name(value, f"invalid_{self.spec.family}_{field}", field)

    def require_room_for(self, venue: dict[str, object], guests: int, noun: str) -> None:
        """Refuse a party beyond this venue's capacity."""
        require_room_for(self.spec, venue, guests, noun)

    def require_advanced_instructor(self, label: str, instructor: str, *, needed: bool) -> None:
        """Refuse an advanced class with no named instructor."""
        require_advanced_instructor(self.spec, label, instructor, needed=needed)
