"""MarshallTest port and parser behavior."""

from __future__ import annotations

import io
from datetime import timezone

import pytest

from seismic_response.validation import (
    SchemaValidationError,
    StationXMLError,
    UnrecognizedFileError,
    is_stationxml,
    read_file,
    validate,
)
from seismic_response.validation.parser import read_document

from .helpers import data


def test_reads_document():
    document = read_document(data("F1_101.xml"))
    assert document.networks
    assert document.schema_version


@pytest.mark.parametrize("name", ["xmlVSxsd.xml", "F1_330.xml", "F1_331.xml"])
def test_schema_failures(name):
    with pytest.raises(SchemaValidationError, match=r"^line \d+, column \d+: "):
        read_document(data(name))


def test_malformed_xml():
    with pytest.raises(SchemaValidationError) as info:
        read_document(data("continueonerror/fail.xml"))
    message = str(info.value)
    assert message.startswith("line 622, column ")
    assert "Opening and ending tag mismatch: Station" in message
    assert not message.endswith(", column 3")


def test_sources():
    raw = data("pass.xml").read_bytes()
    assert read_document(raw).networks[0].code == "QI"
    assert read_document(io.BytesIO(raw)).networks[0].code == "QI"
    assert read_document(str(data("pass.xml"))).networks[0].code == "QI"


def test_schema_version_10():
    assert read_document(data("pass.xml"), schema_version="1.0").networks[0].code == "QI"


def test_missing_file(tmp_path):
    with pytest.raises(StationXMLError):
        read_document(tmp_path / "missing.xml")
    with pytest.raises(StationXMLError, match="does not exist"):
        validate(tmp_path / "missing.xml")


def test_unexpected_root_without_validation():
    with pytest.raises(StationXMLError, match="Unexpected root element"):
        read_document(b"<root/>", validate=False)


def test_bad_date_without_validation():
    xml = (
        b'<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1" schemaVersion="1.1">'
        b'<Network code="XX" startDate="yesterday"/></FDSNStationXML>'
    )
    with pytest.raises(StationXMLError, match="could not be parsed"):
        read_document(xml, validate=False)


def test_is_stationxml(tmp_path):
    assert is_stationxml(data("pass.xml"))
    binary = tmp_path / "binary"
    binary.write_bytes(b"\x00\x00\x00\x01Bud1")
    assert not is_stationxml(binary)
    assert not is_stationxml(tmp_path / "missing.xml")
    other = tmp_path / "other.xml"
    other.write_text("<root/>")
    assert not is_stationxml(other)
    empty = tmp_path / "empty.xml"
    empty.write_text("")
    assert not is_stationxml(empty)


def test_bytes_and_paths_are_recognized_alike(tmp_path):
    text = data("pass.xml").read_bytes().replace(b"?>", b"?><!--" + b"x" * 8000 + b"-->", 1)
    path = tmp_path / "long-prolog.xml"
    path.write_bytes(text)
    assert is_stationxml(text) and is_stationxml(path)
    assert validate(text).keys() == validate(path).keys()


def test_is_stationxml_malformed_after_root(tmp_path):
    text = data("pass.xml").read_text().replace("<Network", "<Network &bogus;", 1)
    path = tmp_path / "entity.xml"
    path.write_text(text)
    assert is_stationxml(path)
    with pytest.raises(SchemaValidationError, match=r"^line 9, column \d+: "):
        read_document(path)


def test_model_contents():
    channel = read_document(data("pass.xml")).networks[0].stations[0].channels[0]
    assert channel.station.channels[0] is channel
    assert channel.start_date.tzinfo is timezone.utc
    assert channel.response.instrument_sensitivity.value is not None
    stage = channel.response.stages[0]
    assert stage.number == 1
    assert stage.poles_zeros is not None
    assert stage.poles_zeros.input_units.name


def test_read_file_recognizes_content(tmp_path):
    assert read_file(data("pass.xml")).networks
    junk = tmp_path / ".DS_Store"
    junk.write_bytes(b"\x00\x00\x00\x01Bud1")
    with pytest.raises(UnrecognizedFileError, match="is not StationXML"):
        read_file(junk)
    with pytest.raises(UnrecognizedFileError):
        validate(junk)
    with pytest.raises(StationXMLError, match="does not exist"):
        read_file(tmp_path / "missing.xml")


def test_unvalidated_document_without_stage_numbers_is_validated():
    xml = data("pass.xml").read_bytes().replace(b'<Stage number="1">', b"<Stage>")
    assert b"<Stage>" in xml
    results = validate(read_document(xml, validate=False))
    assert any("[stage None]" in v.description for vs in results.values() for v in vs)
