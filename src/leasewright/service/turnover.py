"""How much of the portfolio turned over in a window, and what each turn cost in empty days.

Turnover is the number an owner reads first: how many tenancies ended, how many began, and how
long each unit stood empty between them. A building can turn over the same number of tenancies
and lose very different amounts of rent, and the difference is the days in the gap, so this
states both.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import apply_ratio
from leasewright.service.vacancy import VacancyService
from leasewright.wiring import AuditedComponent

ENDED_SQL = (
    "SELECT p.code AS property_code, count(*) AS ended "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE COALESCE(l.terminated_on, l.end_date) >= ? "
    "AND COALESCE(l.terminated_on, l.end_date) <= ? "
    "AND (? IS NULL OR p.code = ?) GROUP BY p.code"
)

STARTED_SQL = (
    "SELECT p.code AS property_code, count(*) AS started "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.start_date >= ? AND l.start_date <= ? AND (? IS NULL OR p.code = ?) "
    "GROUP BY p.code"
)

UNITS_SQL = (
    "SELECT p.code AS property_code, count(u.id) AS units FROM properties p "
    "LEFT JOIN units u ON u.property_id = p.id WHERE (? IS NULL OR p.code = ?) GROUP BY p.code"
)


@dataclass(frozen=True)
class TurnoverRow:
    """One property's turnover in the window: tenancies out, tenancies in, and the empty days."""

    property_code: str
    units: int
    ended: int
    started: int
    gaps: int
    gap_days: int
    turnover_bp: int
    average_gap_days: int


class TurnoverService(AuditedComponent):
    """Three counts and the gaps the vacancy service already walks."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[TurnoverRow]:
        window = (from_date.isoformat(), to_date.isoformat(), property_code, property_code)
        units = {
            row["property_code"]: int(row["units"])
            for row in self._database.query(UNITS_SQL, (property_code, property_code))
        }
        ended = {
            row["property_code"]: int(row["ended"])
            for row in self._database.query(ENDED_SQL, window)
        }
        started = {
            row["property_code"]: int(row["started"])
            for row in self._database.query(STARTED_SQL, window)
        }
        gaps = VacancyService(self._database, self._audit).vacancies(
            period_start=from_date, period_end=to_date, property_code=property_code
        )
        days: dict[str, int] = {}
        counts: dict[str, int] = {}
        for gap in gaps:
            counts[gap.property_code] = counts.get(gap.property_code, 0) + 1
            days[gap.property_code] = days.get(gap.property_code, 0) + gap.days
        found: list[TurnoverRow] = []
        for code in sorted(units):
            out = ended.get(code, 0)
            gap_count = counts.get(code, 0)
            found.append(
                TurnoverRow(
                    property_code=code,
                    units=units[code],
                    ended=out,
                    started=started.get(code, 0),
                    gaps=gap_count,
                    gap_days=days.get(code, 0),
                    turnover_bp=0 if units[code] <= 0 else apply_ratio(10_000, out, units[code]),
                    average_gap_days=0 if gap_count <= 0 else days.get(code, 0) // gap_count,
                )
            )
        return found

    def totals(self, rows: list[TurnoverRow]) -> TurnoverRow:
        """The portfolio added up, which is the line a report quotes."""
        units = sum(row.units for row in rows)
        ended = sum(row.ended for row in rows)
        gaps = sum(row.gaps for row in rows)
        days = sum(row.gap_days for row in rows)
        return TurnoverRow(
            property_code="all",
            units=units,
            ended=ended,
            started=sum(row.started for row in rows),
            gaps=gaps,
            gap_days=days,
            turnover_bp=0 if units <= 0 else apply_ratio(10_000, ended, units),
            average_gap_days=0 if gaps <= 0 else days // gaps,
        )


@dataclass(frozen=True)
class TurnoverBand:
    """One band of turnover: how many properties churn that hard and the empty days they cost."""

    band: str
    properties: int
    ended: int
    gap_days: int


BANDS = ((0, "no turnover"), (1_000, "under ten per cent"), (2_500, "under a quarter"))


def band_for(turnover_bp: int) -> str:
    """Which band a property's turnover rate falls in, the stillest first."""
    for limit, label in BANDS:
        if turnover_bp <= limit:
            return label
    return "a quarter and over"


def by_band(rows: list[TurnoverRow]) -> list[TurnoverBand]:
    """The properties banded by their turnover rate, the stillest first."""
    grouped: dict[str, list[TurnoverRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.turnover_bp), []).append(row)
    order = [label for _, label in BANDS] + ["a quarter and over"]
    return [
        TurnoverBand(
            band=band,
            properties=len(grouped[band]),
            ended=sum(item.ended for item in grouped[band]),
            gap_days=sum(item.gap_days for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
