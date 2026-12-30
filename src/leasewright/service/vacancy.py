"""The days a unit sat empty between one tenancy and the next.

A rent roll shows what is let today. It cannot show what a building lost between leases: the
weeks a unit stood empty after a tenant left and before the next one moved in, which is the
number that explains a fall in income that the roll still looks fine against. This walks each
unit's leases in date order and reports every gap inside the window asked for.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.errors import UnusableInput
from leasewright.money import apply_ratio
from leasewright.service.totals import sum_by
from leasewright.wiring import AuditedComponent

UNIT_LEASES_SQL = (
    "SELECT u.code AS unit_code, p.code AS property_code, l.code AS lease_code, "
    "l.start_date, l.end_date, l.status, u.market_rent_cents "
    "FROM units u "
    "JOIN properties p ON p.id = u.property_id "
    "LEFT JOIN leases l ON l.unit_id = u.id AND l.status IN ('active', 'holdover', 'expired', "
    "'terminated') "
    "WHERE (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, u.code, l.start_date"
)


VACANT_UNITS_SQL = (
    "SELECT p.code AS property_code, u.code AS unit_code, l.code AS last_lease, "
    "l.end_date AS last_end, u.area_milli_sqm, u.market_rent_cents "
    "FROM units u "
    "JOIN properties p ON p.id = u.property_id "
    "LEFT JOIN leases l ON l.id = ("
    "  SELECT l2.id FROM leases l2 WHERE l2.unit_id = u.id "
    "  AND l2.status IN ('active', 'holdover', 'expired', 'terminated') "
    "  ORDER BY COALESCE(l2.end_date, l2.start_date) DESC, l2.id DESC LIMIT 1) "
    "WHERE NOT EXISTS (SELECT 1 FROM leases l3 WHERE l3.unit_id = u.id "
    "  AND l3.status IN ('active', 'holdover') AND l3.start_date <= ? "
    "  AND (l3.end_date IS NULL OR l3.end_date >= ?)) "
    "ORDER BY p.code, u.code"
)


@dataclass(frozen=True)
class VacancyRow:
    property_code: str
    unit_code: str
    gap_start: date
    gap_end: date
    days: int
    after_lease: str | None
    before_lease: str | None
    market_rent_cents: int = 0

    @property
    def lost_rent_cents(self) -> int:
        """What the unit would have earned over the gap, at the rent the market asks for it.

        A month is thirty days here because the gap is a count of days, not a calendar month:
        pricing it at thirty keeps two gaps of different lengths comparable.
        """
        return apply_ratio(self.market_rent_cents, self.days, 30)


@dataclass(frozen=True)
class VacantUnit:
    """A unit with nothing let in it today."""

    property_code: str
    unit_code: str
    last_lease: str | None
    last_end: date | None
    days_vacant: int | None
    area_milli_sqm: int = 0
    market_rent_cents: int = 0


@dataclass(frozen=True)
class VacancyTotal:
    property_code: str
    gaps: int
    days: int
    lost_rent_cents: int


@dataclass(frozen=True)
class VacancyGap:
    """One stretch with no tenancy: from the day after a lease ended to the day before the next."""

    start: date
    end: date
    after_lease: str | None
    before_lease: str | None

    @property
    def days(self) -> int:
        return max((self.end - self.start).days + 1, 0)


@dataclass(frozen=True)
class VacantUnitTotal:
    """One property's empty units today: how many, how long, and the rent they are asking."""

    property_code: str
    units: int
    empty_days: int
    rent_asked_cents: int


class VacancyService(AuditedComponent):
    """One query over the leases per unit; the gaps are the arithmetic between them."""

    def vacancies(
        self,
        *,
        period_start: date,
        period_end: date,
        property_code: str | None = None,
    ) -> list[VacancyRow]:
        if period_end < period_start:
            raise UnusableInput("the window ends before it starts", field="period_end")
        rows = self._database.query(UNIT_LEASES_SQL, (property_code, property_code))
        by_unit: dict[tuple[str, str], list[dict[str, str | None]]] = {}
        for row in rows:
            key = (row["property_code"], row["unit_code"])
            by_unit.setdefault(key, []).append(dict(row))
        found: list[VacancyRow] = []
        for (property_code_value, unit_code), leases in by_unit.items():
            for gap in self._gaps(leases, period_start=period_start, period_end=period_end):
                found.append(
                    VacancyRow(
                        property_code=property_code_value,
                        unit_code=unit_code,
                        gap_start=gap.start,
                        gap_end=gap.end,
                        days=gap.days,
                        after_lease=gap.after_lease,
                        before_lease=gap.before_lease,
                        market_rent_cents=int(leases[0].get("market_rent_cents") or 0),
                    )
                )
        return sorted(found, key=lambda item: (item.property_code, item.unit_code, item.gap_start))

    def vacant_units(self, *, as_of: date, property_code: str | None = None) -> list[VacantUnit]:
        """Units with no running lease on ``as_of``, and how long they have been empty.

        A unit that has never been let has no last lease, so it reports no end date: it is
        empty, and the report says so without inventing a day it became empty.
        """
        rows = self._database.query(VACANT_UNITS_SQL, (as_of.isoformat(), as_of.isoformat()))
        found: list[VacantUnit] = []
        for row in rows:
            if property_code is not None and row["property_code"] != property_code:
                continue
            last_end = None if row["last_end"] is None else date.fromisoformat(row["last_end"])
            found.append(
                VacantUnit(
                    property_code=row["property_code"],
                    unit_code=row["unit_code"],
                    last_lease=row["last_lease"],
                    last_end=last_end,
                    days_vacant=None if last_end is None else max((as_of - last_end).days, 0),
                    area_milli_sqm=int(row["area_milli_sqm"] or 0),
                    market_rent_cents=int(row["market_rent_cents"] or 0),
                )
            )
        return found

    def totals(self, rows: list[VacancyRow]) -> list[VacancyTotal]:
        """The same rows added up per property, which is the number a report quotes."""
        lost = {
            total.key: total.total
            for total in sum_by(rows, key="property_code", value="lost_rent_cents")
        }
        return [
            VacancyTotal(
                property_code=total.key,
                gaps=total.rows,
                days=total.total,
                lost_rent_cents=lost.get(total.key, 0),
            )
            for total in sum_by(rows, key="property_code", value="days")
        ]

    def _gaps(
        self, leases: list[dict[str, str | None]], *, period_start: date, period_end: date
    ) -> list[VacancyGap]:
        """Every gap the leases leave, clipped to the window being asked about."""
        gaps: list[VacancyGap] = []
        previous_end: date | None = None
        previous_code: str | None = None
        for lease in leases:
            start_text = lease["start_date"]
            end_text = lease["end_date"]
            if start_text is None:
                continue
            start = date.fromisoformat(str(start_text))
            if previous_end is not None and start > previous_end + timedelta(days=1):
                gaps.append(
                    VacancyGap(
                        start=previous_end + timedelta(days=1),
                        end=start - timedelta(days=1),
                        after_lease=previous_code,
                        before_lease=str(lease["lease_code"]),
                    )
                )
            previous_end = None if end_text is None else date.fromisoformat(str(end_text))
            previous_code = str(lease["lease_code"])
        # A unit whose last lease ended and has no successor is empty now, which is the gap
        # that costs the most: nothing has been signed to close it.
        if previous_end is not None and previous_end < period_end:
            gaps.append(
                VacancyGap(
                    start=previous_end + timedelta(days=1),
                    end=period_end,
                    after_lease=previous_code,
                    before_lease=None,
                )
            )
        clipped = [
            self._clip(gap, period_start=period_start, period_end=period_end) for gap in gaps
        ]
        return [gap for gap in clipped if gap.days > 0]

    def _clip(self, gap: VacancyGap, *, period_start: date, period_end: date) -> VacancyGap:
        """The part of a gap that falls inside the window, so the report adds up to the window."""
        return VacancyGap(
            start=max(gap.start, period_start),
            end=min(gap.end, period_end),
            after_lease=gap.after_lease,
            before_lease=gap.before_lease,
        )

    def vacant_by_property(self, rows: list[VacantUnit]) -> list[VacantUnitTotal]:
        """The empty units added up per property, which is where the rent is lost."""
        grouped: dict[str, list[VacantUnit]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            VacantUnitTotal(
                property_code=property_code,
                units=len(items),
                empty_days=sum(item.days_vacant or 0 for item in items),
                rent_asked_cents=sum(item.market_rent_cents for item in items),
            )
            for property_code, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class VacancyBand:
    """One band of empty days: how many gaps sat empty that long and the rent they lost."""

    band: str
    gaps: int
    lost_rent_cents: int


BANDS = ((30, "inside a month"), (90, "inside a quarter"), (180, "inside half a year"))


def band_for(days: int) -> str:
    """Which band an empty stretch falls in, the shortest stretch first."""
    for limit, label in BANDS:
        if days <= limit:
            return label
    return "over half a year"


def gaps_by_band(rows: list[VacancyRow]) -> list[VacancyBand]:
    """The empty stretches banded by how long they ran, the shortest first."""
    grouped: dict[str, list[VacancyRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days), []).append(row)
    order = [label for _, label in BANDS] + ["over half a year"]
    return [
        VacancyBand(
            band=band,
            gaps=len(grouped[band]),
            lost_rent_cents=sum(item.lost_rent_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class VacantBand:
    """One band of how long a unit has been empty: how many units and the rent asked for them."""

    band: str
    units: int
    rent_asked_cents: int


VACANT_BANDS = ((30, "inside a month"), (90, "inside a quarter"), (180, "inside half a year"))


def vacant_band_for(days_vacant: int) -> str:
    """Which band a unit's emptiness falls in, the shortest first."""
    for limit, label in VACANT_BANDS:
        if days_vacant <= limit:
            return label
    return "over half a year"


def vacant_by_band(rows: list[VacantUnit]) -> list[VacantBand]:
    """The units empty today banded by how long they have been empty, shortest first."""
    grouped: dict[str, list[VacantUnit]] = {}
    for row in rows:
        grouped.setdefault(vacant_band_for(row.days_vacant or 0), []).append(row)
    order = [label for _, label in VACANT_BANDS] + ["over half a year"]
    return [
        VacantBand(
            band=band,
            units=len(grouped[band]),
            rent_asked_cents=sum(item.market_rent_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
