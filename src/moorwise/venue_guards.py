"""Booking gates shared by the venue families.

Each family refuses a booking whole when the party asks for more
equipment than the venue holds, more room than it has, or an
advanced class with no instructor named; the family's own error
codes and messages are derived from its ``VenueSpec`` so behaviour
is unchanged. Split out of ``venue_common``, which re-exports
these guards for the existing call sites.
"""

from __future__ import annotations

from datetime import time, timedelta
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


class SportGuards:
    """Match-sport booking gates bound to one family's spec.

    The court, pitch and diamond families refuse the same shapes:
    a coaching or advanced session with no coach named, a match or
    tournament with no official named, a beginner tournament, a
    party the format cannot field, a youngest player under the
    family's minimum or unsupervised, a junior division with no
    junior declared, a venue without the fitting the purpose
    needs, and a window shorter than the playing time plus its
    breaks. Error codes keep each family's established suffixes;
    the few families whose code differs pass it explicitly.
    """

    spec: VenueSpec

    @property
    def _sport(self) -> str:
        return self.spec.family.replace("_", " ")

    def _refuse(self, suffix: str, message: str) -> None:
        raise ValidationError(f"{self.spec.family}_{suffix}", message)

    def require_coaching_coach(
        self, purpose: str, coach: str, purposes: tuple[str, ...] = ("coaching",)
    ) -> None:
        """A coaching (or, where declared, tournament) session names
        its coach."""
        if purpose in purposes and not coach:
            self._refuse(
                f"{purpose}_needs_coach",
                f"a {self._sport} {purpose} session must name its coach",
            )

    def require_advanced_coach(self, level: str, coach: str) -> None:
        """An advanced session names its coach."""
        if level == "advanced" and not coach:
            self._refuse(
                "advanced_needs_coach",
                f"an advanced {self._sport} session must name its coach",
            )

    def require_official(
        self,
        purpose: str,
        name: str,
        role: str,
        purposes: tuple[str, ...] = ("match", "tournament"),
        *,
        code_purpose: str = "",
    ) -> None:
        """A match or tournament names its referee or umpire. The
        code names the first declared purpose unless the family
        codes it per purpose (lacrosse)."""
        if purpose in purposes and not name:
            self._refuse(
                f"{code_purpose or purposes[0]}_needs_{role}",
                f"a {self._sport} {purpose} must name its {role.replace('_', ' ')}",
            )

    def require_distinct_officials(
        self, name: str, other: str, role: str, other_role: str, *, code: str = ""
    ) -> None:
        """The second official is a second person, not the first
        official named twice (case does not make two people)."""
        if name and name.casefold() == other.casefold():
            self._refuse(
                code or f"{role}_is_{other_role}",
                f"the {role.replace('_', ' ')} is not the "
                f"{other_role.replace('_', ' ')}; name a second official",
            )

    def require_tournament_level(
        self, purpose: str, level: str, *, code: str = "beginner_tournament"
    ) -> None:
        """A tournament is not beginner play."""
        if purpose == "tournament" and level == "beginner":
            self._refuse(code, f"a {self._sport} tournament is not beginner play")

    def require_players(
        self,
        players: int,
        format_name: str,
        *,
        exact: int | None = None,
        minimum: int | None = None,
        maximum: int | None = None,
    ) -> None:
        """The party the format fields: exactly, a range, or a
        minimum with no ceiling."""
        validate.require_whole_number(
            players,
            f"invalid_{self.spec.family}_players",
            "players must be a whole number",
        )
        if exact is not None and players != exact:
            raise ValidationError(
                f"invalid_{self.spec.family}_players",
                f"{self._sport} {format_name} is exactly {exact} players, not {players}",
            )
        if minimum is not None and maximum is not None and not minimum <= players <= maximum:
            raise ValidationError(
                f"invalid_{self.spec.family}_players",
                f"{self._sport} {format_name} fields {minimum}..{maximum} "
                f"players, not {players}",
            )
        if minimum is not None and maximum is None and players < minimum:
            raise ValidationError(
                f"invalid_{self.spec.family}_players",
                f"{self._sport} {format_name} fields at least {minimum} " f"players, not {players}",
            )

    def require_youngest(self, youngest_age: int, minimum: int, *, code: str = "too_young") -> None:
        """Nobody under the family's minimum age plays; zero means
        no youngest player was declared."""
        if 0 < youngest_age < minimum:
            self._refuse(code, f"nobody under {minimum} plays {self._sport} here")

    def require_junior_coach(
        self,
        youngest_age: int,
        supervised_age: int,
        coach: str,
        purpose: str = "",
        purposes: tuple[str, ...] = (),
    ) -> None:
        """Juniors under the supervised age play under a named
        coach, for every purpose or only the declared ones."""
        if (
            0 < youngest_age < supervised_age
            and (not purposes or purpose in purposes)
            and not coach
        ):
            self._refuse(
                "junior_needs_coach",
                f"juniors under {supervised_age} play under a named coach",
            )

    def require_junior_division(
        self, division: str, youngest_age: int, minimum: int, *, code: str = "junior_division_age"
    ) -> None:
        """A junior division declares a youngest player who is a
        junior: at least the family minimum, under eighteen."""
        if division == "junior" and not minimum <= youngest_age < 18:
            declared = "under eighteen" if minimum <= 1 else f"aged {minimum}..17"
            self._refuse(code, f"the junior division declares a youngest player {declared}")

    def require_age(
        self,
        youngest_age: int,
        minimum: int,
        *,
        code: str = "too_young",
        supervised_age: int = 0,
        coach: str = "",
    ) -> None:
        """The declared youngest player, checked in the usual order.

        The age itself is a whole number in ``0..120`` (zero
        declares nobody), nobody under the family minimum plays,
        and where the family supervises juniors, a youngest under
        ``supervised_age`` plays under the named coach. Families
        whose junior-coach gate is purpose-bound, or whose
        division gate runs first, keep those calls explicit.
        """
        require_range(self.spec, youngest_age, 0, 120, "youngest_age")
        self.require_youngest(youngest_age, minimum, code=code)
        if supervised_age:
            self.require_junior_coach(youngest_age, supervised_age, coach)

    def require_fitting(
        self,
        venue: dict[str, object],
        purpose: str,
        column: str,
        purposes: tuple[str, ...] = ("match", "tournament"),
    ) -> None:
        """The venue carries the fitting the purpose needs: a
        scoreboard, shot clock, foul board and the like."""
        if purpose in purposes and not store.as_int(venue[column]):
            self._refuse(
                f"{purposes[0]}_needs_{column}",
                f"{self.spec.unit} {venue['code']} has no "
                f"{column.replace('_', ' ')} for a {purpose}",
            )

    def require_competitive_window(
        self,
        starts_at: str,
        ends_at: str,
        purpose: str,
        playing_minutes: int,
        match_breaks: timedelta,
        tournament_breaks: timedelta,
        description: str,
    ) -> None:
        """A match or tournament window holds the playing time
        plus its breaks, refused whole when shorter."""
        if purpose not in ("match", "tournament"):
            return
        breaks = match_breaks if purpose == "match" else tournament_breaks
        needed = timedelta(minutes=playing_minutes) + breaks
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < needed:
            self._refuse(
                "window_too_short",
                f"a {description} {purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on {self.spec.unit}",
            )

    def require_best_of_window(
        self, starts_at: str, ends_at: str, best_of: int, needed_best: int, minimum: timedelta
    ) -> None:
        """A best-of-five or best-of-seven match gets its minimum
        window."""
        if best_of != needed_best:
            return
        word = {5: "five", 7: "seven"}[needed_best]
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < minimum:
            place = (
                f"in the {self.spec.unit}" if self.spec.unit == "hall" else f"on {self.spec.unit}"
            )
            self._refuse(
                f"best_of_{word}_too_short",
                f"a best-of-{word} {self._sport} match needs at least "
                f"{int(minimum.total_seconds() // 60)} minutes {place}",
            )

    def require_flags(self, **flags: bool) -> None:
        """Boolean venue or booking flags, checked together."""
        for field, value in flags.items():
            require_flag(self.spec, value, field)

    def require_inventories(self, capacity: int, **items: int) -> None:
        """Venue inventory counts held to the venue's capacity,
        checked together in declaration order."""
        for field, value in items.items():
            require_inventory(self.spec, value, capacity, field)

    def require_ranges(self, **fields: tuple[int, int, int]) -> None:
        """Whole-number ranges checked together, in declaration
        order: ``field=(value, low, high)``."""
        for field, (value, low, high) in fields.items():
            require_range(self.spec, value, low, high, field)

    def optional_names(self, **names: str) -> tuple[str, ...]:
        """Optional coach/instructor/official names checked
        together, returned in declaration order for unpacking."""
        return tuple(
            validate.require_optional_name(value, f"invalid_{self.spec.family}_{field}", field)
            for field, value in names.items()
        )

    def require_kind_range(
        self, kind: str, field: str, value: int, ranges: dict[str, tuple[int, int]]
    ) -> None:
        """A dimension held to the range its venue kind allows."""
        low, high = ranges[kind]
        require_range(self.spec, value, low, high, field)
