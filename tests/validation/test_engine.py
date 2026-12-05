"""RuleEngineServiceTest port, plus validator traversal and registry behavior."""

from __future__ import annotations

import pytest

from seismic_response.validation import (
    Rule,
    RuleRegistry,
    SchemaValidationError,
    Severity,
    Validator,
    validate,
)
from seismic_response.validation.conditions import CodeCondition, StartTimeCondition
from seismic_response.validation.engine import is_empty, is_special
from seismic_response.validation.model import Channel, Network, Response, Sensitivity, Station
from seismic_response.validation.registry import ADDED_RULES

from .helpers import data, load


@pytest.fixture
def validator():
    return Validator()


@pytest.mark.parametrize(
    ("fixture", "rule_id", "count"),
    [
        ("F1_101.xml", 101, 1),
        ("F1_110.xml", 110, 1),
        ("F1_111.xml", 111, 1),
        ("F1_112.xml", 112, 1),
        ("F1_201.xml", 201, 1),
        ("F1_210.xml", 210, 1),
        ("F1_211.xml", 211, 1),
        ("F1_212.xml", 212, 4),
        ("F1_222.xml", 222, 1),
        ("F1_223.xml", 223, 1),
        ("F1_304.xml", 304, 1),
        ("F1_320.xml", 320, 1),
        ("F1_321.xml", 321, 2),
        ("F1_402.xml", 402, 22),
        ("F1_405.xml", 405, 1),
        ("F1_410.xml", 410, 1),
        ("F2_410.xml", 410, 1),
        ("F1_412.xml", 412, 1),
        ("F1_413.xml", 413, 1),
        ("F1_414.xml", 414, 2),
        ("F1_421.xml", 421, 1),
        ("F1_422.xml", 422, 1),
    ],
)
def test_rule_violation_count(validator, fixture, rule_id, count):
    violations = validator.validate(load(fixture))[rule_id]
    assert len(violations) == count
    assert all(v.rule_id == rule_id for v in violations)


def test_rule_411_result_rules(validator):
    assert len(validator.validate(load("F1_411.xml"))) == 2


def test_pass_has_only_warnings(validator):
    results = validator.validate(load("pass.xml"))
    violations = [v for vs in results.values() for v in vs]
    assert violations
    assert all(v.severity is Severity.WARNING for v in violations)
    assert Validator(ignore_warnings=True).validate(load("pass.xml")) == {}


def test_schema_failure_raises():
    with pytest.raises(SchemaValidationError):
        load("xmlVSxsd.xml")


def test_ignore_rules():
    assert 412 not in Validator(ignore_rules=[412]).validate(load("F1_412.xml"))


def test_violations_carry_nodes(validator):
    violation = validator.validate(load("F1_412.xml"))[412][0]
    assert violation.is_error
    assert violation.network.code == "XX"
    assert violation.station.code == "TPASS"
    assert violation.channel.code == "BDF"


def test_station_rule_violations_have_no_channel(validator):
    violations = validator.validate(load("F1_212.xml"))[212]
    assert all(v.is_error for v in violations)
    assert all(v.station is not None and v.channel is None for v in violations)


@pytest.mark.parametrize(
    ("code", "special"),
    [("ACE", True), ("LOG", True), ("SOH", True), ("BHZ", False), (None, False)],
)
def test_is_special(code, special):
    assert is_special(Channel(code=code)) is special


def test_special_channels_are_skipped(validator):
    document = load("F1_412.xml")
    document.networks[0].stations[0].channels[0].code = "SOH"
    assert 412 not in validator.validate(document)


def test_is_empty():
    assert is_empty(None)
    assert is_empty(Response())
    assert not is_empty(Response(instrument_sensitivity=Sensitivity(value=1.0)))


def test_add_and_remove_rule(validator):
    rule = validator.registry.add(901, CodeCondition("Network code must be XX", pattern="XX"), Network)
    assert rule.description == "Network code must be XX"
    assert validator.registry.get(901) is rule
    assert 901 in validator.registry
    assert 901 in validator.validate(load("F1_101.xml"))
    assert validator.registry.remove(901) is rule
    assert validator.registry.get(901) is None
    assert 901 not in validator.registry


def test_registry_levels():
    registry = RuleRegistry()
    registry.add(902, StartTimeCondition(""), Station)
    registry.add(903, StartTimeCondition(""), Channel)
    registry.add(904, StartTimeCondition(""), Response)
    assert 902 in registry.by_level[Station]
    assert 903 in registry.by_level[Channel]
    assert 904 in registry.by_level[Response]
    registry.add(902, StartTimeCondition(""), Network)
    assert 902 in registry.by_level[Network]
    assert 902 not in registry.by_level[Station]
    with pytest.raises(ValueError):
        registry.add(905, StartTimeCondition(""), str)
    with pytest.raises(KeyError):
        registry.remove(999)
    assert registry.remove(999, missing_ok=True) is None


def test_registered_rule_ids():
    registry = RuleRegistry()
    ids = [rule.id for rule in registry]
    assert ids == sorted(ids)
    assert len(registry) == len(ids)
    assert set(ids) == {101, 110, 111, 112, 201, 210, 211, 212, 222, 223, 301, 302, 303, 304,
                        305, 310, 320, 321, 332, 333, 334, 401, 402, 403, 404, 405, 410, 411,
                        412, 413, 414, 415, 416, 420, 421, 422, 423} | ADDED_RULES  # fmt: skip
    assert ADDED_RULES == set(range(430, 438))


def test_ignored_rules_are_not_registered():
    registry = RuleRegistry([101, 412])
    assert 101 not in registry
    assert 412 not in registry


def test_rule():
    condition = StartTimeCondition("d")
    rule = Rule(1, condition)
    assert rule.description == "d"
    assert rule == Rule(1, condition)
    assert hash(rule) == hash(Rule(1, condition))
    with pytest.raises(AttributeError):
        rule.id = 2


def test_validate_api():
    assert 412 in validate(data("F1_412.xml"))
    assert 412 in validate(str(data("F1_412.xml")))
    assert 412 in validate(data("F1_412.xml").read_bytes())
    with open(data("F1_412.xml"), "rb") as f:
        assert 412 in validate(f)
    assert 412 in validate(load("F1_412.xml"))
    assert validate(data("pass.xml"), ignore_warnings=True) == {}
    assert 412 not in validate(data("F1_412.xml"), ignore_rules=[412])
