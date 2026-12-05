"""Conditions on channel metadata."""

from __future__ import annotations

from ..model import Channel
from ..rules.units import is_unit, is_unit_ignoring_case
from ..rules.violation import Violation
from .base import Condition, match_pattern, stage_filter


class LocationCodeCondition(Condition):
    """Rule 302: the location code matches ``pattern``."""

    def __init__(self, description: str, *, pattern: str, required: bool = True) -> None:
        super().__init__(description, required=required)
        self.pattern = pattern

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        return match_pattern(self.pattern, channel.location_code, self.required)


class CalibrationUnitCondition(Condition):
    """Rule 303: calibration units come from the unit dictionary."""

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        units = channel.calibration_units
        if units is None:
            if self.required:
                return [Violation.error("expected a value for calibration unit but was null")]
            return []
        if units.name is None:
            return [Violation.error("expected a value for calibration unit/name but was null")]
        if is_unit(units.name):
            return []
        if is_unit_ignoring_case(units.name):
            return [Violation.warning(f"expected {units.name.lower()} for calibration unit/name but was {units.name}")]
        return [Violation.error(f"Invalid unit {units.name}")]


class SensorCondition(Condition):
    """Rule 304: the sensor has a description."""

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        if channel.sensor is None:
            return [Violation.warning("expected equipment/sensor but was null")]
        description = channel.sensor.description
        if description is None or not description.strip():
            return [Violation.warning("expected equipment/sensor description but was null")]
        return []


class SampleRateCondition(Condition):
    """Rule 305: a channel without a sample rate has no response."""

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        if not channel.sample_rate and channel.response is not None:
            return [Violation.warning("Sample rate cannot be 0 or null.")]
        return []


class AzimuthDipCondition(Condition):
    """Rule 320: H, L, M and N channels have an azimuth and dip."""

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        code = channel.code
        if code is None or len(code) < 2:
            return []
        instrument = code[1]
        if instrument.upper() not in "HLMN":
            return []
        if channel.azimuth is None:
            return [Violation.error(f"Azimuth must be included for channels with {instrument} instrument values")]
        if channel.dip is None:
            return [Violation.error(f"Dip must be included for channels with {instrument} instrument values")]
        return []


class SeismometerUnitsCondition(Condition):
    """Rule 321: H and L channels measure velocity and record counts."""

    instrument_codes = "HL"
    input_units = ("m/s", "cm/s", "mm/s", "um/s", "nm/s")
    input_label = "?m/s"

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        code = channel.code
        stages = channel.response.stages if channel.response is not None else []
        if code is None or len(code) < 2 or not stages:
            return []
        first, last = stage_filter(stages[0]), stage_filter(stages[-1])
        if (
            first is None
            or last is None
            or first.input_units is None
            or first.input_units.name is None
            or last.output_units is None
        ):
            return []
        instrument = code[1]
        if instrument.upper() not in self.instrument_codes:
            return []

        violations = []
        input_unit, output_unit = first.input_units.name, last.output_units.name
        if input_unit.lower() not in self.input_units:
            violations.append(
                Violation.warning(
                    f"Instrument code {instrument} should have stage 1 input units similar "
                    f"to {self.input_label} but input units are {input_unit}"
                )
            )
        if output_unit is not None and output_unit.lower() not in ("count", "counts"):
            violations.append(
                Violation.warning(
                    f"Instrument code {instrument} should have stage last output units "
                    f"similar to count? but output units are {output_unit}"
                )
            )
        return violations


class AccelerometerUnitsCondition(SeismometerUnitsCondition):
    """Rule 322: N channels measure acceleration and record counts."""

    instrument_codes = "N"
    input_units = ("m/s**2", "cm/s**2", "mm/s**2", "um/s**2", "nm/s**2")
    input_label = "?m/s**2"


class _OrientationCondition(Condition):
    """Shared checks for rules 332, 333 and 334 on channels whose code ends in ``component``."""

    component = ""

    def evaluate_channel(self, channel: Channel) -> list[Violation]:
        code = channel.code
        if code is None or len(code.strip()) < 3 or channel.azimuth is None or channel.dip is None:
            return []
        if code[2] != self.component:
            return []
        azimuth_ok, dip_ok = self._accepts(channel.azimuth, channel.dip)
        problems = ""
        if not azimuth_ok:
            problems += f"azimuth: {channel.azimuth} "
        if not dip_ok:
            problems += f"dip: {channel.dip} "
        if not problems:
            return []
        return [Violation.warning(f"Invalid channel orientation: {problems}for {code}")]

    def _accepts(self, azimuth: float, dip: float) -> tuple[bool, bool]:
        """Whether the azimuth and the dip are acceptable."""
        raise NotImplementedError


class NorthOrientationCondition(_OrientationCondition):
    """Rule 332: orientation of N channels."""

    component = "N"

    def _accepts(self, azimuth: float, dip: float) -> tuple[bool, bool]:
        azimuth_ok = 0 <= azimuth <= 5 or 355 <= azimuth <= 360 or 175 <= azimuth <= 185
        dip_ok = dip < 5 or dip > -5
        return azimuth_ok, dip_ok


class EastOrientationCondition(_OrientationCondition):
    """Rule 333: orientation of E channels."""

    component = "E"

    def _accepts(self, azimuth: float, dip: float) -> tuple[bool, bool]:
        azimuth_ok = 85 < azimuth < 95 or 265 < azimuth < 275
        dip_ok = not (dip > 5 or dip < -5)
        return azimuth_ok, dip_ok


class VerticalOrientationCondition(_OrientationCondition):
    """Rule 334: orientation of Z channels."""

    component = "Z"

    def _accepts(self, azimuth: float, dip: float) -> tuple[bool, bool]:
        azimuth_ok = not 5 <= azimuth <= 355
        dip_ok = -95 < dip < -85 or 85 < dip < 95
        return azimuth_ok, dip_ok
