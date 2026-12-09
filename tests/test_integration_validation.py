"""StationXML validation through seismic_response: API alias, umbrella command, response checks."""

from __future__ import annotations

import pytest
from conftest import DATA

import seismic_response as sr
from seismic_response import cli as sr_cli
from seismic_response.checks import check_file

stationxml_validator = pytest.importorskip("stationxml_validator")
from stationxml_validator import SchemaValidationError, StationXMLError, validate  # noqa: E402
from stationxml_validator.cli import main as validator_main  # noqa: E402
from stationxml_validator.registry import ADDED_RULES  # noqa: E402

VALIDATION = DATA / "validation"


def test_errors_share_the_package_base_class():
    assert issubclass(StationXMLError, sr.SeismicResponseError)
    assert issubclass(SchemaValidationError, sr.SeismicResponseError)


@pytest.mark.parametrize("name", ["pass.xml", "F1_220.xml"])
def test_validate_stationxml_alias(name):
    def flat(results):
        return sorted((rule, v.severity, v.description) for rule, vs in results.items() for v in vs)

    expected = validate(VALIDATION / name, ignore_rules=[222])
    assert flat(sr.validate_stationxml(VALIDATION / name, ignore_rules=[222])) == flat(expected)


def test_validate_stationxml_alias_ignore_warnings():
    results = sr.validate_stationxml(VALIDATION / "F1_220.xml", ignore_warnings=True)
    assert all(v.is_error for vs in results.values() for v in vs)


@pytest.mark.parametrize(
    "args",
    [
        ["pass.xml", "--offline"],
        ["F1_220.xml"],
        ["F1_220.xml", "--ignore-warnings"],
        ["F1_220.xml", "--ignore-rules", "222,402"],
    ],
)
def test_umbrella_validate_matches_stationxml_validator(capsys, args):
    argv = [str(VALIDATION / args[0]), *args[1:]]
    assert validator_main(argv) == 0
    expected = capsys.readouterr()
    assert sr_cli.main(["validate", *argv]) == 0
    got = capsys.readouterr()
    assert got.out == expected.out
    assert got.out


def test_umbrella_validate_version(capsys):
    assert sr_cli.main(["validate", "--version"]) == 0
    assert capsys.readouterr().out.strip() == stationxml_validator.__version__


@pytest.mark.parametrize(
    "relative",
    [
        "real/RESP.IU.ANMO.00.BHZ",
        "real/station-3.xml",
        "synthetic/sacpz_II_PFO_BHZ.pz",
        "synthetic/pz_hz_fir_odd.resp",
        "validation/F1_220.xml",
    ],
)
def test_response_checks_match_validation(relative):
    path = DATA / relative
    validated = sorted(
        (rule, v.severity.value.lower(), v.description)
        for rule, vs in validate(path).items()
        if rule in ADDED_RULES
        for v in vs
    )
    checked = sorted(
        (f.rule, f.severity, f.message) for _, findings in check_file(path, defer=(411, 412, 413)) for f in findings
    )
    assert checked == validated
