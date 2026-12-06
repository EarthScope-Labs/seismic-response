"""Numerical conditions on channel responses (rules 430-437).

These read a channel's response in the evaluation model (``Channel.evaluation``), which
holds the coefficients, normalization and delays as stated.  Nothing is renormalized, as
:func:`seismic_response.evaluate` does, and the channel is not modified.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ...evaluate import stage_response
from ...model import FIR, Z_TRANSFORM, IIRCoefficients, PolesZeros, ResponseList, Stage
from ...units import DIS, classify_units
from ..model import Channel, Response
from ..rules.violation import Violation
from .base import Condition
from .response import _label

_SENSITIVITY_TOL = 0.05  # relative tolerance of the sensitivity
_A0_TOL = 0.02  # relative tolerance of |A0 * T(f0)| == 1
_PASSBAND = 10 ** (-3 / 20)  # -3 dB
_PASSBAND_SPAN = 100.0  # passband search range: gain frequency divided and multiplied by this
_PASSBAND_POINTS = 200
_COMPLEX_TOL = 1e-8  # a root whose |imag| is above this fraction of |root| is complex
_CONJUGATE_TOL = 1e-4  # relative distance of a conjugate partner
_SYMMETRY_TOL = 1e-6  # relative tolerance of symmetric FIR coefficients
_FIR_SUM_TOL = 0.02  # tolerance of the FIR coefficient sum, as evalresp's FIR normalization


class NumericCondition(Condition):
    """A check of the channel's evaluation model; channels without one pass.

    Responses with a stage numbered 0 (rule 401) pass, as stage 0 is the sensitivity in
    the evaluation model. Subclasses implement :meth:`check_stage`, called for each stage
    other than stage 0, or override :meth:`check`.
    """

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        if channel.evaluation is None or any(s.number == 0 for s in response.stages):
            return []
        stages = [s for s in channel.evaluation.stages if s.sequence != 0]
        return self.check(response, stages)

    def check(self, response: Response, stages: Sequence[Stage]) -> list[Violation]:
        return [v for stage in stages for v in self.check_stage(stage)]

    def check_stage(self, stage: Stage) -> list[Violation]:
        raise NotImplementedError


def _sint(stage: Stage) -> float | None:
    """Input sample interval of a digital stage, or ``None`` without a finite positive rate."""
    d = stage.decimation
    if d is None or not (d.input_sample_rate > 0 and math.isfinite(d.input_sample_rate)):
        return None
    return 1.0 / d.input_sample_rate


def _is_digital(stage: Stage) -> bool:
    f = stage.filter
    return isinstance(f, (FIR, IIRCoefficients)) or (isinstance(f, PolesZeros) and f.kind == Z_TRANSFORM)


def _full_fir(fir: FIR) -> list[float]:
    """All coefficients of a FIR, expanding symmetry B (odd) and C (even)."""
    a = list(fir.coefficients)
    if fir.symmetry == "B":
        return a + a[-2::-1]
    if fir.symmetry == "C":
        return a + a[::-1]
    return a


def _magnitude(stage: Stage, freq: float) -> float | None:
    """``|filter response|`` of a stage at ``freq`` as stated, or ``None`` if it has none."""
    value = stage_response(stage, freq)
    return None if value is None else abs(value)


def _usable(value: float | None) -> bool:
    return value is not None and math.isfinite(value) and value != 0


class SensitivityResponseCondition(NumericCondition):
    """Rule 430: the stage gains, carried to the sensitivity frequency, give the sensitivity.

    Each stage contributes its gain times its filter's response at the sensitivity
    frequency relative to the gain frequency. Magnitudes are compared, so polarity is not.
    Passes the cases other rules check: a sensitivity frequency at or above the output
    Nyquist frequency (411), every gain given at the sensitivity frequency with a
    positive product (412) and a zero gain (413). Also reports channels whose response
    could not be read for the numerical rules.
    """

    def evaluate_response(self, channel: Channel, response: Response) -> list[Violation]:
        if channel.evaluation_error is not None:
            return [Violation.warning(f"Response not checked: {channel.evaluation_error}")]
        return super().evaluate_response(channel, response)

    def check(self, response: Response, stages: Sequence[Stage]) -> list[Violation]:
        sens = response.instrument_sensitivity
        if sens is None or not _usable(sens.value) or not stages:
            return []
        fs = sens.frequency or 0.0
        decimating = [st.decimation for st in stages if st.decimation is not None]
        if decimating and decimating[-1].input_sample_rate > 0 and decimating[-1].factor > 0:
            if fs >= decimating[-1].input_sample_rate / decimating[-1].factor / 2:
                return []  # rule 411
        gains = [st.gain for st in stages]
        if any(g is not None and g.value == 0 for g in gains):
            return []  # rule 413
        if all(g is not None and g.frequency == fs for g in gains) and math.prod(g.value for g in gains) > 0:
            return []  # rule 412
        product = 1.0
        for st in stages:
            if st.filter is not None:
                at_fs = _magnitude(st, fs)
                if not _usable(at_fs):
                    return []
                if st.gain is None:
                    product *= at_fs
                    continue
                at_gain = _magnitude(st, st.gain.frequency)
                if not _usable(at_gain):
                    return []
                product *= at_fs / at_gain
            if st.gain is not None:
                product *= st.gain.value
        reported = abs(sens.value)
        diff = abs(abs(product) - reported) / reported
        if diff < _SENSITIVITY_TOL:
            return []
        return [
            Violation.warning(
                f"Stage gains give {abs(product):.6g} at {fs:g} Hz but InstrumentSensitivity is "
                f"{reported:.6g} ({diff:.1%} apart)"
            )
        ]


class NormalizationCondition(NumericCondition):
    """Rule 431: a Laplace PolesZeros stage has unity gain at its normalization frequency."""

    def check_stage(self, st: Stage) -> list[Violation]:
        f = st.filter
        if not isinstance(f, PolesZeros) or f.kind == Z_TRANSFORM:
            return []
        label = _label(st.sequence)
        value = _magnitude(st, f.a0_freq)
        if not _usable(value):
            if f.a0_freq == 0:
                return []  # no normalization at 0 Hz is possible with a pole or zero at the origin
            return [Violation.warning(f"[stage {label}] NormalizationFrequency {f.a0_freq:g} Hz is at a pole or zero")]
        if abs(value - 1) <= _A0_TOL:
            return []
        message = (
            f"[stage {label}] NormalizationFactor {f.a0:.6g} gives a gain of {value:.6g} at {f.a0_freq:g} Hz, not 1"
        )
        n = len(f.poles) - len(f.zeros)
        if n and any(abs(value / (2 * math.pi) ** k - 1) <= _A0_TOL for k in (n, -n)):
            message += "; PzTransferFunctionType may have Hz and rad/s swapped"
        return [Violation.warning(message)]


class FirSumCondition(NumericCondition):
    """Rule 432: FIR coefficients sum to 1 (unity gain at 0 Hz)."""

    def check_stage(self, st: Stage) -> list[Violation]:
        f = st.filter
        if not isinstance(f, FIR) or not f.coefficients:
            return []
        coefficients = _full_fir(f)
        try:
            total = math.fsum(coefficients)
        except (OverflowError, ValueError):  # infinite partial sums
            total = sum(coefficients)
        label = _label(st.sequence)
        if abs(total) < _FIR_SUM_TOL:
            return [Violation.warning(f"[stage {label}] FIR coefficients sum to {total:.6g}, a high-pass filter?")]
        if abs(total - 1) > _FIR_SUM_TOL:
            return [Violation.warning(f"[stage {label}] FIR coefficients sum to {total:.6g}, not 1")]
        return []


class GainFrequencyCondition(NumericCondition):
    """Rule 433: the gain frequency is below the Nyquist frequency and in the passband.

    The passband is within 3 dB of a digital filter's gain at 0 Hz, or of an analog
    filter's peak within a factor of 100 of the gain frequency, in velocity for a
    displacement input.
    """

    def check_stage(self, st: Stage) -> list[Violation]:
        if st.gain is None or not isinstance(st.filter, (PolesZeros, FIR, IIRCoefficients)):
            return []
        fg = st.gain.frequency
        label = _label(st.sequence)
        at_gain = _magnitude(st, fg)
        if at_gain is None:
            return []
        if _is_digital(st):
            nyquist = 0.5 / _sint(st)
            if fg >= nyquist:
                return [
                    Violation.warning(
                        f"[stage {label}] StageGain:Frequency {fg:g} Hz is not below Nyquist {nyquist:g} Hz"
                    )
                ]
        if fg == 0 and at_gain == 0:
            return []  # rule 414
        if not _usable(at_gain):
            return [Violation.warning(f"[stage {label}] StageGain:Frequency {fg:g} Hz is at a pole or zero")]
        if fg <= 0:
            return []
        if _is_digital(st):
            reference, where = _magnitude(st, 0.0), "the gain at 0 Hz"
            if not _usable(reference):
                return []  # high-pass
            at_level = at_gain
        else:
            displacement = classify_units(st.input_units)[0] == DIS
            lo, hi = fg / _PASSBAND_SPAN, fg * _PASSBAND_SPAN
            step = math.log(hi / lo) / (_PASSBAND_POINTS - 1)

            def level(freq: float) -> float:
                value = _magnitude(st, freq) or 0.0
                return value / freq if displacement else value

            reference = max(level(lo * math.exp(k * step)) for k in range(_PASSBAND_POINTS))
            where = f"the peak between {lo:g} and {hi:g} Hz"
            at_level = level(fg)
        if at_level >= reference * _PASSBAND:
            return []
        below = 20 * math.log10(reference / at_level)
        return [
            Violation.warning(
                f"[stage {label}] StageGain:Frequency {fg:g} Hz is outside the passband, {below:.1f} dB below {where}"
            )
        ]


class ConjugateCondition(NumericCondition):
    """Rule 434: complex poles and zeros come in conjugate pairs, counting multiplicity."""

    def check_stage(self, st: Stage) -> list[Violation]:
        f = st.filter
        if not isinstance(f, PolesZeros):
            return []
        violations = []
        for kind, roots in (("Zero", f.zeros), ("Pole", f.poles)):
            pending = [r for r in roots if abs(r.imag) > _COMPLEX_TOL * abs(r)]
            while pending:
                root = pending.pop(0)
                target, tol = root.conjugate(), _CONJUGATE_TOL * abs(root)
                partner = next((i for i, r in enumerate(pending) if abs(r - target) <= tol), None)
                if partner is None:
                    violations.append(
                        Violation.warning(f"[stage {_label(st.sequence)}] {kind} {root} has no complex conjugate")
                    )
                else:
                    del pending[partner]
        return violations


class StabilityCondition(NumericCondition):
    """Rule 435: poles lie in the left half-plane (Laplace) or inside the unit circle (Z-transform).

    Integrators (a Laplace pole at 0, a Z-transform pole at 1) are accepted; other poles
    on the boundary give a warning.
    """

    def check_stage(self, st: Stage) -> list[Violation]:
        f = st.filter
        if not isinstance(f, PolesZeros):
            return []
        digital = f.kind == Z_TRANSFORM
        violations = []
        for p in f.poles:
            if p == (1 if digital else 0):
                continue
            if digital:
                margin, tol, where = abs(p) - 1, _COMPLEX_TOL, "outside the unit circle"
            else:
                margin, tol, where = p.real, _COMPLEX_TOL * abs(p), "in the right half-plane"
            label = _label(st.sequence)
            if margin > tol:
                violations.append(Violation.error(f"[stage {label}] Pole {p} is {where}"))
            elif abs(margin) <= tol:
                violations.append(Violation.warning(f"[stage {label}] Pole {p} is marginally stable"))
        return violations


class FirDelayCondition(NumericCondition):
    """Rule 436: the delay of a symmetric FIR is half its length, within one input sample."""

    def check_stage(self, st: Stage) -> list[Violation]:
        f = st.filter
        sint = _sint(st)
        if not isinstance(f, FIR) or not f.coefficients or sint is None:
            return []
        delay = st.decimation.estimated_delay
        a = f.coefficients
        tol = _SYMMETRY_TOL * max(abs(c) for c in a)
        symmetric = f.symmetry in ("B", "C") or all(abs(x - y) <= tol for x, y in zip(a, reversed(a)))
        expected = (len(_full_fir(f)) - 1) / 2 * sint
        if not symmetric or not delay or abs(delay - expected) <= sint:
            return []
        return [
            Violation.warning(
                f"[stage {_label(st.sequence)}] Decimation:Delay {delay:g} s of a symmetric FIR "
                f"is not half its length, {expected:g} s"
            )
        ]


class ResponseListValuesCondition(NumericCondition):
    """Rule 437: ResponseList frequencies are positive and increase; amplitudes and phases are valid."""

    def check_stage(self, st: Stage) -> list[Violation]:
        f = st.filter
        if not isinstance(f, ResponseList):
            return []
        label = _label(st.sequence)
        freqs = f.frequencies
        problems = []
        if any(not (x > 0 and math.isfinite(x)) for x in freqs):
            problems.append("frequencies must be positive")
        if any(b <= a for a, b in zip(freqs, freqs[1:])):
            problems.append("frequencies must increase")
        if any(not (x >= 0 and math.isfinite(x)) for x in f.amplitudes):
            problems.append("amplitudes must be finite and not negative")
        if any(not math.isfinite(x) for x in f.phases):
            problems.append("phases must be finite")
        return [Violation.warning(f"[stage {label}] ResponseList {problem}") for problem in problems]
