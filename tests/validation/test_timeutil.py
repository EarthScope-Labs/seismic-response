from __future__ import annotations

from datetime import datetime, timezone

import pytest

from seismic_response.validation.timeutil import is_after, is_before, parse_datetime, to_text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2018-08-06T00:00:00", datetime(2018, 8, 6, tzinfo=timezone.utc)),
        ("2018-08-06T00:00:00Z", datetime(2018, 8, 6, tzinfo=timezone.utc)),
        ("2018-08-06T12:34:56.5", datetime(2018, 8, 6, 12, 34, 56, 500000, timezone.utc)),
        ("2018-08-06T12:34:56.123456789Z", datetime(2018, 8, 6, 12, 34, 56, 123456, timezone.utc)),
        ("2018-08-06T12:34:56+05:30", datetime(2018, 8, 6, 7, 4, 56, tzinfo=timezone.utc)),
        ("2018-08-06T12:34:56-05:00", datetime(2018, 8, 6, 17, 34, 56, tzinfo=timezone.utc)),
        ("2018-08-06", datetime(2018, 8, 6, tzinfo=timezone.utc)),
        ("2018-08-06T12:34:56.1234567890Z", datetime(2018, 8, 6, 12, 34, 56, 123456, timezone.utc)),
        ("2018-12-31T24:00:00Z", datetime(2019, 1, 1, tzinfo=timezone.utc)),
    ],
)
def test_parse(text, expected):
    value = parse_datetime(text)
    assert value == expected
    assert value.utcoffset() is not None


def test_parse_empty_and_invalid():
    assert parse_datetime(None) is None
    assert parse_datetime("  ") is None
    with pytest.raises(ValueError):
        parse_datetime("yesterday")
    with pytest.raises(ValueError):
        parse_datetime("2018-08-06T24:00:01Z")
    with pytest.raises(ValueError):
        parse_datetime("9999-12-31T24:00:00Z")


def test_to_text():
    assert to_text(None) is None
    value = parse_datetime("2020-12-31T20:00:00-05:00")
    assert to_text(value) == "2021-01-01T01:00:00"
    assert to_text(datetime(5, 1, 2, tzinfo=timezone.utc)) == "0005-01-02T00:00:00"
    assert to_text(parse_datetime("0001-01-01T00:00:00+01:00")) == "0001-01-01T00:00:00"


def test_comparisons():
    early = parse_datetime("2020-01-01T00:00:00")
    late = parse_datetime("2021-01-01T00:00:00")
    assert is_after(late, early)
    assert not is_after(early, late)
    assert is_before(early, late)
    assert not is_before(late, early)
    assert is_after(None, early)
    assert is_before(early, None)
