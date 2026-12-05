"""The subset of the FDSN StationXML object model that the validation rules read.

``None`` means the element or attribute is absent. Element text is kept as written.
Separate from :mod:`seismic_response.model`, which normalizes these values for evaluation;
each channel also carries its evaluation model, which the numerical response rules read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .. import model as evaluation_model


@dataclass(eq=False)
class Units:
    name: str | None = None
    description: str | None = None


@dataclass(eq=False)
class Equipment:
    description: str | None = None


@dataclass(eq=False)
class BaseFilter:
    input_units: Units | None = None
    output_units: Units | None = None


@dataclass(eq=False)
class PoleZero:
    number: int | None = None
    real: float | None = None
    imaginary: float | None = None


@dataclass(eq=False)
class PolesZeros(BaseFilter):
    pz_transfer_function_type: str | None = None
    zeros: list[PoleZero] = field(default_factory=list)
    poles: list[PoleZero] = field(default_factory=list)


@dataclass(eq=False)
class Coefficients(BaseFilter):
    cf_transfer_function_type: str | None = None


@dataclass(eq=False)
class ResponseList(BaseFilter):
    pass


@dataclass(eq=False)
class FIR(BaseFilter):
    pass


@dataclass(eq=False)
class Polynomial(BaseFilter):
    pass


@dataclass(eq=False)
class Decimation:
    input_sample_rate: float | None = None
    factor: int | None = None


@dataclass(eq=False)
class Gain:
    value: float | None = None
    frequency: float | None = None


@dataclass(eq=False)
class Sensitivity(Gain):
    input_units: Units | None = None
    output_units: Units | None = None


@dataclass(eq=False)
class ResponseStage:
    number: int | None = None
    poles_zeros: PolesZeros | None = None
    coefficients: Coefficients | None = None
    response_list: ResponseList | None = None
    fir: FIR | None = None
    polynomial: Polynomial | None = None
    decimation: Decimation | None = None
    stage_gain: Gain | None = None


@dataclass(eq=False)
class Response:
    instrument_sensitivity: Sensitivity | None = None
    instrument_polynomial: Polynomial | None = None
    stages: list[ResponseStage] = field(default_factory=list)


@dataclass(eq=False)
class BaseNode:
    code: str | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None


@dataclass(eq=False)
class Channel(BaseNode):
    location_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    elevation: float | None = None
    azimuth: float | None = None
    dip: float | None = None
    types: list[str] = field(default_factory=list)
    sample_rate: float | None = None
    calibration_units: Units | None = None
    sensor: Equipment | None = None
    response: Response | None = None
    station: Station | None = field(default=None, repr=False)
    #: The channel in the evaluation model, or ``None`` with the reason in ``evaluation_error``.
    evaluation: evaluation_model.Channel | None = field(default=None, repr=False)
    evaluation_error: str | None = None


@dataclass(eq=False)
class Station(BaseNode):
    latitude: float | None = None
    longitude: float | None = None
    elevation: float | None = None
    channels: list[Channel] = field(default_factory=list)


@dataclass(eq=False)
class Network(BaseNode):
    stations: list[Station] = field(default_factory=list)


@dataclass(eq=False)
class FDSNStationXML:
    schema_version: str | None = None
    source: str | None = None
    networks: list[Network] = field(default_factory=list)
    #: Converted from a format other than StationXML: only response rules apply.
    response_only: bool = False
    #: Rules that do not apply to the document's format.
    skipped_rules: frozenset[int] = frozenset()
