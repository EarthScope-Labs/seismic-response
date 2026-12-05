"""Every fixture through every rule, including the unregistered ones.

Golden CSV files in ``data/golden`` record the command line output for each fixture
that has rule violations. Set ``UPDATE_GOLDEN=1`` to rewrite them.
"""

from __future__ import annotations

import io
import os

import pytest

from seismic_response.validation import SchemaValidationError, Validator, read_document
from seismic_response.validation.cli import Application, CommandLine
from seismic_response.validation.conditions import (
    AccelerometerUnitsCondition,
    DecimationAnalogFilterCondition,
    DecimationStageUnitCondition,
    LastStageUnitCondition,
    PolesZerosSequenceCondition,
)
from seismic_response.validation.model import Channel, Response
from seismic_response.validation.restrictions import C1_C2
from seismic_response.validation.rules import Violation

from .helpers import DATA

GOLDEN = DATA / "golden"
FIXTURES = sorted(p.name for p in DATA.glob("*.xml"))
UNREGISTERED = {
    322: (lambda: AccelerometerUnitsCondition("", restrictions=C1_C2), Channel),
    406: (lambda: LastStageUnitCondition(""), Response),
    417: (lambda: PolesZerosSequenceCondition("", restrictions=C1_C2), Response),
    424: (lambda: DecimationStageUnitCondition(""), Response),
    425: (lambda: DecimationAnalogFilterCondition(""), Response),
}


def _read(name):
    try:
        return read_document(DATA / name)
    except SchemaValidationError:
        return None


def _validator_with_unregistered():
    validator = Validator()
    for rule_id, (factory, level) in UNREGISTERED.items():
        validator.registry.add(rule_id, factory(), level)
    return validator


@pytest.mark.parametrize("name", FIXTURES)
def test_all_rules_run(name):
    document = _read(name)
    if document is None:
        pytest.skip("not schema valid")
    results = _validator_with_unregistered().validate(document)
    for rule_id, violations in results.items():
        for violation in violations:
            assert isinstance(violation, Violation)
            assert violation.rule_id == rule_id
            assert violation.description


@pytest.mark.parametrize("name", FIXTURES)
def test_golden_output(name):
    if _read(name) is None:
        pytest.skip("not schema valid")
    out = io.StringIO()
    Application(CommandLine(input=DATA / name)).run(out)
    text = out.getvalue()
    golden = GOLDEN / (name.removesuffix(".xml") + ".csv")
    if text.startswith("PASSED"):
        assert not golden.exists()
        return
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(text, encoding="utf-8", newline="")
    assert text == golden.read_text(encoding="utf-8")
