"""Unit names accepted by the unit rules."""

from __future__ import annotations

# The trailing blank entries pad the --units listing to whole columns, and make an
# empty unit name valid.
UNITS: tuple[str, ...] = (
    "meter", "meters", "m", "m/s", "m/s**2",
    "centimeter", "centimeters", "cm", "cm/s", "cm/s**2", "millimeter", "millimeters", "mm", "mm/s", "mm/s**2",
    "mm/hour", "micrometer", "micrometers", "um", "um/s", "um/s**2", "nanometer", "nm", "nm/s", "nm/s**2",
    "second", "seconds", "nanometers", "nanoradians", "bars", "s", "millisecond", "ms", "microsecond", "us",
    "nanosecond", "nanoseconds", "ns", "minute", "minutes", "min", "hour", "hours", "radian", "radians", "rad",
    "microradian", "microradians", "urad", "nanoradian", "nrad", "rad/s", "rad/s**2", "degree", "degrees",
    "deg", "kelvin", "K", "celsius", "degC", "candela", "cd", "cPa", "pascal", "pascals", "Pa", "kilopascal",
    "kilopascals", "kPa", "hectopascal", "hectopascals", "hPa", "bar", "millibar", "millibars", "mbar",
    "ampere", "amperes", "A", "milliamp", "milliamps", "mA", "volt", "volts", "V", "millivolt", "millivolts",
    "mV", "microvolt", "microvolts", "uV", "ohm", "hertz", "Hz", "newton", "newtons", "N", "joule", "joules",
    "J", "tesla", "T", "nanotesla", "nT", "strain", "m/m", "m**3/m**3", "cm/cm", "mm/mm", "um/um", "nm/nm",
    "microstrain", "watt", "watts", "W", "milliwatt", "milliwatts", "mW", "V/m", "mV/km", "W/m**2", "kW/m**2",
    "hit/(cm**2*hour)", "hit/cm**2", "gap", "reboot", "byte", "bytes", "bit", "bit/s", "percent", "%", "count",
    "counts", "number", "unitless", "unknown", "UNKNOWN", "", "",
)  # fmt: skip

_UNITS = frozenset(UNITS)
_LOWER_UNITS = frozenset(unit.lower() for unit in UNITS)


def is_unit(name: str | None) -> bool:
    """True if ``name`` is an accepted unit name, matching case."""
    return name in _UNITS


def is_unit_ignoring_case(name: str | None) -> bool:
    """True if ``name`` is an accepted unit name in any case."""
    return name is not None and name.lower() in _LOWER_UNITS
