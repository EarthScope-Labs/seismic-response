"""Evaluate seismological instrument responses.

Read a StationXML, SEED RESP or SAC poles-and-zeros response, pick a channel and time, and compute the
complex frequency response with results that match the C ``evalresp`` program::

    import seismic_response as sr

    channels = sr.read_response("RESP.IU.ANMO.00.BHZ")
    chan = sr.select_channel(channels, "FDSN:IU_ANMO_00_B_H_Z", time=datetime(2000, 1, 1, tzinfo=timezone.utc))
    freqs = sr.generate_frequencies(0.001, 50, 200)
    result = chan.evaluate(freqs, unit="vel")
    print(result.amplitudes[0], result.phases(unwrap=True)[0])

Response evaluation and the numerical response checks (:func:`check_response`) are pure
Python, so they also run under Pyodide.  StationXML validation (:func:`validate_stationxml`)
needs the stationxml-validator package: ``pip install 'seismic-response[validation]'``.
"""

__version__ = "0.3.0"

from pathlib import Path
from typing import Any, Iterable, List, Optional, Union

from .checks import Finding, check_response
from .errors import (
    AmbiguousChannelError,
    ChannelNotFoundError,
    ResponseParseError,
    ResponseValueError,
    SeismicResponseError,
    UnsupportedFeatureError,
)
from .evaluate import (
    ResponseInfo,
    ResponseResult,
    StageInfo,
    evaluate,
    generate_frequencies,
    phase_degrees,
)
from .model import (
    FIR,
    Channel,
    Decimation,
    Gain,
    Generic,
    IIRCoefficients,
    PolesZeros,
    Polynomial,
    ResponseList,
    Stage,
    nslc_to_source_id,
    source_id_to_nslc,
)
from .resp import looks_like_resp, parse_resp
from .sacpz import looks_like_sacpz, parse_sacpz
from .selection import select_channel, select_channels
from .stationxml import looks_like_stationxml, parse_stationxml

__all__ = [
    "__version__",
    "read_response",
    "detect_format",
    "parse_response",
    "evaluate",
    "generate_frequencies",
    "select_channel",
    "select_channels",
    "phase_degrees",
    "validate_stationxml",
    "check_response",
    "Finding",
    "parse_resp",
    "parse_stationxml",
    "parse_sacpz",
    "looks_like_sacpz",
    "looks_like_resp",
    "looks_like_stationxml",
    "Channel",
    "Stage",
    "PolesZeros",
    "FIR",
    "IIRCoefficients",
    "ResponseList",
    "Polynomial",
    "Generic",
    "Decimation",
    "Gain",
    "ResponseResult",
    "ResponseInfo",
    "StageInfo",
    "nslc_to_source_id",
    "source_id_to_nslc",
    "SeismicResponseError",
    "ResponseParseError",
    "ResponseValueError",
    "ChannelNotFoundError",
    "AmbiguousChannelError",
    "UnsupportedFeatureError",
]


def parse_response(content: Union[str, bytes], origin: str = "", fmt: str = "auto") -> List[Channel]:
    """Parse StationXML, SAC poles-and-zeros or RESP content.

    ``fmt`` is ``"auto"`` (detect), ``"stationxml"``, ``"sacpz"`` or ``"resp"``.  Like
    evalresp, anything that is neither StationXML nor SAC PZ is treated as RESP.
    """
    fmt = _resolve_format(content, fmt)
    if fmt == "stationxml":
        return parse_stationxml(content, origin)
    if fmt == "sacpz":
        return parse_sacpz(content, origin)
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    return parse_resp(text, origin)


_FORMAT_NAMES = {
    "stationxml": "stationxml",
    "xml": "stationxml",
    "sxml": "stationxml",
    "sacpz": "sacpz",
    "pz": "sacpz",
    "sac": "sacpz",
    "resp": "resp",
}


def _resolve_format(content: Union[str, bytes], fmt: str = "auto") -> str:
    """``"stationxml"``, ``"sacpz"`` or ``"resp"`` for a format name or alias, detected for ``"auto"``."""
    fmt = fmt.lower()
    if fmt == "auto":
        if looks_like_stationxml(content):
            return "stationxml"
        return "sacpz" if looks_like_sacpz(content) else "resp"
    try:
        return _FORMAT_NAMES[fmt]
    except KeyError:
        raise ResponseValueError(f"Unknown response format {fmt!r}") from None


def detect_format(content: Union[str, bytes]) -> Optional[str]:
    """``"stationxml"``, ``"sacpz"`` or ``"resp"`` for content in that format, else ``None``.

    Unlike :func:`parse_response`, content in none of the formats is not taken to be RESP.
    """
    if looks_like_stationxml(content):
        return "stationxml"
    if looks_like_sacpz(content):
        return "sacpz"
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    return "resp" if looks_like_resp(text) else None


def read_response(path: Union[str, Path], fmt: str = "auto") -> List[Channel]:
    """Read all channel epochs from a StationXML, SAC PZ or RESP file."""
    p = Path(path)
    return parse_response(p.read_bytes(), origin=p.name, fmt=fmt)


def validate_stationxml(
    source: Any, *, ignore_warnings: bool = False, ignore_rules: Iterable[int] = ()
) -> "dict[int, list]":
    """Validate StationXML against the FDSN schema and metadata rules; see :func:`stationxml_validator.validate`.

    Returns a mapping of rule id to the violations that rule found; an empty mapping
    means the document passed.  Needs the stationxml-validator package
    (``pip install 'seismic-response[validation]'``); raises :class:`SeismicResponseError`
    without it.
    """
    from ._validation import load

    return load().validate(source, ignore_warnings=ignore_warnings, ignore_rules=ignore_rules)
