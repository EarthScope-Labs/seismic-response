"""Conditions on network, station and channel codes, epochs and positions."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from itertools import pairwise

from ..model import BaseNode, Network, Station
from ..rules.violation import Violation
from ..timeutil import is_after, to_text
from .base import Condition, match_pattern

_EARLIEST = datetime.min.replace(tzinfo=timezone.utc)


class CodeCondition(Condition):
    """Rules 101, 201, 301: the code matches ``pattern``."""

    def __init__(self, description: str, *, pattern: str, required: bool = True) -> None:
        super().__init__(description, required=required)
        self.pattern = pattern

    def _check(self, node: BaseNode) -> list[Violation]:
        return match_pattern(self.pattern, node.code, self.required)

    evaluate_network = evaluate_station = evaluate_channel = _check


class StartTimeCondition(Condition):
    """Rules 110, 210, 310: the start date precedes the end date."""

    def _check(self, node: BaseNode) -> list[Violation]:
        if node.end_date is None:
            return []
        if node.start_date is None:
            if isinstance(node, Network):
                return []
            return [Violation.error(f"startDate is required for {node.code}")]
        if not node.start_date < node.end_date:
            return [
                Violation.error(
                    f"EndDate {to_text(node.end_date)} must be greater than Start Time {to_text(node.start_date)}"
                )
            ]
        return []

    evaluate_network = evaluate_station = evaluate_channel = _check


class EpochOverlapCondition(Condition):
    """Rules 111, 211: sibling epochs with the same code do not overlap."""

    def evaluate_network(self, network: Network) -> list[Violation]:
        return self._overlaps(network.stations, channel_level=False)

    def evaluate_station(self, station: Station) -> list[Violation]:
        return self._overlaps(station.channels, channel_level=True)

    @staticmethod
    def _overlaps(nodes: Sequence[BaseNode], channel_level: bool) -> list[Violation]:
        groups: dict[tuple[str | None, str | None], list[BaseNode]] = {}
        for node in nodes:
            location = node.location_code if channel_level else None
            groups.setdefault((node.code, location), []).append(node)

        violations = []
        for epochs in groups.values():
            # Epochs without a start date sort first.
            epochs.sort(key=lambda e: (e.start_date is not None, e.start_date or _EARLIEST))
            for first, second in pairwise(epochs):
                if not is_after(first.end_date, second.start_date):
                    continue
                if channel_level:
                    text = (
                        f"Chan: {first.code} Loc: {first.location_code} "
                        f"{to_text(first.start_date)} {to_text(first.end_date)} "
                        f"epoch overlaps with {second.code} {second.location_code} "
                        f"{to_text(second.start_date)} {to_text(second.end_date)}"
                    )
                else:
                    text = (
                        f"Sta: {first.code} "
                        f"{to_text(first.start_date)} {to_text(first.end_date)} "
                        f"epoch overlaps with {second.code} "
                        f"{to_text(second.start_date)} {to_text(second.end_date)}"
                    )
                violations.append(Violation.error(text))
        return violations


class EpochRangeCondition(Condition):
    """Rules 112, 212: the parent epoch encloses every child epoch."""

    def evaluate_network(self, network: Network) -> list[Violation]:
        return self._check(network, network.stations, lambda s: f"Sta: {s.code}", "network", "network")

    def evaluate_station(self, station: Station) -> list[Violation]:
        return self._check(
            station,
            station.channels,
            lambda c: f"Chan: {c.code} Loc: {c.location_code}",
            "station",
            "Station",
        )

    @staticmethod
    def _check(
        parent: BaseNode,
        children: Sequence[BaseNode],
        name: Callable[[BaseNode], str],
        null_label: str,
        label: str,
    ) -> list[Violation]:
        """``null_label`` names the parent in the missing endDate message, ``label`` elsewhere."""
        start, end = parent.start_date, parent.end_date
        if start is None:
            return []
        violations = []
        for child in children:
            if end is not None and child.end_date is None:
                violations.append(
                    Violation.error(
                        f"{name(child)} endDate cannot be null if {null_label} endDate is defined as: {to_text(end)}"
                    )
                )
            if child.start_date is not None and child.start_date < start:
                violations.append(
                    Violation.error(
                        f"{name(child)} startDate {to_text(child.start_date)} "
                        f"cannot occur before {label} startDate {to_text(start)}"
                    )
                )
            if end is not None and child.end_date is not None and child.end_date > end:
                violations.append(
                    Violation.error(
                        f"{name(child)} endDate {to_text(child.end_date)} "
                        f"cannot occur after {label} endDate {to_text(end)}"
                    )
                )
        return violations


_EARTH_RADIUS_KM = 6371.0  # mean radius


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance by the haversine formula on a sphere of ``_EARTH_RADIUS_KM``."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    h = (
        math.sin((phi2 - phi1) / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


class DistanceCondition(Condition):
    """Rule 222: channels lie within ``margin_km`` of their station."""

    def __init__(self, description: str, *, margin_km: float, required: bool = True) -> None:
        super().__init__(description, required=required)
        self.margin_km = margin_km

    def evaluate_station(self, station: Station) -> list[Violation]:
        if not station.channels:
            return []
        violations = []
        station_located = station.latitude is not None and station.longitude is not None
        if not station_located:
            violations.append(Violation.warning("Latitude value is null"))
        for channel in station.channels:
            if channel.latitude is None or channel.longitude is None:
                violations.append(Violation.warning("Longitude value is null"))
                continue
            if not station_located:
                continue
            distance = _distance_km(channel.latitude, channel.longitude, station.latitude, station.longitude)
            if distance > self.margin_km:
                violations.append(
                    Violation.warning(
                        f"Distance between Sta: {station.code} and Chan: "
                        f"{channel.code} Loc: {channel.location_code} is expected "
                        f"to be less than {self.margin_km} km but is {distance} km"
                    )
                )
        return violations


class StationElevationCondition(Condition):
    """Rule 223: channels lie within 1000 m elevation of their station."""

    def evaluate_station(self, station: Station) -> list[Violation]:
        if station.elevation is None:
            return []
        violations = []
        for channel in station.channels:
            if channel.elevation is None:
                continue
            delta = abs(channel.elevation - station.elevation)
            if delta > 1000:
                violations.append(
                    Violation.warning(
                        f"Elevation between Sta: {station.code} and Chan: "
                        f"{channel.code} Loc: {channel.location_code} is "
                        f"expected to be less than 1000 m but is {delta} m"
                    )
                )
        return violations
