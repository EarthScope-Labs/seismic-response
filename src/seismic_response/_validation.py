"""Access to the optional stationxml-validator package."""

from __future__ import annotations

import importlib
import importlib.util
from types import ModuleType

from .errors import SeismicResponseError

INSTALL_HINT = (
    "StationXML validation requires the stationxml-validator package: pip install 'seismic-response[validation]'"
)


def available() -> bool:
    """stationxml-validator is installed; it is not imported, nor is lxml."""
    try:
        return importlib.util.find_spec("stationxml_validator") is not None
    except (ImportError, ValueError):
        return False


def load() -> ModuleType:
    """The ``stationxml_validator`` package with its ``cli``, ``engine`` and ``output`` modules imported.

    Raises :class:`SeismicResponseError` with the install hint when it is not installed,
    and naming the missing module when one it needs, such as lxml, is not.
    """
    try:
        package = importlib.import_module("stationxml_validator")
        for name in ("cli", "engine", "output"):
            importlib.import_module(f"stationxml_validator.{name}")
    except ModuleNotFoundError as exc:
        if exc.name == "stationxml_validator":
            raise SeismicResponseError(INSTALL_HINT) from exc
        raise SeismicResponseError(f"StationXML validation requires the {exc.name} package: {exc}") from exc
    return package
