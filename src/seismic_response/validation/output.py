"""Write rule violations as CSV rows."""

from __future__ import annotations

from typing import TextIO

from .rules.violation import Violation
from .timeutil import to_text

HEADER = (
    "RuleId",
    "Type",
    "Network",
    "Station",
    "Channel",
    "Location",
    "StartDate",
    "EndDate",
    "Message",
)


def row(violation: Violation) -> list[str]:
    """The CSV fields for ``violation``; dates come from its most specific node."""
    network, station, channel = violation.network, violation.station, violation.channel
    node = channel or station or network
    fields = [
        violation.rule_id,
        violation.severity.value,
        network.code if network else None,
        station.code if station else None,
        channel.code if channel else None,
        channel.location_code if channel else None,
        to_text(node.start_date) if node else None,
        to_text(node.end_date) if node else None,
        violation.description,
    ]
    return ["" if field is None else str(field) for field in fields]


class CsvWriter:
    """Unquoted CSV, one row per violation.

    Fields are written as-is, so a comma inside a message is not escaped.
    """

    def __init__(self, stream: TextIO) -> None:
        self.stream = stream

    def write_header(self) -> None:
        self._write(HEADER)

    def write(self, violation: Violation) -> None:
        self._write(row(violation))

    def _write(self, fields) -> None:
        self.stream.write(",".join(fields) + "\n")
