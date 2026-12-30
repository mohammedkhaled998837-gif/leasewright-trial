"""How often each unit stood empty, which is the question a letting decision turns on.

The vacancy report walks the gaps and the turnover report adds them up per property; neither says
which unit keeps coming back. A unit that empties twice a year is a pricing or a condition problem
rather than bad luck, and the way to see it is the count beside the days, per unit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.service.vacancy import VacancyService
from leasewright.wiring import AuditedComponent

REPEATED_GAPS = 2


@dataclass(frozen=True)
class UnitVacancyRow:
    """One unit and what its gaps inside the window add up to."""

    property_code: str
    unit_code: str
    gaps: int
    days: int
    longest_gap_days: int
    average_gap_days: int
    last_empty_to: date | None

    @property
    def empties_often(self) -> bool:
        """Two gaps or more in the window is a pattern rather than an accident."""
        return self.gaps >= REPEATED_GAPS


class UnitVacancyService(AuditedComponent):
    """The gaps the vacancy service already walks, added up per unit instead of per property."""

    def rows(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[UnitVacancyRow]:
        gaps = VacancyService(self._database, self._audit).vacancies(
            period_start=from_date, period_end=to_date, property_code=property_code
        )
        by_unit: dict[tuple[str, str], list[object]] = {}
        for gap in gaps:
            by_unit.setdefault((gap.property_code, gap.unit_code), []).append(gap)
        found: list[UnitVacancyRow] = []
        for (property_code_value, unit_code), items in sorted(by_unit.items()):
            days = sum(gap.days for gap in items)  # type: ignore[attr-defined]
            longest = max(gap.days for gap in items)  # type: ignore[attr-defined]
            last = max(gap.gap_end for gap in items)  # type: ignore[attr-defined]
            found.append(
                UnitVacancyRow(
                    property_code=property_code_value,
                    unit_code=unit_code,
                    gaps=len(items),
                    days=days,
                    longest_gap_days=longest,
                    average_gap_days=days // len(items),
                    last_empty_to=last,
                )
            )
        return sorted(found, key=lambda row: (-row.days, row.property_code, row.unit_code))


@dataclass(frozen=True)
class PropertyVacancy:
    """One property's empty days added up, with the unit that stood empty longest."""

    property_code: str
    units: int
    gaps: int
    days: int
    longest_gap_days: int

    @property
    def average_gap_days(self) -> int:
        return self.days // self.gaps if self.gaps else 0


def by_property(rows: list[UnitVacancyRow]) -> list[PropertyVacancy]:
    """The empty days per property, worst first, so the property to look at is the first row."""
    grouped: dict[str, list[UnitVacancyRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyVacancy(
                property_code=property_code,
                units=len(lines),
                gaps=sum(line.gaps for line in lines),
                days=sum(line.days for line in lines),
                longest_gap_days=max(line.longest_gap_days for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.days, item.property_code),
    )


BANDS = ((30, "0-30"), (60, "31-60"), (90, "61-90"), (None, "91+"))


@dataclass(frozen=True)
class VacancyBand:
    """One band of longest gaps: how many units sat empty that long and for how many days."""

    band: str
    units: int
    days: int


def band_for(longest_gap_days: int) -> str:
    """Which band a unit's longest empty stretch falls in, longest band last."""
    for limit, label in BANDS:
        if limit is None or longest_gap_days <= limit:
            return label
    return "91+"


def by_band(rows: list[UnitVacancyRow]) -> list[VacancyBand]:
    """The units banded by their longest empty stretch, so a slow letter is visible as a band."""
    order = {label: position for position, (_, label) in enumerate(BANDS)}
    grouped: dict[str, list[UnitVacancyRow]] = {}
    for row in rows:
        if row.gaps == 0:
            continue
        grouped.setdefault(gap_band_for(row.longest_gap_days), []).append(row)
    found = [
        VacancyBand(
            band=band,
            units=len(lines),
            days=sum(line.days for line in lines),
        )
        for band, lines in grouped.items()
    ]
    return sorted(found, key=lambda item: order.get(item.band, len(order)))


@dataclass(frozen=True)
class UnitGapBand:
    """One band of longest gap: how many units sat empty that long and the days they cost."""

    band: str
    units: int
    days: int


GAP_BANDS = ((7, "inside a week"), (30, "inside a month"), (90, "inside a quarter"))


def gap_band_for(longest_gap_days: int) -> str:
    """Which band a unit's longest gap falls in, the shortest first."""
    for limit, label in GAP_BANDS:
        if longest_gap_days <= limit:
            return label
    return "over a quarter"


def by_gap_band(rows: list[UnitVacancyRow]) -> list[UnitGapBand]:
    """The units banded by their longest gap, the shortest first."""
    grouped: dict[str, list[UnitVacancyRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.longest_gap_days), []).append(row)
    order = [label for _, label in GAP_BANDS] + ["over a quarter"]
    return [
        UnitGapBand(
            band=band,
            units=len(grouped[band]),
            days=sum(item.days for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
