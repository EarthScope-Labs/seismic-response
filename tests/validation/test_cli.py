"""MainTest and mainTestContinueOnError ports, plus argument parsing."""

from __future__ import annotations

import io
import logging
import subprocess
import sys

import pytest

from seismic_response.validation import UNITS, __version__
from seismic_response.validation.cli import (
    PACKAGE_LOGGER,
    CommandLineError,
    exception_message,
    main,
    parse_args,
    print_rules,
    print_units,
)

from .helpers import data


def test_main_pass(capsys):
    """MainTest.mainTest."""
    assert main(["--verbose", "--ignore-warnings", "--input", str(data("pass.xml"))]) == 0
    assert "PASSED" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--help", "--rules", "--units", "-h", "-r", "-u"])
def test_info_flags_exit_zero(flag, capsys):
    """MainTest.help, MainTest.rules, MainTest.units."""
    assert main([flag]) == 0
    assert capsys.readouterr().out


def test_continue_on_error_directory(capsys):
    """mainTestContinueOnError.mainTest, with messages from this implementation."""
    assert main(["--verbose", "--continue-on-error", str(data("continueonerror"))]) == 0
    captured = capsys.readouterr()
    assert "[ERROR] seismic_response.validation.cli: " in captured.err
    assert "Opening and ending tag mismatch: Station" in captured.err
    assert "line 622" in captured.err
    assert "not StationXML" in captured.err
    assert "Traceback" in captured.err


def test_units_output():
    """mainTestContinueOnError.unitsOutput."""
    out = io.StringIO()
    print_units(out)
    assert "Table of Acceptable Units" in out.getvalue()
    printed = set(out.getvalue().split())
    for unit in UNITS:
        if unit:
            assert unit in printed


def test_rules_message():
    """mainTestContinueOnError.rulesMessage."""
    out = io.StringIO()
    print_rules(out)
    text = out.getvalue()
    assert "StationXML Validation Rule List" in text
    assert "Indices: (N AND M) > 1 AND (N > M)" in text
    assert "101      Network:Code must be assigned" in text


def test_help_message(capsys):
    """mainTestContinueOnError.helpMessage."""
    assert main(["--help"]) == 0
    text = capsys.readouterr().out
    assert f"FDSN StationXML Validator {__version__}" in text
    assert "--ignore-warnings" in text
    assert "report errors only" in text


def test_version(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == __version__
    assert main(["-v"]) == 0


def test_failing_document_prints_rows(capsys):
    assert main([str(data("F1_412.xml")), "--ignore-warnings"]) == 0
    out = capsys.readouterr().out
    assert (
        "412,Error,XX,TPASS,BDF,00,2018-08-06T00:00:00,2500-12-31T23:59:59,"
        "Product of stage gains 80000.0 must equal total gain 10.0\n"
    ) in out
    assert out.endswith("\n\n")


def test_ignore_rules(capsys):
    assert main([str(data("F1_412.xml")), "--ignore-warnings", "--ignore-rules", "412,"]) == 0
    assert "PASSED" in capsys.readouterr().out


def test_output_file(tmp_path, capsys):
    output = tmp_path / "out.csv"
    assert main(["-i", str(data("pass.xml")), "-o", str(output), "--ignore-warnings"]) == 0
    assert output.read_text().startswith("PASSED")
    assert "PASSED" not in capsys.readouterr().out


def test_schema_failure_exits_one(capsys):
    assert main([str(data("continueonerror/fail.xml")), "--debug"]) == 1
    captured = capsys.readouterr()
    assert "does not comply with the FDSN-StationXML xsd schema" in captured.out
    assert "[ERROR]" in captured.err


def test_missing_single_file_exits_one(capsys):
    assert main(["no-such-file.xml"]) == 1
    err = capsys.readouterr().err
    assert "File no-such-file.xml does not exist!" in err
    assert "usage:" in err


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--verbose", "--input"],
        ["--verbose", "--output"],
        ["--verbose", "--ignore-rules"],
        ["x", "--ignore-rules", "a,b"],
        [str(data("pass.xml")), "--rules"],
        [str(data("pass.xml")), "--units"],
        ["--input", "no-such-file.xml"],
        ["no-such-file.xml", "--verbose"],
        ["--rules", "--units"],
        ["--version", "--help"],
        ["--IGNORE-WARNINGS", str(data("pass.xml"))],
        ["--bogus"],
        [str(data("pass.xml")), "-i", str(data("pass.xml"))],
    ],
)
def test_parse_errors(args):
    with pytest.raises(CommandLineError):
        parse_args(args)


def test_parse_errors_exit_one(capsys):
    assert main(["--verbose", "--ignore-rules"]) == 1
    captured = capsys.readouterr()
    assert "--ignore-rules: expected one argument" in captured.err
    assert "usage:" in captured.err


def test_no_input_exits_one(capsys):
    assert main(["--verbose", "--ignore-warnings"]) == 1
    assert "an input file is required" in capsys.readouterr().err


def test_parse_options():
    command_line = parse_args(
        [str(data("pass.xml")), "--ignore-warnings", "--ignore-rules", " 101 , 102,,", "--debug",
         "--continue-on-error", "--offline", "--output", "out.csv"]
    )  # fmt: skip
    assert command_line.input == data("pass.xml")
    assert command_line.ignore_warnings
    assert command_line.ignore_rules == [101, 102]
    assert command_line.log_level == logging.DEBUG
    assert command_line.continue_on_error
    assert command_line.offline
    assert not parse_args([str(data("pass.xml"))]).offline
    assert str(command_line.output) == "out.csv"
    assert parse_args(["--help", "--verbose"]).show_help


def test_parse_single_flags():
    assert parse_args(["-h"]).show_help
    assert parse_args(["--rules"]).show_rules
    assert parse_args(["--units"]).show_units
    assert parse_args([str(data("pass.xml"))]).input == data("pass.xml")


def test_exception_message_includes_traceback_when_verbose():
    try:
        raise ValueError("boom")
    except ValueError as exc:
        error = exc
    level = PACKAGE_LOGGER.level
    try:
        PACKAGE_LOGGER.setLevel(logging.WARNING)
        assert exception_message(error) == "boom"
        PACKAGE_LOGGER.setLevel(logging.INFO)
        assert "Traceback" in exception_message(error)
        assert exception_message(RuntimeError()).startswith("RuntimeError")
    finally:
        PACKAGE_LOGGER.setLevel(level)


def test_unexpected_error_exits_one(monkeypatch, capsys):
    def explode(self, stream=None):
        raise RuntimeError("unexpected")

    monkeypatch.setattr("seismic_response.validation.cli.Application.run", explode)
    assert main([str(data("pass.xml")), "--ignore-warnings"]) == 1
    assert "unexpected" in capsys.readouterr().err
    assert main([str(data("pass.xml")), "--continue-on-error"]) == 1


def test_module_entry_point():
    result = subprocess.run(
        [sys.executable, "-m", "seismic_response.validation", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == __version__


@pytest.mark.parametrize("args", [["--continue-on-error"], []])
def test_closed_stdout_exits_quietly(args):
    command = [sys.executable, "-m", "seismic_response.validation", str(data("F3_111.xml")), *args]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        process.stdout.readline()
        process.stdout.close()
        stderr = process.stderr.read()
        assert process.wait() == 1
    assert stderr == b""


def test_import_does_not_load_network_modules():
    code = "import sys, seismic_response.validation.cli; print('urllib.request' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_main_restores_package_logger(capsys):
    level, propagate = PACKAGE_LOGGER.level, PACKAGE_LOGGER.propagate
    main(["--debug", str(data("pass.xml"))])
    assert (PACKAGE_LOGGER.level, PACKAGE_LOGGER.propagate) == (level, propagate)
