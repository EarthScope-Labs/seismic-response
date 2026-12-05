#!/usr/bin/env python3
"""Run the Java and Python validators on the same files and compare their output.

Each input file is validated by ``java -jar <jar> <file> [ARGS]`` and by this
package's ``stationxml-validator <file> [ARGS]`` (in-process), and the two are
compared on stdout and exit status. Arguments after ``--`` are passed to both. The
Python validator also ignores the rules Java does not have (``ADDED_RULES``).

Messages are compared after normalizing formatting that differs between the two
(see ``normalize_row``): number and date notation, ``null``/``None``, letter case
and a few rewordings. Numbers in otherwise equal messages may differ by a relative
``REL_TOL``. Files that match only after normalizing are reported as equivalent.

Results are appended to ``<out>/results.jsonl`` one line per file, so an interrupted
run continues where it stopped when run again with the same ``--out``. A summary is
written to ``<out>/report.md``: files by outcome, differing rows by rule, and the most
common differing messages with numbers masked, so a large corpus reduces to a short
list of distinct differences. ``--diffs`` also writes a unified diff per differing file.

Examples::

    tools/compare_stationxml_validator.py /data/stationxml --jobs 8 --out compare-out
    find /data -name '*.xml' | tools/compare_stationxml_validator.py --file-list - --out compare-out -- --ignore-warnings
    tools/compare_stationxml_validator.py --report-only --out compare-out
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import datetime as dt
import difflib
import io
import itertools
import json
import math
import os
import re
import shlex
import subprocess
import sys
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_JAR = REPO.parent / "stationxml-validator" / "target" / "stationxml-validator-1.9.0-jar-with-dependencies.jar"
JAR_ENV = "STATIONXML_VALIDATOR_JAR"
# Faster JVM startup; most of a run's time is spent starting one JVM per file.
DEFAULT_JAVA_OPTS = "-XX:TieredStopAtLevel=1 -Xshare:auto"

SCHEMA_PREAMBLE = "XML Document does not comply with the FDSN-StationXML xsd schema."
ROW_RE = re.compile(r"^\d+,(Error|Warning|),")
NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?(?:E-?\d+)?")

# Outcomes, in report order
IDENTICAL = "identical"
EQUIVALENT = "identical after normalizing formatting"
# Rows are sorted by rule id and message. Java leaves ties in HashSet order, and
# formatting differences change the order of messages, so order within a rule is
# not a difference.
TIE_ORDER = "same rows, ordered differently within a rule"
ROWS_DIFFER = "rows differ"
ORDER_DIFFERS = "row order differs"
OUTPUT_DIFFERS = "other output differs"
EXIT_DIFFERS = "exit status differs"
# Both rejected the input: schema errors are compared by line, kind and subject
SAME_SCHEMA_ERROR = "both rejected input, same schema error"
# Xerces reports some errors, such as text inside an element-only element, at the
# element's end tag, and libxml2 at its start tag.
SCHEMA_ERROR_LINE_DIFFERS = "both rejected input, same schema error on another line"
SCHEMA_ERROR_DIFFERS = "both rejected input, different schema error"
BOTH_UNREADABLE = "both rejected input, errors not compared"
JAVA_EXCEPTION = "java crashed, python validated"
JAVA_TIMEOUT = "java timed out"
PYTHON_CRASH = "python crashed"
OUTCOMES = [
    IDENTICAL,
    EQUIVALENT,
    TIE_ORDER,
    SAME_SCHEMA_ERROR,
    BOTH_UNREADABLE,
    SCHEMA_ERROR_LINE_DIFFERS,
    SCHEMA_ERROR_DIFFERS,
    ROWS_DIFFER,
    ORDER_DIFFERS,
    OUTPUT_DIFFERS,
    EXIT_DIFFERS,
    JAVA_EXCEPTION,
    JAVA_TIMEOUT,
    PYTHON_CRASH,
]
MATCHING = {
    IDENTICAL,
    EQUIVALENT,
    TIE_ORDER,
    SAME_SCHEMA_ERROR,
    SCHEMA_ERROR_LINE_DIFFERS,
    BOTH_UNREADABLE,
}


# Running the validators


def run_java(path: str, args: list[str], java: str, jar: str, java_opts: list[str], timeout: float):
    command = [java, *java_opts, "-jar", jar, path, *args]
    start = time.monotonic()
    try:
        proc = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"exit": None, "stdout": "", "stderr": "", "seconds": time.monotonic() - start}
    return {
        "exit": proc.returncode,
        "stdout": _decode(proc.stdout),
        "stderr": _decode(proc.stderr),
        "seconds": time.monotonic() - start,
    }


def without_added_rules(args: list[str]) -> list[str]:
    """``args`` with the rules absent from Java added to ``--ignore-rules``."""
    from seismic_response.validation.registry import ADDED_RULES

    ignored = set(ADDED_RULES)
    rest = []
    items = iter(args)
    for arg in items:
        if arg == "--ignore-rules":
            ignored.update(int(r) for r in next(items, "").split(",") if r.strip())
        elif arg.startswith("--ignore-rules="):
            ignored.update(int(r) for r in arg.split("=", 1)[1].split(",") if r.strip())
        else:
            rest.append(arg)
    return [*rest, "--ignore-rules", ",".join(map(str, sorted(ignored)))]


def run_python(path: str, args: list[str]):
    from seismic_response.validation.cli import main

    stdout, stderr = io.StringIO(), io.StringIO()
    start = time.monotonic()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main([path, *without_added_rules(args)])
    except BaseException:  # noqa: BLE001 - any failure is a comparison result
        stderr.write(traceback.format_exc())
        code = None
    return {
        "exit": code,
        "stdout": stdout.getvalue().replace("\r\n", "\n"),
        "stderr": stderr.getvalue(),
        "seconds": time.monotonic() - start,
    }


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n")


def compare_file(path: str, args: list[str], java: str, jar: str, java_opts: list[str], timeout: float):
    """Validate ``path`` with both validators and return the comparison record."""
    java_result = run_java(path, args, java, jar, java_opts, timeout)
    python_result = run_python(path, args)
    record = {"path": path, **classify(java_result, python_result)}
    record["java_exit"] = java_result["exit"]
    record["python_exit"] = python_result["exit"]
    record["java_seconds"] = round(java_result["seconds"], 3)
    record["python_seconds"] = round(python_result["seconds"], 3)
    if record["outcome"] not in MATCHING:
        record["java_stdout"] = java_result["stdout"]
        record["python_stdout"] = python_result["stdout"]
        record["java_stderr"] = _tail(java_result["stderr"])
        record["python_stderr"] = _tail(python_result["stderr"])
    return record


def _tail(text: str, limit: int = 4000) -> str:
    return text if len(text) <= limit else "...\n" + text[-limit:]


# Comparison


def rows(stdout: str) -> list[str]:
    return [line for line in stdout.split("\n") if ROW_RE.match(line)]


# Formatting normalized before rows are compared
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(Z|[+-]\d{2}:\d{2})?(?:\[UTC\])?")
# Java Double.toString (1.0E-4, Infinity, NaN) and Python repr (0.0001, 1e-05, inf, nan)
_NUMBER_RE = re.compile(r"(?<![\w.*])-?(?:\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|Infinity|NaN|inf|nan)(?![\w.])")
# Java wording, lowercased, and the Python wording it corresponds to
JAVA_REWORDINGS = {
    "channel:samplerate:": "chan:samplerate",
}


def _normalize_date(match: re.Match) -> str:
    text, offset = match.group(1), match.group(2)
    if len(text) == 16:
        text += ":00"
    value = dt.datetime.fromisoformat(text.split(".")[0])
    if offset and offset != "Z":
        value = value.replace(tzinfo=dt.datetime.fromisoformat("2000-01-01T00:00" + offset).tzinfo)
        value = value.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return value.strftime("%Y-%m-%dT%H:%M:%S")


def _normalize_number(match: re.Match) -> str:
    return repr(float(match.group(0)))


def normalize_message(message: str) -> str:
    """``message`` with formatting that differs between Java and Python made uniform."""
    message = _DATE_RE.sub(_normalize_date, message)
    message = _NUMBER_RE.sub(_normalize_number, message)
    message = re.sub(r"\bnull\b", "None", message).lower()
    for java, python in JAVA_REWORDINGS.items():
        message = message.replace(java, python)
    return message


def normalize_row(row: str) -> str:
    """``row`` with its message field normalized; other fields are kept as written."""
    fields = row.split(",", 8)
    if len(fields) > 8:
        fields[8] = normalize_message(fields[8])
    return ",".join(fields)


# Relative difference allowed between numbers in messages, by rule id.
REL_TOL = 1e-6
# Rule 222: Java's distance uses 111.18957696 km per degree, a radius of 6370.69 km;
# Python uses 6371.0 km, which is 4.8e-5 larger.
RULE_REL_TOL = {"222": 1e-4}


def _close(a: str, b: str, rel_tol: float = REL_TOL) -> bool:
    return a == b or math.isclose(float(a), float(b), rel_tol=rel_tol)


def rows_match(a: str, b: str) -> bool:
    """Whether normalized rows ``a`` and ``b`` are equal, numbers within the rule's
    tolerance."""
    if a == b:
        return True
    fields_a, fields_b = a.split(",", 8), b.split(",", 8)
    if fields_a[:8] != fields_b[:8] or len(fields_a) != len(fields_b) or len(fields_a) < 9:
        return False
    rel_tol = RULE_REL_TOL.get(fields_a[0], REL_TOL)
    numbers_a, numbers_b = _NUMBER_RE.findall(fields_a[8]), _NUMBER_RE.findall(fields_b[8])
    return (
        _NUMBER_RE.sub("#", fields_a[8]) == _NUMBER_RE.sub("#", fields_b[8])
        and len(numbers_a) == len(numbers_b)
        and all(_close(x, y, rel_tol) for x, y in zip(numbers_a, numbers_b, strict=True))
    )


def _unpaired(a: list[str], b: list[str]) -> list[str]:
    remaining = collections.Counter(normalize_row(row) for row in b)
    result = []
    for row in a:
        key = normalize_row(row)
        if remaining[key]:
            remaining[key] -= 1
        else:
            result.append(row)
    return result


def unmatched_rows(a: list[str], b: list[str]) -> tuple[list[str], list[str]]:
    """Rows of ``a`` and of ``b`` left unpaired; rows pair when ``rows_match`` after
    ``normalize_row``."""
    only_a, only_b = _unpaired(a, b), _unpaired(b, a)
    for row in list(only_a):
        key = normalize_row(row)
        partner = next((r for r in only_b if rows_match(key, normalize_row(r))), None)
        if partner is not None:
            only_a.remove(row)
            only_b.remove(partner)
    return only_a, only_b


def classify(java_result: dict, python_result: dict) -> dict:
    """Outcome of one file, with the CSV rows only one validator printed."""
    java_out, python_out = java_result["stdout"], python_result["stdout"]
    only_java, only_python = unmatched_rows(rows(java_out), rows(python_out))
    java_rows = [normalize_row(r) for r in rows(java_out)]
    python_rows = [normalize_row(r) for r in rows(python_out)]
    result = {"only_java": only_java, "only_python": only_python}
    java_schema = python_schema = None
    if java_result["exit"] not in (None, 0):
        java_schema = java_schema_error(java_result["stderr"])
        result["java_schema"] = java_schema
    if python_result["exit"] not in (None, 0):
        python_schema = python_schema_error(python_result["stderr"])
        result["python_schema"] = python_schema

    if java_result["exit"] is None:
        outcome = JAVA_TIMEOUT
    elif python_result["exit"] is None:
        outcome = PYTHON_CRASH
    elif java_result["exit"] != python_result["exit"]:
        java_crashed = (
            java_result["exit"] != 0
            and python_result["exit"] == 0
            and SCHEMA_PREAMBLE not in java_out
            and "Exception" in java_result["stderr"]
        )
        outcome = JAVA_EXCEPTION if java_crashed else EXIT_DIFFERS
    elif java_result["exit"] != 0:
        if java_out != python_out:
            outcome = OUTPUT_DIFFERS
        elif java_schema is None and python_schema is None:
            outcome = BOTH_UNREADABLE
        elif same_schema_error(java_schema, python_schema):
            outcome = SAME_SCHEMA_ERROR
        elif same_schema_error(java_schema, python_schema, compare_line=False):
            outcome = SCHEMA_ERROR_LINE_DIFFERS
        else:
            outcome = SCHEMA_ERROR_DIFFERS
    elif java_out == python_out:
        outcome = IDENTICAL
    elif only_java or only_python:
        outcome = ROWS_DIFFER
    elif _non_rows(java_out) != _non_rows(python_out):
        outcome = OUTPUT_DIFFERS
    elif len(java_rows) == len(python_rows) and all(
        itertools.starmap(rows_match, zip(java_rows, python_rows, strict=True))
    ):
        outcome = EQUIVALENT
    elif [rule_id(r) for r in java_rows] == [rule_id(r) for r in python_rows]:
        outcome = TIE_ORDER
    else:
        outcome = ORDER_DIFFERS
    result["outcome"] = outcome
    if java_result["exit"] not in (None, 0):
        result["java_error"] = _error_line(java_result["stderr"])
    if python_result["exit"] not in (None, 0):
        result["python_error"] = _error_line(python_result["stderr"])
    return result


# Schema errors. Xerces (Java) and libxml2 (Python) word errors differently, and
# libxml2 gives no column for schema errors, so an error is reduced to its line, a
# kind and a subject (an element, attribute or offending value).

# Java's message ends at "]" followed by a stack frame, or at the end of the line.
_JAVA_ERROR_RE = re.compile(r"lineNumber: (\d+); columnNumber: (\d+); (.*?)(?:\][\w.$]+\(|\]?$)", re.MULTILINE)
_PYTHON_ERROR_RE = re.compile(r"line (\d+|None), column (\d+|None): (.*)$", re.MULTILINE)
_FACETS = "minInclusive|maxInclusive|minExclusive|maxExclusive|pattern|enumeration|minLength|maxLength|length|totalDigits|fractionDigits"
_JAVA_KINDS = [
    (
        r"cvc-complex-type\.2\.4\.[ad]: Invalid content was found starting with element '(.*?)'",
        "unexpected element",
        "{0}",
    ),
    (
        r"cvc-complex-type\.2\.4\.b: The content of element '(.*?)' is not complete",
        "incomplete element",
        "{0}",
    ),
    (
        r"cvc-complex-type\.4: Attribute '(.*?)' must appear on element '(.*?)'",
        "missing attribute",
        "{1}@{0}",
    ),
    (
        r"cvc-complex-type\.3\.2\.2: Attribute '(.*?)' is not allowed to appear in element '(.*?)'",
        "unexpected attribute",
        "{1}@{0}",
    ),
    (r"cvc-complex-type\.2\.[13][a-z]?: Element '(.*?)'", "unexpected content", "{0}"),
    (
        rf"cvc-({_FACETS})-valid: Value '(.*?)' (?:is not facet-valid|with length)",
        "facet {0}",
        "{1}",
    ),
    (r"cvc-datatype-valid\.1\.2\.\d: '(.*?)' is not a valid value", "invalid value", "{0}"),
    (
        r"cvc-elt\.1(?:\.a)?: Cannot find the declaration of element '(.*?)'",
        "unknown root element",
        "{0}",
    ),
]
_PYTHON_KINDS = [
    (r"^Element '(.*?)': This element is not expected", "unexpected element", "{0}"),
    (r"^Element '(.*?)': Missing child element", "incomplete element", "{0}"),
    (
        r"^Element '(.*?)': The attribute '(.*?)' is required but missing",
        "missing attribute",
        "{0}@{1}",
    ),
    (
        r"^Element '(.*?)', attribute '(.*?)': The attribute '.*?' is not allowed",
        "unexpected attribute",
        "{0}@{1}",
    ),
    (
        r"^Element '(.*?)': (?:Character|Element) content .*?is not allowed",
        "unexpected content",
        "{0}",
    ),
    (rf"\[facet '({_FACETS})'\] The value '(.*?)'", "facet {0}", "{1}"),
    (r"(?:^|: )'([^']*)' is not a valid value of the", "invalid value", "{0}"),
    (r"^Element '(.*?)': No matching global declaration", "unknown root element", "{0}"),
]


def _local_name(name: str) -> str:
    """Element name without its namespace, as either validator writes it."""
    parts = [part for part in re.split(r"[{}:]", name) if part.strip('"')]
    return parts[-1].strip('"') if parts else name


def _schema_error(line: str, column: str, message: str, kinds, schema_message: bool) -> dict:
    error = {
        "line": int(line) if line.isdigit() else None,
        "column": column,
        "message": message[:500],
    }
    for pattern, kind, subject in kinds:
        match = re.search(pattern, message)
        if match:
            groups = [
                _local_name(g) if "element" in kind or "attribute" in kind or "content" in kind else g
                for g in match.groups()
            ]
            error["kind"] = kind.format(*groups)
            error["subject"] = subject.format(*groups)
            return error
    if schema_message:
        error["kind"] = "other schema error"
        error["subject"] = NUMBER_RE.sub("#", message)[:200]
    else:
        error["kind"] = "not well-formed"
        error["subject"] = ""
    return error


def java_schema_error(stderr: str) -> dict | None:
    """The first SAX parse error in Java's log, or None."""
    match = _JAVA_ERROR_RE.search(stderr)
    if not match:
        return None
    line, column, message = match.groups()
    return _schema_error(line, column, message.strip(), _JAVA_KINDS, message.startswith("cvc-"))


def python_schema_error(stderr: str) -> dict | None:
    """The schema or well-formedness error in Python's log, or None."""
    match = _PYTHON_ERROR_RE.search(stderr)
    if not match:
        return None
    line, column, message = match.groups()
    return _schema_error(line, column, message.strip(), _PYTHON_KINDS, message.startswith("Element "))


def same_schema_error(java: dict | None, python: dict | None, compare_line: bool = True) -> bool:
    """Same kind, subject and (unless ``compare_line`` is false) line; columns are not compared."""
    if java is None or python is None:
        return False
    keys = ("line", "kind", "subject") if compare_line else ("kind", "subject")
    return all(java.get(key) == python.get(key) for key in keys)


def rule_id(row: str) -> str:
    return row.split(",", 1)[0]


def _non_rows(stdout: str) -> list[str]:
    return [line for line in stdout.split("\n") if not ROW_RE.match(line)]


def _error_line(stderr: str) -> str:
    for line in stderr.split("\n"):
        if "[SEVERE]" in line or "[ERROR]" in line or "Exception" in line or "Error" in line:
            return line.strip()[:300]
    return stderr.strip().split("\n")[0][:300] if stderr.strip() else ""


def signature(row: str) -> str:
    """Rule id, type and message with numbers masked, for grouping similar rows."""
    fields = row.split(",", 8)
    message = fields[8] if len(fields) > 8 else ""
    return f"{fields[0]},{fields[1]},{_NUMBER_RE.sub('#', message)}"


# Input files and results


def iter_inputs(paths: list[str], file_list: str | None, pattern: str):
    seen = set()

    def emit(path: Path):
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            return str(path)
        return None

    if file_list:
        handle = sys.stdin if file_list == "-" else open(file_list, encoding="utf-8")  # noqa: SIM115
        with handle:
            for line in handle:
                line = line.strip()
                if line and (p := emit(Path(line))):
                    yield p
    for name in paths:
        path = Path(name)
        if path.is_dir():
            for root, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for file in sorted(files):
                    candidate = Path(root, file)
                    if not file.startswith(".") and candidate.match(pattern) and (p := emit(candidate)):
                        yield p
        elif p := emit(path):
            yield p


def load_results(results_path: Path) -> dict[str, dict]:
    records = {}
    if results_path.exists():
        with open(results_path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    with contextlib.suppress(ValueError):
                        record = json.loads(line)
                        records[record["path"]] = record
    return records


# Reporting


def write_diff(diff_dir: Path, record: dict) -> None:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", record["path"].lstrip("/"))[-180:] + ".diff"
    lines = difflib.unified_diff(
        record.get("java_stdout", "").splitlines(keepends=True),
        record.get("python_stdout", "").splitlines(keepends=True),
        fromfile=f"java (exit {record['java_exit']})",
        tofile=f"python (exit {record['python_exit']})",
    )
    text = "".join(lines)
    for side in ("java", "python"):
        error = record.get(f"{side}_schema")
        if error:
            text += (
                f"\n--- {side} schema error: line {error['line']}, column {error['column']}, "
                f"{error['kind']}: {error['subject']}\n{error['message']}\n"
            )
    for side in ("java", "python"):
        if record.get(f"{side}_stderr"):
            text += f"\n--- {side} stderr ---\n{record[f'{side}_stderr']}\n"
    (diff_dir / name).write_text(text, encoding="utf-8")


def build_report(records: list[dict], args_used: list[str], top: int) -> str:
    outcomes = collections.Counter(r["outcome"] for r in records)
    by_rule = collections.defaultdict(lambda: [0, 0, set()])
    signatures = collections.defaultdict(lambda: [0, set(), ""])
    java_errors = collections.Counter()
    python_errors = collections.Counter()
    for record in records:
        for side, index in (("only_java", 0), ("only_python", 1)):
            for row in record.get(side, []):
                rule = row.split(",", 1)[0]
                by_rule[rule][index] += 1
                by_rule[rule][2].add(record["path"])
                key = (side, signature(normalize_row(row)))
                signatures[key][0] += 1
                signatures[key][1].add(record["path"])
                signatures[key][2] = signatures[key][2] or record["path"]
        if record["outcome"] in (JAVA_EXCEPTION, EXIT_DIFFERS, OUTPUT_DIFFERS):
            if record.get("java_error"):
                java_errors[NUMBER_RE.sub("#", record["java_error"])] += 1
            if record.get("python_error"):
                python_errors[NUMBER_RE.sub("#", record["python_error"])] += 1

    java_time = sum(r.get("java_seconds", 0) for r in records)
    python_time = sum(r.get("python_seconds", 0) for r in records)
    out = ["# Java vs Python validator comparison", ""]
    out.append(f"Files: {len(records)}  ")
    out.append(f"Validator arguments: `{shlex.join(args_used) or '(none)'}`  ")
    out.append(f"Total time: Java {java_time:.0f} s, Python {python_time:.0f} s")
    out += ["", "## Outcomes", "", "| Outcome | Files |", "| --- | ---: |"]
    for outcome in OUTCOMES + sorted(set(outcomes) - set(OUTCOMES)):
        if outcomes[outcome]:
            out.append(f"| {outcome} | {outcomes[outcome]} |")

    if by_rule:
        out += ["", "## Differing rows by rule", ""]
        out += [
            "| Rule | Rows only in Java | Rows only in Python | Files |",
            "| --- | ---: | ---: | ---: |",
        ]
        for rule in sorted(by_rule, key=lambda r: int(r) if r.isdigit() else 0):
            only_java, only_python, files = by_rule[rule]
            out.append(f"| {rule} | {only_java} | {only_python} | {len(files)} |")

    for side, title in (("only_java", "Java"), ("only_python", "Python")):
        items = sorted(
            ((count, files, example, sig) for (s, sig), (count, files, example) in signatures.items() if s == side),
            key=lambda item: (-item[0], item[3]),
        )
        if items:
            out += ["", f"## Most common rows only in {title} (numbers masked as #)", ""]
            out += [
                "| Rows | Files | Rule,Type,Message | Example file |",
                "| ---: | ---: | --- | --- |",
            ]
            for count, files, example, sig in items[:top]:
                out.append(f"| {count} | {len(files)} | `{sig}` | {example} |")

    for title, errors in (("Java", java_errors), ("Python", python_errors)):
        if errors:
            out += ["", f"## {title} errors on files where the validators disagree", ""]
            out += ["| Files | Error |", "| ---: | --- |"]
            for message, count in errors.most_common(top):
                out.append(f"| {count} | `{message}` |")

    pairs = collections.defaultdict(lambda: [0, 0, ""])
    one_sided = collections.defaultdict(lambda: [0, ""])
    for record in records:
        java, python = record.get("java_schema"), record.get("python_schema")
        if java and python:
            key = (java["kind"], python["kind"])
            pairs[key][0] += 1
            pairs[key][1] += java.get("line") == python.get("line")
            if not same_schema_error(java, python):
                pairs[key][2] = pairs[key][2] or record["path"]
        elif java or python:
            error = java or python
            key = ("Java" if java else "Python", error["kind"])
            one_sided[key][0] += 1
            one_sided[key][1] = one_sided[key][1] or record["path"]
    if pairs:
        out += ["", "## Schema errors when both rejected the input", ""]
        out += [
            "| Java error | Python error | Files | Same line | Example of a mismatch |",
            "| --- | --- | ---: | ---: | --- |",
        ]
        for (java_kind, python_kind), (count, same_line, example) in sorted(
            pairs.items(), key=lambda item: -item[1][0]
        ):
            out.append(f"| {java_kind} | {python_kind} | {count} | {same_line} | {example} |")
    if one_sided:
        out += ["", "## Schema errors from only one validator", ""]
        out += ["| Rejected by | Error | Files | Example |", "| --- | --- | ---: | --- |"]
        for (side, kind), (count, example) in sorted(one_sided.items(), key=lambda item: -item[1][0]):
            out.append(f"| {side} | {kind} | {count} | {example} |")

    examples = collections.defaultdict(list)
    for record in records:
        if record["outcome"] not in MATCHING and len(examples[record["outcome"]]) < 10:
            examples[record["outcome"]].append(record["path"])
    if examples:
        out += ["", "## Example files by outcome", ""]
        for outcome in OUTCOMES:
            if examples[outcome]:
                out.append(f"### {outcome}")
                out += [f"- {path}" for path in examples[outcome]]
                out.append("")
    return "\n".join(out).rstrip() + "\n"


# Command line


def parse_args(argv: list[str]):
    if "--" in argv:
        split = argv.index("--")
        argv, validator_args = argv[:split], argv[split + 1 :]
    else:
        validator_args = []
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog="Arguments after -- are passed to both validators, e.g. -- --ignore-warnings",
    )
    parser.add_argument("paths", nargs="*", help="files or directories (searched recursively)")
    parser.add_argument("--file-list", help="file with one input path per line, or - for stdin")
    parser.add_argument("--pattern", default="*", help="glob that files found in directories must match")
    parser.add_argument("--out", default="compare-out", help="output directory (default: %(default)s)")
    parser.add_argument("--jar", default=os.environ.get(JAR_ENV, str(DEFAULT_JAR)), help="Java validator jar")
    parser.add_argument("--java", default="java", help="java executable")
    parser.add_argument("--java-opts", default=DEFAULT_JAVA_OPTS, help="JVM options (default: %(default)s)")
    parser.add_argument("--jobs", "-j", type=int, default=os.cpu_count() or 1, help="parallel files")
    parser.add_argument("--timeout", type=float, default=600, help="seconds per Java run")
    parser.add_argument("--limit", type=int, help="stop after this many new files")
    parser.add_argument("--diffs", action="store_true", help="write a diff per differing file")
    parser.add_argument("--fresh", action="store_true", help="discard earlier results in --out")
    parser.add_argument("--report-only", action="store_true", help="rebuild the report from results")
    parser.add_argument("--top", type=int, default=50, help="rows in each ranked table")
    parser.add_argument("--quiet", "-q", action="store_true", help="no progress output")
    options = parser.parse_args(argv)
    options.validator_args = validator_args
    if not options.report_only and not options.paths and not options.file_list:
        parser.error("give input paths or --file-list")
    return options


def main(argv: list[str] | None = None) -> int:
    options = parse_args(sys.argv[1:] if argv is None else argv)
    out_dir = Path(options.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    meta_path = out_dir / "run.json"
    if options.fresh:
        results_path.unlink(missing_ok=True)

    if options.report_only:
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        options.validator_args = meta.get("validator_args", options.validator_args)
    else:
        if not Path(options.jar).is_file():
            print(
                f"Java validator jar not found: {options.jar} (set --jar or {JAR_ENV})",
                file=sys.stderr,
            )
            return 2
        if meta_path.exists() and results_path.exists():
            meta = json.loads(meta_path.read_text())
            if meta.get("validator_args") != options.validator_args:
                print(
                    f"{results_path} holds results for validator arguments {meta.get('validator_args')}; "
                    "use the same arguments, another --out, or --fresh",
                    file=sys.stderr,
                )
                return 2
        meta_path.write_text(
            json.dumps({"validator_args": options.validator_args, "jar": str(Path(options.jar).resolve())})
        )
        run(options, results_path, out_dir)

    records = list(load_results(results_path).values())
    if options.diffs:
        diff_dir = out_dir / "diffs"
        diff_dir.mkdir(exist_ok=True)
        for record in records:
            if record["outcome"] not in MATCHING:
                write_diff(diff_dir, record)
    report = build_report(records, options.validator_args, options.top)
    (out_dir / "report.md").write_text(report, encoding="utf-8")
    if not options.quiet:
        print(report.split("\n## Differing")[0].split("\n## Most")[0].rstrip(), file=sys.stderr)
        print(f"\nReport: {out_dir / 'report.md'}", file=sys.stderr)
    return 0 if all(r["outcome"] in MATCHING for r in records) else 1


def run(options, results_path: Path, out_dir: Path) -> None:
    done = set(load_results(results_path))
    java_opts = shlex.split(options.java_opts)
    pending = (p for p in iter_inputs(options.paths, options.file_list, options.pattern) if p not in done)
    submitted = completed = 0
    differing = 0
    start = time.monotonic()
    with (
        open(results_path, "a", encoding="utf-8") as results,
        ProcessPoolExecutor(max_workers=max(1, options.jobs)) as pool,
    ):
        futures = set()

        def fill():
            nonlocal submitted
            while len(futures) < options.jobs * 2:
                if options.limit is not None and submitted >= options.limit:
                    return
                path = next(pending, None)
                if path is None:
                    return
                futures.add(
                    pool.submit(
                        compare_file,
                        path,
                        options.validator_args,
                        options.java,
                        options.jar,
                        java_opts,
                        options.timeout,
                    )
                )
                submitted += 1

        fill()
        while futures:
            finished, _ = wait(futures, return_when=FIRST_COMPLETED)
            for future in finished:
                futures.discard(future)
                record = future.result()
                results.write(json.dumps(record) + "\n")
                results.flush()
                completed += 1
                if record["outcome"] not in MATCHING:
                    differing += 1
                if not options.quiet and (record["outcome"] not in MATCHING or completed % 100 == 0):
                    rate = completed / max(time.monotonic() - start, 1e-9)
                    print(
                        f"[{completed} done, {differing} differ, {rate:.1f}/s] {record['outcome']}: {record['path']}",
                        file=sys.stderr,
                    )
            fill()


if __name__ == "__main__":
    sys.exit(main())
