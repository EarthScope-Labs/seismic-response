from __future__ import annotations

from seismic_response.validation.model import Channel, Polynomial, Response, ResponseStage
from seismic_response.validation.restrictions import (
    C1_C2,
    C1_C2_R1,
    has_polynomial,
    is_health_channel,
    is_soh_channel,
)


def test_soh_channel():
    assert is_soh_channel(Channel(code="LOG"))
    assert is_soh_channel(Channel(code="VM1"))
    assert not is_soh_channel(Channel(code="BHZ"))
    assert not is_soh_channel(Channel())


def test_health_channel():
    assert is_health_channel(Channel(types=["CONTINUOUS", "health"]))
    assert is_health_channel(Channel(types=["FLAG"]))
    assert is_health_channel(Channel(types=["Maintenance"]))
    assert not is_health_channel(Channel(types=["CONTINUOUS"]))
    assert not is_health_channel(Channel())


def test_has_polynomial():
    assert has_polynomial(Channel(response=Response(instrument_polynomial=Polynomial())))
    stages = [ResponseStage(number=1), ResponseStage(number=2, polynomial=Polynomial())]
    assert has_polynomial(Channel(response=Response(stages=stages)))
    assert not has_polynomial(Channel(response=Response(stages=[ResponseStage(number=1)])))
    assert not has_polynomial(Channel())


def test_restriction_sets():
    assert (is_soh_channel, is_health_channel) == C1_C2
    assert (*C1_C2, has_polynomial) == C1_C2_R1
