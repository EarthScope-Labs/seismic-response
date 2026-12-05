"""The condition base class and helpers shared by conditions."""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..model import BaseFilter, Channel, Network, Response, ResponseStage, Station
from ..restrictions import Restriction
from ..rules.violation import Violation


class Condition:
    """A check evaluated against a network, station, channel or channel response.

    Each ``evaluate_*`` method returns the violations found; an empty list means the
    check passed. Subclasses implement the methods for the levels they apply to.
    ``restrictions`` exempt matching channels from channel and response checks.
    """

    def __init__(
        self,
        description: str,
        *,
        required: bool = True,
        restrictions: Iterable[Restriction] = (),
    ) -> None:
        self.description = description
        self.required = required
        self.restrictions = tuple(restrictions)

    def is_restricted(self, channel: Channel) -> bool:
        return any(restriction(channel) for restriction in self.restrictions)

    def evaluate_network(self, network: Network) -> list[Violation]:
        raise NotImplementedError(f"{type(self).__name__} does not apply to networks")

    def evaluate_station(self, station: Station) -> list[Violation]:
        raise NotImplementedError(f"{type(self).__name__} does not apply to stations")

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        raise NotImplementedError(f"{type(self).__name__} does not apply to channels")

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        raise NotImplementedError(f"{type(self).__name__} does not apply to responses")

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.description!r})"


def stage_filter(stage: ResponseStage) -> BaseFilter | None:
    """The stage's filter; the schema allows at most one."""
    return stage.poles_zeros or stage.coefficients or stage.response_list or stage.fir or stage.polynomial


def match_pattern(pattern: str, value: str | None, required: bool) -> list[Violation]:
    """An error unless ``value`` matches ``pattern`` in full; a missing value fails if required."""
    if value is None:
        if required:
            return [Violation.error(f"Expected a value like {pattern} but was null.")]
        return []
    if not re.fullmatch(pattern, value):
        return [Violation.error(f"Expected a value like {pattern} but was {value}")]
    return []
