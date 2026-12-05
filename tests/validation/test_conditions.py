"""Condition tests ported from the Java validator's station/conditions test classes."""

from __future__ import annotations

import pytest

from seismic_response.validation import SchemaValidationError, Severity
from seismic_response.validation.conditions import (
    AccelerometerUnitsCondition,
    AzimuthDipCondition,
    CalibrationUnitCondition,
    CodeCondition,
    DecimationAnalogFilterCondition,
    DecimationCondition,
    DecimationSampleRateCondition,
    DecimationStageGainCondition,
    DecimationStageUnitCondition,
    DigitalFilterCondition,
    DistanceCondition,
    EastOrientationCondition,
    EmptySensitivityCondition,
    EpochOverlapCondition,
    EpochRangeCondition,
    FrequencyCondition,
    InstrumentSensitivityCondition,
    LastStageUnitCondition,
    LocationCodeCondition,
    MissingDecimationCondition,
    NorthOrientationCondition,
    PolesZerosCondition,
    PolynomialCondition,
    ResponseListCondition,
    SampleRateCondition,
    SeismometerUnitsCondition,
    SensorCondition,
    StageGainNonZeroCondition,
    StageGainProductCondition,
    StageSequenceCondition,
    StageUnitCondition,
    StartTimeCondition,
    StationElevationCondition,
    UnitCondition,
    VerticalOrientationCondition,
)
from seismic_response.validation.model import Units
from seismic_response.validation.parser import read_document
from seismic_response.validation.restrictions import C1_C2

from .helpers import (
    data,
    descriptions,
    evaluate,
    first_channel,
    first_network,
    first_station,
    load,
    outcome,
)

TARGETS = {"network": first_network, "station": first_station, "channel": first_channel}

NET2 = r"[A-Za-z0-9\*\?]{1,2}"
STA5 = r"[A-Za-z0-9\*\?]{1,5}"
CHA3 = r"[A-Z0-9_\*\?]{3}"

# (fixture, target, condition factory, expected outcome)
OUTCOME_CASES = [
    # Condition101Test, Condition101Test2
    ("F1_101.xml", "network", lambda: CodeCondition("", pattern=NET2), "error"),
    ("F2_101.xml", "network", lambda: CodeCondition("", pattern=NET2), "error"),
    # Condition110Test, Condition110Test2
    ("F1_110.xml", "network", lambda: StartTimeCondition(""), "error"),
    ("F2_110.xml", "network", lambda: StartTimeCondition(""), "error"),
    ("P1_110.xml", "network", lambda: StartTimeCondition(""), "pass"),
    ("P2_110.xml", "network", lambda: StartTimeCondition(""), "pass"),
    ("P3_110.xml", "network", lambda: StartTimeCondition(""), "pass"),
    # Condition111Pass
    ("P1_111.xml", "network", lambda: EpochOverlapCondition(""), "pass"),
    # Condition112Pass, Condition112Pass2
    ("F2_112.xml", "network", lambda: EpochRangeCondition(""), "error"),
    ("P1_112.xml", "network", lambda: EpochRangeCondition(""), "pass"),
    ("P2_112.xml", "network", lambda: EpochRangeCondition(""), "pass"),
    # Condition201Test, Condition201Test2
    ("F1_201.xml", "station", lambda: CodeCondition("", pattern=STA5), "error"),
    ("F2_201.xml", "station", lambda: CodeCondition("", pattern=r"[A-Za-z0-9\*\?]{1,6}"), "error"),
    # Condition210Test, Condition210Test2
    ("F1_210.xml", "station", lambda: StartTimeCondition(""), "error"),
    ("F2_210.xml", "station", lambda: StartTimeCondition(""), "error"),
    # Condition211Pass
    ("P1_211.xml", "station", lambda: EpochOverlapCondition(""), "pass"),
    # Condition301Pass, Condition301Test, Condition301Test2, Condition301Test3
    ("P1_301.xml", "channel", lambda: CodeCondition("", pattern=CHA3), "pass"),
    ("F1_301.xml", "channel", lambda: CodeCondition("", pattern=CHA3), "error"),
    ("F2_301.xml", "channel", lambda: CodeCondition("", pattern=r"[A-Za-z0-9\*\?]{1,3}"), "error"),
    ("F3_301.xml", "channel", lambda: CodeCondition("", pattern=CHA3), "error"),
    # Condition302Test, Condition302Test2
    ("F1_302.xml", "channel", lambda: LocationCodeCondition("", pattern=""), "error"),
    ("F2_302.xml", "channel", lambda: LocationCodeCondition("", pattern=""), "error"),
    # Condition303Test
    ("F1_303.xml", "channel", lambda: CalibrationUnitCondition(""), "error"),
    # Condition304Test, SensorCondition304Test
    ("F1_304.xml", "channel", lambda: SensorCondition(""), "warning"),
    ("pass.xml", "channel", lambda: SensorCondition(""), "pass"),
    # Condition305Pass, Condition305Test, Condition305Test2
    ("P1_305.xml", "channel", lambda: SampleRateCondition(""), "pass"),
    ("F1_305.xml", "channel", lambda: SampleRateCondition(""), "warning"),
    ("F2_305.xml", "channel", lambda: SampleRateCondition("0"), "warning"),
    # Condition310Test, Condition310Test2
    ("F1_310.xml", "channel", lambda: StartTimeCondition(""), "error"),
    ("F2_310.xml", "channel", lambda: StartTimeCondition(""), "error"),
    # Condition320Test
    ("F1_320.xml", "channel", lambda: AzimuthDipCondition("", restrictions=C1_C2), "error"),
    ("F2_320.xml", "channel", lambda: AzimuthDipCondition("", restrictions=C1_C2), "error"),
    ("P3_3201.xml", "channel", lambda: AzimuthDipCondition("", restrictions=C1_C2), "pass"),
    ("pass.xml", "channel", lambda: AzimuthDipCondition("", restrictions=C1_C2), "pass"),
    # Condition321Test, Condition322Test
    ("pass.xml", "channel", lambda: SeismometerUnitsCondition("", restrictions=C1_C2), "pass"),
    # Condition332Pass..Pass4, Condition332Test, OrientationConditionTest
    ("P1_332.xml", "channel", lambda: NorthOrientationCondition("", restrictions=C1_C2), "pass"),
    ("P2_332.xml", "channel", lambda: NorthOrientationCondition("", restrictions=C1_C2), "pass"),
    ("P3_332.xml", "channel", lambda: NorthOrientationCondition("", restrictions=C1_C2), "pass"),
    ("P4_332.xml", "channel", lambda: NorthOrientationCondition("", restrictions=C1_C2), "pass"),
    ("F1_332.xml", "channel", lambda: NorthOrientationCondition("", restrictions=C1_C2), "warning"),
    ("F1_333.xml", "channel", lambda: EastOrientationCondition("", restrictions=C1_C2), "warning"),
    (
        "F1_334.xml",
        "channel",
        lambda: VerticalOrientationCondition("", restrictions=C1_C2),
        "warning",
    ),
    # Condition403Test, Condition403Test2
    ("pass.xml", "channel", lambda: StageUnitCondition("", restrictions=C1_C2), "pass"),
    # Condition404Pass
    ("P1_404.xml", "channel", lambda: DigitalFilterCondition("", restrictions=C1_C2), "pass"),
    # Condition405Pass, Condition405Test
    ("P1_405.xml", "channel", lambda: ResponseListCondition("", restrictions=C1_C2), "pass"),
    ("F1_405.xml", "channel", lambda: ResponseListCondition("", restrictions=C1_C2), "error"),
    # Condition406Test
    ("F1_406.xml", "channel", lambda: LastStageUnitCondition("", restrictions=C1_C2), "error"),
    ("pass.xml", "channel", lambda: LastStageUnitCondition("", restrictions=C1_C2), "pass"),
    # Condition410Test, Condition410Test2
    ("F1_410.xml", "channel", lambda: EmptySensitivityCondition(""), "error"),
    ("F2_410.xml", "channel", lambda: EmptySensitivityCondition(""), "error"),
    # Condition411Test
    ("F1_411.xml", "channel", lambda: FrequencyCondition(""), "warning"),
    # Condition412Pass, Condition412Pass2
    ("P1_412.xml", "channel", lambda: StageGainProductCondition(""), "pass"),
    ("P2_412.xml", "channel", lambda: StageGainProductCondition(""), "pass"),
    ("P3_412.xml", "channel", lambda: StageGainProductCondition(""), "pass"),
    ("pass.xml", "channel", lambda: StageGainProductCondition(""), "pass"),
    # Condition413Pass
    ("P1_413.xml", "channel", lambda: StageGainNonZeroCondition("", restrictions=C1_C2), "pass"),
    # Condition414Pass
    ("P1_414.xml", "channel", lambda: PolesZerosCondition("", restrictions=C1_C2), "pass"),
    # Condition415Pass, Condition415Pass2, Condition415Test
    ("P1_415.xml", "channel", lambda: PolynomialCondition("", restrictions=C1_C2), "pass"),
    ("P2_415.xml", "channel", lambda: PolynomialCondition("", restrictions=C1_C2), "pass"),
    ("F1_415.xml", "channel", lambda: PolynomialCondition("", restrictions=C1_C2), "error"),
    # Condition416Test
    (
        "F1_416.xml",
        "channel",
        lambda: InstrumentSensitivityCondition("", restrictions=C1_C2),
        "error",
    ),
    (
        "P1_415.xml",
        "channel",
        lambda: InstrumentSensitivityCondition("", restrictions=C1_C2),
        "pass",
    ),
    (
        "P3_415.xml",
        "channel",
        lambda: InstrumentSensitivityCondition("", restrictions=C1_C2),
        "pass",
    ),
    ("pass.xml", "channel", lambda: InstrumentSensitivityCondition(""), "pass"),
    # Condition420Test
    (
        "F1_420.xml",
        "channel",
        lambda: MissingDecimationCondition("", restrictions=C1_C2),
        "warning",
    ),
    # Condition421Test, DecimationSampleRateCondition421Test
    (
        "F1_421.xml",
        "channel",
        lambda: DecimationSampleRateCondition("", restrictions=C1_C2),
        "error",
    ),
    ("pass.xml", "channel", lambda: DecimationSampleRateCondition("", restrictions=C1_C2), "pass"),
    # DecimationCondition422Test, ResponseList405Test
    ("pass.xml", "channel", lambda: DecimationCondition("", restrictions=C1_C2), "pass"),
    # Condition424Test, Condition425Test
    ("pass.xml", "channel", lambda: DecimationStageUnitCondition("", restrictions=C1_C2), "pass"),
    (
        "pass.xml",
        "channel",
        lambda: DecimationAnalogFilterCondition("", restrictions=C1_C2),
        "pass",
    ),
    # RestrictionC1Pass, RestrictionC1Pass2
    ("P2_C1.xml", "channel", lambda: StageSequenceCondition("", restrictions=C1_C2), "pass"),
    ("P1_C1.xml", "channel", lambda: StageSequenceCondition("", restrictions=C1_C2), "pass"),
    # The shared pass() case of the Java condition test classes
    ("pass.xml", "station", lambda: EpochRangeCondition(""), "pass"),
    ("pass.xml", "station", lambda: EpochOverlapCondition(""), "pass"),
    ("pass.xml", "channel", lambda: EmptySensitivityCondition(""), "pass"),
]


@pytest.mark.parametrize(
    ("fixture", "target", "factory", "expected"),
    OUTCOME_CASES,
    ids=[f"{c[0]}-{c[2]().__class__.__name__}" for c in OUTCOME_CASES],
)
def test_outcome(fixture, target, factory, expected):
    assert outcome(evaluate(factory(), TARGETS[target](fixture))) == expected


# (fixture, target, condition factory, expected substrings of the descriptions, in order)
DESCRIPTION_CASES = [
    # Condition111Test, Condition111Test2, Condition111Test3
    ("F1_111.xml", "network", lambda: EpochOverlapCondition(""),
     ["Sta: TPASS 2016-06-06T00:00:00 2019-09-06T00:00:00 epoch"]),
    ("F2_111.xml", "network", lambda: EpochOverlapCondition(""),
     ["Sta: TPASS 2016-06-06T00:00:00 2019-09-06T00:00:00 epoch",
      "Sta: TPSS2 2016-06-06T00:00:00 2018-09-06T00:00:00 epoch"]),
    ("F3_111.xml", "network", lambda: EpochOverlapCondition(""),
     ["Sta: 2405 2018-01-17T23:10:56 2018-03-29T21:37:57 epoch overlaps",
      "Sta: 2405 2018-03-27T13:39:35 2018-03-29T21:37:57 epoch overlaps"]),
    ("F3_111.xml", "station", lambda: EpochOverlapCondition(""),
     ["Chan: DP1 Loc:  2018-01-17T23:02:28 2018-01-26T16:12:38 epoch overlaps with DP1"]),
    # Condition112Test
    ("F1_112.xml", "network", lambda: EpochRangeCondition(""),
     ["Sta: TPASS startDate 1982-12-26T01:01:01 cannot occur before network startDate "
      "2018-08-06T00:00:00"]),
    # Condition211Test
    ("F1_211.xml", "station", lambda: EpochOverlapCondition(""),
     ["Chan: BDF Loc: 00 2016-06-06T00:00:00 2019-09-30T23:59:59 epoch"]),
    # Condition212Test
    ("F1_212.xml", "station", lambda: EpochRangeCondition(""),
     ["Chan: BDF Loc: 00 startDate 1951-08-06T00:00:00 cannot occur before Station startDate "
      "2018-08-06T00:00:00",
      "Chan: BDF Loc: 00 endDate 2750-12-31T23:59:59 cannot occur after Station endDate "
      "2500-12-31T23:59:59"]),
    ("F2_212.xml", "station", lambda: EpochRangeCondition(""),
     ["Chan: BDF Loc: 00 endDate cannot be null if station endDate is defined as: "
      "2500-12-31T23:59:59"]),
    # Condition222Test
    ("F1_222.xml", "station", lambda: DistanceCondition("", margin_km=1),
     ["Distance between Sta: TPASS and Chan: BDF Loc: 00 is expected to be less than 1 km but "
      "is 10229.933251299402 km"]),
    # Condition223Test
    ("F1_223.xml", "station", lambda: StationElevationCondition(""),
     ["Elevation between Sta: TPASS and Chan: BDF Loc: 00 is expected to be less than 1000 m "
      "but is 10000000.0 m"]),
    # Condition321Test
    ("F1_321.xml", "channel", lambda: SeismometerUnitsCondition("", restrictions=C1_C2),
     ["Instrument code H should have stage 1 input units similar to ?m/s but input units are PA",
      "Instrument code H should have stage last output units similar to count? but output units "
      "are m/s"]),
    ("F2_321.xml", "channel", lambda: SeismometerUnitsCondition("", restrictions=C1_C2),
     ["Instrument code H should have stage 1 input units similar to ?m/s but input units are "
      "PA/m/s**2",
      "Instrument code H should have stage last output units similar to count? but output units "
      "are m/s"]),
    # Condition322Test
    ("F1_322.xml", "channel", lambda: AccelerometerUnitsCondition("", restrictions=C1_C2),
     ["Instrument code N should have stage 1 input units similar to ?m/s**2 but input units are "
      "m/s",
      "Instrument code N should have stage last output units similar to count? but output units "
      "are m/s"]),
    ("F2_322.xml", "channel", lambda: AccelerometerUnitsCondition("", restrictions=C1_C2),
     ["Instrument code N should have stage last output units similar to count? but output units "
      "are m/s"]),
    # Condition401Test
    ("F1_401.xml", "channel", lambda: StageSequenceCondition("", restrictions=C1_C2),
     ["Stage sequence number [5] is invalid [2] is expected"]),
    # Condition403Test, Condition403Test2
    ("F1_403.xml", "channel", lambda: StageUnitCondition("", restrictions=C1_C2),
     ["Stage [03] input unit V must equal stage [01] output unit volt"]),
    ("F2_403.xml", "channel", lambda: StageUnitCondition("", restrictions=C1_C2),
     ["Stage [03] input unit Volts must equal stage [01] output unit PA"]),
    # Condition404Test, Condition404Test2, Condition404Test4
    ("F1_404.xml", "channel", lambda: DigitalFilterCondition("", restrictions=C1_C2),
     ["[stage 03] must include StageGain and Decimation",
      "[stage 04] must include StageGain and Decimation"]),
    ("F2_404.xml", "channel", lambda: DigitalFilterCondition("", restrictions=C1_C2),
     ["[stage 03] must include StageGain and Decimation"]),
    ("F4_404.xml", "channel", lambda: DigitalFilterCondition("", restrictions=C1_C2),
     ["[stage 01] must include StageGain and Decimation"]),
    # Condition413Test
    ("F1_413.xml", "channel", lambda: StageGainNonZeroCondition("", restrictions=C1_C2),
     ["[stage 01] StageGain:Value must not be 0"]),
    # Condition414Test, Condition414Test2, Condition414Test3
    ("F1_414.xml", "channel", lambda: PolesZerosCondition("", restrictions=C1_C2),
     ["[stage 01] Zero:number 0 Zero:Real==0 and Zero:Imaginary==0 StageGain:Frequency must not "
      "equal 0",
      "[stage 01] Zero:number 1 Zero:Real==0 and Zero:Imaginary==0 StageGain:Frequency must not "
      "equal 0"]),
    ("F2_414.xml", "channel", lambda: PolesZerosCondition("", restrictions=C1_C2),
     ["[stage 01] Zero:number 0 Zero:Real==0 and Zero:Imaginary==0 InstrumentSensitivity:Frequency "
      "must not equal 0",
      "[stage 01] Zero:number 1 Zero:Real==0 and Zero:Imaginary==0 InstrumentSensitivity:Frequency "
      "must not equal 0"]),
    ("F3_414.xml", "channel", lambda: PolesZerosCondition("", restrictions=C1_C2),
     ["[stage 01] Zero:number 0 Zero:Real==0 and Zero:Imaginary==0 InstrumentSensitivity:Frequency "
      "must not equal 0",
      "[stage 01] Zero:number 1 Zero:Real==0 and Zero:Imaginary==0 InstrumentSensitivity:Frequency "
      "must not equal 0"]),
    # Condition422Test
    ("F1_422.xml", "channel", lambda: DecimationCondition("", restrictions=C1_C2),
     ["[stage 05] Decimation:InputSampleRate 20.0 != [stage 04] "
      "Decimation:InputSampleRate/Decimation:Factor 10.0"]),
    # Condition423
    ("F1_423.xml", "channel", lambda: DecimationStageGainCondition("", restrictions=C1_C2),
     ["[stage 01] includes Decimation and StageGain but does not include a filter",
      "[stage 07] includes Decimation and StageGain but does not include a filter"]),
    # Condition424Test
    ("F1_424.xml", "channel", lambda: DecimationStageUnitCondition("", restrictions=C1_C2),
     ["Stage [08] output unit M/S must be count(s) because Stage[08].Decimation is included"]),
    # Condition425Test
    ("F1_425.xml", "channel", lambda: DecimationAnalogFilterCondition("", restrictions=C1_C2),
     ["Stage [01] includes PolesZeros:PzTransferFunctionType:LAPLACE (RADIANS/SECOND) so "
      "decimation must not be included in stage [01]"]),
    ("F2_425.xml", "channel", lambda: DecimationAnalogFilterCondition("", restrictions=C1_C2),
     ["Stage [01] includes PolesZeros:PzTransferFunctionType:LAPLACE (HERTZ) so decimation must "
      "not be included in stage [01]"]),
    ("F3_425.xml", "channel", lambda: DecimationAnalogFilterCondition("", restrictions=C1_C2),
     ["Stage [04] includes CoefficientsType:CfTransferFunctionType:ANALOG (RADIANS/SECOND) so "
      "decimation must not be included in stage [04]",
      "Stage [10] includes CoefficientsType:CfTransferFunctionType:ANALOG (HERTZ) so decimation "
      "must not be included in stage [10]"]),
]  # fmt: skip


@pytest.mark.parametrize(
    ("fixture", "target", "factory", "expected"),
    DESCRIPTION_CASES,
    ids=[f"{c[0]}-{c[1]}" for c in DESCRIPTION_CASES],
)
def test_descriptions(fixture, target, factory, expected):
    found = descriptions(evaluate(factory(), TARGETS[target](fixture)))
    assert len(found) >= len(expected)
    for text, description in zip(expected, found, strict=False):
        assert text in description


def test_code_condition_on_modified_network():
    """CodeConditionTest."""
    network = first_network("test.xml")
    condition = CodeCondition("", pattern=NET2)
    assert evaluate(condition, network) == []
    network.code = "IIIIII"
    assert outcome(evaluate(condition, network)) == "error"


@pytest.mark.parametrize("fixture", ["F1_212.xml", "F2_212.xml"])
def test_epoch_range_violations_are_errors(fixture):
    """Condition212Test, EpochRangeCondition112Test."""
    violations = evaluate(EpochRangeCondition(""), first_station(fixture))
    assert violations
    assert all(v.severity is Severity.ERROR for v in violations)


def test_station_epoch_overlap():
    """StationEpochOverlapConditionTest."""
    condition = EpochOverlapCondition(
        "Channel:Epoch cannot be partly concurrent with any other Channel:Epoch encompassed in parent Station:Epoch."
    )
    station = first_network("F1_211.xml").stations[0]
    assert outcome(evaluate(condition, station)) == "error"


@pytest.mark.parametrize("fixture", ["F1_330.xml", "F1_331.xml"])
def test_schema_rejects_out_of_range_orientation(fixture):
    """Condition330Test, Condition331Test."""
    with pytest.raises(SchemaValidationError):
        load(fixture)


@pytest.mark.parametrize("fixture", ["F2_332.xml", "F3_332.xml"])
def test_orientation_passes(fixture):
    """Condition332Test2, Condition332Test3."""
    condition = NorthOrientationCondition("", restrictions=C1_C2)
    assert evaluate(condition, first_channel(fixture)) == []


def test_unit_condition_counts_violations():
    """Condition402Test, StageUnitConditionTest."""
    channel = first_channel("F1_402.xml")
    assert len(evaluate(UnitCondition("", restrictions=C1_C2), channel)) == 22
    assert len(evaluate(UnitCondition(""), channel)) == 22


def test_stage_unit_condition_tracks_changed_units():
    """UnitCondition402Test."""
    channel = first_channel("test.xml")
    condition = StageUnitCondition("", restrictions=C1_C2)
    assert evaluate(condition, channel) == []
    stage = channel.response.stages[1]
    assert stage.number == 2
    original = stage.coefficients.output_units
    stage.coefficients.output_units = Units(name="Dummy", description="Dummy")
    assert outcome(evaluate(condition, channel)) == "error"
    stage.coefficients.output_units = original
    assert evaluate(condition, channel) == []


def test_stage_sequence_on_response():
    """StageSequenceConditionTest."""
    channel = first_channel("stage_sequence_test.xml")
    condition = StageSequenceCondition("", restrictions=C1_C2)
    assert condition.evaluate_response(channel, channel.response) == []


def test_stage_gain_product_message():
    """Condition412Test."""
    violations = evaluate(StageGainProductCondition(""), first_channel("F1_412.xml"))
    assert descriptions(violations) == ["Product of stage gains 80000.0 must equal total gain 10.0"]
    assert violations[0].severity is Severity.ERROR


# Conditions evaluated with an explicit response: (fixture, factory, expected outcome)
RESPONSE_CASES = [
    # EmptySensitivity410Test, F2410
    ("pass.xml", lambda: EmptySensitivityCondition(""), "pass"),
    ("F1_410.xml", lambda: EmptySensitivityCondition(""), "error"),
    ("F2_410.xml", lambda: EmptySensitivityCondition(""), "error"),
    # ResponseList405Test
    ("F1_405.xml", lambda: ResponseListCondition(""), "error"),
    # DecimationSampleRateCondition421Test
    ("F1_421.xml", lambda: DecimationSampleRateCondition(""), "error"),
    # PolynomialCondition415Test
    ("P2_415.xml", lambda: PolynomialCondition(""), "pass"),
    ("F1_415.xml", lambda: PolynomialCondition(""), "error"),
    # PolesZerosCondition414Test, StageGainNonZeroCondition413Test
    ("pass.xml", lambda: PolesZerosCondition(""), "pass"),
    ("pass.xml", lambda: StageGainNonZeroCondition(""), "pass"),
    # DecimationCondition422Test, PolesZerosCondition414Test, StageGainNonZeroCondition413Test
    ("F1_422.xml", lambda: DecimationCondition(""), "error"),
    ("F1_414.xml", lambda: PolesZerosCondition(""), "error"),
    ("F1_413.xml", lambda: StageGainNonZeroCondition(""), "error"),
]


@pytest.mark.parametrize(("fixture", "factory", "expected"), RESPONSE_CASES)
def test_response_outcome(fixture, factory, expected):
    channel = first_channel(fixture)
    violations = factory().evaluate_response(channel, channel.response)
    assert outcome(violations) == expected
    assert all(v.severity is Severity.ERROR for v in violations)


def test_marshall_reads_document():
    """MarshallTest."""
    assert read_document(data("F1_101.xml")).networks
