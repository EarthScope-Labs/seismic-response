"""Validate FDSN StationXML against the FDSN schema and EarthScope metadata rules.

RESP and SAC poles-and-zeros responses are validated against the response rules.

Example::

    from seismic_response.validation import validate

    for rule_id, violations in validate("station.xml").items():
        for violation in violations:
            print(rule_id, violation.severity.value, violation.description)
"""

from __future__ import annotations

import os
from collections.abc import Iterable

from .. import __version__
from ..stationxml import looks_like_stationxml
from .convert import document_from_channels, read_response_document
from .engine import Results, Validator
from .exceptions import StationXMLError, TemporaryNetworkLookupError, UnrecognizedFileError
from .model import FDSNStationXML
from .networks import network_labels
from .parser import SchemaValidationError, Source, is_stationxml, read_document, read_file
from .registry import RuleRegistry
from .rules import UNITS, Rule, Severity, Violation


def validate(
    source: Source | FDSNStationXML,
    *,
    ignore_warnings: bool = False,
    ignore_rules: Iterable[int] = (),
) -> Results:
    """Validate a StationXML document and return the rule violations.

    ``source`` is a path, bytes, binary file object or an already-read document, of
    StationXML, RESP or SAC PZ. Returns a mapping of rule id to the violations that rule
    found; an empty mapping means the document passed. Raises
    :class:`UnrecognizedFileError` for input in none of these formats.
    """
    if isinstance(source, FDSNStationXML):
        document = source
    elif isinstance(source, (str, os.PathLike)):
        document = read_file(source)
    else:
        content = source if isinstance(source, bytes) else source.read()
        document = read_document(content) if looks_like_stationxml(content) else read_response_document(content)
    return Validator(ignore_warnings, ignore_rules).validate(document)


__all__ = [
    "UNITS",
    "FDSNStationXML",
    "Results",
    "Rule",
    "RuleRegistry",
    "SchemaValidationError",
    "Severity",
    "StationXMLError",
    "TemporaryNetworkLookupError",
    "UnrecognizedFileError",
    "Validator",
    "Violation",
    "__version__",
    "document_from_channels",
    "read_response_document",
    "is_stationxml",
    "network_labels",
    "read_document",
    "read_file",
    "validate",
]
