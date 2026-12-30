"""The vacancy report: the days each unit stood empty between one tenancy and the next.

Its own module rather than another command on `report_cmd`, which is already past the size
where the next command belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, table
from leasewright.cli.report_cmd import (
    PROPERTY_OPTION,
    period_options,
    report_group,
    write_sheet_answer,
)
from leasewright.io.exports import (
    vacancy_band_csv,
    vacancy_csv,
    vacancy_totals_csv,
    vacant_units_band_csv,
    vacant_units_by_property_csv,
    vacant_units_csv,
)
from leasewright.service.vacancy import VacancyService, gaps_by_band, vacant_by_band


@report_group.command("vacancy")
@period_options
@PROPERTY_OPTION
@click.option(
    "--min-days",
    default=1,
    show_default=True,
    type=click.IntRange(min=1),
    help="Only gaps at least this long.",
)
@click.option(
    "--open-only",
    is_flag=True,
    help="Only the gaps nothing has closed: units empty right now.",
)
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the gaps up per property instead of listing every one.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the empty stretches by how long they ran instead of listing every one.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_vacancy(
    app: AppContext,
    period_start: datetime,
    period_end: datetime,
    property_code: str | None,
    min_days: int,
    by_property: bool,
    by_band_flag: bool,
    open_only: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Days each unit sat empty inside the window, with the leases either side of it."""
    rows = VacancyService(app.database, app.audit).vacancies(
        period_start=period_start.date(),
        period_end=period_end.date(),
        property_code=property_code,
    )
    rows = [row for row in rows if row.days >= min_days]
    if open_only:
        rows = [row for row in rows if row.before_lease is None]
    if by_band_flag:
        bands = gaps_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, vacancy_band_csv(bands), unit="bands")
        text = table(
            ["band", "gaps", "lost rent"],
            [[item.band, str(item.gaps), money_column(item.lost_rent_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, text or "no unit stood empty")
    if by_property:
        totals = VacancyService(app.database, app.audit).totals(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, vacancy_totals_csv(totals), unit="properties")
        text = table(
            ["property", "gaps", "days", "lost rent"],
            [
                [
                    item.property_code,
                    str(item.gaps),
                    str(item.days),
                    money_column(item.lost_rent_cents),
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, totals, text or "no unit stood empty in this window"
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, vacancy_csv(rows), unit="gaps")
    total = sum(row.days for row in rows)
    text = table(
        ["property", "unit", "empty from", "empty to", "days", "lost rent", "after", "before"],
        [
            [
                row.property_code,
                row.unit_code,
                row.gap_start.isoformat(),
                row.gap_end.isoformat(),
                str(row.days),
                money_column(row.lost_rent_cents),
                row.after_lease or "-",
                row.before_lease or "-",
            ]
            for row in rows
        ],
    )
    if rows:
        lost = sum(row.lost_rent_cents for row in rows)
        text += f"\n\nempty in total {total} days, {money_column(lost)} of rent"
    payload = [{**asdict(row), "lost_rent_cents": row.lost_rent_cents} for row in rows]
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, text or "no unit stood empty in this window"
    )


@report_group.command("vacant-units")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the empty units up per property instead of listing every unit.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the empty units by how long they have been empty instead of listing them.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_vacant_units(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_property_flag: bool,
    by_band_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Units with nothing let in them today, and how long each has been empty."""
    target = app.day_of(as_of)
    service = VacancyService(app.database, app.audit)
    rows = service.vacant_units(as_of=target, property_code=property_code)
    if by_band_flag:
        bands = vacant_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, vacant_units_band_csv(bands), unit="bands")
        body = table(
            ["band", "units", "rent asked"],
            [[item.band, str(item.units), money_column(item.rent_asked_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "every unit is let")
    if by_property_flag:
        totals = service.vacant_by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, vacant_units_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "units", "empty days", "rent asked"],
            [
                [
                    total.property_code,
                    str(total.units),
                    str(total.empty_days),
                    money_column(total.rent_asked_cents),
                ]
                for total in totals
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, totals, body or "every unit is let")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, vacant_units_csv(rows), unit="units")
    text = table(
        ["property", "unit", "last lease", "empty since", "days", "rent asked"],
        [
            [
                row.property_code,
                row.unit_code,
                row.last_lease or "never let",
                "" if row.last_end is None else row.last_end.isoformat(),
                "" if row.days_vacant is None else str(row.days_vacant),
                money_column(row.market_rent_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        asked = sum(row.market_rent_cents for row in rows)
        text += f"\n\n{len(rows)} units empty, {money_column(asked)} a month asked for them"
    return EXIT_ANSWERED, choose(app.json_mode, rows, text or "every unit is let")
