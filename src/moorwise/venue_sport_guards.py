"""Match-sport booking gates bound to one family's spec.

Split out of ``venue_guards`` at its line cap: the unbound
venue guards stay there, the bound ``SportGuards`` mixin
inherited by ``VenueBookings`` lives here.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import TYPE_CHECKING, cast

from moorwise import store, validate, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError
from moorwise.venue_guards import require_flag, require_inventory, require_range

if TYPE_CHECKING:
    from moorwise.venue_common import VenueSpec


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
    _choices: dict[str, tuple[str, ...]]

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

    def require_coach(self, purpose: str, level: str, coach: str) -> None:
        """The coach a session names, checked together: a coaching
        session and an advanced session both name their coach, in
        that order."""
        self.require_coaching_coach(purpose, coach)
        self.require_advanced_coach(level, coach)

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

    def require_officials(
        self,
        purpose: str,
        *,
        distinct: bool = True,
        distinct_code: str = "",
        **officials: str | tuple[str, tuple[str, ...]],
    ) -> None:
        """The officials a competitive game names, checked together.

        Each ``role=name`` official is required for a match or
        tournament; ``role=(name, purposes)`` narrows that to the
        declared purposes (a second official only a tournament
        names, say). Unless the family declares otherwise, every
        pair must be two different people, checked in declaration
        order after every official has been required.
        """
        named: list[tuple[str, str]] = []
        for role, ask in officials.items():
            if isinstance(ask, tuple):
                name, purposes = ask
            else:
                name, purposes = ask, ("match", "tournament")
            self.require_official(purpose, name, role, purposes)
            named.append((role, name))
        if distinct:
            for later in range(1, len(named)):
                for earlier in range(later):
                    self.require_distinct_officials(
                        named[later][1],
                        named[earlier][1],
                        named[later][0],
                        named[earlier][0],
                        code=distinct_code,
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

    def require_fittings(
        self,
        venue: dict[str, object],
        purpose: str,
        match: str = "",
        *,
        tournament: str = "",
    ) -> None:
        """The fittings a competitive game needs, checked together.

        ``match`` names the fittings every match or tournament
        needs and ``tournament`` the further fittings only a
        tournament needs, each a space-separated column list
        checked in declaration order, match fittings first.
        """
        for column in match.split():
            self.require_fitting(venue, purpose, column)
        for column in tournament.split():
            self.require_fitting(venue, purpose, column, ("tournament",))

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

    def _picked(self, values: Mapping[str, object], names: str, caller: str) -> dict[str, object]:
        """Pick a leaf's own locals by name, in declaration
        order; a name the caller does not hold is a
        programming error, refused loudly as in :meth:`fields`
        rather than checked as a default."""
        picked: dict[str, object] = {}
        for name in names.split():
            if name not in values:
                raise TypeError(f"{caller} got no local value for {name!r}")
            picked[name] = values[name]
        return picked

    def require_flags_from(self, values: Mapping[str, object], names: str) -> None:
        """Boolean flags checked together, declared as a
        space-separated string picked out of the leaf's own
        locals instead of ``flag=flag`` pairs."""
        for field, value in self._picked(values, names, "require_flags_from()").items():
            require_flag(self.spec, cast(bool, value), field)

    def require_inventories(self, capacity: int, **items: int) -> None:
        """Venue inventory counts held to the venue's capacity,
        checked together in declaration order."""
        for field, value in items.items():
            require_inventory(self.spec, value, capacity, field)

    def require_inventories_from(
        self, capacity: int, values: Mapping[str, object], names: str
    ) -> None:
        """Venue inventory counts held to the venue's capacity,
        declared as a space-separated string picked out of the
        create leaf's own locals."""
        picked = self._picked(values, names, "require_inventories_from()")
        for field, value in picked.items():
            require_inventory(self.spec, cast(int, value), capacity, field)

    def require_ranges(self, **fields: tuple[int, int, int]) -> None:
        """Whole-number ranges checked together, in declaration
        order: ``field=(value, low, high)``."""
        for field, (value, low, high) in fields.items():
            require_range(self.spec, value, low, high, field)

    def require_ranges_from(self, values: Mapping[str, object], **ranges: tuple[int, int]) -> None:
        """Whole-number ranges checked together, in declaration
        order: each ``field=(low, high)`` count rides in the
        leaf's own locals under its field name."""
        for field, (low, high) in ranges.items():
            if field not in values:
                raise TypeError(f"require_ranges_from() got no local value for {field!r}")
            require_range(self.spec, cast(int, values[field]), low, high, field)

    def require_capped(self, values: Mapping[str, object], **maxima: int) -> None:
        """Counts held to their declared maxima, checked
        together in declaration order: each ``field=maximum``
        count rides in the leaf's own locals under its field
        name and is refused whole outside ``0..maximum``."""
        for field, maximum in maxima.items():
            if field not in values:
                raise TypeError(f"require_capped() got no local value for {field!r}")
            require_range(self.spec, cast(int, values[field]), 0, maximum, field)

    def optional_names(self, **names: str) -> tuple[str, ...]:
        """Optional coach/instructor/official names checked
        together, returned in declaration order for unpacking."""
        return tuple(
            validate.require_optional_name(value, f"invalid_{self.spec.family}_{field}", field)
            for field, value in names.items()
        )

    def optional_names_from(self, values: Mapping[str, object], names: str) -> tuple[str, ...]:
        """Optional names checked together, declared as a
        space-separated string picked out of the leaf's own
        locals, returned in declaration order for unpacking."""
        picked = self._picked(values, names, "optional_names_from()")
        return tuple(
            validate.require_optional_name(
                cast(str, value), f"invalid_{self.spec.family}_{field}", field
            )
            for field, value in picked.items()
        )

    def clean_choices(self, values: Mapping[str, object], names: str) -> tuple[str, ...]:
        """Clean a leaf's choice fields against the bound choices.

        The family's choice columns are declared once at
        :func:`bind_venue` (its kinds and ``choices``), so a
        create/book leaf names only the fields it cleans, in
        order, as a space-separated string picked out of its own
        locals (``format purpose division level`` -- a
        ``column:local`` token where the parameter spelling
        differs, as in :meth:`fields`). The shared ``level``
        column cleans against the common levels. A field the
        family did not bind is a programming error, refused
        loudly rather than cleaned against a guessed tuple.
        """
        cleaned = []
        for token in names.split():
            column, _, local = token.partition(":")
            choices = self._choices.get(column)
            if choices is None and column == "level":
                choices = venue_common.LEVELS
            if choices is None:
                raise TypeError(f"clean_choices() got no bound choices for {token!r}")
            if (local or column) not in values:
                raise TypeError(f"clean_choices() got no local value for {token!r}")
            value = cast(str, values[local or column])
            cleaned.append(validate.require_choice(value, column, choices))
        return tuple(cleaned)

    def require_game_window(
        self,
        values: Mapping[str, object],
        purpose: str,
        playing_minutes: int,
        description: str,
        match_breaks: timedelta = timedelta(minutes=20),
        tournament_breaks: timedelta = timedelta(minutes=30),
    ) -> None:
        """Bound the window, then hold a competitive game to it.

        A match-sport leaf checks its window in the usual order:
        the half-open window itself parses and fits the family's
        maximum length, and a match or tournament window holds
        the playing time plus its breaks (twenty minutes for a
        match, thirty for a tournament unless the family
        declares its own). The window rides in the leaf's own
        locals under ``starts_at``/``ends_at``.
        """
        starts_at = cast(str, values["starts_at"])
        ends_at = cast(str, values["ends_at"])
        venue_common.parse_booking_window(self.spec, starts_at, ends_at)
        self.require_competitive_window(
            starts_at,
            ends_at,
            purpose,
            playing_minutes,
            match_breaks,
            tournament_breaks,
            description,
        )

    def require_kind_range(
        self, kind: str, field: str, value: int, ranges: dict[str, tuple[int, int]]
    ) -> None:
        """A dimension held to the range its venue kind allows."""
        low, high = ranges[kind]
        require_range(self.spec, value, low, high, field)

    def require_kind_ranges(
        self,
        kind: str,
        values: Mapping[str, object],
        **ranges_by_field: dict[str, tuple[int, int]],
    ) -> None:
        """Several dimensions held to their kind's ranges together.

        A pitch family's capacity, length and width are each
        held to the range its kind allows, checked in
        declaration order; the values ride in the create leaf's
        own locals under their field names, so the leaf declares
        only ``capacity=CAPACITY length_cm=LENGTH_CM`` and the
        like instead of one call per dimension.
        """
        for field, ranges in ranges_by_field.items():
            if field not in values:
                raise TypeError(f"require_kind_ranges() got no local value for {field!r}")
            self.require_kind_range(kind, field, cast(int, values[field]), ranges)
