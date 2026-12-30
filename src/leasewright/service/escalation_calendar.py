"""Every contractual rent step dated inside a window, and the rent it steps to.

A rent step is agreed years before it bites, and the office that agreed it has to be able to see the
whole portfolio's steps in one place: which lease steps up next month, from what to what, and by how
much. Each lease's schedule is derived from its base rent and its escalations, so the calendar reads
the rent either side of the step off the schedule rather than trusting a stored number.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.calendar_math import add_months
from leasewright.domain.escalations import RentStep, build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.models.enums import EscalationKind
from leasewright.models.lease import Escalation
from leasewright.money import Cents
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent

STEPPING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, l.base_rent_cents, "
    "p.code AS property_code, pt.legal_name AS tenant "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)

BASIS_POINTS = 10_000
FLAT_TERM_MONTHS = 24
HIGH = "high"
MEDIUM = "medium"


@dataclass(frozen=True)
class EscalationStep:
    """One agreed step: when it takes effect, and the rent either side of it."""

    effective_date: date
    lease_code: str
    tenant: str
    property_code: str
    kind: str
    percent_bp: int | None
    amount_cents: Cents | None
    rent_before_cents: Cents
    rent_after_cents: Cents

    @property
    def step_cents(self) -> Cents:
        """What the step adds to a month's rent, which is the number a budget is built on."""
        return self.rent_after_cents - self.rent_before_cents

    @property
    def step_bp(self) -> int:
        """The step as a share of the rent it lands on, so a percent and an amount compare."""
        if self.rent_before_cents <= 0:
            return 0
        return self.step_cents * BASIS_POINTS // self.rent_before_cents

    @property
    def is_reduction(self) -> bool:
        return self.step_cents < 0


class EscalationCalendarService(AuditedComponent):
    """The running leases, with each step they take inside the window dated and priced."""

    def rows(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[EscalationStep]:
        readings = CpiStore(self._database, self._audit).readings()
        escalations = EscalationStore(self._database, self._audit)
        found: list[EscalationStep] = []
        for lease in self._database.query(
            STEPPING_SQL,
            (to_date.isoformat(), from_date.isoformat(), property_code, property_code),
        ):
            lease_id = int(lease["lease_id"])
            term_end = None if lease["end_date"] is None else date.fromisoformat(lease["end_date"])
            agreed = escalations.all(lease_id)
            schedule = build_schedule(
                lease_code=lease["lease_code"],
                start_date=date.fromisoformat(lease["start_date"]),
                base_rent_cents=int(lease["base_rent_cents"]),
                escalations=agreed,
                term_end=term_end,
                cpi_readings=readings,
            )
            for escalation in agreed:
                if not from_date <= escalation.effective_date <= to_date:
                    continue
                if term_end is not None and escalation.effective_date > term_end:
                    continue
                found.append(
                    EscalationStep(
                        effective_date=escalation.effective_date,
                        lease_code=lease["lease_code"],
                        tenant=lease["tenant"],
                        property_code=lease["property_code"],
                        kind=escalation.kind.value,
                        percent_bp=escalation.percent_bp,
                        amount_cents=escalation.amount_cents,
                        rent_before_cents=_rent_before(schedule, escalation.effective_date),
                        rent_after_cents=_rent_after(schedule, escalation.effective_date),
                    )
                )
        return sorted(found, key=lambda step: (step.effective_date, step.lease_code))

    def totals(self, rows: list[EscalationStep]) -> tuple[int, Cents, int]:
        """How many steps, what they add to a month's rent, and how many go the wrong way."""
        return (
            len(rows),
            sum(step.step_cents for step in rows),
            sum(1 for step in rows if step.is_reduction),
        )


def _rent_before(schedule: Sequence[RentStep], day: date) -> Cents:
    """The rent the day before the step, or the rent on the step if it opens the term."""
    try:
        return rent_on(schedule, day - timedelta(days=1))
    except RuleViolation:
        return rent_on(schedule, day)


def _rent_after(schedule: Sequence[RentStep], day: date) -> Cents:
    """The rent from the step onward; a step past the term end lands on no rent at all."""
    try:
        return rent_on(schedule, day)
    except RuleViolation:
        return 0


@dataclass(frozen=True)
class StepFindingTotal:
    """The step findings of one property: how many, and how many stop the rent being priced."""

    property_code: str
    findings: int
    high: int


@dataclass(frozen=True)
class StepFindingCode:
    """One kind of step finding: how often it happens and how often it stops the rent."""

    code: str
    findings: int
    high: int


@dataclass(frozen=True)
class StepFinding:
    """One problem with a lease's rent steps, stated so it can be checked without rebuilding it."""

    code: str
    severity: str
    lease_code: str
    tenant: str
    property_code: str
    detail: str

    @property
    def is_high(self) -> bool:
        return self.severity == HIGH


class StepAuditService(AuditedComponent):
    """The rent steps read against the term they sit in, and against the index they depend on.

    A step that cannot be scheduled is worse than a missing one: every report that prices the lease
    falls back to the base rent, so the office bills a rent it did not agree. That is why the audit
    tries the schedule and reports what refused it, instead of checking each rule by hand.
    """

    def findings(self, *, as_of: date, property_code: str | None = None) -> list[StepFinding]:
        readings = CpiStore(self._database, self._audit).readings()
        escalations = EscalationStore(self._database, self._audit)
        found: list[StepFinding] = []
        for lease in self._database.query(
            STEPPING_SQL,
            (as_of.isoformat(), as_of.isoformat(), property_code, property_code),
        ):
            lease_id = int(lease["lease_id"])
            start = date.fromisoformat(lease["start_date"])
            term_end = None if lease["end_date"] is None else date.fromisoformat(lease["end_date"])
            agreed = escalations.all(lease_id)
            found.extend(self._lease_findings(lease, start, term_end, agreed, readings))
            try:
                build_schedule(
                    lease_code=lease["lease_code"],
                    start_date=start,
                    base_rent_cents=int(lease["base_rent_cents"]),
                    escalations=agreed,
                    term_end=term_end,
                    cpi_readings=readings,
                )
            except RuleViolation as failure:
                found.append(
                    _step_finding(
                        lease,
                        code="unbuildable-schedule",
                        severity=HIGH,
                        detail=(
                            f"the rent schedule cannot be built ({failure}), so every report"
                            " prices this lease at its base rent"
                        ),
                    )
                )
        return sorted(found, key=lambda item: (not item.is_high, item.lease_code, item.code))

    def _lease_findings(
        self,
        lease: sqlite3.Row,
        start: date,
        term_end: date | None,
        agreed: list[Escalation],
        readings: dict[date, int],
    ) -> list[StepFinding]:
        """The problems that can be named without building the schedule."""
        found: list[StepFinding] = []
        for step in agreed:
            if term_end is not None and step.effective_date > term_end:
                found.append(
                    _step_finding(
                        lease,
                        code="step-past-term",
                        severity=HIGH,
                        detail=(
                            f"a step is dated {step.effective_date}, after the term ends on"
                            f" {term_end}, so it can never be billed"
                        ),
                    )
                )
            if step.kind is EscalationKind.CPI and step.effective_date not in readings:
                found.append(
                    _step_finding(
                        lease,
                        code="cpi-without-reading",
                        severity=HIGH,
                        detail=(
                            f"a CPI step on {step.effective_date} has no index reading recorded,"
                            " so the rent from that date cannot be worked out"
                        ),
                    )
                )
            if _is_reduction(step) and not step.note:
                found.append(
                    _step_finding(
                        lease,
                        code="reduction-without-note",
                        severity=MEDIUM,
                        detail=(
                            f"the step on {step.effective_date} lowers the rent and gives no"
                            " reason, which is the first thing an auditor asks about"
                        ),
                    )
                )
        if not agreed and term_end is not None and term_end >= add_months(start, FLAT_TERM_MONTHS):
            found.append(
                _step_finding(
                    lease,
                    code="flat-multi-year-term",
                    severity=MEDIUM,
                    detail=(
                        f"the term runs to {term_end} with no rent step at all, which is"
                        " either an agreed flat rent or a step nobody entered"
                    ),
                )
            )
        return found

    def totals(self, findings: list[StepFinding]) -> tuple[int, int]:
        """How many findings, and how many mean the lease cannot be priced from its steps."""
        return len(findings), sum(1 for finding in findings if finding.is_high)

    def by_property(self, findings: list[StepFinding]) -> list[StepFindingTotal]:
        """The findings counted per property, with the ones that stop billing named apart."""
        grouped: dict[str, list[StepFinding]] = {}
        for finding in findings:
            grouped.setdefault(finding.property_code, []).append(finding)
        return [
            StepFindingTotal(
                property_code=property_code,
                findings=len(items),
                high=sum(1 for item in items if item.is_high),
            )
            for property_code, items in sorted(grouped.items())
        ]

    def by_code(self, findings: list[StepFinding]) -> list[StepFindingCode]:
        """The findings counted by kind, worst first, so the fix order is the code order."""
        grouped: dict[str, list[StepFinding]] = {}
        for finding in findings:
            grouped.setdefault(finding.code, []).append(finding)
        return sorted(
            (
                StepFindingCode(
                    code=code,
                    findings=len(items),
                    high=sum(1 for item in items if item.is_high),
                )
                for code, items in grouped.items()
            ),
            key=lambda item: (-item.high, -item.findings, item.code),
        )


from leasewright.service.step_rules import _is_reduction, _step_finding  # noqa: E402
from leasewright.service.step_totals import PropertySteps, steps_by_property  # noqa: E402

__all__ = [
    "Escalation",
    "EscalationStep",
    "PropertySteps",
    "StepAuditService",
    "StepFinding",
    "StepFindingCode",
    "StepFindingTotal",
    "steps_by_property",
]


@dataclass(frozen=True)
class TenantSteps:
    """One tenant's steps: how many, and what they add to a month's rent together."""

    tenant: str
    steps: int
    step_cents: Cents


def by_tenant(rows: list[EscalationStep]) -> list[TenantSteps]:
    """The rent steps added up per tenant, the largest step first."""
    grouped: dict[str, list[EscalationStep]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantSteps(
                tenant=tenant,
                steps=len(items),
                step_cents=sum(item.rent_after_cents - item.rent_before_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.step_cents, item.tenant),
    )


@dataclass(frozen=True)
class YearSteps:
    """One year's steps: how many, and what they add to a month's rent across the year."""

    year: str
    steps: int
    step_cents: Cents


def by_year(rows: list[EscalationStep]) -> list[YearSteps]:
    """The rent steps added up per year they take effect in, the earliest year first."""
    grouped: dict[str, list[EscalationStep]] = {}
    for row in rows:
        grouped.setdefault(row.effective_date.strftime("%Y"), []).append(row)
    return [
        YearSteps(
            year=year,
            steps=len(items),
            step_cents=sum(item.rent_after_cents - item.rent_before_cents for item in items),
        )
        for year, items in sorted(grouped.items())
    ]
