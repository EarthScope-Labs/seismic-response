"""Numeric helpers used by the gain and decimation rules."""

from __future__ import annotations

import math


def divide(numerator: float, denominator: float) -> float:
    """IEEE 754 division: division by zero gives an infinity, or NaN for 0/0 and NaN/0."""
    try:
        return numerator / denominator
    except ZeroDivisionError:
        if numerator == 0 or math.isnan(numerator):
            return math.nan
        negative = (numerator < 0) != (math.copysign(1.0, denominator) < 0)
        return -math.inf if negative else math.inf


def within_five_percent(a: float, b: float) -> bool:
    """True when ``b`` is within 5% of ``a``, relative to ``a``; always true for negative ``a``."""
    ratio = divide(abs(a - b), a)
    return not math.isnan(ratio) and ratio < 0.05
