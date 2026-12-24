"""Refusal gates bound to one family's spec.

The sliding and jumping families refuse a venue or booking whole
when a declared shape breaks the sport's own rules: a natural-ice
track carrying a championship, a scoreboard with no timing system
behind it, a practice format entered as a race, a mixed team in a
single-sex division, a championship starting below the top start,
or a competitive run on ice nobody prepared. Those refusals share
one shape -- a condition, the family's error code and the message
naming what was asked -- so :meth:`GateGuards.refuse_if` carries
that shape once and the named gates below declare only their
condition, code and message. Inherited by ``VenueBookings``
through ``MatchGuards``; error codes keep each family's
established spelling, passed in full where the family declares
its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from harborlog.errors import ValidationError
from harborlog.venue_guards import require_range
from harborlog.venue_match_guards import MatchGuards


class GateGuards(MatchGuards):
    """Whole-refusal gates checked the same way per family."""

    def refuse_if(self, condition: bool, code: str, message: str) -> None:
        """Refuse the venue or booking whole when ``condition``
        holds, under the family's own ``code`` and ``message``.

        A family gate is a condition the sport refuses, never a
        value trimmed to fit: the caller declares the condition
        it checked, the code its tests and API consumers match
        on, and the message naming the declared shape, and the
        refusal itself lives here once instead of as a raise
        block per gate per family.
        """
        if condition:
            raise ValidationError(code, message)

    def require_natural_track(self, kind: str, track_size: str) -> None:
        """A natural-ice sliding track is a standard or training
        track; a championship track is refrigerated, so its ice
        holds a championship field through every run."""
        self.refuse_if(
            kind == "natural" and track_size == "championship",
            f"{self.spec.family}_natural_track_not_championship",
            f"a natural-ice {self._sport} track is a standard or "
            "training track; a championship track is refrigerated",
        )

    def require_scoreboard_timing(self, scoreboard: bool, timing_system: bool) -> None:
        """A sliding track's scoreboard shows times read off its
        timing system; a board with no timing behind it shows
        nothing a race can be scored from."""
        self.refuse_if(
            scoreboard and not timing_system,
            f"{self.spec.family}_scoreboard_needs_timing",
            f"a {self._sport} scoreboard shows times read off the timing system",
        )

    def require_start_houses(self, track_size: str, start_houses: int) -> None:
        """A sliding track carries one to three start houses, and
        a championship track at least two, so its top and lower
        starts are both housed."""
        require_range(self.spec, start_houses, 1, 3, "start_houses")
        self.refuse_if(
            track_size == "championship" and start_houses < 2,
            f"invalid_{self.spec.family}_start_houses",
            f"a championship {self._sport} track carries at least 2 "
            f"start houses, not {start_houses}",
        )

    def require_prepared_ice(
        self,
        purpose: str,
        ice_prepared: bool,
        purposes: tuple[str, ...],
        tail: str = "is raced on prepared ice",
    ) -> None:
        """A competitive sliding run is raced on prepared ice,
        declared before the first run, never assumed from the
        track being refrigerated. A family whose athletes race
        in a declared posture names it in ``tail``."""
        self.refuse_if(
            purpose in purposes and not ice_prepared,
            f"{self.spec.family}_race_needs_prepared_ice",
            f"a {self._sport} {purpose} {tail}",
        )

    def require_practice_format(
        self,
        format_name: str,
        practice_format: str,
        purpose: str,
        purposes: tuple[str, ...],
        code: str,
        alternatives: str,
    ) -> None:
        """A practice format is practice, never a competitive
        purpose entered under a practice name; the refusal names
        the competitive formats the family declares instead."""
        self.refuse_if(
            format_name == practice_format and purpose in purposes,
            code,
            f"{practice_format.replace('-', ' ')} is not a {purpose}; " f"declare {alternatives}",
        )

    def require_mixed_team(self, format_name: str, division: str, code: str, tail: str) -> None:
        """A mixed-team format fields a mixed team; entered in a
        single-sex, junior or masters division it is not the
        format it declares, and the refusal names the team the
        format actually fields."""
        self.refuse_if(
            format_name == "mixed-team" and division != "mixed",
            code,
            f"a {self._sport} mixed team {tail}, not a {division} team",
        )

    def require_championship_top_start(
        self, purpose: str, start_position: str, phrase: str
    ) -> None:
        """A sliding championship starts from the top start, the
        full length of the track; a lower start shortens the
        championship it declares. ``phrase`` carries how the
        family's athletes leave the start house."""
        self.refuse_if(
            purpose == "championship" and start_position != "top",
            f"{self.spec.family}_championship_needs_top_start",
            f"a {self._sport} championship {phrase} from the top "
            f"start, not the {start_position} start",
        )

    def require_championship_field(
        self,
        values: Mapping[str, object],
        party: int,
        noun: str,
        minimum: Mapping[str, int],
        maximum: Mapping[str, int] | None = None,
    ) -> None:
        """The championship field gates together, in the usual order.

        The cleaned purpose, level and format ride in the book
        leaf's own locals: a championship is not beginner play
        (``noun`` names the play, as in sliding or skating), and
        the format fields its party, at least the declared
        minimum and, where the family declares one, at most the
        maximum. Families with a gate of their own between the
        two keep the separate calls.
        """
        picked = self._picked(
            values, "clean_purpose clean_level clean_format", "require_championship_field()"
        )
        self.require_tournament_level(
            cast(str, picked["clean_purpose"]),
            cast(str, picked["clean_level"]),
            code="beginner_championship",
            top="championship",
            noun=noun,
        )
        format_name = cast(str, picked["clean_format"])
        self.require_players(
            party,
            format_name,
            minimum=minimum[format_name],
            maximum=maximum[format_name] if maximum is not None else None,
        )
