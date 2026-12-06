"""Validation documents for RESP and SAC poles-and-zeros responses.

These formats carry responses without station or channel metadata, so a converted
document is ``response_only``: only the response rules apply, and of those not the ones
that need what the format lacks.
"""

from __future__ import annotations

from collections.abc import Sequence

from .. import model as em
from .. import parse_response
from ..errors import SeismicResponseError
from ..resp import looks_like_resp
from ..sacpz import looks_like_sacpz
from ..units import unit_symbol
from .exceptions import StationXMLError, UnrecognizedFileError
from .model import (
    FIR,
    Channel,
    Coefficients,
    Decimation,
    FDSNStationXML,
    Gain,
    Network,
    PolesZeros,
    PoleZero,
    Polynomial,
    Response,
    ResponseList,
    ResponseStage,
    Sensitivity,
    Station,
    Units,
)
from .rules.units import UNITS

#: Rules that need the channel sample rate, which RESP and SAC PZ do not give.
RESP_SKIPPED_RULES: frozenset[int] = frozenset({411, 421})
#: SAC PZ describes the analog response only, so it has no decimation either, and its
#: normalization and gain frequency (1 Hz) are set by the reader, not stated.
SACPZ_SKIPPED_RULES: frozenset[int] = RESP_SKIPPED_RULES | {420, 431, 433}

_PZ_TYPES = {
    em.LAPLACE_RADIANS: "LAPLACE (RADIANS/SECOND)",
    em.LAPLACE_HERTZ: "LAPLACE (HERTZ)",
    em.Z_TRANSFORM: "DIGITAL (Z-TRANSFORM)",
}
# lower-cased unit to its first spelling in the unit dictionary
_UNIT_SPELLING = {unit.lower(): unit for unit in reversed(UNITS)}


def _units(text: str | None) -> Units | None:
    """Units with the symbol as name, spelled as in the unit dictionary when it is listed in any case."""
    if not text or not text.strip():
        return None
    text = text.strip()
    symbol = unit_symbol(text)
    description = text[len(symbol) :].strip(" -")
    return Units(name=_UNIT_SPELLING.get(symbol.lower(), symbol), description=description or None)


def _filter(stage: em.Stage):
    """The stage's filter as ``(ResponseStage field, value)``, or ``None``."""
    f = stage.filter
    units = {"input_units": _units(stage.input_units), "output_units": _units(stage.output_units)}
    if isinstance(f, em.PolesZeros):
        return "poles_zeros", PolesZeros(
            **units,
            pz_transfer_function_type=_PZ_TYPES[f.kind],
            zeros=[PoleZero(i, z.real, z.imag) for i, z in enumerate(f.zeros)],
            poles=[PoleZero(i, p.real, p.imag) for i, p in enumerate(f.poles)],
        )
    if isinstance(f, em.FIR):
        return "fir", FIR(**units)
    if isinstance(f, em.IIRCoefficients):
        return "coefficients", Coefficients(**units, cf_transfer_function_type="DIGITAL")
    if isinstance(f, em.ResponseList):
        return "response_list", ResponseList(**units)
    if isinstance(f, em.Polynomial):
        return "polynomial", Polynomial(**units)
    return None


def _stage(stage: em.Stage) -> ResponseStage:
    result = ResponseStage(number=stage.sequence)
    converted = _filter(stage)
    if converted is not None:
        setattr(result, *converted)
    if stage.decimation is not None:
        result.decimation = Decimation(stage.decimation.input_sample_rate, stage.decimation.factor)
    if stage.gain is not None:
        result.stage_gain = Gain(stage.gain.value, stage.gain.frequency)
    return result


def _response(channel: em.Channel, sensitivity_from_gain: bool) -> Response:
    response = Response(stages=[_stage(s) for s in channel.stages if s.sequence != 0])
    for stage in channel.stages:
        if stage.sequence != 0:
            continue
        if isinstance(stage.filter, em.Polynomial):
            response.instrument_polynomial = Polynomial(_units(stage.input_units), _units(stage.output_units))
        elif stage.gain is not None:
            response.instrument_sensitivity = Sensitivity(
                stage.gain.value, stage.gain.frequency, _units(stage.input_units), _units(stage.output_units)
            )
    gains = [s for s in channel.stages if s.sequence != 0]
    if sensitivity_from_gain and response.instrument_sensitivity is None and len(gains) == 1 and gains[0].gain:
        only = gains[0]
        response.instrument_sensitivity = Sensitivity(
            only.gain.value, only.gain.frequency, _units(only.input_units), _units(only.output_units)
        )
    return response


def document_from_channels(channels: Sequence[em.Channel], fmt: str = "resp") -> FDSNStationXML:
    """A ``response_only`` document of RESP (``fmt="resp"``) or SAC PZ (``"sacpz"``) channels.

    Channels are grouped by network and station in order. A SAC PZ channel's single
    stage gain is its sensitivity, as the format has no other.
    """
    sacpz = fmt == "sacpz"
    networks: dict[str, Network] = {}
    stations: dict[tuple[str, str], Station] = {}
    for ch in channels:
        network = networks.setdefault(ch.network, Network(code=ch.network))
        station = stations.get((ch.network, ch.station))
        if station is None:
            station = stations[ch.network, ch.station] = Station(code=ch.station)
            network.stations.append(station)
        station.channels.append(
            Channel(
                code=ch.channel,
                start_date=ch.start_time,
                end_date=ch.end_time,
                location_code=ch.location,
                response=_response(ch, sacpz),
                station=station,
                evaluation=ch,
            )
        )
    return FDSNStationXML(
        networks=list(networks.values()),
        response_only=True,
        skipped_rules=SACPZ_SKIPPED_RULES if sacpz else RESP_SKIPPED_RULES,
    )


def response_format(content: str | bytes) -> str | None:
    """``"sacpz"`` or ``"resp"`` for content in either format, else ``None``."""
    if looks_like_sacpz(content):
        return "sacpz"
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    return "resp" if looks_like_resp(text) else None


def read_response_document(content: str | bytes, origin: str = "") -> FDSNStationXML:
    """Read RESP or SAC PZ content as a ``response_only`` document.

    Raises :class:`UnrecognizedFileError` for content in neither format and
    :class:`StationXMLError` for content that cannot be read.
    """
    fmt = response_format(content)
    if fmt is None:
        raise UnrecognizedFileError(f"{origin or 'input'} is not StationXML, RESP or SAC PZ")
    try:
        channels = parse_response(content, origin=origin, fmt=fmt)
    except SeismicResponseError as exc:
        raise StationXMLError(str(exc)) from exc
    return document_from_channels(channels, fmt)
