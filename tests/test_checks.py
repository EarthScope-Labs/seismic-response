"""Numerical response checks (rules 430-437)."""

from __future__ import annotations

import copy
import math
import subprocess
import sys
from pathlib import Path

import pytest

from seismic_response import Finding, check_response, parse_response
from seismic_response.checks import CHECKS, ERROR, WARNING, check_file
from seismic_response.cli import main
from seismic_response.evaluate import stage_response
from seismic_response.model import (
    FIR,
    LAPLACE_HERTZ,
    LAPLACE_RADIANS,
    Z_TRANSFORM,
    Channel,
    Decimation,
    Gain,
    PolesZeros,
    Polynomial,
    ResponseList,
    Stage,
)

RESPONSES = Path(__file__).parent / "data"
SENSOR_POLES = [complex(-0.037, 0.037), complex(-0.037, -0.037), complex(-251.3, 0), complex(-131.0, 467.3), complex(-131.0, -467.3)]  # fmt: skip
SENSOR_GAIN = 1500.0
DIGITIZER_GAIN = 4.0e5


def normalized(pz: PolesZeros, freq: float) -> PolesZeros:
    """``pz`` with A0 giving unity gain at ``freq``."""
    pz.a0, pz.a0_freq = 1.0, freq
    pz.a0 = 1.0 / abs(stage_response(Stage(1, filter=pz), freq))
    return pz


def sensor(**changes) -> Stage:
    pz = normalized(PolesZeros(LAPLACE_RADIANS, [0j, 0j], list(SENSOR_POLES)), 1.0)
    stage = Stage(1, "M/S - velocity", "V - volts", pz, gain=Gain(SENSOR_GAIN, 1.0))
    for name, value in changes.items():
        setattr(stage, name, value)
    return stage


def digitizer() -> Stage:
    return Stage(2, "V", "COUNTS", None, Decimation(200.0, 1), Gain(DIGITIZER_GAIN, 0.0))


def fir(sequence=3, coefficients=(0.25, 0.5, 0.25), symmetry="A", rate=200.0, factor=2, delay=0.005) -> Stage:
    return Stage(
        sequence,
        "COUNTS",
        "COUNTS",
        FIR(symmetry, list(coefficients)),
        Decimation(rate, factor, estimated_delay=delay, correction_applied=delay),
        Gain(1.0, 0.0),
    )


def channel(*stages: Stage, sensitivity=None, sensitivity_frequency=1.0) -> Channel:
    stages = list(stages) or [sensor(), digitizer(), fir()]
    if sensitivity is None:
        sensitivity = SENSOR_GAIN * DIGITIZER_GAIN * abs(0.5 + 0.5 * math.cos(2 * math.pi / 200))
    sensitivity_stage = Stage(0, gain=Gain(sensitivity, sensitivity_frequency))
    return Channel("XX", "TEST", "00", "BHZ", stages=[*stages, sensitivity_stage])


def violations(chan: Channel) -> list[Finding]:
    return check_response(chan)


def found(chan: Channel) -> list[tuple[int, str]]:
    return [(f.rule, f.severity) for f in check_response(chan)]


def rule_ids(chan: Channel) -> set[int]:
    return {f.rule for f in check_response(chan)}


def messages(chan: Channel, rule: int) -> list[str]:
    return [f.message for f in check_response(chan) if f.rule == rule]


# ------------------------------------------------------------------ whole channels


def test_checks_are_rules_430_to_437():
    assert sorted(CHECKS) == list(range(430, 438))


def test_consistent_response_has_no_findings():
    assert found(channel()) == []


@pytest.mark.parametrize(
    "relative",
    ["real/RESP.IU.ANMO.00.BHZ", "real/station-3.xml", "synthetic/sacpz_II_PFO_BHZ.pz"],
)
def test_real_responses_pass(relative):
    assert all(findings == [] for _, findings in check_file(RESPONSES / relative))


def test_channel_is_not_modified():
    chan = channel(sensor(), digitizer(), fir(coefficients=(0.5, 1.0, 0.5)))
    before = copy.deepcopy(chan)
    assert found(chan)
    assert chan == before


def test_findings_carry_rule_severity_and_stage():
    [finding] = violations(channel(sensor(), digitizer(), fir(coefficients=(0.5, 1.0, 0.5))))
    assert finding == Finding(432, "warning", 3, "[stage 03] FIR coefficients sum to 2, not 1")


def test_rules_and_skip_select_checks():
    chan = channel(
        sensor(), digitizer(), fir(coefficients=(0.5, 1.0, 0.5)), sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2
    )
    assert rule_ids(chan) == {430, 432}
    assert {f.rule for f in check_response(chan, rules=[430])} == {430}
    assert {f.rule for f in check_response(chan, skip=[430])} == {432}


def test_extra_stage_zero_is_not_checked():
    # A stage numbered 0 besides the sensitivity is a numbering error, not a sensitivity.
    chan = channel(sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2)
    chan.stages.insert(0, Stage(0, gain=Gain(1500.0, 1.0)))
    assert found(chan) == []
    chan = channel(sensor(), digitizer(), fir(coefficients=(0.5, 1.0, 0.5)))
    chan.stages[0].sequence = 0
    assert found(chan) == []


def test_polynomial_response_is_not_checked():
    poly = Stage(1, "DEGC", "V", Polynomial([0.0, 1.0]), gain=Gain(1.0, 0.0))
    assert found(channel(poly, fir(sequence=2, coefficients=(0.5, 1.0, 0.5)))) == []


# ------------------------------------------------------------------ 430 sensitivity


def test_sensitivity_mismatch():
    assert found(channel(sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 1.2)) == [(430, "warning")]
    assert found(channel(sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 1.04)) == []
    assert found(channel(sensitivity=-SENSOR_GAIN * DIGITIZER_GAIN)) == []  # polarity is not compared


def test_sensitivity_projects_stage_gains_to_the_sensitivity_frequency():
    # The sensor gain is given at 0.01 Hz, below the corner; projected to 1 Hz it matches.
    stage = sensor()
    stage.gain = Gain(SENSOR_GAIN * abs(stage_response(stage, 0.01)), 0.01)
    stage.filter = normalized(stage.filter, 0.01)
    assert 430 not in rule_ids(channel(stage, digitizer(), fir()))


def deferred_ids(chan: Channel) -> set[int]:
    return {f.rule for f in check_response(chan, defer=(411, 412, 413))}


def test_sensitivity_checks_gains_at_the_sensitivity_frequency():
    stages = [sensor(), digitizer(), fir()]
    for stage in stages[1:]:
        stage.gain = Gain(stage.gain.value, 1.0)
    assert 430 not in rule_ids(channel(*stages, sensitivity=SENSOR_GAIN * DIGITIZER_GAIN))
    [finding] = [f for f in violations(channel(*stages, sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2)) if f.rule == 430]
    assert finding.severity == WARNING and "50.0% apart" in finding.message


def test_sensitivity_defers_rule_412_cases_to_412():
    # Every gain at the sensitivity frequency with a positive product: rule 412 checks it.
    stages = [sensor(), digitizer(), fir()]
    for stage in stages[1:]:
        stage.gain = Gain(stage.gain.value, 1.0)
    assert 430 not in deferred_ids(channel(*stages, sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2))
    stages[1].gain = Gain(-DIGITIZER_GAIN, 1.0)  # a negative product, which 412 passes
    assert 430 in deferred_ids(channel(*stages, sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2))


def test_sensitivity_reports_zero_gains_and_nyquist():
    zero = digitizer()
    zero.gain = Gain(0.0, 0.0)
    [finding] = [f for f in violations(channel(sensor(), zero, fir())) if f.rule == 430]
    assert (finding.severity, finding.message) == (ERROR, "[stage 02] StageGain is 0")
    above = channel(sensitivity_frequency=60.0)  # output Nyquist is 50 Hz
    [finding] = [f for f in violations(above) if f.rule == 430]
    assert finding.severity == WARNING and "at or above the output Nyquist frequency 50 Hz" in finding.message


def test_sensitivity_defers_zero_gains_and_nyquist_to_413_and_411():
    zero = digitizer()
    zero.gain = Gain(0.0, 0.0)
    assert 430 not in deferred_ids(channel(sensor(), zero, fir()))
    assert 430 not in deferred_ids(channel(sensitivity_frequency=60.0))


# ------------------------------------------------------------------ 431 normalization


def test_normalization_off_by_ten_percent():
    stage = sensor()
    stage.filter.a0 *= 1.1
    [message] = messages(channel(stage, digitizer(), fir()), 431)
    assert message.startswith("[stage 01] NormalizationFactor ")
    assert "swapped" not in message


def test_normalization_hz_rad_hint():
    # Roots given in rad/s, A0 left as computed for Hz: off by 2*pi**(poles - zeros).
    stage = sensor()
    stage.filter.a0 /= (2 * math.pi) ** (len(SENSOR_POLES) - 2)
    [message] = messages(channel(stage, digitizer(), fir()), 431)
    assert "Hz and rad/s swapped" in message


def test_normalization_factor_zero():
    pz = PolesZeros(LAPLACE_RADIANS, [], [complex(-1, 0)], a0=0.0, a0_freq=1.0)
    assert messages(channel(sensor(filter=pz)), 431) == ["[stage 01] NormalizationFactor is 0"]


def test_normalization_laplace_hertz_and_zero_frequency():
    pz = normalized(PolesZeros(LAPLACE_HERTZ, [], [complex(-1, 1), complex(-1, -1)]), 0.0)
    assert 431 not in rule_ids(channel(sensor(filter=pz)))
    # A pole at the origin cannot be normalized at 0 Hz; that is not reported.
    pz = PolesZeros(LAPLACE_RADIANS, [], [0j], a0=3.0, a0_freq=0.0)
    assert 431 not in rule_ids(channel(sensor(filter=pz)))


# ------------------------------------------------------------------ 432 FIR sum


@pytest.mark.parametrize(
    "symmetry, coefficients",
    [("A", [0.25, 0.5, 0.25]), ("B", [0.25, 0.5]), ("C", [0.125, 0.375])],
)
def test_fir_sum_expands_symmetry(symmetry, coefficients):
    assert found(channel(sensor(), digitizer(), fir(coefficients=coefficients, symmetry=symmetry))) == []


def test_fir_sum_not_one_and_high_pass():
    [finding] = violations(channel(sensor(), digitizer(), fir(coefficients=(0.5, 1.0, 0.5))))
    assert (finding.rule, finding.message) == (432, "[stage 03] FIR coefficients sum to 2, not 1")
    [finding] = violations(channel(sensor(), digitizer(), fir(coefficients=(-0.5, 1.0, -0.5))))
    assert finding.rule == 432 and "high-pass" in finding.message


def test_fir_sum_of_huge_coefficients():
    huge = violations(channel(sensor(), digitizer(), fir(coefficients=(1e308, 1e308))))
    assert [f.message for f in huge if f.rule == 432] == ["[stage 03] FIR coefficients sum to inf, not 1"]
    infinite = violations(channel(sensor(), digitizer(), fir(coefficients=(math.inf, -math.inf))))
    assert [f.message for f in infinite if f.rule == 432] == ["[stage 03] FIR coefficients sum to nan, not 1"]


def test_gain_frequency_of_a_decimating_stage_is_below_its_output_nyquist():
    stage = fir(rate=1000.0, factor=10)
    stage.gain = Gain(1.0, 200.0)  # below the input Nyquist of 500 Hz, above the output Nyquist of 50 Hz
    assert messages(channel(sensor(), digitizer(), stage), 433) == [
        "[stage 03] StageGain:Frequency 200 Hz is not below Nyquist 50 Hz"
    ]


def test_fir_sum_of_nan_coefficients():
    found_nan = violations(channel(sensor(), digitizer(), fir(coefficients=(math.nan, 0.5))))
    assert [f.message for f in found_nan if f.rule == 432] == ["[stage 03] FIR coefficients sum to nan, not 1"]


# ------------------------------------------------------------------ 433 gain frequency


def test_gain_frequency_above_nyquist():
    stage = fir()
    stage.gain = Gain(1.0, 150.0)
    assert (433, "warning") in found(channel(sensor(), digitizer(), stage))


def test_gain_frequency_below_high_pass_corner():
    corner = 2 * math.pi * 0.7071
    pz = PolesZeros(LAPLACE_RADIANS, [0j, 0j], [complex(-corner, corner), complex(-corner, -corner)])
    stage = sensor(filter=normalized(pz, 0.1), gain=Gain(SENSOR_GAIN, 0.1))
    [message] = messages(channel(stage), 433)
    assert "outside the passband" in message


def test_gain_frequency_of_displacement_input_uses_velocity():
    # A velocity sensor given in displacement has one more zero at the origin.
    pz = normalized(PolesZeros(LAPLACE_RADIANS, [0j, 0j, 0j], list(SENSOR_POLES)), 1.0)
    assert 433 not in rule_ids(channel(sensor(filter=pz, input_units="M - displacement")))


def test_gain_frequency_zero_with_zero_at_origin_is_left_to_414():
    assert 433 not in rule_ids(channel(sensor(gain=Gain(SENSOR_GAIN, 0.0))))


def test_gain_frequency_of_digital_stage_without_coefficients():
    stage = fir(coefficients=())
    stage.gain = Gain(1.0, 150.0)
    assert 433 not in rule_ids(channel(sensor(), digitizer(), stage))


# ------------------------------------------------------------------ 434 conjugates


def test_missing_conjugate():
    poles = [complex(-0.037, 0.037), complex(-251.3, 0)]
    [message] = messages(channel(sensor(filter=normalized(PolesZeros(LAPLACE_RADIANS, [], poles), 1.0))), 434)
    assert message == "[stage 01] Pole (-0.037+0.037j) has no complex conjugate"


def test_conjugates_count_multiplicity():
    p = complex(-1, 2)
    pz = PolesZeros(LAPLACE_RADIANS, [], [p, p, p.conjugate()])
    assert found(channel(sensor(filter=normalized(pz, 1.0)))).count((434, "warning")) == 1


def test_conjugates_within_tolerance_and_real_roots():
    pz = PolesZeros(LAPLACE_RADIANS, [-5 + 0j], [complex(-1, 2), complex(-1, -2.00001), -3 + 0j])
    assert 434 not in rule_ids(channel(sensor(filter=normalized(pz, 1.0))))
    pz = PolesZeros(LAPLACE_RADIANS, [], [complex(-1, 2), complex(-1, -2.01)])
    assert found(channel(sensor(filter=normalized(pz, 1.0)))).count((434, "warning")) == 2


def test_z_transform_conjugates():
    pz = PolesZeros(Z_TRANSFORM, [], [complex(0.5, 0.5)])
    stage = Stage(3, "COUNTS", "COUNTS", pz, Decimation(200.0, 1), Gain(1.0, 0.0))
    assert (434, "warning") in found(channel(sensor(), digitizer(), stage))


# ------------------------------------------------------------------ 435 stability


def test_unstable_poles():
    pz = PolesZeros(LAPLACE_RADIANS, [], [complex(0.1, 0)])
    assert (435, "error") in found(channel(sensor(filter=normalized(pz, 1.0))))
    z = Stage(3, "COUNTS", "COUNTS", PolesZeros(Z_TRANSFORM, [], [1.5 + 0j]), Decimation(200.0, 1), Gain(1.0, 0.0))
    assert (435, "error") in found(channel(sensor(), digitizer(), z))


def test_integrators_and_marginal_poles():
    pz = PolesZeros(LAPLACE_RADIANS, [], [0j, complex(-1, 1), complex(-1, -1)])
    assert 435 not in rule_ids(channel(sensor(filter=normalized(pz, 1.0))))
    pz = PolesZeros(LAPLACE_RADIANS, [], [complex(0, 3), complex(0, -3)])
    assert found(channel(sensor(filter=normalized(pz, 1.0)))).count((435, "warning")) == 2


# ------------------------------------------------------------------ 436 FIR delay


def test_symmetric_fir_delay():
    assert found(channel(sensor(), digitizer(), fir(delay=0.005))) == []
    assert (436, "warning") in found(channel(sensor(), digitizer(), fir(delay=0.02)))
    # Symmetry B stores half the coefficients: 5 in all, a delay of 2 samples.
    b = fir(coefficients=(0.125, 0.25, 0.25), symmetry="B", delay=0.01)
    assert 436 not in rule_ids(channel(sensor(), digitizer(), b))


def test_asymmetric_fir_delay_is_not_checked():
    assert 436 not in rule_ids(channel(sensor(), digitizer(), fir(coefficients=(0.7, 0.2, 0.1), delay=0.5)))


# ------------------------------------------------------------------ 437 response list


def test_response_list():
    good = Stage(1, "M/S", "COUNTS", ResponseList([0.1, 1.0, 10.0], [1.0, 1.0, 1.0], [0.0, 0.0, 0.0]))
    assert 437 not in rule_ids(channel(good))
    bad = Stage(1, "M/S", "COUNTS", ResponseList([1.0, 0.1, -1.0], [1.0, -1.0, math.nan], [0.0, math.inf, 0.0]))
    assert messages(channel(bad), 437) == [
        "[stage 01] ResponseList frequencies must be positive",
        "[stage 01] ResponseList frequencies must increase",
        "[stage 01] ResponseList amplitudes must be finite and not negative",
        "[stage 01] ResponseList phases must be finite",
    ]


# ------------------------------------------------------------------ files and the command line


SAC_PZ_GEOPHONE = """* NETWORK   (KNETWK): XX
* STATION    (KSTNM): GEO
* LOCATION   (KHOLE):
* CHANNEL   (KCMPNM): EHZ
* START             : 2020-01-01T00:00:00
* INPUT UNIT        : M
* OUTPUT UNIT       : COUNTS
ZEROS 3
POLES 2
-19.99 20.4
-19.99 -20.4
CONSTANT 1.0e9
"""


def test_sacpz_gain_frequency_is_not_checked():
    # The reader normalizes SAC PZ at 1 Hz, below this 4.5 Hz geophone's passband.
    for fmt in ("auto", "sacpz", "PZ"):
        [(_, findings)] = check_file(SAC_PZ_GEOPHONE.encode(), fmt=fmt)
        assert findings == []
    [geophone] = parse_response(SAC_PZ_GEOPHONE)
    assert 433 in rule_ids(geophone)


def test_check_file_of_resp():
    [(chan, findings)] = check_file(RESPONSES / "synthetic/pz_hz_fir_odd.resp")
    assert chan.nslc == "SY.SYN1.00.BHZ"
    assert {f.rule for f in findings} == {431, 432}
    [(_, skipped)] = check_file(RESPONSES / "synthetic/pz_hz_fir_odd.resp", skip=[432])
    assert {f.rule for f in skipped} == {431}


def test_command_line(capsys):
    resp = str(RESPONSES / "synthetic/pz_hz_fir_odd.resp")
    assert main(["check", resp, "--ignore-rules", "432"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("431,Warning,SY,SYN1,BHZ,00,2000-01-01T00:00:00,,[stage 01] NormalizationFactor 2.5 ")
    assert "432," not in out
    assert main(["check", resp, "--ignore-warnings"]) == 0
    assert capsys.readouterr().out == "PASSED\n\n"
    assert main(["check", resp, "-c", "XX.*"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "NO CHANNELS\n\n" and "no channels checked" in captured.err
    assert main(["check", str(RESPONSES / "real/RESP.IU.ANMO.00.BHZ"), "-c", "IU.ANMO.00.BH?"]) == 0
    assert capsys.readouterr().out == "PASSED\n\n"


def test_command_line_names_each_of_several_files_on_stderr(capsys):
    files = [str(RESPONSES / "synthetic/pz_hz_fir_odd.resp"), str(RESPONSES / "real/RESP.IU.ANMO.00.BHZ")]
    assert main(["check", *files, "--ignore-warnings"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "PASSED\n\nPASSED\n\n"
    assert captured.err.splitlines() == [f"{files[0]}:", f"{files[1]}:"]
    assert main(["check", files[0], "--ignore-warnings"]) == 0
    assert capsys.readouterr().err == ""


def test_command_line_unreadable_file(capsys, tmp_path):
    assert main(["check", str(tmp_path / "missing.xml")]) == 1
    assert "missing.xml" in capsys.readouterr().err


@pytest.mark.parametrize("module", ["seismic_response", "seismic_response.web_api", "seismic_response.checks"])
def test_import_does_not_load_lxml(module):
    code = f"import sys, {module}; print('lxml' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_umbrella_help_lists_check_and_validate(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "check" in out and "validate" in out
