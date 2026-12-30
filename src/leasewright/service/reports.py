"""Read-only reports over the whole portfolio.

Each report is one set-based query plus, where a derived amount is needed, a
single follow-up query for every lease at once. No report loops a query per
row: a rent roll for two hundred units must not become two hundred round trips.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.audit import AuditEntry, AuditTrail
from leasewright.db.connection import Database
from leasewright.domain.escalations import RentStep, build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.models.lease import Escalation
from leasewright.money import Cents, apply_ratio
from leasewright.service.portfolio_reports import ConcessionRow, DepositLiabilityRow  # noqa: F401
from leasewright.service.totals import sum_by
from leasewright.service.vacancy import VacantUnit
from leasewright.service.write_off import WriteOffReport, WriteOffService
from leasewright.store.cpi import CpiStore
from leasewright.wiring import AuditedComponent

AGING_BUCKETS = ((0, "current"), (30, "1-30"), (60, "31-60"), (90, "61-90"), (None, "90+"))

OLD_DEBT_DAYS = 90


@dataclass(frozen=True)
class RentRollRow:
    property_code: str
    unit_code: str
    lease_code: str
    tenant: str
    area_milli_sqm: int
    rent_cents: Cents
    deposit_cents: Cents
    start_date: date
    end_date: date | None
    status: str


@dataclass(frozen=True)
class RentRollTotal:
    """One line of the roll added up per property, with the empty units beside the let ones."""

    property_code: str
    let_units: int
    vacant_units: int
    rent_cents: Cents
    lost_rent_cents: Cents


@dataclass(frozen=True)
class AgingRow:
    lease_code: str
    tenant: str
    invoice_number: str
    due_date: date
    days_late: int
    bucket: str
    outstanding_cents: Cents


@dataclass(frozen=True)
class TenantAging:
    """One tenant's open money: how many invoices and how much of it is past its bucket."""

    tenant: str
    invoices: int
    oldest_days: int
    outstanding_cents: Cents


@dataclass(frozen=True)
class BucketAging:
    """One bucket of the ladder: how many invoices sit in it and what they still owe."""

    bucket: str
    invoices: int
    leases: int
    outstanding_cents: Cents


def aging_by_bucket(rows: list[AgingRow]) -> list[BucketAging]:
    """The ladder one rung per line, youngest first, which is how the desk reads it."""
    order = {label: position for position, (_, label) in enumerate(AGING_BUCKETS)}
    grouped: dict[str, list[AgingRow]] = {}
    for row in rows:
        grouped.setdefault(row.bucket, []).append(row)
    found = [
        BucketAging(
            bucket=bucket,
            invoices=len(lines),
            leases=len({line.lease_code for line in lines}),
            outstanding_cents=sum(line.outstanding_cents for line in lines),
        )
        for bucket, lines in grouped.items()
    ]
    return sorted(found, key=lambda item: order.get(item.bucket, len(order)))


@dataclass(frozen=True)
class PropertyAging:
    """One property's open money: how many invoices are unpaid and how old the oldest one is."""

    property_code: str
    invoices: int
    leases: int
    outstanding_cents: Cents
    oldest_days_late: int
    over_ninety_cents: Cents


@dataclass(frozen=True)
class OccupancyRow:
    property_code: str
    units: int
    occupied_units: int
    area_milli_sqm: int
    occupied_area_milli_sqm: int
    contracted_rent_cents: Cents
    market_rent_cents: Cents
    unit_occupancy_bp: int
    area_occupancy_bp: int
    vacant_area_milli_sqm: int
    rent_gap_cents: Cents
    rent_per_sqm_cents: Cents


@dataclass(frozen=True)
class ForecastRow:
    lease_code: str
    tenant: str
    effective_date: date
    kind: str
    current_rent_cents: Cents
    new_rent_cents: Cents


@dataclass(frozen=True)
class ForecastMonth:
    """One month of rent changes: how many land and what they add a month."""

    month: str
    changes: int
    added_cents: Cents


def forecast_by_month(rows: list[ForecastRow]) -> list[ForecastMonth]:
    """The rent changes per month they take effect in, earliest month first."""
    grouped: dict[str, list[ForecastRow]] = {}
    for row in rows:
        grouped.setdefault(row.effective_date.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            ForecastMonth(
                month=month,
                changes=len(items),
                added_cents=sum(item.new_rent_cents - item.current_rent_cents for item in items),
            )
            for month, items in grouped.items()
        ),
        key=lambda item: item.month,
    )


def bucket_for(days_late: int) -> str:
    """Map days past due onto the report's buckets, oldest bucket last."""
    if days_late <= 0:
        return "current"
    for limit, label in AGING_BUCKETS[1:]:
        if limit is None or days_late <= limit:
            return label
    return "90+"


class ReportService(AuditedComponent):
    def __init__(self, database: Database, audit: AuditTrail) -> None:
        super().__init__(database, audit)

    def rent_roll(self, *, as_of: date, property_code: str | None = None) -> list[RentRollRow]:
        """Running leases with the rent in force on ``as_of``."""
        rows = self._database.query(
            "SELECT p.code AS property_code, u.code AS unit_code, l.code AS lease_code, "
            "pt.legal_name AS tenant, u.area_milli_sqm, l.base_rent_cents, l.deposit_cents, "
            "l.start_date, l.end_date, l.status, l.id AS lease_id, l.proration_basis "
            "FROM leases l JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "JOIN parties pt ON pt.id = l.party_id "
            "WHERE l.status IN ('active', 'holdover') AND (? IS NULL OR p.code = ?) "
            "AND l.start_date <= ? AND (l.end_date IS NULL OR l.end_date >= ?) "
            "ORDER BY p.code, u.code",
            (property_code, property_code, as_of.isoformat(), as_of.isoformat()),
        )
        if not rows:
            return []
        schedules = self._schedules_for([row["lease_id"] for row in rows])
        result: list[RentRollRow] = []
        for row in rows:
            # The query already restricted the roll to leases in force on the
            # report date, so the schedule always has a step covering it.
            rent = rent_on(schedules[row["lease_id"]], as_of)
            result.append(
                RentRollRow(
                    property_code=row["property_code"],
                    unit_code=row["unit_code"],
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    area_milli_sqm=row["area_milli_sqm"],
                    rent_cents=rent,
                    deposit_cents=row["deposit_cents"],
                    start_date=date.fromisoformat(row["start_date"]),
                    end_date=None
                    if row["end_date"] is None
                    else date.fromisoformat(row["end_date"]),
                    status=row["status"],
                )
            )
        return result

    def _schedules_for(self, lease_ids: list[int]) -> dict[int, list[RentStep]]:
        """Build every lease's rent schedule from one query for all of them."""
        placeholders = ",".join("?" for _ in lease_ids)
        # The placeholders carry the values; only the placeholder count is built
        # here, so nothing from outside can reach the statement text.
        lease_rows = self._database.query(
            f"SELECT id, code, start_date, end_date, base_rent_cents FROM leases "  # noqa: S608
            f"WHERE id IN ({placeholders})",
            lease_ids,
        )
        escalation_rows = self._database.query(
            "SELECT * FROM lease_escalations WHERE lease_id IN "  # noqa: S608
            f"({placeholders}) ORDER BY effective_date",
            lease_ids,
        )
        grouped: dict[int, list[Escalation]] = {lease_id: [] for lease_id in lease_ids}
        for row in escalation_rows:
            grouped[row["lease_id"]].append(Escalation.from_row(row))
        schedules: dict[int, list[RentStep]] = {}
        for row in lease_rows:
            schedules[row["id"]] = build_schedule(
                lease_code=row["code"],
                start_date=date.fromisoformat(row["start_date"]),
                base_rent_cents=row["base_rent_cents"],
                escalations=grouped[row["id"]],
                term_end=None if row["end_date"] is None else date.fromisoformat(row["end_date"]),
                cpi_readings=CpiStore(self._database, self._audit).readings(),
            )
        return schedules

    def aging(
        self, *, as_of: date, lease_code: str | None = None, bucket: str | None = None
    ) -> list[AgingRow]:
        """Open invoices with what is still owed, bucketed by days past due.

        A bucket is a question the collections desk asks one at a time ("what is over ninety
        days"), so the filter is applied to the rows after the day count decides the bucket,
        which is the only place the bucket exists.
        """
        rows = self._database.query(
            "SELECT l.code AS lease_code, pt.legal_name AS tenant, b.number, b.due_date, "
            "b.outstanding_cents AS outstanding "
            "FROM invoice_balances b JOIN leases l ON l.id = b.lease_id "
            "JOIN parties pt ON pt.id = l.party_id "
            "WHERE b.status IN ('issued', 'part_paid') AND (? IS NULL OR l.code = ?) "
            "AND b.outstanding_cents > 0 "
            "ORDER BY b.due_date, b.number",
            (lease_code, lease_code),
        )
        result: list[AgingRow] = []
        for row in rows:
            due = date.fromisoformat(row["due_date"])
            days_late = (as_of - due).days
            result.append(
                AgingRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    invoice_number=row["number"],
                    due_date=due,
                    days_late=days_late,
                    bucket=bucket_for(days_late),
                    outstanding_cents=int(row["outstanding"]),
                )
            )
        return [row for row in result if bucket is None or row.bucket == bucket]

    def aging_by_property(self, *, as_of: date, bucket: str | None = None) -> list[PropertyAging]:
        """The same open invoices, added up per property, oldest money first.

        The bucket is decided per invoice by the day count, so a bucket filter cannot move into the
        query without moving the rule; the sum is taken here instead.
        """
        rows = self._database.query(
            "SELECT p.code AS property_code, l.code AS lease_code, b.number, b.due_date, "
            "b.outstanding_cents AS outstanding "
            "FROM invoice_balances b JOIN leases l ON l.id = b.lease_id "
            "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
            "WHERE b.status IN ('issued', 'part_paid') AND b.outstanding_cents > 0 "
            "ORDER BY b.due_date, b.number",
            (),
        )
        grouped: dict[str, list[tuple[str, int, int]]] = {}
        for row in rows:
            days_late = (as_of - date.fromisoformat(row["due_date"])).days
            if bucket is not None and bucket_for(days_late) != bucket:
                continue
            grouped.setdefault(row["property_code"], []).append(
                (row["lease_code"], days_late, int(row["outstanding"]))
            )
        return sorted(
            (
                PropertyAging(
                    property_code=property_code,
                    invoices=len(lines),
                    leases=len({line[0] for line in lines}),
                    outstanding_cents=sum(line[2] for line in lines),
                    oldest_days_late=max(line[1] for line in lines),
                    over_ninety_cents=sum(line[2] for line in lines if line[1] > OLD_DEBT_DAYS),
                )
                for property_code, lines in grouped.items()
            ),
            key=lambda item: (-item.outstanding_cents, item.property_code),
        )

    def bad_debt(self, *, start: date, end: date) -> WriteOffReport:
        """What was written off and what came back in a window, and the net loss."""
        return WriteOffService(self._database, self._audit).report(start=start, end=end)

    def occupancy(self, *, as_of: date, property_code: str | None = None) -> list[OccupancyRow]:
        """Per property: units, let units, area and the rent they carry."""
        rows = self._database.query(
            "SELECT p.code AS property_code, count(u.id) AS units, "
            "COALESCE(sum(u.area_milli_sqm), 0) AS area, "
            "COALESCE(sum(u.market_rent_cents), 0) AS market_rent, "
            "(SELECT count(DISTINCT u2.id) FROM units u2 JOIN leases l2 ON l2.unit_id = u2.id "
            " WHERE u2.property_id = p.id AND l2.status IN ('active', 'holdover') "
            " AND l2.start_date <= ? AND (l2.end_date IS NULL OR l2.end_date >= ?)) "
            " AS occupied_units, "
            "(SELECT COALESCE(sum(u3.area_milli_sqm), 0) FROM units u3 "
            " WHERE u3.id IN (SELECT l3.unit_id FROM leases l3 WHERE l3.status IN "
            " ('active', 'holdover') AND l3.start_date <= ? "
            " AND (l3.end_date IS NULL OR l3.end_date >= ?)) "
            " AND u3.property_id = p.id) AS occupied_area, "
            "(SELECT COALESCE(sum(l4.base_rent_cents), 0) FROM leases l4 "
            " JOIN units u4 ON u4.id = l4.unit_id WHERE u4.property_id = p.id "
            " AND l4.status IN ('active', 'holdover') AND l4.start_date <= ? "
            " AND (l4.end_date IS NULL OR l4.end_date >= ?)) AS contracted_rent "
            "FROM properties p LEFT JOIN units u ON u.property_id = p.id "
            "WHERE (? IS NULL OR p.code = ?) "
            "GROUP BY p.id, p.code ORDER BY p.code",
            (
                as_of.isoformat(),
                as_of.isoformat(),
                as_of.isoformat(),
                as_of.isoformat(),
                as_of.isoformat(),
                as_of.isoformat(),
                property_code,
                property_code,
            ),
        )
        return [
            OccupancyRow(
                property_code=row["property_code"],
                units=int(row["units"]),
                occupied_units=int(row["occupied_units"]),
                area_milli_sqm=int(row["area"]),
                occupied_area_milli_sqm=int(row["occupied_area"]),
                contracted_rent_cents=int(row["contracted_rent"]),
                market_rent_cents=int(row["market_rent"]),
                unit_occupancy_bp=_share(int(row["occupied_units"]), int(row["units"])),
                area_occupancy_bp=_share(int(row["occupied_area"]), int(row["area"])),
                vacant_area_milli_sqm=max(int(row["area"]) - int(row["occupied_area"]), 0),
                rent_gap_cents=max(int(row["market_rent"]) - int(row["contracted_rent"]), 0),
                rent_per_sqm_cents=_per_sqm(int(row["contracted_rent"]), int(row["occupied_area"])),
            )
            for row in rows
        ]

    def escalation_forecast(self, *, as_of: date, months: int = 12) -> list[ForecastRow]:
        """Rent changes due in the next ``months`` months, with both amounts."""
        horizon = date.fromordinal(as_of.toordinal() + 31 * months)
        rows = self._database.query(
            "SELECT l.id AS lease_id, l.code AS lease_code, pt.legal_name AS tenant, "
            "e.effective_date, e.kind FROM lease_escalations e "
            "JOIN leases l ON l.id = e.lease_id JOIN parties pt ON pt.id = l.party_id "
            "WHERE l.status IN ('active', 'holdover') AND e.effective_date > ? "
            "AND e.effective_date <= ? ORDER BY e.effective_date, l.code",
            (as_of.isoformat(), horizon.isoformat()),
        )
        if not rows:
            return []
        lease_ids = sorted({row["lease_id"] for row in rows})
        schedules = self._schedules_for(lease_ids)
        forecast: list[ForecastRow] = []
        for row in rows:
            schedule = schedules[row["lease_id"]]
            effective = date.fromisoformat(row["effective_date"])
            try:
                new_rent = rent_on(schedule, effective)
                old_rent = rent_on(schedule, effective - timedelta(days=1))
            except RuleViolation:
                # An escalation dated outside the term changes nothing that can be
                # billed, so it is left out of the forecast rather than guessed at.
                continue
            forecast.append(
                ForecastRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    effective_date=effective,
                    kind=row["kind"],
                    current_rent_cents=old_rent,
                    new_rent_cents=new_rent,
                )
            )
        return forecast

    def audit_history(self, *, entity: str, entity_id: str | int) -> list[AuditEntry]:
        return self._audit.history(entity, entity_id)

    def rent_roll_totals(
        self, rows: list[RentRollRow], vacant: list[VacantUnit]
    ) -> list[RentRollTotal]:
        """The roll per property: how many units are let, how many stand empty, what it earns."""
        let = {total.key: total for total in sum_by(rows, key="property_code", value="rent_cents")}
        counted = Counter(line.property_code for line in vacant)
        lost = {
            total.key: total.total
            for total in sum_by(vacant, key="property_code", value="market_rent_cents")
        }
        codes = sorted(set(let) | set(counted))
        return [
            RentRollTotal(
                property_code=code,
                let_units=let[code].rows if code in let else 0,
                vacant_units=counted.get(code, 0),
                rent_cents=let[code].total if code in let else 0,
                lost_rent_cents=lost.get(code, 0),
            )
            for code in codes
        ]


@dataclass(frozen=True)
class TenantRollTotal:
    """One tenant's share of the roll: how many leases it holds and what they pay today."""

    tenant: str
    leases: int
    rent_cents: Cents


def rent_roll_by_tenant(rows: list[RentRollRow]) -> list[TenantRollTotal]:
    """The roll per tenant, largest rent first, so a group of leases reads as one line."""
    return sorted(
        (
            TenantRollTotal(tenant=total.key, leases=total.rows, rent_cents=total.total)
            for total in sum_by(rows, key="tenant", value="rent_cents")
        ),
        key=lambda item: (-item.rent_cents, item.tenant),
    )


def _share(part: int, whole: int) -> int:
    """``part`` of ``whole`` in basis points, with nothing to divide meaning no occupancy."""
    if whole <= 0:
        return 0
    return apply_ratio(10_000, part, whole)


def _per_sqm(rent_cents: int, area_milli_sqm: int) -> int:
    """The rent a square metre carries, in cents, with an empty building asking nothing.

    The area is stored in thousandths of a square metre, so a metre is a thousand of them: the
    ratio is the same either way, and keeping it that way avoids a rounding step.
    """
    if area_milli_sqm <= 0:
        return 0
    return apply_ratio(rent_cents, 1000, area_milli_sqm)


def aging_by_tenant(rows: list[AgingRow]) -> list[TenantAging]:
    """The open money added up per tenant, the most outstanding first."""
    grouped: dict[str, list[AgingRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantAging(
                tenant=tenant,
                invoices=len(items),
                oldest_days=max(item.days_late for item in items),
                outstanding_cents=sum(item.outstanding_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.outstanding_cents, item.tenant),
    )
