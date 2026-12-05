"""Conditions on restricted channels, unsupported levels and incomplete metadata."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from seismic_response.validation import Validator
from seismic_response.validation.conditions import (
    CodeCondition,
    Condition,
    DecimationCondition,
    DecimationSampleRateCondition,
    DecimationStageUnitCondition,
    DigitalFilterCondition,
    DistanceCondition,
    EpochOverlapCondition,
    FrequencyCondition,
    SampleRateCondition,
    StageUnitCondition,
    UnitCondition,
)
from seismic_response.validation.model import (
    FIR,
    Coefficients,
    Decimation,
    FDSNStationXML,
    Network,
    Response,
    ResponseStage,
    Sensitivity,
    Station,
    Units,
)
from seismic_response.validation.model import Channel as ChannelModel
from seismic_response.validation.registry import RuleRegistry
from seismic_response.validation.restrictions import has_polynomial

from .helpers import descriptions, evaluate, first_channel, outcome


def _document(channel: ChannelModel) -> FDSNStationXML:
    station = Station(code="STA", channels=[channel])
    return FDSNStationXML(networks=[Network(code="XX", stations=[station])])


def _restricted_rule_ids() -> list[int]:
    return [rule.id for rule in RuleRegistry() if rule.condition.restrictions]


def _bad_response() -> Response:
    # Rule 401 (sequence) and 410 (sensitivity) both fail on this response.
    return Response(stages=[ResponseStage(number=5)])


@pytest.mark.parametrize(
    "channel",
    [
        ChannelModel(code="GPS", response=_bad_response()),
        ChannelModel(code="BHZ", types=["health"], response=_bad_response()),
    ],
    ids=["C1", "C2"],
)
def test_validator_skips_restricted_channels(channel):
    unrestricted = Validator().validate(_document(ChannelModel(code="BHZ", response=_bad_response())))
    assert {401, 410} <= set(unrestricted)
    results = Validator().validate(_document(channel))
    assert not set(results) & set(_restricted_rule_ids())


def test_polynomial_responses_are_restricted():
    channel = first_channel("P1_415.xml")
    assert has_polynomial(channel)
    assert not has_polynomial(ChannelModel(code="BHZ"))


def test_base_condition_levels():
    condition = Condition("d")
    assert condition.required
    assert repr(condition) == "Condition('d')"
    assert not condition.is_restricted(ChannelModel(code="SOH"))
    for method, node in (
        (condition.evaluate_network, Network()),
        (condition.evaluate_station, Station()),
        (condition.evaluate_channel, ChannelModel()),
    ):
        with pytest.raises(NotImplementedError):
            method(node)
    with pytest.raises(NotImplementedError):
        condition.evaluate_response(ChannelModel(), Response())


@pytest.mark.parametrize("node", [Network(), Station(), ChannelModel()])
def test_code_condition_null_code(node):
    assert outcome(evaluate(CodeCondition("", pattern="[A-Z]{2}"), node)) == "error"
    assert evaluate(CodeCondition("", pattern="[A-Z]{2}", required=False), node) == []


# Inputs that stopped the Java validator with a NullPointerException


def _stage(number, input_units="V", output_units="counts", **kwargs):
    return ResponseStage(
        number=number,
        coefficients=Coefficients(
            input_units=Units(name=input_units) if input_units else None,
            output_units=Units(name=output_units) if output_units else None,
        ),
        **kwargs,
    )


def test_sample_rate_null_with_response():
    channel = ChannelModel(code="BHZ", response=Response())
    assert outcome(evaluate(SampleRateCondition(""), channel)) == "warning"
    channel.sample_rate = 40.0
    assert evaluate(SampleRateCondition(""), channel) == []


def test_distance_with_null_coordinates():
    station = Station(code="STA", latitude=10.0, longitude=10.0)
    station.channels = [
        ChannelModel(code="BHZ", location_code="00", latitude=None, longitude=10.0),
        ChannelModel(code="BHN", location_code="00", latitude=10.0, longitude=10.0),
    ]
    condition = DistanceCondition("", margin_km=1)
    assert descriptions(evaluate(condition, station)) == ["Longitude value is null"]
    station.latitude = None
    assert descriptions(evaluate(condition, station)) == [
        "Latitude value is null",
        "Longitude value is null",
    ]


def test_distance_of_coincident_and_close_channels_is_finite():
    station = Station(code="STA", latitude=37.7749295, longitude=-122.4194155)
    station.channels = [
        ChannelModel(code="BHZ", location_code="00", latitude=37.7749295, longitude=-122.4194155),
        ChannelModel(code="BHN", location_code="00", latitude=37.7749295, longitude=-122.4069),
    ]
    condition = DistanceCondition("", margin_km=1)
    assert descriptions(evaluate(condition, station)) == [
        "Distance between Sta: STA and Chan: BHN Loc: 00 is expected to be less than 1 km but is 1.1000003237248543 km"
    ]


def test_decimation_null_input_rate():
    response = Response(
        stages=[
            _stage(1, decimation=Decimation(input_sample_rate=40.0, factor=2)),
            _stage(2, decimation=Decimation(input_sample_rate=None, factor=1)),
            _stage(3, decimation=Decimation(input_sample_rate=20.0, factor=1)),
        ]
    )
    channel = ChannelModel(code="BHZ", response=response)
    assert descriptions(evaluate(DecimationCondition(""), channel)) == ["[stage 02] must include Decimation:Samplerate"]


def test_unit_condition_null_output_units_from_stage_10():
    stages = [_stage(n, "counts", "counts") for n in range(1, 11)]
    stages[9] = _stage(10, "counts", None)
    stages[0] = _stage(1, None, "counts")
    channel = ChannelModel(code="BHZ", response=Response(stages=stages))
    assert descriptions(evaluate(UnitCondition(""), channel)) == [
        "Input unit cannot be null [stage 01]",
        "Output unit cannot be null [stage 10]",
    ]


def test_epoch_overlap_with_null_start_dates():
    start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    station = Station(code="STA")
    station.channels = [
        ChannelModel(code="BHZ", location_code="00", start_date=start),
        ChannelModel(code="BHZ", location_code="00", start_date=None),
    ]
    assert len(evaluate(EpochOverlapCondition(""), station)) == 1
    network = Network(code="XX", stations=[Station(code="STA", start_date=start), Station(code="STA")])
    assert len(evaluate(EpochOverlapCondition(""), network)) == 1


def test_fir_stage_missing_gain_reports_once():
    channel = ChannelModel(code="BHZ", response=Response(stages=[ResponseStage(number=3, fir=FIR())]))
    assert descriptions(evaluate(DigitalFilterCondition(""), channel)) == [
        "[stage 03] must include StageGain and Decimation"
    ]


def test_decimation_sample_rate_names_decimating_stage():
    stages = [_stage(n) for n in range(1, 4)]
    stages[1].decimation = Decimation(input_sample_rate=100.0, factor=2)
    channel = ChannelModel(code="BHZ", sample_rate=40.0, response=Response(stages=stages))
    assert descriptions(evaluate(DecimationSampleRateCondition(""), channel)) == [
        "Chan:Samplerate 40.0 != [stage 02] Decimation:Frequency/Decimation:Factor 50.0"
    ]


def test_decimation_chain_names_previous_decimating_stage():
    stages = [_stage(n) for n in range(1, 12)]
    stages[1].decimation = Decimation(input_sample_rate=100.0, factor=2)
    stages[10].decimation = Decimation(input_sample_rate=40.0, factor=1)
    channel = ChannelModel(code="BHZ", response=Response(stages=stages))
    assert descriptions(evaluate(DecimationCondition(""), channel)) == [
        "[stage 11] Decimation:InputSampleRate 40.0 != [stage 02] Decimation:InputSampleRate/Decimation:Factor 50.0"
    ]


def test_stage_unit_names_previous_stage_with_units():
    stages = [_stage(1, "m/s", "V"), ResponseStage(number=2), _stage(3, "counts", "counts")]
    channel = ChannelModel(code="BHZ", response=Response(stages=stages))
    assert descriptions(evaluate(StageUnitCondition(""), channel)) == [
        "Stage [03] input unit counts must equal stage [01] output unit V"
    ]


def test_decimation_stage_unit_checks_stages_after_missing_units():
    decimation = Decimation(input_sample_rate=100.0, factor=1)
    stages = [
        ResponseStage(number=1, decimation=decimation),
        _stage(2, "V", "V", decimation=decimation),
    ]
    channel = ChannelModel(code="BHZ", response=Response(stages=stages))
    assert descriptions(evaluate(DecimationStageUnitCondition(""), channel)) == [
        "Stage[01] output unit  must not be null because response.Decimation is included",
        "Stage [02] output unit V must be count(s) because Stage[02].Decimation is included",
    ]


def test_decimation_without_factor():
    stages = [
        ResponseStage(number=1, decimation=Decimation(input_sample_rate=100.0)),
        ResponseStage(number=2, decimation=Decimation(input_sample_rate=50.0, factor=1)),
    ]
    channel = ChannelModel(code="BHZ", sample_rate=50.0, response=Response(stages=stages))
    assert descriptions(evaluate(DecimationCondition(""), channel)) == ["[stage 01] must include Decimation:Factor"]
    stages.reverse()
    assert descriptions(evaluate(DecimationSampleRateCondition(""), channel)) == [
        "[stage 01] must include Decimation:Factor"
    ]


def test_frequency_uses_given_response():
    channel = ChannelModel(code="BHZ", sample_rate=1.0, response=Response())
    response = Response(instrument_sensitivity=Sensitivity(value=1.0, frequency=5.0))
    violations = FrequencyCondition("").evaluate_response(channel, response)
    assert descriptions(violations) == ["5.0>1.0/2"]
