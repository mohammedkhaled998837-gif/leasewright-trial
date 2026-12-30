"""Read-only reports: rent roll, aging, occupancy, forecast and the audit trail."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.io.exports import (
    audit_csv,
    expiring_by_month_csv,
    expiring_by_property_csv,
    expiring_csv,
    forecast_csv,
    occupancy_csv,
    rent_changes_by_month_csv,
    rent_roll_by_tenant_csv,
    rent_roll_csv,
    rent_roll_totals_csv,
)
from leasewright.service.expiring import ExpiringService
from leasewright.service.expiring import by_month as expiring_by_month
from leasewright.service.expiring import by_property as expiring_by_property
from leasewright.service.reports import ReportService, forecast_by_month, rent_roll_by_tenant
from leasewright.service.vacancy import VacancyService

DAY_OPTION = click.DateTime(formats=["%Y-%m-%d"])

# Every report that answers "as of when" asks the same way, so the wording and the
# default are written once.

# Three reports ask for the same window; the options are written once so they
# cannot drift apart, and a new windowed report reuses them.
PERIOD_OPTIONS = (
    click.option("--from", "period_start", required=True, type=DAY_OPTION),
    click.option("--to", "period_end", required=True, type=DAY_OPTION),
)


PROPERTY_OPTION = click.option("--property", "property_code", default=None)


def period_options(command: Any) -> Any:
    """Attach the standard period window to a report command."""
    for option in reversed(PERIOD_OPTIONS):
        command = option(command)
    return command


def write_sheet_answer(app: AppContext, csv_path: str, text: str, *, unit: str) -> tuple[int, str]:
    """Write an exported sheet and answer with the file and how many rows landed.

    All three exports answer the same way; ``unit`` names what the rows are, so a
    rent roll reports leases and a tax summary reports months.
    """
    Path(csv_path).write_text(text, encoding="utf-8")
    rows_written = max(text.count("\n") - 1, 0)
    body = key_values([("file", csv_path), (unit, str(rows_written))])
    return EXIT_ANSWERED, choose(app.json_mode, {"path": csv_path, "rows": rows_written}, body)


@click.group()
def report_group() -> None:
    """Report on the portfolio."""


@report_group.command("rent-roll")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the roll up per property instead of listing every unit.",
)
@click.option(
    "--by-tenant",
    "by_tenant",
    is_flag=True,
    help="Add the roll up per tenant instead of listing every unit.",
)
@click.option(
    "--include-vacant",
    is_flag=True,
    help="Also list the units nothing is let in, so the total shows what is missing.",
)
@csv_option("Write the same roll to a spreadsheet instead of printing it.")
@pass_app
def report_rent_roll(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    include_vacant: bool,
    by_property: bool,
    by_tenant: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Running leases with the rent in force."""

    target = app.day_of(as_of)
    if by_tenant:
        tenants = rent_roll_by_tenant(
            ReportService(app.database, app.audit).rent_roll(
                as_of=target, property_code=property_code
            )
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, rent_roll_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "leases", "monthly rent"],
            [[item.tenant, str(item.leases), money_column(item.rent_cents)] for item in tenants],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"tenant": item.tenant, "leases": item.leases, "rent_cents": item.rent_cents}
                for item in tenants
            ],
            body or "nothing is let on this day",
        )
    vacant = (
        VacancyService(app.database, app.audit).vacant_units(
            as_of=target, property_code=property_code
        )
        if include_vacant or by_property
        else []
    )
    if by_property:
        service = ReportService(app.database, app.audit)
        totals = service.rent_roll_totals(
            service.rent_roll(as_of=target, property_code=property_code), vacant
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, rent_roll_totals_csv(totals), unit="properties"
            )
        body = table(
            ["property", "let", "vacant", "monthly rent", "lost to vacancy"],
            [
                [
                    total.property_code,
                    str(total.let_units),
                    str(total.vacant_units),
                    money_column(total.rent_cents),
                    money_column(total.lost_rent_cents),
                ]
                for total in totals
            ],
        )
        earned = sum(total.rent_cents for total in totals)
        answer = section(body, f"monthly rent  {money_column(earned)}")
        return EXIT_ANSWERED, choose(
            app.json_mode, {"totals": totals, "monthly_rent_cents": earned}, answer
        )
    if csv_path is not None:
        text = rent_roll_csv(
            app.database,
            app.audit,
            as_of=target,
            property_code=property_code,
            include_vacant=include_vacant,
        )
        return write_sheet_answer(app, csv_path, text, unit="leases")
    rows = ReportService(app.database, app.audit).rent_roll(
        as_of=target, property_code=property_code
    )
    total = sum(row.rent_cents for row in rows)
    body = table(
        ["property", "unit", "lease", "tenant", "rent", "end"],
        [
            [
                row.property_code,
                row.unit_code,
                row.lease_code,
                row.tenant,
                money_column(row.rent_cents),
                row.end_date.isoformat() if row.end_date else "open",
            ]
            for row in rows
        ]
        + [
            [
                line.property_code,
                line.unit_code,
                "-",
                "vacant",
                money_column(0),
                "-" if line.days_vacant is None else f"{line.days_vacant} days",
            ]
            for line in vacant
        ],
    )
    summary = f"monthly rent  {money_column(total)}"
    if include_vacant:
        summary = f"{summary}   vacant units  {len(vacant)}"
    answer = section(body, summary)
    payload = {
        "rows": rows,
        "monthly_rent_cents": total,
        "vacant_units": [
            {
                "property": line.property_code,
                "unit": line.unit_code,
                "days_vacant": line.days_vacant,
            }
            for line in vacant
        ],
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


@report_group.command("occupancy")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_occupancy(
    app: AppContext, as_of: datetime | None, property_code: str | None, csv_path: str | None
) -> tuple[int, str]:
    """Per-property unit counts, let area and contracted rent."""

    target = app.day_of(as_of)
    rows = ReportService(app.database, app.audit).occupancy(
        as_of=target, property_code=property_code
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, occupancy_csv(rows), unit="properties")
    text = table(
        [
            "property",
            "units",
            "let",
            "let %",
            "area let %",
            "vacant sqm",
            "contracted rent",
            "rent gap",
            "rent/sqm",
        ],
        [
            [
                row.property_code,
                str(row.units),
                str(row.occupied_units),
                f"{row.unit_occupancy_bp / 100:.1f}",
                f"{row.area_occupancy_bp / 100:.1f}",
                f"{row.vacant_area_milli_sqm / 1000:.0f}",
                money_column(row.contracted_rent_cents),
                money_column(row.rent_gap_cents),
                money_column(row.rent_per_sqm_cents),
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(app.json_mode, rows, text or "no properties")


@report_group.command("expiring")
@AS_OF_OPTION
@click.option("--within-days", default=90, show_default=True, type=click.IntRange(min=1))
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the expiries up per property instead of listing every lease.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the expiries up per calendar month instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_expiring(
    app: AppContext,
    as_of: datetime | None,
    within_days: int,
    property_code: str | None,
    by_property_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Leases whose term ends soon, with the notice deadline and any open option."""
    target = app.day_of(as_of)
    if by_property_flag or by_month_flag:
        expiring_rows = ExpiringService(app.database, app.audit).expiring(
            as_of=target, within_days=within_days, property_code=property_code
        )
        if by_month_flag:
            months = expiring_by_month(expiring_rows)
            if csv_path is not None:
                return write_sheet_answer(
                    app, csv_path, expiring_by_month_csv(months), unit="months"
                )
            body = table(
                ["month", "leases", "rent"],
                [[item.month, str(item.leases), money_column(item.rent_cents)] for item in months],
            )
            return EXIT_ANSWERED, choose(
                app.json_mode,
                [
                    {"month": item.month, "leases": item.leases, "rent_cents": item.rent_cents}
                    for item in months
                ],
                body or "no term ends in this window",
            )
        properties = expiring_by_property(expiring_rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, expiring_by_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "leases", "rent", "with option", "soonest"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    money_column(item.rent_cents),
                    str(item.with_option),
                    f"{item.soonest_days_left} d",
                ]
                for item in properties
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "leases": item.leases,
                    "rent_cents": item.rent_cents,
                    "with_option": item.with_option,
                    "soonest_days_left": item.soonest_days_left,
                }
                for item in properties
            ],
            body or "no term ends in this window",
        )
    rows = ExpiringService(app.database, app.audit).expiring(
        as_of=target, within_days=within_days, property_code=property_code
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, expiring_csv(rows), unit="leases")
    text = table(
        ["lease", "tenant", "property", "unit", "ends", "days left", "notice by", "rent", "option"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                row.end_date.isoformat(),
                str(row.days_left),
                row.notice_deadline.isoformat(),
                money_column(row.base_rent_cents),
                "open" if row.open_options else "none",
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, rows, text or f"nothing ending in the next {within_days} days"
    )


@report_group.command("forecast")
@AS_OF_OPTION
@click.option("--months", default=12, show_default=True, type=click.IntRange(1, 120))
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the rent changes up per month instead of listing every change.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_forecast(
    app: AppContext,
    as_of: datetime | None,
    months: int,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Rent changes due in the coming months."""

    target = app.day_of(as_of)
    rows = ReportService(app.database, app.audit).escalation_forecast(as_of=target, months=months)
    if by_month_flag:
        by_month = forecast_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, rent_changes_by_month_csv(by_month), unit="months"
            )
        body = table(
            ["month", "changes", "added a month"],
            [[item.month, str(item.changes), money_column(item.added_cents)] for item in by_month],
        )
        return EXIT_ANSWERED, choose(app.json_mode, by_month, body or "no rent change is due")

    if csv_path is not None:
        return write_sheet_answer(app, csv_path, forecast_csv(rows), unit="changes")
    text = table(
        ["effective", "lease", "tenant", "kind", "from", "to", "change"],
        [
            [
                row.effective_date.isoformat(),
                row.lease_code,
                row.tenant,
                row.kind,
                money_column(row.current_rent_cents),
                money_column(row.new_rent_cents),
                money_column(row.new_rent_cents - row.current_rent_cents),
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(app.json_mode, rows, text or "no escalations due")


@report_group.command("audit")
@click.option("--entity", required=True, help="Entity name, e.g. lease or invoice.")
@click.option("--entity-id", required=True, help="Entity id or code as recorded.")
@csv_option("Write the same entries to a spreadsheet instead of printing them.")
@pass_app
def report_audit(
    app: AppContext, entity: str, entity_id: str, csv_path: str | None
) -> tuple[int, str]:
    """Every recorded change to one record."""

    entries = ReportService(app.database, app.audit).audit_history(
        entity=entity, entity_id=entity_id
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, audit_csv(entries), unit="entries")
    text = table(
        ["when", "actor", "action", "details"],
        [
            [entry.occurred_at, entry.actor, entry.action, str(dict(entry.details))]
            for entry in entries
        ],
    )
    return EXIT_ANSWERED, choose(app.json_mode, entries, text or "no audit entries")


GROUPS = (report_group,)
