"""Run the registered rules over a document and collect the violations."""

from __future__ import annotations

from collections.abc import Iterable

from .model import Channel, FDSNStationXML, Network, Response, Station
from .registry import RuleRegistry
from .rules.rule import Rule
from .rules.violation import Severity, Violation

#: Rule id to the violations that rule found.
Results = dict[int, list[Violation]]


def sorted_violations(results: Results) -> list[Violation]:
    """Every violation, sorted by rule id and description; ties keep their order."""
    return sorted(
        (v for rule_violations in results.values() for v in rule_violations),
        key=lambda v: (v.rule_id, v.description),
    )


def is_special(channel: Channel) -> bool:
    """Channels whose code starts with A, or is LOG or SOH, are not validated."""
    code = channel.code or ""
    return code.startswith("A") or code in ("LOG", "SOH")


def is_empty(response: Response | None) -> bool:
    """A response with no sensitivity, polynomial or stages is not validated."""
    return response is None or (
        response.instrument_polynomial is None and response.instrument_sensitivity is None and not response.stages
    )


class Validator:
    """Evaluates rules level by level: networks, stations, channels and responses.

    Channel and response rules skip :func:`is_special` channels, channels their
    condition's restrictions exempt, and :func:`is_empty` responses. Warnings are
    dropped when ``ignore_warnings`` is set.
    """

    def __init__(self, ignore_warnings: bool = False, ignore_rules: Iterable[int] = ()) -> None:
        self.registry = RuleRegistry(ignore_rules)
        self.ignore_warnings = ignore_warnings

    def validate(self, document: FDSNStationXML) -> Results:
        """Run every rule over every network in ``document``."""
        results: Results = {}
        for network in document.networks:
            self._network(results, network)
        return results

    def _network(self, results: Results, network: Network) -> None:
        for rule in self.registry.by_level[Network].values():
            self._report(results, rule, rule.condition.evaluate_network(network), network)
        for station in network.stations:
            self._station(results, network, station)

    def _station(self, results: Results, network: Network, station: Station) -> None:
        for rule in self.registry.by_level[Station].values():
            violations = rule.condition.evaluate_station(station)
            self._report(results, rule, violations, network, station)
        for channel in station.channels:
            if not is_special(channel):
                self._channel(results, network, station, channel)

    def _channel(self, results: Results, network: Network, station: Station, channel: Channel) -> None:
        for rule in self.registry.by_level[Channel].values():
            if not rule.condition.is_restricted(channel):
                violations = rule.condition.evaluate_channel(channel)
                self._report(results, rule, violations, network, station, channel)
        response = channel.response
        if is_empty(response):
            return
        for rule in self.registry.by_level[Response].values():
            if not rule.condition.is_restricted(channel):
                violations = rule.condition.evaluate_response(channel, response)
                self._report(results, rule, violations, network, station, channel)

    def _report(
        self,
        results: Results,
        rule: Rule,
        violations: list[Violation],
        network: Network,
        station: Station | None = None,
        channel: Channel | None = None,
    ) -> None:
        for violation in violations:
            if self.ignore_warnings and violation.severity is Severity.WARNING:
                continue
            violation.rule_id = rule.id
            violation.network = network
            violation.station = station
            violation.channel = channel
            results.setdefault(rule.id, []).append(violation)
