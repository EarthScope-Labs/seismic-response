from __future__ import annotations

import io

from seismic_response.validation import Severity, Validator, Violation
from seismic_response.validation.model import Network, Station
from seismic_response.validation.output import CsvWriter, row

from .helpers import load


def test_row_from_validator():
    violation = Validator().validate(load("F1_412.xml"))[412][0]
    assert row(violation) == [
        "412", "Error", "XX", "TPASS", "BDF", "00", "2018-08-06T00:00:00", "2500-12-31T23:59:59",
        "Product of stage gains 80000.0 must equal total gain 10.0",
    ]  # fmt: skip


def test_station_and_network_rows():
    network = load("F1_212.xml").networks[0]
    station = network.stations[0]
    violation = Violation(Severity.WARNING, "w", 201, network, station)
    assert row(violation)[:6] == ["201", "Warning", "XX", "TPASS", "", ""]
    assert row(Violation.error("e")) == ["", "Error", "", "", "", "", "", "", "e"]


def test_writer():
    out = io.StringIO()
    writer = CsvWriter(out)
    writer.write_header()
    network, station = Network(code="XX"), Station(code="STA")
    writer.write(Violation(Severity.ERROR, "first", 212, network, station))
    writer.write(Violation(Severity.WARNING, "second", 212, network, station))
    assert out.getvalue() == (
        "RuleId,Type,Network,Station,Channel,Location,StartDate,EndDate,Message\n"
        "212,Error,XX,STA,,,,,first\n"
        "212,Warning,XX,STA,,,,,second\n"
    )


def test_violation():
    violation = Validator().validate(load("F1_412.xml"))[412][0]
    assert violation.is_error
    assert violation.channel.code == "BDF"
    assert repr(violation).startswith("Violation(severity=<Severity.ERROR: 'Error'>")
    assert not Violation.warning("w").is_error
