"""Conditions on channel responses (rules 4xx)."""

from __future__ import annotations

from ..model import Channel, Response, ResponseStage, Units
from ..rules.units import is_unit, is_unit_ignoring_case
from ..rules.util import divide, within_five_percent
from ..rules.violation import Violation
from .base import Condition, stage_filter


def _label(number: int | None) -> str:
    """A stage number zero padded to two digits."""
    return "None" if number is None else f"{number:02d}"


def _stage_units(stage: ResponseStage) -> tuple[Units, Units] | None:
    """Input and output units of the stage's filter, or ``None`` if either is missing."""
    f = stage_filter(stage)
    if f is None or f.input_units is None or f.output_units is None:
        return None
    return f.input_units, f.output_units


class StageSequenceCondition(Condition):
    """Rule 401: stage numbers start at 1 and are sequential."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        stages = response.stages
        if not stages:
            return []
        if stages[-1].number == len(stages) - 1:
            return [Violation.error(f"Invalid stage sequence number {stages[-1].number}")]
        return [
            Violation.error(f"Stage sequence number [{stage.number}] is invalid [{expected}] is expected")
            for expected, stage in enumerate(stages, start=1)
            if stage.number != expected
        ]


class UnitCondition(Condition):
    """Rule 402: stage units come from the unit dictionary."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        if len(response.stages) < 2:
            return []
        violations = []
        for stage in response.stages:
            f = stage_filter(stage)
            if f is None:
                continue
            label = _label(stage.number)
            for kind, units in (("input", f.input_units), ("output", f.output_units)):
                if units is None or units.name is None:
                    violations.append(Violation.error(f"{kind.title()} unit cannot be null [stage {label}]"))
                elif not is_unit(units.name):
                    make = Violation.warning if is_unit_ignoring_case(units.name) else Violation.error
                    violations.append(make(f"[stage {label}] invalid {kind} units {units.name}"))
        return violations


class StageUnitCondition(Condition):
    """Rule 403: each stage's input units equal the previous stage's output units."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        violations = []
        previous: ResponseStage | None = None
        previous_output: Units | None = None
        for stage in response.stages:
            units = _stage_units(stage)
            if units is None:
                continue
            if previous is not None and previous_output.name != units[0].name:
                violations.append(
                    Violation.error(
                        f"Stage [{_label(stage.number)}] input unit {units[0].name} must equal "
                        f"stage [{_label(previous.number)}] output unit {previous_output.name}"
                    )
                )
            previous, previous_output = stage, units[1]
        return violations


class DigitalFilterCondition(Condition):
    """Rule 404: digital filter stages include Decimation and StageGain."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        violations = []
        for s in response.stages:
            if s.decimation is not None and s.stage_gain is not None:
                continue
            digital = (
                s.fir is not None
                or (s.coefficients is not None and s.coefficients.cf_transfer_function_type == "DIGITAL")
                or (s.poles_zeros is not None and s.poles_zeros.pz_transfer_function_type == "DIGITAL (Z-TRANSFORM)")
            )
            if digital:
                violations.append(Violation.error(f"[stage {_label(s.number)}] must include StageGain and Decimation"))
        return violations


class ResponseListCondition(Condition):
    """Rule 405: a ResponseList is not the only kind of filter."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        stages = response.stages
        has_list = any(s.response_list is not None for s in stages)
        has_other = any(s.poles_zeros is not None or s.coefficients is not None or s.fir is not None for s in stages)
        if has_list and not has_other:
            return [Violation.error("Response includes only ResponseList")]
        return []


class LastStageUnitCondition(Condition):
    """Rule 406: the last stage outputs counts."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        last = len(response.stages)
        for stage in response.stages:
            if stage.number != last:
                continue
            units = _stage_units(stage)
            if units is None:
                return [Violation.error(f"Stage [{_label(stage.number)}] output unit  must not be null")]
            if "count" not in (units[1].name or "").lower():
                return [
                    Violation.error(
                        f"Stage [{_label(stage.number)}] output unit is {units[1].name} but must be count(s)"
                    )
                ]
        return []


class EmptySensitivityCondition(Condition):
    """Rule 410: InstrumentSensitivity has a nonzero value."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        sensitivity = response.instrument_sensitivity
        if sensitivity is None or sensitivity.value is None or sensitivity.value == 0:
            return [Violation.error("InstrumentSensitivity/value is required")]
        return []


class FrequencyCondition(Condition):
    """Rule 411: the sensitivity frequency is below the Nyquist frequency."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        sensitivity = response.instrument_sensitivity
        sample_rate = channel.sample_rate
        if (
            sensitivity is not None
            and sensitivity.frequency is not None
            and sample_rate is not None
            and sensitivity.frequency > sample_rate / 2
        ):
            return [Violation.warning(f"{sensitivity.frequency}>{sample_rate}/2")]
        return []


class StageGainProductCondition(Condition):
    """Rule 412: InstrumentSensitivity equals the product of the stage gains.

    Passes when any stage lacks a StageGain or has a gain frequency other than the
    sensitivity frequency.
    """

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        sensitivity = response.instrument_sensitivity
        if sensitivity is None or not response.stages:
            return []
        product = 1.0
        for stage in response.stages:
            gain = stage.stage_gain
            if gain is None:
                return []
            if gain.frequency is not None:
                if gain.frequency != sensitivity.frequency:
                    return []
                if gain.value is not None:
                    product *= gain.value
        if sensitivity.value is None or not within_five_percent(product, sensitivity.value):
            return [Violation.error(f"Product of stage gains {product} must equal total gain {sensitivity.value}")]
        return []


class StageGainNonZeroCondition(Condition):
    """Rule 413: every non-polynomial stage has a nonzero StageGain."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        violations = []
        for stage in response.stages:
            if stage.polynomial is not None:
                continue
            gain = stage.stage_gain
            if gain is None:
                violations.append(Violation.error(f"[stage {_label(stage.number)}] must include StageGain"))
            elif gain.value == 0:
                violations.append(Violation.error(f"[stage {_label(stage.number)}] StageGain:Value must not be 0"))
        return violations


class PolesZerosCondition(Condition):
    """Rule 414: a zero at the origin requires nonzero normalization frequencies."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        sensitivity = response.instrument_sensitivity
        sensitivity_unset = sensitivity is None or sensitivity.frequency == 0
        target = "InstrumentSensitivity" if sensitivity_unset else "StageGain"
        violations = []
        for s in response.stages:
            gain = s.stage_gain
            if s.poles_zeros is None:
                continue
            if not (sensitivity_unset or gain is None or gain.frequency == 0):
                continue
            for z in s.poles_zeros.zeros:
                if z.real == 0 and z.imaginary == 0:
                    violations.append(
                        Violation.error(
                            f"[stage {_label(s.number)}] Zero:number {z.number} "
                            f"Zero:Real==0 and Zero:Imaginary==0 {target}:Frequency must not equal 0"
                        )
                    )
        return violations


class PolynomialCondition(Condition):
    """Rule 415: a Polynomial stage requires an InstrumentPolynomial."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        if response.instrument_polynomial is not None:
            return []
        for stage in response.stages:
            if stage.polynomial is not None:
                return [
                    Violation.error(
                        f"[stage {_label(stage.number)}] includes a Polynomial so InstrumentPolynomial must be included"
                    )
                ]
        return []


class InstrumentSensitivityCondition(Condition):
    """Rule 416: a response without polynomial stages has an InstrumentSensitivity.

    Passes at the first Polynomial stage when an InstrumentPolynomial is present, so
    the result depends on stage order.
    """

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        if response.instrument_sensitivity is not None:
            return []
        fail = False
        for stage in response.stages:
            if stage.polynomial is None:
                fail = True
            elif response.instrument_polynomial is not None:
                return []
        if fail:
            return [Violation.error("InstrumentSensitivity must be included for a non-polynomial responses.")]
        return []


class PolesZerosSequenceCondition(Condition):
    """Rule 417: pole and zero numbers start at 0 and are sequential."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        violations = []
        for s in response.stages:
            if s.poles_zeros is None:
                continue
            for kind, items in (("Zero", s.poles_zeros.zeros), ("Pole", s.poles_zeros.poles)):
                for expected, item in enumerate(items):
                    if item.number != expected:
                        violations.append(
                            Violation.error(
                                f"[stage {_label(s.number)}] {kind}:number "
                                f"{item.number} is out of sequence {expected} is expected"
                            )
                        )
        return violations


class MissingDecimationCondition(Condition):
    """Rule 420: the response includes at least one Decimation."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        if not response.stages or any(s.decimation is not None for s in response.stages):
            return []
        return [Violation.warning("Response does not include decimation")]


class DecimationSampleRateCondition(Condition):
    """Rule 421: the last decimation produces the channel sample rate."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        sample_rate = channel.sample_rate
        if sample_rate is None:
            return [Violation.warning("Expected samplerate but was null")]
        last = next((s for s in reversed(response.stages) if s.decimation is not None), None)
        if last is None:
            return [Violation.warning("Decimation cannot be null")]
        label = _label(last.number)
        frequency, factor = last.decimation.input_sample_rate, last.decimation.factor
        if frequency is None:
            return [Violation.error(f"[stage {label}] Decimation:Frequency must not be null")]
        if factor is None:
            return [Violation.error(f"[stage {label}] must include Decimation:Factor")]
        rate = divide(frequency, float(factor))
        if abs(sample_rate - rate) > 0.0001:
            return [
                Violation.error(
                    f"Chan:Samplerate {sample_rate} != [stage {label}] Decimation:Frequency/Decimation:Factor {rate}"
                )
            ]
        return []


class DecimationCondition(Condition):
    """Rule 422: decimation rates and factors are positive, and each input rate follows from the previous decimation."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        violations = []
        previous_rate: float | None = None
        previous_number: int | None = None
        for stage in response.stages:
            decimation = stage.decimation
            if decimation is None:
                continue
            label = _label(stage.number)
            input_rate = decimation.input_sample_rate
            if input_rate is None:
                violations.append(Violation.error(f"[stage {label}] must include Decimation:Samplerate"))
                continue
            if not input_rate > 0 or (decimation.factor is not None and decimation.factor < 1):
                violations.append(
                    Violation.error(
                        f"[stage {label}] Decimation:InputSampleRate {input_rate} and Decimation:Factor "
                        f"{decimation.factor} must be positive"
                    )
                )
                previous_rate = None
                continue
            if previous_rate is not None and abs(input_rate - previous_rate) > 0.001:
                violations.append(
                    Violation.error(
                        f"[stage {label}] Decimation:InputSampleRate {input_rate} "
                        f"!= [stage {_label(previous_number)}] "
                        f"Decimation:InputSampleRate/Decimation:Factor {previous_rate}"
                    )
                )
            if decimation.factor is None:
                violations.append(Violation.error(f"[stage {label}] must include Decimation:Factor"))
                previous_rate = None
                continue
            previous_rate = divide(input_rate, float(decimation.factor))
            previous_number = stage.number
        return violations


class DecimationStageGainCondition(Condition):
    """Rule 423: a stage with Decimation and StageGain also has a filter."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        return [
            Violation.error(
                f"[stage {_label(s.number)}] includes Decimation and StageGain but does not include a filter"
            )
            for s in response.stages
            if s.decimation is not None
            and s.stage_gain is not None
            and s.coefficients is None
            and s.poles_zeros is None
            and s.fir is None
            and s.response_list is None
        ]


class DecimationStageUnitCondition(Condition):
    """Rule 424: a stage with Decimation outputs counts."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        violations = []
        for stage in response.stages:
            if stage.decimation is None:
                continue
            units = _stage_units(stage)
            label = _label(stage.number)
            if units is None:
                violations.append(
                    Violation.error(
                        f"Stage[{label}] output unit  must not be null because response.Decimation is included"
                    )
                )
            elif units[1].name is None or "count" not in units[1].name.lower():
                violations.append(
                    Violation.error(
                        f"Stage [{label}] output unit {units[1].name} must be count(s) "
                        f"because Stage[{label}].Decimation is included"
                    )
                )
        return violations


_ANALOG_PZ_TYPES = ("LAPLACE (RADIANS/SECOND)", "LAPLACE (HERTZ)")
_ANALOG_CF_TYPES = ("ANALOG (RADIANS/SECOND)", "ANALOG (HERTZ)")


class DecimationAnalogFilterCondition(Condition):
    """Rule 425: analog filter stages do not include Decimation."""

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        violations = []
        for stage in response.stages:
            if stage.decimation is None:
                continue
            kind = None
            if stage.poles_zeros is not None:
                pz_type = (stage.poles_zeros.pz_transfer_function_type or "").upper()
                if pz_type in _ANALOG_PZ_TYPES:
                    kind = f"PolesZeros:PzTransferFunctionType:{pz_type}"
            if kind is None and stage.coefficients is not None:
                cf_type = (stage.coefficients.cf_transfer_function_type or "").upper()
                if cf_type in _ANALOG_CF_TYPES:
                    kind = f"CoefficientsType:CfTransferFunctionType:{cf_type}"
            if kind is not None:
                label = _label(stage.number)
                violations.append(
                    Violation.error(
                        f"Stage [{label}] includes {kind} so decimation must not be included in stage [{label}]."
                    )
                )
        return violations
