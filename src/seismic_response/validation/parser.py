"""Read FDSN StationXML: schema validation followed by conversion to the object model.

Response evaluation uses :mod:`seismic_response.stationxml`, which normalizes into the
evalresp-shaped model of :mod:`seismic_response.model` without a schema check.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
from functools import cache
from importlib import resources
from typing import IO

from lxml import etree

from ..errors import SeismicResponseError
from ..stationxml import parse_channel
from .exceptions import StationXMLError, UnrecognizedFileError
from .model import (
    FIR,
    BaseFilter,
    Channel,
    Coefficients,
    Decimation,
    Equipment,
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
from .timeutil import parse_datetime

NAMESPACE = "http://www.fdsn.org/xml/station/1"
ROOT_TAG = f"{{{NAMESPACE}}}FDSNStationXML"
_SNIFF_BYTES = 65536  # read to recognize RESP and SAC PZ before reading a whole file

#: Printed by the command line tool before a schema or well-formedness error.
SCHEMA_ERROR_PREAMBLE = (
    "XML Document does not comply with the FDSN-StationXML xsd schema. \n"
    "Error occurs in the StationXML Document and is described by the line below "
    "(refer to trace for line #):"
)

Source = str | os.PathLike | bytes | IO[bytes]


class SchemaValidationError(StationXMLError):
    """The document is not well-formed XML or does not conform to the StationXML schema."""


def _q(name: str) -> str:
    return f"{{{NAMESPACE}}}{name}"


@cache
def _schema(version: str) -> etree.XMLSchema:
    if version not in ("1.0", "1.1"):
        raise ValueError(f"Unsupported StationXML schema version {version!r}")
    data = resources.files(__package__).joinpath("resources", f"station.{version}.xsd").read_bytes()
    return etree.XMLSchema(etree.fromstring(data, _xml_parser()))


def _xml_parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)


def _read_tree(source: Source) -> etree._ElementTree:
    if isinstance(source, bytes):
        source = io.BytesIO(source)
    elif isinstance(source, os.PathLike):
        source = os.fspath(source)
    try:
        return etree.parse(source, _xml_parser())
    except etree.XMLSyntaxError as exc:
        raise SchemaValidationError(_describe_syntax_error(exc)) from exc
    except OSError as exc:
        raise StationXMLError(str(exc)) from exc


def _describe_syntax_error(exc: etree.XMLSyntaxError) -> str:
    line, column = exc.position if exc.position else (None, None)
    message = re.sub(r", line \d+, column \d+$", "", exc.msg or str(exc))
    return f"line {line}, column {column}: {message}"


def read_document(source: Source, schema_version: str = "1.1", validate: bool = True) -> FDSNStationXML:
    """Read a StationXML document from a path, bytes or binary file object.

    The document is validated against the bundled FDSN StationXML schema (1.1 unless
    ``schema_version`` is ``"1.0"``) before it is converted. Raises
    :class:`SchemaValidationError` when the document is malformed or invalid, and
    :class:`StationXMLError` for any other read failure. With ``validate`` false,
    content the schema requires may be missing, which the rules report as ``None``.
    """
    tree = _read_tree(source)
    if validate:
        schema = _schema(schema_version)
        if not schema.validate(tree):
            error = schema.error_log[0]
            raise SchemaValidationError(f"line {error.line}, column {error.column}: {error.message}")
    root = tree.getroot()
    if root.tag != ROOT_TAG:
        raise StationXMLError(f"Unexpected root element {root.tag}")
    try:
        return _document(root)
    except ValueError as exc:
        raise StationXMLError(str(exc)) from exc


class _RootFound(Exception):
    pass


class _RootTarget:
    """Parser target that records the root tag and stops parsing there."""

    def __init__(self) -> None:
        self.tag: str | None = None

    def start(self, tag, attrib, nsmap=None) -> None:
        self.tag = tag
        raise _RootFound

    def close(self) -> None:
        return None


def is_stationxml(source: str | os.PathLike | bytes) -> bool:
    """True if the root element of a file, or of content given as bytes, is ``FDSNStationXML``
    in the StationXML namespace.

    Only the root start tag is read, so a document that is malformed after it is
    still recognized.
    """
    target = _RootTarget()
    parser = etree.XMLParser(target=target, resolve_entities=False, no_network=True, huge_tree=True)
    with contextlib.suppress(_RootFound, etree.XMLSyntaxError, OSError):
        etree.parse(io.BytesIO(source) if isinstance(source, bytes) else os.fspath(source), parser)
    return target.tag == ROOT_TAG


def read_file(path: str | os.PathLike) -> FDSNStationXML:
    """Read a StationXML, RESP or SAC PZ file, recognized by its content.

    RESP and SAC PZ give a ``response_only`` document (see
    :func:`~.convert.read_response_document`). Raises :class:`UnrecognizedFileError`
    for a file in none of these formats.
    """
    if is_stationxml(path):
        return read_document(path)
    from .convert import read_response_document, response_format

    try:
        with open(path, "rb") as f:
            content = f.read(_SNIFF_BYTES)
            if response_format(content) is None:
                raise UnrecognizedFileError(f"{os.fspath(path)} is not StationXML, RESP or SAC PZ")
            content += f.read()
    except OSError as exc:
        if not os.path.exists(path):
            raise StationXMLError(f"File {os.fspath(path)} does not exist") from exc
        raise StationXMLError(str(exc)) from exc
    return read_response_document(content, origin=os.path.basename(path))


# Conversion helpers. The schema has already been checked, so required content exists.


def _child(element: etree._Element, name: str) -> etree._Element | None:
    return element.find(_q(name))


def _children(element: etree._Element, name: str) -> list[etree._Element]:
    return element.findall(_q(name))


def _text(element: etree._Element | None) -> str | None:
    if element is None:
        return None
    return element.text or ""


def _float(element: etree._Element | None) -> float | None:
    text = _text(element)
    if text is None:
        return None
    return float(text.strip())


def _int(text: str | None) -> int | None:
    if text is None:
        return None
    return int(text.strip())


def _units(element: etree._Element | None) -> Units | None:
    if element is None:
        return None
    return Units(name=_text(_child(element, "Name")), description=_text(_child(element, "Description")))


def _gain(element: etree._Element | None) -> Gain | None:
    if element is None:
        return None
    return Gain(value=_float(_child(element, "Value")), frequency=_float(_child(element, "Frequency")))


def _filter(element: etree._Element | None, cls: type[BaseFilter]) -> BaseFilter | None:
    if element is None:
        return None
    result = cls(
        input_units=_units(_child(element, "InputUnits")),
        output_units=_units(_child(element, "OutputUnits")),
    )
    if isinstance(result, PolesZeros):
        result.pz_transfer_function_type = _text(_child(element, "PzTransferFunctionType"))
        result.zeros = [_pole_zero(z) for z in _children(element, "Zero")]
        result.poles = [_pole_zero(p) for p in _children(element, "Pole")]
    elif isinstance(result, Coefficients):
        result.cf_transfer_function_type = _text(_child(element, "CfTransferFunctionType"))
    return result


def _pole_zero(element: etree._Element) -> PoleZero:
    return PoleZero(
        number=_int(element.get("number")),
        real=_float(_child(element, "Real")),
        imaginary=_float(_child(element, "Imaginary")),
    )


def _stage(element: etree._Element) -> ResponseStage:
    decimation = _child(element, "Decimation")
    return ResponseStage(
        number=_int(element.get("number")),
        poles_zeros=_filter(_child(element, "PolesZeros"), PolesZeros),
        coefficients=_filter(_child(element, "Coefficients"), Coefficients),
        response_list=_filter(_child(element, "ResponseList"), ResponseList),
        fir=_filter(_child(element, "FIR"), FIR),
        polynomial=_filter(_child(element, "Polynomial"), Polynomial),
        decimation=None
        if decimation is None
        else Decimation(
            input_sample_rate=_float(_child(decimation, "InputSampleRate")),
            factor=_int(_text(_child(decimation, "Factor"))),
        ),
        stage_gain=_gain(_child(element, "StageGain")),
    )


def _response(element: etree._Element | None) -> Response | None:
    if element is None:
        return None
    sensitivity = _child(element, "InstrumentSensitivity")
    return Response(
        instrument_sensitivity=None
        if sensitivity is None
        else Sensitivity(
            value=_float(_child(sensitivity, "Value")),
            frequency=_float(_child(sensitivity, "Frequency")),
            input_units=_units(_child(sensitivity, "InputUnits")),
            output_units=_units(_child(sensitivity, "OutputUnits")),
        ),
        instrument_polynomial=_filter(_child(element, "InstrumentPolynomial"), Polynomial),
        stages=[_stage(s) for s in _children(element, "Stage")],
    )


def _node_fields(element: etree._Element) -> dict:
    return {
        "code": element.get("code"),
        "start_date": parse_datetime(element.get("startDate")),
        "end_date": parse_datetime(element.get("endDate")),
    }


def _evaluation(element: etree._Element, network: str | None, station: str | None) -> dict:
    """The ``evaluation`` and ``evaluation_error`` fields of a channel."""
    try:
        return {"evaluation": parse_channel(etree.tostring(element), network or "", station or "")}
    except SeismicResponseError as exc:
        return {"evaluation_error": str(exc)}


def _channel(element: etree._Element, network: str | None, station: Station) -> Channel:
    sensor = _child(element, "Sensor")
    return Channel(
        **_node_fields(element),
        location_code=element.get("locationCode"),
        latitude=_float(_child(element, "Latitude")),
        longitude=_float(_child(element, "Longitude")),
        elevation=_float(_child(element, "Elevation")),
        azimuth=_float(_child(element, "Azimuth")),
        dip=_float(_child(element, "Dip")),
        types=[_text(t) for t in _children(element, "Type")],
        sample_rate=_float(_child(element, "SampleRate")),
        calibration_units=_units(_child(element, "CalibrationUnits")),
        sensor=None if sensor is None else Equipment(description=_text(_child(sensor, "Description"))),
        response=_response(_child(element, "Response")),
        station=station,
        **_evaluation(element, network, station.code),
    )


def _station(element: etree._Element, network: str | None) -> Station:
    station = Station(
        **_node_fields(element),
        latitude=_float(_child(element, "Latitude")),
        longitude=_float(_child(element, "Longitude")),
        elevation=_float(_child(element, "Elevation")),
    )
    station.channels = [_channel(c, network, station) for c in _children(element, "Channel")]
    return station


def _document(root: etree._Element) -> FDSNStationXML:
    return FDSNStationXML(
        schema_version=root.get("schemaVersion"),
        source=_text(_child(root, "Source")),
        networks=[
            Network(**_node_fields(n), stations=[_station(s, n.get("code")) for s in _children(n, "Station")])
            for n in _children(root, "Network")
        ],
    )
