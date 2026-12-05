"""Comparison logic of tools/compare_stationxml_validator.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "compare_stationxml_validator.py"
spec = importlib.util.spec_from_file_location("compare_stationxml_validator", SCRIPT)
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)

A = "402,Warning,XX,STA,BHZ,00,2020-01-01T00:00:00,,[stage 01] invalid input units M/S"
B = "402,Warning,XX,STA,BHN,00,2020-01-01T00:00:00,,[stage 01] invalid input units M/S"
C = "412,Error,XX,STA,BHZ,00,2020-01-01T00:00:00,,Product of stage gains 2.0 must equal total gain 1.0"


def result(stdout, code=0, stderr=""):
    return {"exit": code, "stdout": stdout, "stderr": stderr, "seconds": 0}


def outcome(java, python):
    return compare.classify(java, python)["outcome"]


def test_identical():
    assert outcome(result(f"{A}\n{C}\n\n"), result(f"{A}\n{C}\n\n")) == compare.IDENTICAL


def test_tied_rows_in_another_order_match():
    assert outcome(result(f"{A}\n{B}\n\n"), result(f"{B}\n{A}\n\n")) == compare.TIE_ORDER


def test_formatting_differences_are_equivalent():
    java = C.replace("2.0", "2.0E7")
    python = C.replace("2.0", "20000000.0")
    assert outcome(result(f"{java}\n\n"), result(f"{python}\n\n")) == compare.EQUIVALENT


@pytest.mark.parametrize(
    ("java", "python"),
    [
        ("gain 1.0E-4", "gain 0.0001"),
        ("gain 1.5E-5", "gain 1.5e-05"),
        ("rate Infinity", "rate inf"),
        ("rate -Infinity", "rate -inf"),
        ("rate NaN", "rate nan"),
        ("[stage 9] x", "[stage 09] x"),
        ("required for null", "required for None"),
        ("stage [10] input unit", "Stage [10] input unit"),
        ("Channel:Samplerate: 1.0 != x", "Chan:Samplerate 1.0 != x"),
        ("EndDate 2018-08-06T00:00Z[UTC] x", "EndDate 2018-08-06T00:00:00 x"),
        ("EndDate 2018-08-06T12:34:56.500Z[UTC] x", "EndDate 2018-08-06T12:34:56 x"),
        ("EndDate 2018-08-06T12:34:56-05:00 x", "EndDate 2018-08-06T17:34:56 x"),
    ],
)
def test_normalize_message(java, python):
    assert compare.normalize_message(java) == compare.normalize_message(python)


def test_normalize_keeps_codes_and_meaningful_numbers():
    assert compare.normalize_message("Sta: 5D01 m/s**2") == "sta: 5d01 m/s**2"
    assert compare.normalize_message("gain 1.0") != compare.normalize_message("gain 1.1")


@pytest.mark.parametrize(
    ("java", "python", "match"),
    [
        ("is 1.091368113572979 km", "is 1.09136811770167 km", True),
        ("is 10229.44108032 km", "is 10229.933251299402 km", True),
        ("is 1.0E7 km", "is 10000000.0 km", True),
        ("is NaN km", "is nan km", True),
        ("is 1.0913 km", "is 1.0923 km", False),
        ("is 1.0 km", "is 1.0 km and 2.0", False),
    ],
)
def test_rows_match_within_tolerance(java, python, match):
    prefix = "222,Warning,XX,STA,,,2020-01-01T00:00:00,,Distance "
    java_row, python_row = (compare.normalize_row(prefix + m) for m in (java, python))
    assert compare.rows_match(java_row, python_row) is match


def test_other_rules_keep_the_tight_tolerance():
    row = "412,Error,XX,STA,BHZ,00,2020-01-01T00:00:00,,Total gain {}"
    java, python = (compare.normalize_row(row.format(v)) for v in ("10229.44108032", "10229.9"))
    assert not compare.rows_match(java, python)


def test_close_numbers_are_equivalent():
    row = "222,Warning,XX,STA,,,2020-01-01T00:00:00,,Distance is {} km"
    java, python = row.format("1.091368113572979"), row.format("1.09136811770167")
    assert outcome(result(f"{A}\n{java}\n\n"), result(f"{A}\n{python}\n\n")) == (compare.EQUIVALENT)
    assert outcome(result(f"{java}\n{A}\n\n"), result(f"{A}\n{python}\n\n")) == (compare.ORDER_DIFFERS)


def test_normalize_row_changes_message_only():
    row = "412,Error,XX,STA,BHZ,00,2020-01-01T00:00:00,,Total gain 1.0E7"
    assert compare.normalize_row(row) == ("412,Error,XX,STA,BHZ,00,2020-01-01T00:00:00,,total gain 10000000.0")


def test_rows_out_of_sort_order():
    assert outcome(result(f"{A}\n{C}\n\n"), result(f"{C}\n{A}\n\n")) == compare.ORDER_DIFFERS


def test_rows_differ():
    record = compare.classify(result(f"{A}\n\n"), result(f"{A}\n{C}\n\n"))
    assert record["outcome"] == compare.ROWS_DIFFER
    assert record["only_java"] == []
    assert record["only_python"] == [C]


def test_duplicate_rows_count():
    record = compare.classify(result(f"{A}\n{A}\n\n"), result(f"{A}\n\n"))
    assert record["only_java"] == [A]


@pytest.mark.parametrize(
    ("java", "python", "expected"),
    [
        (
            result("PASSED\n\nNetworks:\nXX\n"),
            result("PASSED\n\nNetworks:\nYY\n"),
            "OUTPUT_DIFFERS",
        ),
        (result("x", 1), result("x", 1), "BOTH_UNREADABLE"),
        (result("x", 1), result("y", 1), "OUTPUT_DIFFERS"),
        (result("", 1, "java.lang.NullPointerException"), result(f"{A}\n\n"), "JAVA_EXCEPTION"),
        (result(compare.SCHEMA_PREAMBLE, 1, "Exception"), result(f"{A}\n\n"), "EXIT_DIFFERS"),
        (result("", None), result(""), "JAVA_TIMEOUT"),
        (result(""), result("", None), "PYTHON_CRASH"),
    ],
)
def test_outcomes(java, python, expected):
    assert outcome(java, python) == getattr(compare, expected)


def test_signature_masks_numbers():
    assert compare.signature(C) == "412,Error,Product of stage gains # must equal total gain #"


def test_report_groups_rows():
    records = [
        {"path": "a.xml", "outcome": compare.ROWS_DIFFER, "only_java": [], "only_python": [C]},
        {"path": "b.xml", "outcome": compare.IDENTICAL, "only_java": [], "only_python": []},
    ]
    report = compare.build_report(records, ["--ignore-warnings"], 10)
    assert "| rows differ | 1 |" in report
    assert "| 412 | 0 | 1 | 1 |" in report
    assert "`412,Error,product of stage gains # must equal total gain #`" in report


def test_inputs(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "b.xml").write_text("")
    (tmp_path / "d" / "a.xml").write_text("")
    (tmp_path / "d" / "c.txt").write_text("")
    (tmp_path / "d" / ".hidden.xml").write_text("")
    listed = tmp_path / "list.txt"
    listed.write_text(f"{tmp_path / 'd' / 'c.txt'}\n\n")
    found = list(compare.iter_inputs([str(tmp_path / "d")], str(listed), "*.xml"))
    assert [Path(p).name for p in found] == ["c.txt", "a.xml", "b.xml"]


NS = "http://www.fdsn.org/xml/station/1"
JAVA_PREFIX = "[org.xml.sax.SAXParseException; "
JAVA_SUFFIX = "]edu.iris.dmc.DocumentMarshaller.unmarshal(DocumentMarshaller.java:39)\n"
PY_PREFIX = "[2026-01-01 00:00:00] [SEVERE] stationxml_validator.cli exit_with_error: "

SCHEMA_CASES = [
    (
        "lineNumber: 43; columnNumber: 28; cvc-complex-type.2.4.a: Invalid content was found "
        f"starting with element '{{\"{NS}\":StorageFormat}}'. One of '{{\"{NS}\":Sensor}}' is expected.",
        f"line 43, column 0: Element '{{{NS}}}StorageFormat': This element is not expected. "
        f"Expected is one of ( {{{NS}}}Sensor ).",
        ("unexpected element", "StorageFormat"),
    ),
    (
        "lineNumber: 28; columnNumber: 27; cvc-maxExclusive-valid: Value '361' is not facet-valid "
        "with respect to maxExclusive '3.6E2' for type '#AnonType_AzimuthType'.",
        f"line 28, column 0: Element '{{{NS}}}Azimuth': [facet 'maxExclusive'] The value '361' "
        "must be less than '360'.",
        ("facet maxExclusive", "361"),
    ),
    (
        "lineNumber: 13; columnNumber: 230; cvc-datatype-valid.1.2.1: '' is not a valid value for 'dateTime'.",
        f"line 13, column 0: Element '{{{NS}}}Station', attribute 'startDate': '' is not a valid "
        "value of the atomic type 'xs:dateTime'.",
        ("invalid value", ""),
    ),
    (
        "lineNumber: 9; columnNumber: 3; cvc-complex-type.4: Attribute 'code' must appear on element 'Network'.",
        f"line 9, column 0: Element '{{{NS}}}Network': The attribute 'code' is required but missing.",
        ("missing attribute", "Network@code"),
    ),
    (
        'lineNumber: 622; columnNumber: 3; The element type "Station" must be terminated by the '
        'matching end-tag "</Station>".',
        "line 622, column 11: Opening and ending tag mismatch: Station line 13 and Network",
        ("not well-formed", ""),
    ),
]


@pytest.mark.parametrize(("java", "python", "expected"), SCHEMA_CASES)
def test_schema_errors_are_normalized(java, python, expected):
    java_error = compare.java_schema_error(JAVA_PREFIX + java + JAVA_SUFFIX)
    python_error = compare.python_schema_error(PY_PREFIX + python + "\n")
    assert (java_error["kind"], java_error["subject"]) == expected
    assert (python_error["kind"], python_error["subject"]) == expected
    assert compare.same_schema_error(java_error, python_error)


def test_java_message_with_brackets():
    stderr = (
        JAVA_PREFIX + "lineNumber: 622; columnNumber: 13; cvc-complex-type.2.3: Element 'Station' "
        "cannot have character [children], because the type's content type is element-only." + JAVA_SUFFIX
    )
    error = compare.java_schema_error(stderr)
    assert error["message"].endswith("element-only.")
    assert (error["kind"], error["subject"]) == ("unexpected content", "Station")


def test_schema_error_outcomes():
    preamble = compare.SCHEMA_PREAMBLE + "\n"
    java = result(preamble, 1, JAVA_PREFIX + SCHEMA_CASES[1][0] + JAVA_SUFFIX)
    same = result(preamble, 1, PY_PREFIX + SCHEMA_CASES[1][1])
    other_line = result(preamble, 1, PY_PREFIX + SCHEMA_CASES[1][1].replace("line 28", "line 30"))
    other = result(preamble, 1, PY_PREFIX + SCHEMA_CASES[0][1])
    assert outcome(java, same) == compare.SAME_SCHEMA_ERROR
    assert outcome(java, other_line) == compare.SCHEMA_ERROR_LINE_DIFFERS
    assert outcome(java, other) == compare.SCHEMA_ERROR_DIFFERS
    assert outcome(result("", 1, "no file"), result("", 1, "no file")) == compare.BOTH_UNREADABLE


def test_python_ignores_rules_java_lacks():
    added = ",".join(str(r) for r in range(430, 438))
    assert compare.without_added_rules([]) == ["--ignore-rules", added]
    args = compare.without_added_rules(["--ignore-warnings", "--ignore-rules", "412,101"])
    assert args == ["--ignore-warnings", "--ignore-rules", "101,412," + added]
    assert compare.without_added_rules(["--ignore-rules=412"])[-1] == "412," + added
