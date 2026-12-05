"""The validation subpackage as part of seismic_response: lazy import, API alias, umbrella command."""

from __future__ import annotations

import subprocess
import sys

import pytest

import seismic_response as sr
from seismic_response import cli as sr_cli
from seismic_response.validation import SchemaValidationError, StationXMLError, validate
from seismic_response.validation.cli import main as validator_main

from .helpers import data


@pytest.mark.parametrize("module", ["seismic_response", "seismic_response.web_api"])
def test_import_does_not_load_lxml(module):
    code = f"import sys, {module}; print('lxml' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_errors_share_the_package_base_class():
    assert issubclass(StationXMLError, sr.SeismicResponseError)
    assert issubclass(SchemaValidationError, sr.SeismicResponseError)


@pytest.mark.parametrize("name", ["pass.xml", "F1_220.xml"])
def test_validate_stationxml_alias(name):
    def flat(results):
        return sorted((rule, v.severity, v.description) for rule, vs in results.items() for v in vs)

    expected = validate(data(name), ignore_rules=[222])
    assert flat(sr.validate_stationxml(data(name), ignore_rules=[222])) == flat(expected)


def test_validate_stationxml_alias_ignore_warnings():
    assert all(
        v.is_error for vs in sr.validate_stationxml(data("F1_220.xml"), ignore_warnings=True).values() for v in vs
    )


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
    argv = [str(data(args[0])), *args[1:]]
    assert validator_main(argv) == 0
    expected = capsys.readouterr()
    assert sr_cli.main(["validate", *argv]) == 0
    got = capsys.readouterr()
    assert got.out == expected.out
    assert got.out


def test_umbrella_validate_version(capsys):
    assert sr_cli.main(["validate", "--version"]) == 0
    assert capsys.readouterr().out.strip() == sr.__version__


def test_umbrella_help_lists_validate(capsys):
    assert sr_cli.main([]) == 0
    assert "validate" in capsys.readouterr().out
