"""Exceptions raised by the validator."""

from ..errors import SeismicResponseError


class StationXMLError(SeismicResponseError):
    """A document could not be read as FDSN StationXML."""


class UnrecognizedFileError(StationXMLError):
    """A file is not StationXML, RESP or SAC PZ."""


class TemporaryNetworkLookupError(OSError):
    """The FDSN networks service could not resolve a temporary network epoch."""
