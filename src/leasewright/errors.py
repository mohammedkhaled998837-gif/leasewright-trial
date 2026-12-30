"""Typed failures with stable codes and the process exit-status contract.

Every refusal the tool makes is one of these classes, never a bare exception,
so the CLI can turn it into a JSON body and a documented exit status:

* ``0`` the question was answered,
* ``1`` the answer is negative or partial (a rule said no, some rows failed),
* ``2`` the input or the environment cannot be used at all.

Codes are part of the public interface: scripts key on them, so they are added
and never renamed. ``details`` carries machine-readable context for the caller
and must stay JSON-serialisable.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

EXIT_ANSWERED = 0
EXIT_NEGATIVE = 1
EXIT_UNUSABLE = 2


@dataclass(eq=False)
class LeasewrightError(Exception):
    """Base class for every failure the tool raises on purpose."""

    code: str = "E_UNKNOWN"
    message: str = ""
    exit_status: int = EXIT_UNUSABLE
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return f"{self.code}: {self.message}" if self.message else self.code

    def to_payload(self) -> dict[str, Any]:
        """Render the failure as the JSON body the CLI prints on stderr."""
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "exit_status": self.exit_status,
                "details": dict(self.details),
            }
        }


class CodedFailure(LeasewrightError):
    """Base for the failures that carry a message, a code and free-form details.

    Four exception classes were repeating the same ``__init__``; the difference
    between them is the default code, so that is the only thing a subclass states.
    """

    default_code: ClassVar[str] = "E_UNKNOWN"

    def __init__(self, message: str, *, code: str | None = None, **details: Any) -> None:
        super().__init__(
            code=code or self.default_code,
            message=message,
            exit_status=EXIT_UNUSABLE,
            details=dict(details),
        )


class UnusableInput(CodedFailure):
    """The caller's input cannot be interpreted at all."""

    default_code: ClassVar[str] = "E_UNUSABLE_INPUT"


class NotFound(UnusableInput):
    """A referenced record does not exist in this database."""

    def __init__(self, entity: str, identifier: object) -> None:
        super().__init__(
            f"no {entity} matches {identifier!r}",
            code="E_NOT_FOUND",
            entity=entity,
            identifier=str(identifier),
        )


class Conflict(UnusableInput):
    """The write would collide with an existing record or leave the data inconsistent."""

    def __init__(self, message: str, *, code: str = "E_CONFLICT", **details: Any) -> None:
        super().__init__(message, code=code, **details)


class RuleViolation(LeasewrightError):
    """The domain refused the operation; the input was readable but not allowed."""

    def __init__(self, message: str, *, code: str = "E_RULE_VIOLATION", **details: Any) -> None:
        super().__init__(
            code=code,
            message=message,
            exit_status=EXIT_NEGATIVE,
            details=dict(details),
        )


class PartialResult(LeasewrightError):
    """Some rows were applied and some were refused; the caller must see both."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "E_PARTIAL_RESULT",
        applied: int = 0,
        refused: int = 0,
        failures: list[Mapping[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            code=code,
            message=message,
            exit_status=EXIT_NEGATIVE,
            details={
                "applied": applied,
                "refused": refused,
                "failures": [dict(item) for item in (failures or [])],
            },
        )


class EnvironmentProblem(CodedFailure):
    """The database, backup or filesystem cannot be used."""

    default_code: ClassVar[str] = "E_ENVIRONMENT"
