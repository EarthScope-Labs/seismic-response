"""Rule violations found by conditions."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..model import Channel, Network, Station


class Severity(enum.Enum):
    """An error makes a document invalid; a warning is reported without failing it."""

    ERROR = "Error"
    WARNING = "Warning"


@dataclass
class Violation:
    """A failed check.

    Conditions create violations with only a severity and description; the validator
    fills in the rule id and the network, station and channel they apply to.
    """

    severity: Severity
    description: str
    rule_id: int | None = None
    network: Network | None = field(default=None, repr=False)
    station: Station | None = field(default=None, repr=False)
    channel: Channel | None = field(default=None, repr=False)

    @classmethod
    def error(cls, description: str) -> Violation:
        return cls(Severity.ERROR, description)

    @classmethod
    def warning(cls, description: str) -> Violation:
        return cls(Severity.WARNING, description)

    @property
    def is_error(self) -> bool:
        return self.severity is Severity.ERROR
