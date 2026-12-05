"""Network labels for a passed document: temporary networks carry the start year of their FDSN epoch."""

from __future__ import annotations

from datetime import timezone
from typing import TYPE_CHECKING

from .model import FDSNStationXML, Network

if TYPE_CHECKING:
    from .fdsn_networks import FDSNNetworkService


def is_temporary_network_code(net_code: str | None) -> bool:
    """Temporary network codes start with a digit or X, Y or Z."""
    return bool(net_code) and (net_code[0].isdigit() or net_code[0] in "XYZ")


def temporary_network_year(network: Network, service: FDSNNetworkService | None) -> str:
    """Start year of the registered epoch of a temporary network.

    Returns ``""`` for a permanent network, and ``"unknown"`` when the network has no
    start date or there is no ``service`` to ask. Raises
    :class:`TemporaryNetworkLookupError` when the lookup fails.
    """
    if not is_temporary_network_code(network.code):
        return ""
    if network.start_date is None or service is None:
        return "unknown"
    start = network.start_date.astimezone(timezone.utc).date()
    return str(service.start_year(network.code, start))


def network_labels(document: FDSNStationXML, service: FDSNNetworkService | None = None) -> list[str]:
    """One label per network: ``CODE``, or ``CODE:CODE{year}`` for a temporary network.

    Without a ``service`` the year of a temporary network is ``unknown``. Every lookup
    finishes before the list is returned, so a failed lookup yields no partial result.
    """
    labels = []
    for network in document.networks:
        year = temporary_network_year(network, service)
        labels.append(f"{network.code}:{network.code}{year}" if year else f"{network.code}")
    return labels
