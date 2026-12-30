"""One credit line per tenant, built from the four reports that already answer parts of it.

Arrears say what is owed, the payment behaviour says how late the money usually arrives, the
exposure says what the deposit and the guarantee do not cover and the coverage says how many months
of rent stand behind each lease. Each is a separate report and a credit meeting reads all four; this
merges them on the tenant and names the tenants where more than one of them is bad, which is the
distinction a single report cannot make.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.arrears import ArrearsService
from leasewright.service.coverage import CoverageService
from leasewright.service.exposure import ExposureService
from leasewright.service.payment_behaviour import PaymentBehaviourService
from leasewright.wiring import AuditedComponent

LATE_DAYS_THRESHOLD = 15
THIN_COVER_MONTHS_BP = 20_000
WATCH = "watch"
CLEAR = "clear"


@dataclass(frozen=True)
class ScorecardRow:
    """One tenant across the four views, with the count of them that are a problem."""

    tenant: str
    property_code: str
    outstanding_cents: Cents
    average_days_late: int
    uncovered_cents: Cents
    thinnest_cover_months_bp: int
    concerns: int

    @property
    def state(self) -> str:
        return WATCH if self.concerns > 0 else CLEAR


@dataclass(frozen=True)
class PropertyScorecard:
    """One property's tenants read together: how many are on watch and what they owe."""

    property_code: str
    tenants: int
    watching: int
    outstanding_cents: Cents
    uncovered_cents: Cents


class ScorecardService(AuditedComponent):
    """The four services called once each and merged on the tenant, never re-derived here."""

    def rows(
        self,
        *,
        as_of: date,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[ScorecardRow]:
        arrears = ArrearsService(self._database, self._audit).by_lease(
            as_of=as_of, property_code=property_code
        )
        behaviour = PaymentBehaviourService(self._database, self._audit).rows(
            from_date=from_date, to_date=to_date, property_code=property_code
        )
        exposure = ExposureService(self._database, self._audit).exposure(
            as_of=as_of, property_code=property_code
        )
        coverage = CoverageService(self._database, self._audit).rows(
            as_of=as_of, property_code=property_code
        )
        merged: dict[tuple[str, str], dict[str, int]] = {}

        def entry(tenant: str, property_code_value: str) -> dict[str, int]:
            return merged.setdefault(
                (tenant, property_code_value),
                {"outstanding": 0, "late": 0, "uncovered": 0, "cover": 0, "seen_cover": 0},
            )

        for arrears_row in arrears:
            entry(arrears_row.tenant, arrears_row.property_code)["outstanding"] += (
                arrears_row.outstanding_cents
            )
        for behaviour_row in behaviour:
            bucket = entry(behaviour_row.tenant, behaviour_row.property_code)
            bucket["late"] = max(bucket["late"], behaviour_row.average_days_late)
        for exposure_row in exposure:
            entry(exposure_row.tenant, exposure_row.property_code)["uncovered"] += (
                exposure_row.uncovered_cents
            )
        for coverage_row in coverage:
            covered = entry(coverage_row.tenant, coverage_row.property_code)
            if covered["seen_cover"] == 0 or coverage_row.cover_months_bp < covered["cover"]:
                covered["cover"] = coverage_row.cover_months_bp
            covered["seen_cover"] = 1
        rows: list[ScorecardRow] = []
        for (tenant, property_code_value), values in sorted(merged.items()):
            concerns = sum(
                1
                for problem in (
                    values["outstanding"] > 0,
                    values["late"] > LATE_DAYS_THRESHOLD,
                    values["uncovered"] > 0,
                    values["seen_cover"] == 1 and values["cover"] < THIN_COVER_MONTHS_BP,
                )
                if problem
            )
            rows.append(
                ScorecardRow(
                    tenant=tenant,
                    property_code=property_code_value,
                    outstanding_cents=values["outstanding"],
                    average_days_late=values["late"],
                    uncovered_cents=values["uncovered"],
                    thinnest_cover_months_bp=values["cover"],
                    concerns=concerns,
                )
            )
        return sorted(rows, key=lambda row: (-row.concerns, -row.outstanding_cents, row.tenant))

    def by_property(self, rows: list[ScorecardRow]) -> list[PropertyScorecard]:
        """The scorecard added up per property, which is the list a manager is measured on."""
        grouped: dict[str, list[ScorecardRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            PropertyScorecard(
                property_code=property_code,
                tenants=len(items),
                watching=sum(1 for item in items if item.concerns > 0),
                outstanding_cents=sum(item.outstanding_cents for item in items),
                uncovered_cents=sum(item.uncovered_cents for item in items),
            )
            for property_code, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class StateScorecard:
    """One state of the card: how many tenants sit there and what they owe between them."""

    state: str
    tenants: int
    outstanding_cents: Cents
    uncovered_cents: Cents


def by_state(rows: list[ScorecardRow]) -> list[StateScorecard]:
    """The card read by state, so the tenants on watch are separated from the clear ones."""
    grouped: dict[str, list[ScorecardRow]] = {}
    for row in rows:
        grouped.setdefault(row.state, []).append(row)
    return [
        StateScorecard(
            state=state,
            tenants=len(items),
            outstanding_cents=sum(item.outstanding_cents for item in items),
            uncovered_cents=sum(item.uncovered_cents for item in items),
        )
        for state, items in sorted(grouped.items())
    ]


@dataclass(frozen=True)
class ConcernsGroup:
    """One count of concerns: how many tenants carry it and what they owe between them."""

    concerns: int
    tenants: int
    outstanding_cents: Cents
    uncovered_cents: Cents


def by_concerns(rows: list[ScorecardRow]) -> list[ConcernsGroup]:
    """The card added up by how many views flag a tenant, the clean tenants first."""
    grouped: dict[int, list[ScorecardRow]] = {}
    for row in rows:
        grouped.setdefault(row.concerns, []).append(row)
    return [
        ConcernsGroup(
            concerns=concerns,
            tenants=len(items),
            outstanding_cents=sum(item.outstanding_cents for item in items),
            uncovered_cents=sum(item.uncovered_cents for item in items),
        )
        for concerns, items in sorted(grouped.items())
    ]
