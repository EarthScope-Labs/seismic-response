"""The registered validation rules, grouped by the level they apply to.

Rules 1xx apply to networks, 2xx to stations, 3xx to channels and 4xx to channel
responses. Rules 322, 406, 417, 424 and 425 have conditions but are not registered.
Rules 430-437 (:data:`ADDED_RULES`) check response values numerically; the Java
StationXML Validator does not have them.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from .conditions import (
    AzimuthDipCondition,
    CalibrationUnitCondition,
    CodeCondition,
    Condition,
    ConjugateCondition,
    DecimationCondition,
    DecimationSampleRateCondition,
    DecimationStageGainCondition,
    DigitalFilterCondition,
    DistanceCondition,
    EastOrientationCondition,
    EmptySensitivityCondition,
    EpochOverlapCondition,
    EpochRangeCondition,
    FirDelayCondition,
    FirSumCondition,
    FrequencyCondition,
    GainFrequencyCondition,
    InstrumentSensitivityCondition,
    LocationCodeCondition,
    MissingDecimationCondition,
    NormalizationCondition,
    NorthOrientationCondition,
    PolesZerosCondition,
    PolynomialCondition,
    ResponseListCondition,
    ResponseListValuesCondition,
    SampleRateCondition,
    SeismometerUnitsCondition,
    SensitivityResponseCondition,
    SensorCondition,
    StabilityCondition,
    StageGainNonZeroCondition,
    StageGainProductCondition,
    StageSequenceCondition,
    StageUnitCondition,
    StartTimeCondition,
    StationElevationCondition,
    UnitCondition,
    VerticalOrientationCondition,
)
from .model import Channel, Network, Response, Station
from .restrictions import C1_C2, C1_C2_R1
from .rules.rule import Rule

#: The node types rules apply to, in the order the validator evaluates them.
LEVELS: tuple[type, ...] = (Network, Station, Channel, Response)

#: Rules that the Java StationXML Validator does not have.
ADDED_RULES: frozenset[int] = frozenset(range(430, 438))

_CODE = "[A-Z0-9_\\*\\?]"


def default_rules() -> list[tuple[int, type, Condition]]:
    """The standard rules as ``(rule_id, level, condition)``."""
    # fmt: off
    return [
        (101, Network, CodeCondition(
            "Network:Code must be assigned a string consisting of 1-2 uppercase A-Z and numeric 0-9 characters.",
            pattern=_CODE + "{1,2}")),
        (110, Network, StartTimeCondition(
            "If Network:startDate is included then it must occur before Network:endDate if included.")),
        (111, Network, EpochOverlapCondition(
            "Station:Epoch cannot be partly concurrent with any other Station:Epoch encompassed in parent Network:Epoch.")),
        (112, Network, EpochRangeCondition(
            "Network:Epoch must encompass all subordinate Station:Epoch")),

        (201, Station, CodeCondition(
            "Station:Code must be assigned a string consisting of 1-5 uppercase A-Z and numeric 0-9 characters.",
            pattern=_CODE + "{1,5}")),
        (210, Station, StartTimeCondition(
            "Station:startDate must be included and must occur before Station:endDate if included.")),
        (211, Station, EpochOverlapCondition(
            "Channel:Epoch cannot be partly concurrent with any other Channel:Epoch encompassed in parent Station:Epoch.")),
        (212, Station, EpochRangeCondition(
            "Station:Epoch must encompass all subordinate Channel:Epoch.")),
        (222, Station, DistanceCondition(
            "Station:Position must be within 1 km of all subordinate Channel:Position.",
            margin_km=1)),
        (223, Station, StationElevationCondition(
            "Station:Elevation must be within 1 km of all subordinate Channel:Elevation.")),

        (301, Channel, CodeCondition(
            "Channel:Code must be assigned a string consisting of 3 uppercase A-Z and numeric 0-9 characters.",
            pattern=_CODE + "{3}")),
        (302, Channel, LocationCodeCondition(
            "Channel:locationCode must be assigned a string consisting of 0-2 uppercase A-Z and numeric 0-9 characters OR 2 whitespace characters OR --.",
            pattern=r"([A-Z0-9\*\ ]{0,2})?")),
        (303, Channel, CalibrationUnitCondition(
            "If CalibrationUnits are included then CalibrationUnits:Name must be assigned a value from the IRIS StationXML Unit dictionary, case inconsistencies trigger warnings.",
            required=False)),
        (304, Channel, SensorCondition(
            "Channel:Sensor:Description must be included and assigned a string consisting of 1 <= case insensitive A-Z and numeric 0-9 characters.")),
        (305, Channel, SampleRateCondition(
            "If Channel:SampleRate equals 0 or is not included then Response must not be included.",
            restrictions=C1_C2)),
        (310, Channel, StartTimeCondition(
            "Channel:startDate must be included and must occur before Channel:endDate if included.")),
        (320, Channel, AzimuthDipCondition(
            "If Channel:Code[2]==(H | L | M | N) THEN Channel:Azimuth and Channel:Dip must be included.",
            restrictions=C1_C2)),
        (321, Channel, SeismometerUnitsCondition(
            "If Channel:Code[2] == (H | L) then Stage[1]:InputUnit must equal ?m/s AND Stage[Last]:OutputUnits must equal count?",
            restrictions=C1_C2)),
        (332, Channel, NorthOrientationCondition(
            "If Channel:Code[LAST]==N then Channel:Azimuth must be assigned (>=355.0 or <=5.0) or (>=175.0 and <=185.0) and Channel:Dip must be assigned (>=-5 AND <=5.0).",
            restrictions=C1_C2)),
        (333, Channel, EastOrientationCondition(
            "If Channel:Code[LAST]==E then Channel:Azimuth must be assigned (>=85.0 and <=95.0) or (>=265.0 and <=275.0) and Channel:Dip must be assigned (>=-5 and <=5.0).",
            restrictions=C1_C2)),
        (334, Channel, VerticalOrientationCondition(
            "If Channel:Code[LAST]==Z then Channel:Azimuth must be assigned (>=355.0 or <=5.0) and Channel:Dip must be assigned (>=-85.0 and <=-90.0) or (>=85.0 and <=90.0).",
            restrictions=C1_C2)),

        (401, Response, StageSequenceCondition(
            "Stage:number must start at 1 and be sequential.",
            restrictions=C1_C2)),
        (402, Response, UnitCondition(
            "Stage[N]:InputUnits:Name and Stage[N]:OutputUnits:Name must be assigned a value from the IRIS StationXML Unit dictionary, case inconsistencies trigger warnings.",
            restrictions=C1_C2)),
        (403, Response, StageUnitCondition(
            "If length(Stage) > 1 then Stage[N]:InputUnits:Name must equal the previously assigned Stage[M]:OutputUnits:Name.",
            restrictions=C1_C2)),
        (404, Response, DigitalFilterCondition(
            "If Stage[N]:PolesZeros:PzTransferFunctionType:Digital or Stage[N]:FIR or Stage[N]:Coefficients:CfTransferFunctionType:DIGITAL are included then Stage[N] must include Stage[N]:Decimation and Stage[N]:StageGain elements.",
            restrictions=C1_C2)),
        (405, Response, ResponseListCondition(
            "Stage:ResponseList cannot be the only stage included in a response.",
            restrictions=C1_C2)),
        (410, Response, EmptySensitivityCondition(
            "If InstrumentSensitivity is included then InstrumentSensitivity:Value must be assigned a double > 0.0 ",
            restrictions=C1_C2_R1)),
        (411, Response, FrequencyCondition(
            "If InstrumentSensitivity is included then InstrumentSensitivity:Frequency must be less than Channel:SampleRate/2 [Nyquist Frequency]. ")),
        (412, Response, StageGainProductCondition(
            "InstrumentSensitivity:Value must equal the product of all StageGain:Value if all StageGain:Frequency are equal to InstrumentSensitivity:Frequency [Normalization Frequency].",
            restrictions=C1_C2_R1)),
        (413, Response, StageGainNonZeroCondition(
            "Stage[1:N]:StageGain must be included and Stage[1:N]:StageGain:Value must be assigned a double > 0.0 and Stage[1:N]:StageGain:Frequency must be assigned a double.",
            restrictions=C1_C2_R1)),
        (414, Response, PolesZerosCondition(
            "If Stage[N]:PolesZeros contains Zero:Real==0 and Zero:Imaginary==0 then InstrumentSensitivity:Frequency cannot equal 0 and Stage[N]:StageGain:Frequency cannot equal 0.",
            restrictions=C1_C2_R1)),
        (415, Response, PolynomialCondition(
            "Response must include InstrumentPolynomial if a Polynomial stage is included.",
            restrictions=C1_C2)),
        (416, Response, InstrumentSensitivityCondition(
            "Response must include InstrumentSensitivity if no Polynomial stages are included.",
            restrictions=C1_C2)),
        (420, Response, MissingDecimationCondition(
            "A Response must contain at least one instance of Response:Stage:Decimation.",
            restrictions=C1_C2_R1)),
        (421, Response, DecimationSampleRateCondition(
            "Stage[LAST]:Decimation:InputSampleRate divided by Stage[LAST]:Decimation:Factor must equal Channel:SampleRate.",
            restrictions=C1_C2_R1)),
        (422, Response, DecimationCondition(
            "Stage[N]:Decimation:InputSampleRate must equal the previously assigned Stage[M]:Decimation:InputSampleRate divided by Stage[M]:Decimation:Factor.",
            restrictions=C1_C2_R1)),
        (423, Response, DecimationStageGainCondition(
            "If Stage[N]:Decimation and Stage[N]:StageGain are included then Stage[N]:PolesZeros or Stage[N]:Coefficients or Stage[N]:ResponseList or Stage[N]:FIR must also be included.",
            restrictions=C1_C2)),

        (430, Response, SensitivityResponseCondition(
            "InstrumentSensitivity:Value must equal the product of all StageGain:Value, each carried to InstrumentSensitivity:Frequency through the response of its stage.",
            restrictions=C1_C2_R1)),
        (431, Response, NormalizationCondition(
            "If Stage[N]:PolesZeros:PzTransferFunctionType is LAPLACE then Stage[N]:PolesZeros:NormalizationFactor must give a gain of 1 at Stage[N]:PolesZeros:NormalizationFrequency.",
            restrictions=C1_C2_R1)),
        (432, Response, FirSumCondition(
            "Stage[N]:FIR coefficients must sum to 1.",
            restrictions=C1_C2_R1)),
        (433, Response, GainFrequencyCondition(
            "Stage[N]:StageGain:Frequency must be below the Nyquist frequency of a digital Stage[N] and within 3 dB of the passband of Stage[N].",
            restrictions=C1_C2_R1)),
        (434, Response, ConjugateCondition(
            "Complex Stage[N]:PolesZeros:Pole and Stage[N]:PolesZeros:Zero values must occur in complex conjugate pairs.",
            restrictions=C1_C2_R1)),
        (435, Response, StabilityCondition(
            "Stage[N]:PolesZeros:Pole values must have Real < 0 if LAPLACE, or modulus < 1 if DIGITAL (Z-TRANSFORM).",
            restrictions=C1_C2_R1)),
        (436, Response, FirDelayCondition(
            "If Stage[N]:FIR is symmetric then Stage[N]:Decimation:Delay must equal half its length, (number of coefficients - 1)/2 input samples.",
            restrictions=C1_C2_R1)),
        (437, Response, ResponseListValuesCondition(
            "Stage[N]:ResponseList Frequency values must be positive and increasing, and Amplitude and Phase values finite with Amplitude >= 0.",
            restrictions=C1_C2_R1)),
    ]
    # fmt: on


class RuleRegistry:
    """Rules by id, grouped by the level they apply to (one of :data:`LEVELS`).

    Starts with :func:`default_rules`, less ``ignore_rules``.
    """

    def __init__(self, ignore_rules: Iterable[int] = ()) -> None:
        self.by_level: dict[type, dict[int, Rule]] = {level: {} for level in LEVELS}
        ignore = set(ignore_rules)
        for rule_id, level, condition in default_rules():
            if rule_id not in ignore:
                self.add(rule_id, condition, level)

    def add(self, rule_id: int, condition: Condition, level: type) -> Rule:
        """Register ``condition`` as rule ``rule_id`` for ``level``, replacing any rule with that id."""
        if level not in self.by_level:
            raise ValueError(f"Rules cannot apply to {level.__name__}")
        self.remove(rule_id, missing_ok=True)
        rule = Rule(rule_id, condition)
        self.by_level[level][rule_id] = rule
        return rule

    def remove(self, rule_id: int, *, missing_ok: bool = False) -> Rule | None:
        """Remove and return a rule; raise :class:`KeyError` if absent unless ``missing_ok``."""
        for rules in self.by_level.values():
            if rule_id in rules:
                return rules.pop(rule_id)
        if missing_ok:
            return None
        raise KeyError(rule_id)

    def get(self, rule_id: int) -> Rule | None:
        for rules in self.by_level.values():
            if rule_id in rules:
                return rules[rule_id]
        return None

    def __contains__(self, rule_id: object) -> bool:
        return any(rule_id in rules for rules in self.by_level.values())

    def __iter__(self) -> Iterator[Rule]:
        """Every rule, sorted by id."""
        rules = [rule for level in self.by_level.values() for rule in level.values()]
        return iter(sorted(rules, key=lambda rule: rule.id))

    def __len__(self) -> int:
        return sum(len(rules) for rules in self.by_level.values())
