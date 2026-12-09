"""Numerical checks of channel responses (rules 430-437 of stationxml-validator).

The checks read a channel's stages as stated: coefficients, normalization and delays
are not renormalized, as :func:`seismic_response.evaluate` does, and the channel is not
modified.  Stage 0 is the overall sensitivity.

Example::

    import seismic_response as sr

    for channel in sr.read_response("RESP.IU.ANMO.00.BHZ"):
        for finding in sr.check_response(channel):
            print(finding.rule, finding.severity, finding.message)
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .evaluate import stage_response
from .model import FIR, Z_TRANSFORM, Channel, Gain, IIRCoefficients, PolesZeros, Polynomial, ResponseList, Stage
from .units import DIS, classify_units

__all__ = [
    "CHECKS",
    "ERROR",
    "WARNING",
    "RESP_SKIPPED",
    "SACPZ_SKIPPED",
    "Finding",
    "check_file",
    "check_response",
]

#: Rule id to description.
CHECKS: dict[int, str] = {
    430: "InstrumentSensitivity:Value must equal the product of all StageGain:Value, each carried to InstrumentSensitivity:Frequency through the response of its stage.",  # noqa: E501
    431: "If Stage[N]:PolesZeros:PzTransferFunctionType is LAPLACE then Stage[N]:PolesZeros:NormalizationFactor must give a gain of 1 at Stage[N]:PolesZeros:NormalizationFrequency.",  # noqa: E501
    432: "Stage[N]:FIR coefficients must sum to 1.",
    433: "Stage[N]:StageGain:Frequency must be below the Nyquist frequency of a digital Stage[N] and within 3 dB of the passband of Stage[N].",  # noqa: E501
    434: "Complex Stage[N]:PolesZeros:Pole and Stage[N]:PolesZeros:Zero values must occur in complex conjugate pairs.",  # noqa: E501
    435: "Stage[N]:PolesZeros:Pole values must have Real < 0 if LAPLACE, or modulus < 1 if DIGITAL (Z-TRANSFORM).",
    436: "If Stage[N]:FIR is symmetric then Stage[N]:Decimation:Delay must equal half its length, (number of coefficients - 1)/2 input samples.",  # noqa: E501
    437: "Stage[N]:ResponseList Frequency values must be positive and increasing, and Amplitude and Phase values finite with Amplitude >= 0.",  # noqa: E501
}

#: Checks that do not apply to RESP responses.
RESP_SKIPPED: frozenset[int] = frozenset()
#: SAC PZ normalization and gain frequency (1 Hz) are set by the reader, not stated.
SACPZ_SKIPPED: frozenset[int] = frozenset({431, 433})

_SENSITIVITY_TOL = 0.05  # relative tolerance of the sensitivity
_A0_TOL = 0.02  # relative tolerance of |A0 * T(f0)| == 1
_PASSBAND = 10 ** (-3 / 20)  # -3 dB
_PASSBAND_SPAN = 100.0  # passband search range: gain frequency divided and multiplied by this
_PASSBAND_POINTS = 200
_COMPLEX_TOL = 1e-8  # a root whose |imag| is above this fraction of |root| is complex
_CONJUGATE_TOL = 1e-4  # relative distance of a conjugate partner
_SYMMETRY_TOL = 1e-6  # relative tolerance of symmetric FIR coefficients
_FIR_SUM_TOL = 0.02  # tolerance of the FIR coefficient sum, as evalresp's FIR normalization

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class Finding:
    """A failed check: ``severity`` is ``"error"`` or ``"warning"``; ``stage`` is ``None`` for the whole response."""

    rule: int
    severity: str
    stage: int | None
    message: str


def _label(number: int | None) -> str:
    """A stage number zero padded to two digits."""
    return "None" if number is None else f"{number:02d}"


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


# Each check returns (severity, message) pairs; a stage check's messages carry its stage label.
_Result = list[tuple[str, str]]


def check_sensitivity(stages: Sequence[Stage], sensitivity: Gain | None, defer: Iterable[int] = ()) -> _Result:
    """Rule 430: the stage gains, carried to the sensitivity frequency, give the sensitivity.

    Each stage contributes its gain times its filter's response at the sensitivity
    frequency relative to the gain frequency. Magnitudes are compared, so polarity is not.
    A sensitivity frequency at or above the output Nyquist frequency is a warning and a
    zero stage gain an error. ``defer`` names rules of stationxml-validator that check
    some cases instead, which then pass here: a sensitivity frequency at or above the
    output Nyquist frequency (411), every gain given at the sensitivity frequency with a
    positive product (412) and a zero gain (413).
    """
    if sensitivity is None or not _usable(sensitivity.value) or not stages:
        return []
    defer = set(defer)
    fs = sensitivity.frequency or 0.0
    decimating = [st.decimation for st in stages if st.decimation is not None]
    if decimating and decimating[-1].input_sample_rate > 0 and decimating[-1].factor > 0:
        nyquist = decimating[-1].input_sample_rate / decimating[-1].factor / 2
        if fs >= nyquist:
            if 411 in defer:
                return []
            return [
                (
                    WARNING,
                    f"InstrumentSensitivity frequency {fs:g} Hz is at or above the output Nyquist "
                    f"frequency {nyquist:g} Hz",
                )
            ]
    gains = [st.gain for st in stages]
    zero = [st for st in stages if st.gain is not None and st.gain.value == 0]
    if zero:
        if 413 in defer:
            return []
        return [(ERROR, f"[stage {_label(st.sequence)}] StageGain is 0") for st in zero]
    if (
        412 in defer
        and all(g is not None and g.frequency == fs for g in gains)
        and math.prod(g.value for g in gains) > 0
    ):
        return []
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
    reported = abs(sensitivity.value)
    diff = abs(abs(product) - reported) / reported
    if diff < _SENSITIVITY_TOL:
        return []
    return [
        (
            WARNING,
            f"Stage gains give {abs(product):.6g} at {fs:g} Hz but InstrumentSensitivity is "
            f"{reported:.6g} ({diff:.1%} apart)",
        )
    ]


def check_normalization(st: Stage) -> _Result:
    """Rule 431: a Laplace PolesZeros stage has unity gain at its normalization frequency."""
    f = st.filter
    if not isinstance(f, PolesZeros) or f.kind == Z_TRANSFORM:
        return []
    label = _label(st.sequence)
    if not _usable(f.a0):
        return [(WARNING, f"[stage {label}] NormalizationFactor is {f.a0:g}")]
    value = _magnitude(st, f.a0_freq)
    if not _usable(value):
        if f.a0_freq == 0:
            return []  # no normalization at 0 Hz is possible with a pole or zero at the origin
        return [(WARNING, f"[stage {label}] NormalizationFrequency {f.a0_freq:g} Hz is at a pole or zero")]
    if abs(value - 1) <= _A0_TOL:
        return []
    message = f"[stage {label}] NormalizationFactor {f.a0:.6g} gives a gain of {value:.6g} at {f.a0_freq:g} Hz, not 1"
    n = len(f.poles) - len(f.zeros)
    if n and any(abs(value / (2 * math.pi) ** k - 1) <= _A0_TOL for k in (n, -n)):
        message += "; PzTransferFunctionType may have Hz and rad/s swapped"
    return [(WARNING, message)]


def check_fir_sum(st: Stage) -> _Result:
    """Rule 432: FIR coefficients sum to 1 (unity gain at 0 Hz)."""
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
        return [(WARNING, f"[stage {label}] FIR coefficients sum to {total:.6g}, a high-pass filter?")]
    if not abs(total - 1) <= _FIR_SUM_TOL:  # NaN too
        return [(WARNING, f"[stage {label}] FIR coefficients sum to {total:.6g}, not 1")]
    return []


def check_gain_frequency(st: Stage) -> _Result:
    """Rule 433: the gain frequency is below the stage's output Nyquist frequency and in the passband.

    The passband is within 3 dB of a digital filter's gain at 0 Hz, or of an analog
    filter's peak within a factor of 100 of the gain frequency, in velocity for a
    displacement input.
    """
    if st.gain is None or not isinstance(st.filter, (PolesZeros, FIR, IIRCoefficients)):
        return []
    fg = st.gain.frequency
    label = _label(st.sequence)
    at_gain = _magnitude(st, fg)
    if at_gain is None:
        return []
    if _is_digital(st):
        sint = _sint(st)
        if sint is None:
            return []
        factor = st.decimation.factor if st.decimation is not None and st.decimation.factor > 0 else 1
        nyquist = 0.5 / sint / factor
        if fg >= nyquist:
            return [(WARNING, f"[stage {label}] StageGain:Frequency {fg:g} Hz is not below Nyquist {nyquist:g} Hz")]
    if fg == 0 and at_gain == 0:
        return []  # rule 414
    if not _usable(at_gain):
        return [(WARNING, f"[stage {label}] StageGain:Frequency {fg:g} Hz is at a pole or zero")]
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

        levels = (level(lo * math.exp(k * step)) for k in range(_PASSBAND_POINTS))
        reference = max((x for x in levels if math.isfinite(x)), default=0.0)
        where = f"the peak between {lo:g} and {hi:g} Hz"
        at_level = level(fg)
    if at_level >= reference * _PASSBAND:
        return []
    below = 20 * math.log10(reference / at_level)
    message = f"[stage {label}] StageGain:Frequency {fg:g} Hz is outside the passband, {below:.1f} dB below {where}"
    return [(WARNING, message)]


def check_conjugates(st: Stage) -> _Result:
    """Rule 434: complex poles and zeros come in conjugate pairs, counting multiplicity."""
    f = st.filter
    if not isinstance(f, PolesZeros):
        return []
    results = []
    for kind, roots in (("Zero", f.zeros), ("Pole", f.poles)):
        pending = [r for r in roots if abs(r.imag) > _COMPLEX_TOL * abs(r)]
        while pending:
            root = pending.pop(0)
            target, tol = root.conjugate(), _CONJUGATE_TOL * abs(root)
            partner = next((i for i, r in enumerate(pending) if abs(r - target) <= tol), None)
            if partner is None:
                results.append((WARNING, f"[stage {_label(st.sequence)}] {kind} {root} has no complex conjugate"))
            else:
                del pending[partner]
    return results


def check_stability(st: Stage) -> _Result:
    """Rule 435: poles lie in the left half-plane (Laplace) or inside the unit circle (Z-transform).

    Integrators (a Laplace pole at 0, a Z-transform pole at 1) are accepted; other poles
    on the boundary give a warning.
    """
    f = st.filter
    if not isinstance(f, PolesZeros):
        return []
    digital = f.kind == Z_TRANSFORM
    results = []
    for p in f.poles:
        if p == (1 if digital else 0):
            continue
        if digital:
            margin, tol, where = abs(p) - 1, _COMPLEX_TOL, "outside the unit circle"
        else:
            margin, tol, where = p.real, _COMPLEX_TOL * abs(p), "in the right half-plane"
        label = _label(st.sequence)
        if margin > tol:
            results.append((ERROR, f"[stage {label}] Pole {p} is {where}"))
        elif abs(margin) <= tol:
            results.append((WARNING, f"[stage {label}] Pole {p} is marginally stable"))
    return results


def check_fir_delay(st: Stage) -> _Result:
    """Rule 436: the delay of a symmetric FIR is half its length, within one input sample."""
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
        (
            WARNING,
            f"[stage {_label(st.sequence)}] Decimation:Delay {delay:g} s of a symmetric FIR "
            f"is not half its length, {expected:g} s",
        )
    ]


def check_response_list(st: Stage) -> _Result:
    """Rule 437: ResponseList frequencies are positive and increase; amplitudes and phases are valid."""
    f = st.filter
    if not isinstance(f, ResponseList):
        return []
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
    return [(WARNING, f"[stage {_label(st.sequence)}] ResponseList {problem}") for problem in problems]


_STAGE_CHECKS: dict[int, Callable[[Stage], _Result]] = {
    431: check_normalization,
    432: check_fir_sum,
    433: check_gain_frequency,
    434: check_conjugates,
    435: check_stability,
    436: check_fir_delay,
    437: check_response_list,
}


def checkable(channel: Channel) -> bool:
    """The response has stages, no polynomial, and stage 0 is only a sensitivity.

    Stage 0 is a sensitivity when there is at most one and it has only a gain; any
    other stage 0 is a numbering error, which the numerical checks leave alone.
    """
    if any(isinstance(st.filter, Polynomial) for st in channel.stages):
        return False
    zeros = [st for st in channel.stages if st.sequence == 0]
    return len(zeros) <= 1 and all(st.filter is None and st.decimation is None for st in zeros)


def check_response(
    channel: Channel, *, rules: Iterable[int] | None = None, skip: Iterable[int] = (), defer: Iterable[int] = ()
) -> list[Finding]:
    """Run the numerical checks (rules 430-437, :data:`CHECKS`) on a channel's response.

    ``rules`` limits the checks run (default all) and ``skip`` leaves some out.
    ``defer`` names stationxml-validator rules 411-413 that the caller runs, whose cases
    rule 430 then passes (see :func:`check_sensitivity`).
    Responses with a polynomial, or with a stage 0 other than the sensitivity, are not
    checked. Findings are in rule order, then stage order.
    """
    selected = set(CHECKS if rules is None else rules) - set(skip)
    if not selected or not checkable(channel):
        return []
    stages = [st for st in channel.stages if st.sequence != 0]
    findings = []
    if 430 in selected:
        findings += [Finding(430, sev, None, msg) for sev, msg in check_sensitivity(stages, channel.sensitivity, defer)]
    for rule, check in _STAGE_CHECKS.items():
        if rule in selected:
            findings += [Finding(rule, sev, st.sequence, msg) for st in stages for sev, msg in check(st)]
    return findings


def check_file(
    source: str | Path | bytes,
    fmt: str = "auto",
    *,
    origin: str = "",
    skip: Iterable[int] = (),
    defer: Iterable[int] = (),
) -> list[tuple[Channel, list[Finding]]]:
    """Read a StationXML, RESP or SAC PZ response and check each channel.

    ``source`` is a path (``str`` or :class:`~pathlib.Path`) or the content as ``bytes``,
    whose file name may be given as ``origin``.
    The checks a format cannot support
    (:data:`RESP_SKIPPED`, :data:`SACPZ_SKIPPED`) are skipped, as well as ``skip``;
    ``defer`` is passed to :func:`check_response`.
    Raises :class:`~seismic_response.SeismicResponseError` for content that cannot be read.
    """
    from . import _resolve_format, parse_response

    if isinstance(source, bytes):
        content = source
    else:
        content, origin = Path(source).read_bytes(), Path(source).name
    resolved = _resolve_format(content, fmt)
    channels = parse_response(content, origin=origin, fmt=resolved)
    skipped = set(skip) | {"sacpz": SACPZ_SKIPPED, "resp": RESP_SKIPPED}.get(resolved, frozenset())
    return [(ch, check_response(ch, skip=skipped, defer=defer)) for ch in channels]


def _report_rows(
    checked: Iterable[tuple[Channel, list[Finding]]], ignore_warnings: bool = False
) -> list[tuple[Channel, Finding]]:
    """The findings of :func:`check_file` paired with their channels, sorted by rule then message."""
    rows = [(ch, f) for ch, findings in checked for f in findings if not (ignore_warnings and f.severity == WARNING)]
    return sorted(rows, key=lambda row: (row[1].rule, row[1].message))
