"""The renewal pipeline: options that need a decision, and successors that are not running.

`lease renew` creates the successor in draft, which is right: a successor is
reviewed before it bills. What was missing is the view of the whole pipeline in one
place. An option whose notice deadline is passing is a decision nobody has taken; a
renewal that was exercised whose successor is still draft is a tenant who stops being
billed the day the old term ends. Both are renewals in flight, and neither was visible
next to the other.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.domain.options import is_expiring
from leasewright.errors import UnusableInput
from leasewright.models.enums import OptionKind, OptionStatus
from leasewright.models.options import OptionRecord
from leasewright.wiring import AuditedComponent

DUE_SQL = (
    "SELECT o.*, l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code "
    "FROM lease_options o "
    "JOIN tenancies l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE o.status = ? AND ? <= l.through_date "
    "ORDER BY o.window_end, o.id"
)

PIPELINE_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "o.exercised_on, l.end_date, s.code AS successor_code, s.start_date AS successor_start, "
    "s.status AS successor_status "
    "FROM lease_options o "
    "JOIN tenancies l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "LEFT JOIN leases s ON s.unit_id = l.unit_id "
    "AND s.start_date = date(l.end_date, '+1 day') "
    "WHERE o.kind = 'renewal' AND o.status = 'exercised' "
    "AND (s.status IS NULL OR s.status = 'draft') "
    "ORDER BY l.end_date, l.code"
)


STAGE_DECIDE = "decide"
STAGE_WAITING = "waiting"
STAGE_LATE = "late"


@dataclass(frozen=True)
class DueOptionRow:
    """An open option whose notice deadline falls inside the horizon."""

    option_id: int
    lease_id: int
    lease_code: str
    tenant: str
    property_code: str
    kind: str
    decide_by: date
    days_left: int


@dataclass(frozen=True)
class PendingRenewalRow:
    lease_code: str
    tenant: str
    property_code: str
    exercised_on: date | None
    current_end: date
    successor_code: str | None
    successor_start: date | None
    successor_status: str | None
    days_until_start: int

    @property
    def is_late(self) -> bool:
        """True when the successor was due to start and is still not running."""
        return self.successor_status != "active" and self.days_until_start <= 0

    @property
    def has_no_successor(self) -> bool:
        return self.successor_code is None


@dataclass(frozen=True)
class PendingRenewalTotal:
    """One property's pending renewals: how many, and how many are already late."""

    property_code: str
    renewals: int
    late: int
    no_successor: int


@dataclass(frozen=True)
class PendingRenewalMonth:
    """One month's pending renewals: how many were due to start and how many are late."""

    month: str
    renewals: int
    late: int
    no_successor: int


@dataclass(frozen=True)
class PipelineRow:
    """One renewal in flight, at whichever stage it has reached."""

    stage: str
    lease_code: str
    tenant: str
    property_code: str
    when: date
    days: int
    detail: str


class RenewalPipelineService(AuditedComponent):
    """Two queries over the options table: one for decisions, one for successors."""

    def due(
        self,
        *,
        as_of: date,
        within_days: int,
        kind: OptionKind | None = None,
    ) -> list[DueOptionRow]:
        """Open options whose notice deadline falls inside ``within_days``, soonest first."""
        if within_days < 0:
            raise UnusableInput("the horizon must not be negative", field="within_days")
        rows = self._database.query(DUE_SQL, (OptionStatus.OPEN.value, as_of.isoformat()))
        found: list[DueOptionRow] = []
        for row in rows:
            record = OptionRecord.from_row(row)
            option = record.as_option()
            if kind is not None and option.kind is not kind:
                continue
            if not is_expiring(option, today=as_of, within_days=within_days):
                continue
            found.append(
                DueOptionRow(
                    option_id=record.id,
                    lease_id=record.lease_id,
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    kind=option.kind.value,
                    decide_by=option.notice_deadline,
                    days_left=(option.notice_deadline - as_of).days,
                )
            )
        return sorted(found, key=lambda item: (item.decide_by, item.lease_code))

    def pending(self, *, as_of: date) -> list[PendingRenewalRow]:
        rows = self._database.query(PIPELINE_SQL)
        result: list[PendingRenewalRow] = []
        for row in rows:
            start = (
                None
                if row["successor_start"] is None
                else date.fromisoformat(row["successor_start"])
            )
            result.append(
                PendingRenewalRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    exercised_on=(
                        None
                        if row["exercised_on"] is None
                        else date.fromisoformat(str(row["exercised_on"])[:10])
                    ),
                    current_end=date.fromisoformat(row["end_date"]),
                    successor_code=row["successor_code"],
                    successor_start=start,
                    successor_status=row["successor_status"],
                    days_until_start=0 if start is None else (start - as_of).days,
                )
            )
        return result

    def pipeline(self, *, as_of: date, within_days: int) -> list[PipelineRow]:
        """Every renewal in flight: decisions due first, then successors not yet running."""
        rows = [
            PipelineRow(
                stage=STAGE_DECIDE,
                lease_code=item.lease_code,
                tenant=item.tenant,
                property_code=item.property_code,
                when=item.decide_by,
                days=item.days_left,
                detail=f"{item.kind} option open; decide by {item.decide_by.isoformat()}",
            )
            for item in self.due(as_of=as_of, within_days=within_days, kind=OptionKind.RENEWAL)
        ]
        for pending in self.pending(as_of=as_of):
            if pending.successor_start is None:
                when, detail = pending.current_end, "exercised with no successor lease created"
            else:
                when = pending.successor_start
                detail = (
                    f"successor {pending.successor_code} is {pending.successor_status}"
                    f"; term ends {pending.current_end.isoformat()}"
                )
            rows.append(
                PipelineRow(
                    stage=STAGE_LATE if pending.is_late else STAGE_WAITING,
                    lease_code=pending.lease_code,
                    tenant=pending.tenant,
                    property_code=pending.property_code,
                    when=when,
                    days=pending.days_until_start,
                    detail=detail,
                )
            )
        return sorted(rows, key=lambda item: (item.when, item.lease_code))

    def pending_by_month(self, rows: list[PendingRenewalRow]) -> list[PendingRenewalMonth]:
        """The pending renewals counted by the month the successor was due to start."""
        grouped: dict[str, list[PendingRenewalRow]] = {}
        for row in rows:
            month = (
                "unscheduled"
                if row.successor_start is None
                else row.successor_start.strftime("%Y-%m")
            )
            grouped.setdefault(month, []).append(row)
        return [
            PendingRenewalMonth(
                month=month,
                renewals=len(items),
                late=sum(1 for item in items if item.is_late),
                no_successor=sum(1 for item in items if item.has_no_successor),
            )
            for month, items in sorted(grouped.items())
        ]

    def pending_by_property(self, rows: list[PendingRenewalRow]) -> list[PendingRenewalTotal]:
        """The pending renewals added up per property, which is where the activation is chased."""
        grouped: dict[str, list[PendingRenewalRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            PendingRenewalTotal(
                property_code=property_code,
                renewals=len(items),
                late=sum(1 for item in items if item.is_late),
                no_successor=sum(1 for item in items if item.has_no_successor),
            )
            for property_code, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class OptionGroup:
    """One group of due options: how many decisions and how soon the nearest one falls."""

    key: str
    options: int
    soonest_days_left: int


def group_by(rows: list[DueOptionRow], *, key: str) -> list[OptionGroup]:
    """The due options counted by one column of the row, the nearest deadline first."""
    grouped: dict[str, list[DueOptionRow]] = {}
    for row in rows:
        grouped.setdefault(getattr(row, key), []).append(row)
    return sorted(
        (
            OptionGroup(
                key=name,
                options=len(lines),
                soonest_days_left=min(line.days_left for line in lines),
            )
            for name, lines in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.key),
    )


@dataclass(frozen=True)
class StagePipeline:
    """One stage of the pipeline: how many renewals sit there and how soon the nearest is due."""

    stage: str
    renewals: int
    soonest_days: int


def by_stage(rows: list[PipelineRow]) -> list[StagePipeline]:
    """The renewals counted by the stage they have reached, the nearest deadline first."""
    grouped: dict[str, list[PipelineRow]] = {}
    for row in rows:
        grouped.setdefault(row.stage, []).append(row)
    return sorted(
        (
            StagePipeline(
                stage=stage,
                renewals=len(items),
                soonest_days=min(item.days for item in items),
            )
            for stage, items in grouped.items()
        ),
        key=lambda item: (item.soonest_days, item.stage),
    )


@dataclass(frozen=True)
class TenantRenewals:
    """One tenant's renewals in flight: how many and how soon the nearest one lands."""

    tenant: str
    renewals: int
    soonest_days: int


def by_tenant(rows: list[PipelineRow]) -> list[TenantRenewals]:
    """The renewals in flight counted per tenant, the nearest renewal first."""
    grouped: dict[str, list[PipelineRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantRenewals(
                tenant=tenant,
                renewals=len(items),
                soonest_days=min(item.days for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (item.soonest_days, item.tenant),
    )
