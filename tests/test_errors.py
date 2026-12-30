"""The error contract: codes are stable, exit statuses are the documented ones."""

from __future__ import annotations

import json

import pytest

from leasewright.errors import (
    EXIT_NEGATIVE,
    EXIT_UNUSABLE,
    Conflict,
    EnvironmentProblem,
    LeasewrightError,
    NotFound,
    PartialResult,
    RuleViolation,
    UnusableInput,
)


def test_base_error_renders_code_and_message() -> None:
    error = LeasewrightError(code="E_X", message="broken")
    assert str(error) == "E_X: broken"
    assert error.exit_status == EXIT_UNUSABLE


def test_base_error_without_message_renders_code_only() -> None:
    assert str(LeasewrightError(code="E_X")) == "E_X"


@pytest.mark.parametrize(
    ("error", "code", "status"),
    [
        (UnusableInput("bad amount"), "E_UNUSABLE_INPUT", EXIT_UNUSABLE),
        (NotFound("lease", 12), "E_NOT_FOUND", EXIT_UNUSABLE),
        (Conflict("unit taken"), "E_CONFLICT", EXIT_UNUSABLE),
        (RuleViolation("cannot bill a draft"), "E_RULE_VIOLATION", EXIT_NEGATIVE),
        (EnvironmentProblem("database locked"), "E_ENVIRONMENT", EXIT_UNUSABLE),
    ],
)
def test_subclasses_carry_their_code_and_exit_status(
    error: LeasewrightError, code: str, status: int
) -> None:
    assert error.code == code
    assert error.exit_status == status


def test_not_found_names_the_entity_and_identifier() -> None:
    error = NotFound("unit", "A-12")
    assert "unit" in error.message
    assert "A-12" in error.message
    assert error.details == {"entity": "unit", "identifier": "A-12"}


def test_partial_result_reports_both_sides() -> None:
    error = PartialResult(
        "3 of 5 rows applied",
        applied=3,
        refused=2,
        failures=[{"row": 4, "code": "E_UNUSABLE_INPUT"}],
    )
    assert error.exit_status == EXIT_NEGATIVE
    assert error.details["applied"] == 3
    assert error.details["refused"] == 2
    assert error.details["failures"] == [{"row": 4, "code": "E_UNUSABLE_INPUT"}]


def test_payload_is_json_serialisable() -> None:
    payload = NotFound("lease", "L-9").to_payload()
    assert json.loads(json.dumps(payload))["error"]["code"] == "E_NOT_FOUND"


def test_payload_details_are_a_copy() -> None:
    error = Conflict("duplicate", unit="A-1")
    payload = error.to_payload()
    payload["error"]["details"]["unit"] = "mutated"
    assert error.details["unit"] == "A-1"
