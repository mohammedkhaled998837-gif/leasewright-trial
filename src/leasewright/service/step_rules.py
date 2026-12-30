"""The two rules a rent step is read by: is it a reduction, and how is it stated."""

from __future__ import annotations

import sqlite3

from leasewright.service.escalation_calendar import Escalation, StepFinding


def _is_reduction(step: Escalation) -> bool:
    """A step that takes rent away, whichever way it was agreed."""
    if step.percent_bp is not None and step.percent_bp < 0:
        return True
    return step.amount_cents is not None and step.amount_cents < 0


def _step_finding(lease: sqlite3.Row, *, code: str, severity: str, detail: str) -> StepFinding:
    return StepFinding(
        code=code,
        severity=severity,
        lease_code=lease["lease_code"],
        tenant=lease["tenant"],
        property_code=lease["property_code"],
        detail=detail,
    )


__all__ = ["_is_reduction", "_step_finding"]
