"""Rules 430-437: numerical checks of response values, and RESP and SAC PZ input."""

from __future__ import annotations

import copy
import math
from pathlib import Path

import pytest

from seismic_response import parse_response, read_response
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
    ResponseList,
    Stage,
)
from seismic_response.validation import (
    UnrecognizedFileError,
    Validator,
    document_from_channels,
    read_file,
    validate,
)
from seismic_response.validation.cli import main
from seismic_response.validation.registry import ADDED_RULES

from .helpers import data

RESPONSES = Path(__file__).parent.parent / "data"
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


def channel(*stages: Stage, sensitivity=None) -> Channel:
    stages = list(stages) or [sensor(), digitizer(), fir()]
    if sensitivity is None:
        sensitivity = SENSOR_GAIN * DIGITIZER_GAIN * abs(0.5 + 0.5 * math.cos(2 * math.pi / 200))
    return Channel("XX", "TEST", "00", "BHZ", stages=[*stages, Stage(0, gain=Gain(sensitivity, 1.0))])


def violations(chan: Channel) -> list:
    """Violations of the added rules, in rule order."""
    results = Validator().validate(document_from_channels([chan]))
    return [v for rule_id in sorted(results) if rule_id in ADDED_RULES for v in results[rule_id]]


def found(chan: Channel) -> list[tuple[int, str]]:
    return [(v.rule_id, v.severity.value) for v in violations(chan)]


def rule_ids(chan: Channel) -> set[int]:
    return {v.rule_id for v in violations(chan)}


# ------------------------------------------------------------------ whole channels


def test_consistent_response_has_no_violations():
    assert found(channel()) == []


@pytest.mark.parametrize(
    "relative",
    ["real/RESP.IU.ANMO.00.BHZ", "real/station-3.xml", "synthetic/sacpz_II_PFO_BHZ.pz"],
)
def test_real_responses_pass(relative):
    assert validate(RESPONSES / relative, ignore_warnings=False).keys().isdisjoint(ADDED_RULES)


def test_real_response_list_is_checked_by_the_java_rules():
    assert set(validate(RESPONSES / "real/RESP.IM.ATTU..BHE")) == {405, 413, 420}


def test_channel_is_not_modified():
    chan = channel(sensor(), digitizer(), fir(coefficients=(0.5, 1.0, 0.5)))
    before = copy.deepcopy(chan)
    assert found(chan)
    assert chan == before


def test_unreadable_response_is_reported():
    results = validate(data("F3_425.xml"))
    [violation] = results[430]
    assert violation.description.startswith("Response not checked: ")


ZERO_BASED = b"""<?xml version="1.0" encoding="UTF-8"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1" schemaVersion="1.1">
 <Source>T</Source><Created>2020-01-01T00:00:00</Created>
 <Network code="XX"><Station code="TEST"><Latitude>0</Latitude><Longitude>0</Longitude><Elevation>0</Elevation><Site><Name>X</Name></Site>
  <Channel code="BHZ" locationCode="00"><Latitude>0</Latitude><Longitude>0</Longitude><Elevation>0</Elevation>
   <Depth>0</Depth><Azimuth>0</Azimuth><Dip>-90</Dip><SampleRate>20</SampleRate>
   <Response>
    <InstrumentSensitivity><Value>6e8</Value><Frequency>1</Frequency>
     <InputUnits><Name>m/s</Name></InputUnits><OutputUnits><Name>count</Name></OutputUnits></InstrumentSensitivity>
    <Stage number="0"><StageGain><Value>1500</Value><Frequency>1</Frequency></StageGain></Stage>
    <Stage number="1"><StageGain><Value>400000</Value><Frequency>2</Frequency></StageGain></Stage>
   </Response>
  </Channel>
 </Station></Network>
</FDSNStationXML>
"""


def test_zero_based_stages_are_left_to_rule_401():
    results = validate(ZERO_BASED)
    assert 401 in results
    assert results.keys().isdisjoint(ADDED_RULES)


def test_rules_can_be_ignored():
    chan = channel(sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2)
    document = document_from_channels([chan])
    assert 430 in Validator().validate(document)
    assert 430 not in Validator(ignore_rules=[430]).validate(document)


# ------------------------------------------------------------------ 430 sensitivity


def test_sensitivity_mismatch():
    assert found(channel(sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 1.2)) == [(430, "Warning")]
    assert found(channel(sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 1.04)) == []
    assert found(channel(sensitivity=-SENSOR_GAIN * DIGITIZER_GAIN)) == []  # polarity is not compared


def test_sensitivity_projects_stage_gains_to_the_sensitivity_frequency():
    # The sensor gain is given at 0.01 Hz, below the corner; projected to 1 Hz it matches.
    stage = sensor()
    stage.gain = Gain(SENSOR_GAIN * abs(stage_response(stage, 0.01)), 0.01)
    stage.filter = normalized(stage.filter, 0.01)
    assert 430 not in rule_ids(channel(stage, digitizer(), fir()))


def test_sensitivity_leaves_rule_412_cases_to_412():
    # Every gain at the sensitivity frequency with a positive product: rule 412 checks it.
    stages = [sensor(), digitizer(), fir()]
    for stage in stages[1:]:
        stage.gain = Gain(stage.gain.value, 1.0)
    assert 430 not in rule_ids(channel(*stages, sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2))
    stages[1].gain = Gain(-DIGITIZER_GAIN, 1.0)  # a negative product, which 412 passes
    assert 430 in rule_ids(channel(*stages, sensitivity=SENSOR_GAIN * DIGITIZER_GAIN * 2))


def test_sensitivity_leaves_zero_gains_and_nyquist_to_413_and_411():
    zero = digitizer()
    zero.gain = Gain(0.0, 0.0)
    assert 430 not in rule_ids(channel(sensor(), zero, fir()))
    above = channel()
    above.stages[-1].gain = Gain(above.stages[-1].gain.value, 60.0)  # output Nyquist is 50 Hz
    assert 430 not in rule_ids(above)


# ------------------------------------------------------------------ 431 normalization


def test_normalization_off_by_ten_percent():
    stage = sensor()
    stage.filter.a0 *= 1.1
    [violation] = [v for v in violations(channel(stage, digitizer(), fir())) if v.rule_id == 431]
    assert violation.description.startswith("[stage 01] NormalizationFactor ")
    assert "swapped" not in violation.description


def test_normalization_hz_rad_hint():
    # Roots given in rad/s, A0 left as computed for Hz: off by 2*pi**(poles - zeros).
    stage = sensor()
    stage.filter.a0 /= (2 * math.pi) ** (len(SENSOR_POLES) - 2)
    [violation] = [v for v in violations(channel(stage, digitizer(), fir())) if v.rule_id == 431]
    assert "Hz and rad/s swapped" in violation.description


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
    [violation] = violations(channel(sensor(), digitizer(), fir(coefficients=(0.5, 1.0, 0.5))))
    assert (violation.rule_id, violation.description) == (432, "[stage 03] FIR coefficients sum to 2, not 1")
    [violation] = violations(channel(sensor(), digitizer(), fir(coefficients=(-0.5, 1.0, -0.5))))
    assert violation.rule_id == 432 and "high-pass" in violation.description


def test_fir_sum_of_huge_coefficients():
    huge = violations(channel(sensor(), digitizer(), fir(coefficients=(1e308, 1e308))))
    assert [v.description for v in huge if v.rule_id == 432] == ["[stage 03] FIR coefficients sum to inf, not 1"]
    assert 432 not in rule_ids(channel(sensor(), digitizer(), fir(coefficients=(math.inf, -math.inf))))


# ------------------------------------------------------------------ 433 gain frequency


def test_gain_frequency_above_nyquist():
    stage = fir()
    stage.gain = Gain(1.0, 150.0)
    assert (433, "Warning") in found(channel(sensor(), digitizer(), stage))


def test_gain_frequency_below_high_pass_corner():
    corner = 2 * math.pi * 0.7071
    pz = PolesZeros(LAPLACE_RADIANS, [0j, 0j], [complex(-corner, corner), complex(-corner, -corner)])
    stage = sensor(filter=normalized(pz, 0.1), gain=Gain(SENSOR_GAIN, 0.1))
    [violation] = [v for v in violations(channel(stage)) if v.rule_id == 433]
    assert "outside the passband" in violation.description


def test_gain_frequency_of_displacement_input_uses_velocity():
    # A velocity sensor given in displacement has one more zero at the origin.
    pz = normalized(PolesZeros(LAPLACE_RADIANS, [0j, 0j, 0j], list(SENSOR_POLES)), 1.0)
    assert 433 not in rule_ids(channel(sensor(filter=pz, input_units="M - displacement")))


def test_gain_frequency_zero_with_zero_at_origin_is_left_to_414():
    results = Validator().validate(document_from_channels([channel(sensor(gain=Gain(SENSOR_GAIN, 0.0)))]))
    assert 414 in results and 433 not in results


def test_gain_frequency_of_digital_stage_without_coefficients():
    stage = fir(coefficients=())
    stage.gain = Gain(1.0, 150.0)
    assert 433 not in rule_ids(channel(sensor(), digitizer(), stage))


# ------------------------------------------------------------------ 434 conjugates


def test_missing_conjugate():
    poles = [complex(-0.037, 0.037), complex(-251.3, 0)]
    [violation] = [
        v
        for v in violations(channel(sensor(filter=normalized(PolesZeros(LAPLACE_RADIANS, [], poles), 1.0))))
        if v.rule_id == 434
    ]
    assert violation.description == "[stage 01] Pole (-0.037+0.037j) has no complex conjugate"


def test_conjugates_count_multiplicity():
    p = complex(-1, 2)
    pz = PolesZeros(LAPLACE_RADIANS, [], [p, p, p.conjugate()])
    assert found(channel(sensor(filter=normalized(pz, 1.0)))).count((434, "Warning")) == 1


def test_conjugates_within_tolerance_and_real_roots():
    pz = PolesZeros(LAPLACE_RADIANS, [-5 + 0j], [complex(-1, 2), complex(-1, -2.00001), -3 + 0j])
    assert 434 not in rule_ids(channel(sensor(filter=normalized(pz, 1.0))))
    pz = PolesZeros(LAPLACE_RADIANS, [], [complex(-1, 2), complex(-1, -2.01)])
    assert found(channel(sensor(filter=normalized(pz, 1.0)))).count((434, "Warning")) == 2


def test_z_transform_conjugates():
    pz = PolesZeros(Z_TRANSFORM, [], [complex(0.5, 0.5)])
    stage = Stage(3, "COUNTS", "COUNTS", pz, Decimation(200.0, 1), Gain(1.0, 0.0))
    assert (434, "Warning") in found(channel(sensor(), digitizer(), stage))


# ------------------------------------------------------------------ 435 stability


def test_unstable_poles():
    pz = PolesZeros(LAPLACE_RADIANS, [], [complex(0.1, 0)])
    assert (435, "Error") in found(channel(sensor(filter=normalized(pz, 1.0))))
    z = Stage(3, "COUNTS", "COUNTS", PolesZeros(Z_TRANSFORM, [], [1.5 + 0j]), Decimation(200.0, 1), Gain(1.0, 0.0))
    assert (435, "Error") in found(channel(sensor(), digitizer(), z))


def test_integrators_and_marginal_poles():
    pz = PolesZeros(LAPLACE_RADIANS, [], [0j, complex(-1, 1), complex(-1, -1)])
    assert 435 not in rule_ids(channel(sensor(filter=normalized(pz, 1.0))))
    pz = PolesZeros(LAPLACE_RADIANS, [], [complex(0, 3), complex(0, -3)])
    assert found(channel(sensor(filter=normalized(pz, 1.0)))).count((435, "Warning")) == 2


# ------------------------------------------------------------------ 436 FIR delay


def test_symmetric_fir_delay():
    assert found(channel(sensor(), digitizer(), fir(delay=0.005))) == []
    assert (436, "Warning") in found(channel(sensor(), digitizer(), fir(delay=0.02)))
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
    assert [v.description for v in violations(channel(bad)) if v.rule_id == 437] == [
        "[stage 01] ResponseList frequencies must be positive",
        "[stage 01] ResponseList frequencies must increase",
        "[stage 01] ResponseList amplitudes must be finite and not negative",
        "[stage 01] ResponseList phases must be finite",
    ]


# ------------------------------------------------------------------ RESP and SAC PZ input


def test_converted_document():
    [chan] = [c for c in read_response(RESPONSES / "synthetic/pz_hz_fir_odd.resp")]
    document = document_from_channels([chan])
    assert document.response_only and document.skipped_rules == {411, 421}
    [network] = document.networks
    [converted] = network.stations[0].channels
    assert (network.code, converted.code, converted.location_code) == ("SY", "BHZ", "00")
    assert converted.evaluation is chan
    first = converted.response.stages[0]
    assert first.poles_zeros.pz_transfer_function_type == "LAPLACE (HERTZ)"
    assert (first.poles_zeros.input_units.name, first.poles_zeros.output_units.name) == ("m/s", "V")


def test_response_only_documents_get_response_rules_only():
    # RESP has no coordinates or station dates: the 1xx-3xx rules would report them missing.
    results = validate(RESPONSES / "synthetic/pz_hz_fir_odd.resp")
    assert sorted(results) == [431, 432]


def test_sacpz_sensitivity_and_skipped_rules():
    document = read_file(RESPONSES / "synthetic/sacpz_II_PFO_BHZ.pz")
    assert document.skipped_rules == {411, 420, 421, 431, 433}
    response = document.networks[0].stations[0].channels[0].response
    assert response.instrument_sensitivity.value == response.stages[0].stage_gain.value
    assert Validator().validate(document) == {}


def test_validate_bytes_of_each_format():
    assert validate((RESPONSES / "synthetic/pz_hz_fir_odd.resp").read_bytes()).keys() == {431, 432}
    assert validate(data("pass.xml").read_bytes(), ignore_warnings=True) == {}
    with pytest.raises(UnrecognizedFileError):
        validate(b"neither format")


def test_command_line_reads_resp(capsys, tmp_path):
    assert main([str(RESPONSES / "synthetic/pz_hz_fir_odd.resp"), "--ignore-rules", "432"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("431,Warning,SY,SYN1,BHZ,00,2000-01-01T00:00:00,,[stage 01] NormalizationFactor 2.5 ")
    assert "432," not in out
    for name in ("RESP.IU.ANMO.00.BHZ", "station-3.xml"):
        (tmp_path / name).write_bytes((RESPONSES / "real" / name).read_bytes())
    (tmp_path / "notes.txt").write_text("not a response")
    assert main([str(tmp_path), "--ignore-warnings", "--offline"]) == 0
    captured = capsys.readouterr()
    assert captured.out.count("PASSED") == 2 and "Skipping" in captured.err


def test_iir_without_numerators_and_infinite_rate_do_not_stop_validation():
    numerator = '<Numerator minusError="0.00000" plusError="0.00000">1.00000</Numerator>'
    xml = data("pass.xml").read_text()
    assert numerator in xml and "<InputSampleRate>512000.0</InputSampleRate>" in xml
    no_numerator = xml.replace(numerator, "<Denominator>1.0</Denominator>", 1)
    assert 433 in validate(no_numerator.encode())
    infinite_rate = xml.replace(
        "<InputSampleRate>512000.0</InputSampleRate>", "<InputSampleRate>INF</InputSampleRate>", 1
    )
    assert isinstance(validate(infinite_rate.encode()), dict)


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
    assert validate(SAC_PZ_GEOPHONE.encode()) == {}
    [geophone] = parse_response(SAC_PZ_GEOPHONE)
    assert 433 in rule_ids(geophone)


def test_large_unrecognized_file_is_not_read_whole(tmp_path, monkeypatch):
    import seismic_response.validation.convert as convert

    sizes = []
    response_format = convert.response_format
    monkeypatch.setattr(
        convert, "response_format", lambda content: sizes.append(len(content)) or response_format(content)
    )
    path = tmp_path / "data.mseed"
    path.write_bytes(b"\0" * 1_000_000)
    with pytest.raises(UnrecognizedFileError):
        read_file(path)
    assert sizes and max(sizes) <= 65536
