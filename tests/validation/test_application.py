"""ApplicationTest port: temporary networks and end-to-end runs."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest

from seismic_response.validation import StationXMLError, TemporaryNetworkLookupError, UnrecognizedFileError
from seismic_response.validation.cli import Application, CommandLine
from seismic_response.validation.fdsn_networks import FDSNNetworkService
from seismic_response.validation.model import Network
from seismic_response.validation.networks import is_temporary_network_code, temporary_network_year

from .helpers import NETWORKS_5D_JSON, data

UNREACHABLE = "http://127.0.0.1:1/query"


class RecordingApplication(Application):
    def __init__(self, command_line):
        super().__init__(command_line)
        self.errors = []

    def _fail(self, exc):
        self.errors.append(exc)


def command_line(name):
    return CommandLine(input=data(name), continue_on_error=True, ignore_warnings=True)


@pytest.fixture
def fake_service(networks_server):
    def make(body):
        server = networks_server(lambda code: (200, body))
        return FDSNNetworkService(server.url, 0, 0)

    return make


@pytest.mark.parametrize("code", ["2M", "1E", "XA", "YI", "Z9", "5D"])
def test_temporary_network_codes(code):
    assert is_temporary_network_code(code)


@pytest.mark.parametrize("code", ["IU", "US", "QI", "W1", "", None])
def test_permanent_network_codes(code):
    assert not is_temporary_network_code(code)


def test_temp_network_year_comes_from_registered_epoch(fake_service):
    service = fake_service(NETWORKS_5D_JSON)
    d1 = datetime(2020, 12, 25, tzinfo=timezone.utc)
    d2 = datetime(2025, 12, 25, tzinfo=timezone.utc)
    assert temporary_network_year(Network(code="5D", start_date=d1), service) == "2009"
    assert temporary_network_year(Network(code="5D", start_date=d2), service) == "2021"


def test_temp_network_start_date_is_compared_in_utc(fake_service):
    service = fake_service(NETWORKS_5D_JSON)
    start = datetime(2020, 12, 31, 20, tzinfo=timezone(timedelta(hours=-5)))
    assert temporary_network_year(Network(code="5D", start_date=start), service) == ("2021")


def test_permanent_network_has_no_year_and_makes_no_lookup():
    service = FDSNNetworkService(UNREACHABLE, 0, 0)
    network = Network(code="IU", start_date=datetime(2020, 1, 1, tzinfo=timezone.utc))
    assert temporary_network_year(network, service) == ""


def test_temp_network_without_start_date_is_unknown():
    service = FDSNNetworkService(UNREACHABLE, 0, 0)
    assert temporary_network_year(Network(code="5D"), service) == "unknown"


def test_temp_network_with_no_qualifying_epoch_raises(fake_service):
    service = fake_service(NETWORKS_5D_JSON)
    network = Network(code="5D", start_date=datetime(2005, 1, 1, tzinfo=timezone.utc))
    with pytest.raises(TemporaryNetworkLookupError):
        temporary_network_year(network, service)


def test_pass_temporary_network(fake_service):
    application = Application(command_line("pass-temp-network.xml"))
    application.network_service = fake_service(NETWORKS_5D_JSON)
    out = io.StringIO()
    application.run(out)
    assert "PASSED" in out.getvalue()
    assert "5D:5D2009" in out.getvalue()


def test_temporary_network_lookup_failure(fake_service):
    application = RecordingApplication(command_line("pass-temp-network.xml"))
    application.network_service = fake_service('{"networks": [{"fdsn_code": "5D", "start_date": "2021-01-01"}]}')
    out = io.StringIO()
    application.run(out)
    assert "PASSED" not in out.getvalue()
    assert isinstance(application.errors[0], TemporaryNetworkLookupError)


def test_failed_lookup_is_not_repeated_for_each_file(networks_server, tmp_path):
    for name in ("a.xml", "b.xml"):
        (tmp_path / name).write_bytes(data("pass-temp-network.xml").read_bytes())
    server = networks_server(lambda code: (503, None))
    application = RecordingApplication(CommandLine(input=tmp_path, continue_on_error=True, ignore_warnings=True))
    application.network_service = FDSNNetworkService(server.url, 0, 0)
    out = io.StringIO()
    application.run(out)
    assert server.calls == ["5D"]
    assert len(application.errors) == 2
    assert "PASSED" not in out.getvalue()


def test_offline_makes_no_lookup():
    command = CommandLine(input=data("pass-temp-network.xml"), ignore_warnings=True, offline=True)
    application = Application(command)
    application.network_service = FDSNNetworkService(UNREACHABLE, 0, 0)
    out = io.StringIO()
    application.run(out)
    assert out.getvalue() == "PASSED\n\nNetworks:\n5D:5Dunknown\n"


def test_temp_network_without_service_is_unknown():
    network = Network(code="5D", start_date=datetime(2020, 1, 1, tzinfo=timezone.utc))
    assert temporary_network_year(network, None) == "unknown"
    assert temporary_network_year(Network(code="IU"), None) == ""


def test_pass():
    out = io.StringIO()
    Application(command_line("pass.xml")).run(out)
    assert out.getvalue() == "PASSED\n\nNetworks:\nQI\n"


def test_fail(capsys):
    application = RecordingApplication(command_line("continueonerror/fail.xml"))
    out = io.StringIO()
    application.run(out)
    assert out.getvalue() == ""
    assert "Opening and ending tag mismatch: Station" in str(application.errors[0])
    assert "does not comply with the FDSN-StationXML xsd schema" in capsys.readouterr().out


def test_results_are_sorted_csv():
    out = io.StringIO()
    Application(CommandLine(input=data("F1_212.xml"))).run(out)
    lines = out.getvalue().splitlines()
    assert lines[-1] == ""
    rows = [line.split(",", 8) for line in lines[:-1]]
    keys = [(int(r[0]), r[8]) for r in rows]
    assert keys == sorted(keys)
    assert any(r[0] == "212" and r[1] == "Error" for r in rows)


def test_default_network_service(monkeypatch):
    monkeypatch.setenv("FDSN_NETWORKS_URL", UNREACHABLE)
    assert Application(CommandLine()).network_service.base_url == UNREACHABLE


def test_directory_input_is_sorted():
    files = Application(CommandLine(input=data("continueonerror"))).input_files()
    assert files == sorted(files)
    assert data("continueonerror/fail.xml") in files


def test_missing_input_is_reported(tmp_path):
    application = RecordingApplication(CommandLine(input=tmp_path / "missing.xml"))
    assert application.input_files() == [tmp_path / "missing.xml"]
    assert application.read(tmp_path / "missing.xml") is None
    assert isinstance(application.errors[0], StationXMLError)
    assert "does not exist" in str(application.errors[0])


def test_output_file(tmp_path):
    output = tmp_path / "out.csv"
    Application(CommandLine(input=data("F1_412.xml"), output=output)).run()
    assert "412,Error,XX,TPASS,BDF,00," in output.read_text()


def test_error_exits_unless_continuing():
    application = Application(CommandLine(input=data("continueonerror/fail.xml")))
    with pytest.raises(SystemExit) as info:
        application.run(io.StringIO())
    assert info.value.code == 1


def test_unrecognized_file_is_an_error(tmp_path):
    path = tmp_path / "notxml.txt"
    path.write_text("plain text")
    application = RecordingApplication(CommandLine(input=path))
    application.run(io.StringIO())
    assert isinstance(application.errors[0], UnrecognizedFileError)


def test_directory_skips_unrecognized_files(tmp_path, caplog):
    (tmp_path / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    (tmp_path / "README.txt").write_text("notes")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "station.xml").write_bytes(data("pass.xml").read_bytes())
    application = RecordingApplication(CommandLine(input=tmp_path, ignore_warnings=True))
    out = io.StringIO()
    application.run(out)
    assert application.errors == []
    assert out.getvalue() == "PASSED\n\nNetworks:\nQI\n"
    skipped = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(skipped) == 2
    assert all("not StationXML" in message for message in skipped)
