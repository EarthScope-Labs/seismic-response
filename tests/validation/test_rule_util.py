from __future__ import annotations

import math

import pytest

from seismic_response.validation.rules.util import divide, within_five_percent


@pytest.mark.parametrize(
    ("numerator", "denominator", "expected"),
    [
        (1.0, 2.0, 0.5),
        (1.0, 0.0, math.inf),
        (-1.0, 0.0, -math.inf),
        (1.0, -0.0, -math.inf),
    ],
)
def test_divide(numerator, denominator, expected):
    assert divide(numerator, denominator) == expected


@pytest.mark.parametrize(("numerator", "denominator"), [(0.0, 0.0), (math.nan, 0.0)])
def test_divide_nan(numerator, denominator):
    assert math.isnan(divide(numerator, denominator))


def test_within_five_percent():
    assert within_five_percent(100.0, 104.0)
    assert not within_five_percent(100.0, 106.0)
    assert not within_five_percent(0.0, 0.0)
    assert within_five_percent(-100.0, 500.0)
