"""Spreadsheet exports: roll.

Split out of the one module these exports had grown into; the public names are
re-exported from the package, so callers keep a single import path.
"""

from __future__ import annotations

from datetime import date

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.io.exports._shared import _record
from leasewright.io.sheet import write_sheet
from leasewright.service.deposit_return import (
    DepositReturnProperty,
    DepositReturnRow,
    MonthReturn,
    ReturnBand,
    TenantReturn,
)
from leasewright.service.expiring import ExpiringRow
from leasewright.service.holdover import HoldoverBand, HoldoverRow, MonthOverruns
from leasewright.service.occupancy_trend import OccupancyTrendRow
from leasewright.service.portfolio_reports import DepositLiabilityRow
from leasewright.service.reports import (
    OccupancyRow,
    RentRollRow,
    ReportService,
)
from leasewright.service.unit_vacancy import UnitVacancyRow
from leasewright.service.vacancy import (
    VacancyBand,
    VacancyRow,
    VacancyService,
    VacantBand,
    VacantUnit,
    VacantUnitTotal,
)

RENT_ROLL_COLUMNS = (
    "as_of",
    "property_code",
    "unit_code",
    "lease_code",
    "tenant",
    "area_sqm",
    "rent_cents",
    "annual_rent_cents",
    "deposit_cents",
    "start_date",
    "end_date",
    "status",
    "state",
)


def rent_roll_csv(
    database: Database,
    audit: AuditTrail,
    *,
    as_of: date,
    property_code: str | None = None,
    include_vacant: bool = False,
) -> str:
    """Render the rent roll for ``as_of`` as CSV, one row per running lease.

    With ``include_vacant`` the units nothing is let in follow the let ones, marked in the
    ``state`` column and carrying no rent: the sheet then adds up to what the building earns
    rather than to what its leases promise.
    """
    rows = ReportService(database, audit).rent_roll(as_of=as_of, property_code=property_code)
    records = [_rent_roll_record(row, as_of) for row in rows]
    if include_vacant:
        records += [
            _vacant_roll_record(line, as_of)
            for line in VacancyService(database, audit).vacant_units(
                as_of=as_of, property_code=property_code
            )
        ]
    return write_sheet(RENT_ROLL_COLUMNS, records)


def _rent_roll_record(row: RentRollRow, as_of: date) -> dict[str, object]:
    """The rent roll row, with the area as square metres and the rent annualised."""
    record = _record(row, dates=("start_date", "end_date"))
    record["as_of"] = as_of.isoformat()
    record["area_sqm"] = f"{row.area_milli_sqm / 1000:.3f}"
    record["annual_rent_cents"] = row.rent_cents * 12
    record["state"] = "let"
    return record


def _vacant_roll_record(line: VacantUnit, as_of: date) -> dict[str, object]:
    """A unit with nothing let in it: no tenant, no rent, and the days it has stood empty."""
    return {
        "as_of": as_of.isoformat(),
        "property_code": line.property_code,
        "unit_code": line.unit_code,
        "lease_code": "",
        "tenant": "",
        "area_sqm": f"{line.area_milli_sqm / 1000:.3f}",
        "rent_cents": 0,
        "annual_rent_cents": 0,
        "deposit_cents": 0,
        "start_date": "",
        "end_date": "" if line.last_end is None else line.last_end.isoformat(),
        "status": "",
        "state": "vacant",
    }


HOLDOVER_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "end_date",
    "status",
    "days_over",
    "notice_deadline",
    "open_invoices",
    "outstanding_cents",
)


def holdover_csv(rows: list[HoldoverRow]) -> str:
    """The tenants who ran past their term, for whoever has to chase them."""
    return write_sheet(
        HOLDOVER_COLUMNS,
        (_record(row, dates=("end_date", "notice_deadline")) for row in rows),
    )


EXPIRING_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "end_date",
    "days_left",
    "notice_deadline",
    "base_rent_cents",
    "open_options",
)


def expiring_csv(rows: list[ExpiringRow]) -> str:
    """The leases running out, for the person who has to send the notices."""
    return write_sheet(
        EXPIRING_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "unit_code": row.unit_code,
                "end_date": row.end_date.isoformat(),
                "days_left": row.days_left,
                "notice_deadline": row.notice_deadline.isoformat(),
                "base_rent_cents": row.base_rent_cents,
                "open_options": row.open_options,
            }
            for row in rows
        ),
    )


OCCUPANCY_COLUMNS = (
    "property_code",
    "units",
    "occupied_units",
    "unit_occupancy_bp",
    "area_milli_sqm",
    "occupied_area_milli_sqm",
    "vacant_area_milli_sqm",
    "area_occupancy_bp",
    "contracted_rent_cents",
    "market_rent_cents",
    "rent_gap_cents",
    "rent_per_sqm_cents",
)


def occupancy_csv(rows: list[OccupancyRow]) -> str:
    """Occupancy per property as a sheet, for the person reporting to the owners."""
    return write_sheet(
        OCCUPANCY_COLUMNS,
        (_record(row, dates=()) for row in rows),
    )


DEPOSIT_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "status",
    "held_cents",
    "released_cents",
    "balance_cents",
)


def deposits_csv(rows: list[DepositLiabilityRow]) -> str:
    """The deposit liability as a sheet: what is held, what went back, what is still owed."""
    return write_sheet(DEPOSIT_COLUMNS, (_deposit_record(row) for row in rows))


def _deposit_record(row: DepositLiabilityRow) -> dict[str, object]:
    """A deposit row as a sheet record, plus the balance the row computes."""
    record = _record(row)
    record["balance_cents"] = row.balance_cents
    return record


VACANCY_COLUMNS = (
    "property_code",
    "unit_code",
    "gap_start",
    "gap_end",
    "days",
    "after_lease",
    "before_lease",
)


def vacancy_csv(rows: list[VacancyRow]) -> str:
    """The empty days as a sheet, for whoever is explaining a fall in income."""
    return write_sheet(
        VACANCY_COLUMNS,
        (_record(row, dates=("gap_start", "gap_end")) for row in rows),
    )


VACANT_UNIT_COLUMNS = (
    "property_code",
    "unit_code",
    "last_lease",
    "last_end",
    "days_vacant",
    "area_sqm",
    "market_rent_cents",
)


def vacant_units_csv(rows: list[VacantUnit]) -> str:
    """The units empty today as a sheet, with how long each has been empty."""
    return write_sheet(
        VACANT_UNIT_COLUMNS,
        (
            {
                **_record(
                    row,
                    dates=("last_end",),
                    empty=("last_lease",),
                ),
                "area_sqm": f"{row.area_milli_sqm / 1000:.3f}",
                "market_rent_cents": row.market_rent_cents,
            }
            for row in rows
        ),
    )


RENT_ROLL_TOTAL_COLUMNS = (
    "property_code",
    "let_units",
    "vacant_units",
    "rent_cents",
    "lost_rent_cents",
)

VACANCY_TOTAL_COLUMNS = ("property_code", "gaps", "days", "lost_rent_cents")

UNIT_VACANCY_COLUMNS = (
    "property_code",
    "unit_code",
    "gaps",
    "days",
    "longest_gap_days",
    "average_gap_days",
    "last_empty_to",
)


def unit_vacancy_csv(rows: list[UnitVacancyRow]) -> str:
    """Each unit's empty history as a sheet, with the count beside the days."""
    return write_sheet(
        UNIT_VACANCY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "unit_code": row.unit_code,
                "gaps": row.gaps,
                "days": row.days,
                "longest_gap_days": row.longest_gap_days,
                "average_gap_days": row.average_gap_days,
                "last_empty_to": "" if row.last_empty_to is None else row.last_empty_to.isoformat(),
            }
            for row in rows
        ),
    )


DEPOSIT_RETURN_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "ended_on",
    "days_since_end",
    "held_cents",
    "outstanding_cents",
    "refundable_cents",
)


def deposit_return_csv(rows: list[DepositReturnRow]) -> str:
    """Deposits held on ended tenancies as a sheet, with what could go back today."""
    return write_sheet(
        DEPOSIT_RETURN_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "unit_code": row.unit_code,
                "ended_on": row.ended_on.isoformat(),
                "days_since_end": row.days_since_end,
                "held_cents": row.held_cents,
                "outstanding_cents": row.outstanding_cents,
                "refundable_cents": row.refundable_cents,
            }
            for row in rows
        ),
    )


OCCUPANCY_TREND_COLUMNS = ("month", "units", "let_units", "unit_occupancy_bp", "area_occupancy_bp")


def occupancy_trend_csv(rows: list[OccupancyTrendRow]) -> str:
    """Occupancy at each month end as a sheet, which is what a trend line is drawn from."""
    return write_sheet(
        OCCUPANCY_TREND_COLUMNS,
        (
            {
                "month": row.month,
                "units": row.units,
                "let_units": row.let_units,
                "unit_occupancy_bp": row.unit_occupancy_bp,
                "area_occupancy_bp": row.area_occupancy_bp,
            }
            for row in rows
        ),
    )


__all__ = [
    "DEPOSIT_COLUMNS",
    "DEPOSIT_RETURN_COLUMNS",
    "EXPIRING_COLUMNS",
    "HOLDOVER_COLUMNS",
    "OCCUPANCY_COLUMNS",
    "OCCUPANCY_TREND_COLUMNS",
    "RENT_ROLL_COLUMNS",
    "RENT_ROLL_TOTAL_COLUMNS",
    "UNIT_VACANCY_COLUMNS",
    "VACANCY_COLUMNS",
    "VACANCY_TOTAL_COLUMNS",
    "VACANT_UNIT_COLUMNS",
    "deposit_return_by_band_csv",
    "deposit_return_by_property_csv",
    "deposit_return_csv",
    "deposit_return_month_csv",
    "deposit_return_tenant_csv",
    "deposits_csv",
    "expiring_csv",
    "holdover_band_csv",
    "holdover_csv",
    "holdover_month_csv",
    "occupancy_csv",
    "occupancy_trend_csv",
    "rent_roll_csv",
    "unit_vacancy_csv",
    "vacancy_band_csv",
    "vacancy_csv",
    "vacant_units_band_csv",
    "vacant_units_by_property_csv",
    "vacant_units_csv",
]


VACANT_UNIT_TOTAL_COLUMNS = ("property_code", "units", "empty_days", "rent_asked_cents")


def vacant_units_by_property_csv(rows: list[VacantUnitTotal]) -> str:
    """The empty units per property as a sheet, one line per property."""
    return write_sheet(
        VACANT_UNIT_TOTAL_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "units": row.units,
                "empty_days": row.empty_days,
                "rent_asked_cents": row.rent_asked_cents,
            }
            for row in rows
        ),
    )


DEPOSIT_RETURN_PROPERTY_COLUMNS = (
    "property_code",
    "leases",
    "waiting",
    "held_cents",
    "refundable_cents",
)


def deposit_return_by_property_csv(rows: list[DepositReturnProperty]) -> str:
    """The refunds owed per property as a sheet, one line per property."""
    return write_sheet(
        DEPOSIT_RETURN_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "waiting": row.waiting,
                "held_cents": row.held_cents,
                "refundable_cents": row.refundable_cents,
            }
            for row in rows
        ),
    )


RETURN_BAND_COLUMNS = ("band", "leases", "refundable_cents")


def deposit_return_by_band_csv(rows: list[ReturnBand]) -> str:
    """The refunds owed per band of waiting as a sheet, the shortest wait first."""
    return write_sheet(
        RETURN_BAND_COLUMNS,
        (
            {"band": row.band, "leases": row.leases, "refundable_cents": row.refundable_cents}
            for row in rows
        ),
    )


HOLDOVER_BAND_COLUMNS = ("band", "leases", "rent_cents")


def holdover_band_csv(rows: list[HoldoverBand]) -> str:
    """The overruns per band as a sheet, the shortest overrun first."""
    return write_sheet(
        HOLDOVER_BAND_COLUMNS,
        ({"band": row.band, "leases": row.leases, "rent_cents": row.rent_cents} for row in rows),
    )


VACANCY_BAND_COLUMNS = ("band", "gaps", "lost_rent_cents")


def vacancy_band_csv(rows: list[VacancyBand]) -> str:
    """The empty stretches per band as a sheet, the shortest stretch first."""
    return write_sheet(
        VACANCY_BAND_COLUMNS,
        (
            {"band": row.band, "gaps": row.gaps, "lost_rent_cents": row.lost_rent_cents}
            for row in rows
        ),
    )


VACANT_BAND_COLUMNS = ("band", "units", "rent_asked_cents")


def vacant_units_band_csv(rows: list[VacantBand]) -> str:
    """The empty units per band of emptiness as a sheet, the shortest first."""
    return write_sheet(
        VACANT_BAND_COLUMNS,
        (
            {"band": row.band, "units": row.units, "rent_asked_cents": row.rent_asked_cents}
            for row in rows
        ),
    )


HOLDOVER_MONTH_COLUMNS = ("month", "leases", "rent_cents")


def holdover_month_csv(rows: list[MonthOverruns]) -> str:
    """The overruns per month the term ended in as a sheet, earliest month first."""
    return write_sheet(
        HOLDOVER_MONTH_COLUMNS,
        ({"month": row.month, "leases": row.leases, "rent_cents": row.rent_cents} for row in rows),
    )


DEPOSIT_RETURN_TENANT_COLUMNS = ("tenant", "tenancies", "overdue", "held_cents", "refundable_cents")


def deposit_return_tenant_csv(rows: list[TenantReturn]) -> str:
    """The deposits still held per tenant as a sheet, the most refundable first."""
    return write_sheet(
        DEPOSIT_RETURN_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "tenancies": row.tenancies,
                "overdue": row.overdue,
                "held_cents": row.held_cents,
                "refundable_cents": row.refundable_cents,
            }
            for row in rows
        ),
    )


DEPOSIT_RETURN_MONTH_COLUMNS = ("period", "tenancies", "overdue", "held_cents", "refundable_cents")


def deposit_return_month_csv(rows: list[MonthReturn]) -> str:
    """The held deposits per month as a sheet, the oldest month first."""
    return write_sheet(
        DEPOSIT_RETURN_MONTH_COLUMNS,
        (
            {
                "period": row.period,
                "tenancies": row.tenancies,
                "overdue": row.overdue,
                "held_cents": row.held_cents,
                "refundable_cents": row.refundable_cents,
            }
            for row in rows
        ),
    )
