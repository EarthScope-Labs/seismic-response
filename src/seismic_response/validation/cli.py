"""The ``stationxml-validator`` command line tool.

Exit status is 0 when the input was read and validated, whether or not rules
failed, and 1 for usage errors or input that cannot be read.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import os
import re
import sys
import traceback
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from .. import __version__
from .engine import Results, Validator, sorted_violations
from .exceptions import StationXMLError, UnrecognizedFileError
from .model import FDSNStationXML
from .networks import network_labels
from .output import CsvWriter
from .parser import SCHEMA_ERROR_PREAMBLE, SchemaValidationError, read_file
from .registry import RuleRegistry
from .rules.units import UNITS

if TYPE_CHECKING:
    from .fdsn_networks import FDSNNetworkService

LOGGER = logging.getLogger(__name__)
PACKAGE_LOGGER = logging.getLogger(__package__)

RULE = "==============================================================="


class CommandLineError(Exception):
    """The command line arguments are invalid."""


@dataclass
class CommandLine:
    input: Path | None = None
    output: Path | None = None
    ignore_warnings: bool = False
    ignore_rules: list[int] = field(default_factory=list)
    show_rules: bool = False
    show_units: bool = False
    show_help: bool = False
    show_version: bool = False
    continue_on_error: bool = False
    offline: bool = False
    log_level: int = logging.WARNING


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str):
        raise CommandLineError(message)


def argument_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="stationxml-validator",
        description=f"FDSN StationXML Validator {__version__}: StationXML, and the response rules for RESP and SAC PZ",
        epilog="--rules, --units and --version take no other arguments.",
        add_help=False,
    )
    parser.add_argument("file", nargs="?", help="StationXML, RESP or SAC PZ file, or a directory")
    parser.add_argument("-i", "--input", help="input file or directory")
    parser.add_argument("-o", "--output", type=Path, help="write results to this file")
    parser.add_argument("--ignore-warnings", action="store_true", help="report errors only")
    parser.add_argument(
        "--ignore-rules",
        type=_parse_rule_list,
        default=[],
        help="comma separated rule IDs to skip",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="log input that cannot be read and continue with the next file",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="do not look up temporary network epochs; list their year as unknown",
    )
    parser.add_argument("-r", "--rules", action="store_true", help="print the rules")
    parser.add_argument("-u", "--units", action="store_true", help="print the accepted units")
    parser.add_argument("--verbose", action="store_true", help="log informational messages")
    parser.add_argument("--debug", action="store_true", help="log debug messages")
    parser.add_argument("-v", "--version", action="store_true", help="print the version")
    parser.add_argument("-h", "--help", action="store_true", help="print this message")
    return parser


def parse_args(args: list[str]) -> CommandLine:
    """Parse command line arguments into a :class:`CommandLine`."""
    if not args:
        raise CommandLineError("an input file is required")
    options = argument_parser().parse_args(args)
    for flag in ("rules", "units", "version"):
        if getattr(options, flag) and len(args) > 1:
            raise CommandLineError(f"--{flag} must be the only argument")
    if options.input is not None and options.file is not None:
        raise CommandLineError("give the input either as FILE or with --input, not both")
    text = options.input if options.input is not None else options.file
    if options.debug:
        log_level = logging.DEBUG
    elif options.verbose:
        log_level = logging.INFO
    else:
        log_level = logging.WARNING
    return CommandLine(
        input=None if text is None else _existing_path(text),
        output=options.output,
        ignore_warnings=options.ignore_warnings,
        ignore_rules=options.ignore_rules,
        show_rules=options.rules,
        show_units=options.units,
        show_help=options.help,
        show_version=options.version,
        continue_on_error=options.continue_on_error,
        offline=options.offline,
        log_level=log_level,
    )


def _existing_path(text: str) -> Path:
    path = Path(text)
    if not path.exists():
        raise CommandLineError(f"File {text} does not exist!")
    return path


def _parse_rule_list(text: str) -> list[int]:
    parts = re.split(r"\s*,\s*", text.strip())
    while parts and parts[-1] == "":
        parts.pop()
    try:
        return [int(part) for part in parts]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid rule list: {text}") from exc


class Application:
    def __init__(self, command_line: CommandLine) -> None:
        self.command_line = command_line

    @cached_property
    def network_service(self) -> FDSNNetworkService:
        from .fdsn_networks import FDSNNetworkService

        return FDSNNetworkService()

    def input_files(self) -> list[Path]:
        """The input file, or every file under the input directory in sorted order."""
        path = self.command_line.input
        if not path.is_dir():
            return [path]
        files = []
        for root, dirs, names in os.walk(path):
            dirs.sort()
            files.extend(Path(root, name) for name in sorted(names))
        return [f for f in files if f.is_file()]

    def run(self, stream: TextIO | None = None) -> None:
        """Validate every input file, writing results to ``stream``, the output file or stdout."""
        files = self.input_files()
        if stream is not None:
            self._run(files, stream)
        elif self.command_line.output is not None:
            with open(self.command_line.output, "w", encoding="utf-8") as out:
                self._run(files, out)
        else:
            self._run(files, sys.stdout)

    def _run(self, files: list[Path], stream: TextIO) -> None:
        validator = Validator(self.command_line.ignore_warnings, self.command_line.ignore_rules)
        for path in files:
            document = self.read(path)
            if document is None:
                continue
            try:
                self.write_results(stream, validator.validate(document), document)
            except BrokenPipeError:
                raise
            except Exception as exc:
                self._fail(exc)
            stream.flush()

    def read(self, path: Path) -> FDSNStationXML | None:
        """Read StationXML, RESP or SAC PZ; ``None`` if it cannot be read.

        When the input is a directory, files in none of these formats are skipped with
        a warning; otherwise they are an error.
        """
        LOGGER.info("Input file: %s", path)
        try:
            return read_file(path)
        except UnrecognizedFileError as exc:
            if self.command_line.input is not None and self.command_line.input.is_dir():
                LOGGER.warning("Skipping %s: not StationXML, RESP or SAC PZ", path)
            else:
                self._fail(exc)
        except SchemaValidationError as exc:
            print(SCHEMA_ERROR_PREAMBLE, flush=True)
            self._fail(exc)
        except StationXMLError as exc:
            self._fail(exc)
        return None

    def write_results(self, stream: TextIO, results: Results, document: FDSNStationXML) -> None:
        """Violations sorted by rule id and description, or ``PASSED`` and the networks."""
        if results:
            writer = CsvWriter(stream)
            for violation in sorted_violations(results):
                writer.write(violation)
            stream.write("\n")
            return
        service = None if self.command_line.offline else self.network_service
        labels = network_labels(document, service)
        stream.write("PASSED\n\nNetworks:\n")
        stream.writelines(f"{label}\n" for label in labels)

    def _fail(self, exc: BaseException) -> None:
        _log_and_exit(exc, self.command_line.continue_on_error)


def _log_and_exit(exc: BaseException, continue_on_error: bool) -> None:
    """Log ``exc``; exit with status 1 unless continuing on errors."""
    LOGGER.error(exception_message(exc))
    if not continue_on_error:
        raise SystemExit(1)


def exception_message(exc: BaseException) -> str:
    """The exception's message, with its traceback when logging at INFO or below."""
    message = str(exc) or type(exc).__name__
    if PACKAGE_LOGGER.isEnabledFor(logging.INFO):
        message += "\n" + "".join(traceback.format_exception(exc)).rstrip()
    return message


def print_rules(out: TextIO | None = None) -> None:
    out = out or sys.stdout
    out.write(
        f"{RULE}\n"
        "StationXML Validation Rule List\n"
        f"{RULE}\n"
        "Enforces FDSN StationXML Schema Version 1.1 Compliance\n"
        "Level 100: Network\n"
        "Level 200: Station\n"
        "Level 300: Channel\n"
        "Level 400: Response\n"
        "Error: IF Error==False than document is invalid\n"
        "Warning: IF Warning==TRUE than Return message and PASS else PASS\n"
        "Epoch=startDate-endDate\n"
        "Indices: (N AND M) > 1 AND (N > M)\n"
        f"{RULE}\n"
        "Rule ID  Description\n"
        f"{RULE}\n"
    )
    for rule in RuleRegistry():
        out.write(f"{rule.id!s:<8} {rule.description}\n")
    out.write(f"{RULE}\n")


def print_units(out: TextIO | None = None) -> None:
    out = out or sys.stdout
    out.write(f"{RULE}\nTable of Acceptable Units\n{RULE}\n")
    rows = (len(UNITS) + 3) // 4
    for row in range(rows):
        cells = [UNITS[i] if i < len(UNITS) else "" for i in range(row, row + 4 * rows, rows)]
        out.write(" ".join(f"{cell:>15}" for cell in cells) + "\n")
    out.write(f"{RULE}\n")


def _configure_logging(level: int) -> tuple[logging.Handler, int, bool]:
    """Log to stderr; returns the handler and the logger's previous level and propagation."""
    previous = PACKAGE_LOGGER.level, PACKAGE_LOGGER.propagate
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("[%(asctime)s] [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    PACKAGE_LOGGER.addHandler(handler)
    PACKAGE_LOGGER.setLevel(level)
    PACKAGE_LOGGER.propagate = False
    return (handler, *previous)


def main(argv: list[str] | None = None) -> int:
    """Run the command line tool and return its exit status."""
    args = sys.argv[1:] if argv is None else list(argv)
    handler, level, propagate = _configure_logging(logging.WARNING)
    try:
        try:
            command_line = parse_args(args)
        except CommandLineError as exc:
            argument_parser().print_usage(sys.stderr)
            LOGGER.error(exc)
            return 1
        PACKAGE_LOGGER.setLevel(command_line.log_level)

        if command_line.show_version:
            print(__version__)
            return 0
        if command_line.show_help:
            argument_parser().print_help()
            return 0
        if command_line.show_rules:
            print_rules()
            return 0
        if command_line.show_units:
            print_units()
            return 0
        if command_line.input is None:
            argument_parser().print_usage(sys.stderr)
            LOGGER.error("an input file is required")
            return 1
        try:
            Application(command_line).run()
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else 1
        except BrokenPipeError:
            raise
        except Exception as exc:
            LOGGER.error(exception_message(exc))
            return 1
        return 0
    except BrokenPipeError:
        _discard_stdout()
        return 1
    finally:
        PACKAGE_LOGGER.removeHandler(handler)
        PACKAGE_LOGGER.setLevel(level)
        PACKAGE_LOGGER.propagate = propagate
        sys.stdout.flush()


def _discard_stdout() -> None:
    """Send further stdout output, including what is still buffered, to the null device."""
    with contextlib.suppress(OSError, ValueError):
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, sys.stdout.fileno())
        finally:
            os.close(devnull)
