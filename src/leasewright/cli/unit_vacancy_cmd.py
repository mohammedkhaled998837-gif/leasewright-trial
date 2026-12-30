"""How often each unit stood empty inside a window.

Its own module rather than another command on `vacancy_report_cmd`, which already carries the gap
report and the worklist.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    unit_vacancy_csv,
    unit_vacancy_gap_csv,
    vacancy_bands_csv,
    vacancy_by_property_csv,
)
from leasewright.service.unit_vacancy import UnitVacancyService, by_band, by_property
from leasewright.service.unit_vacancy import by_gap_band as vacancy_by_gap_band

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("unit-vacancy")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the empty days up per property instead of listing every unit.",
)
@click.option(
    "--by-gap",
    "by_gap_flag",
    is_flag=True,
    help="Band the units by their longest gap instead of listing every unit.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the units by their longest empty stretch instead of listing every unit.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_unit_vacancy(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_band_flag: bool,
    by_gap_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which units keep coming back empty, and how long each gap ran."""
    rows = UnitVacancyService(app.database, app.audit).rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_gap_flag:
        gaps = vacancy_by_gap_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, unit_vacancy_gap_csv(gaps), unit="bands")
        body = table(
            ["longest gap", "units", "days"],
            [[item.band, str(item.units), str(item.days)] for item in gaps],
        )
        return EXIT_ANSWERED, choose(app.json_mode, gaps, body or "no unit stood empty")
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, vacancy_bands_csv(bands), unit="bands")
        body = table(
            ["longest gap", "units", "days empty"],
            [[item.band, str(item.units), str(item.days)] for item in bands],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [{"band": item.band, "units": item.units, "days": item.days} for item in bands],
            body or "no unit sat empty in this window",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, vacancy_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "units", "gaps", "days", "longest", "average"],
            [
                [
                    item.property_code,
                    str(item.units),
                    str(item.gaps),
                    str(item.days),
                    str(item.longest_gap_days),
                    str(item.average_gap_days),
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "units": item.units,
                    "gaps": item.gaps,
                    "days": item.days,
                    "longest_gap_days": item.longest_gap_days,
                    "average_gap_days": item.average_gap_days,
                }
                for item in totals
            ],
            body or "no unit stood empty in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, unit_vacancy_csv(rows), unit="units")
    body = table(
        ["property", "unit", "gaps", "days", "longest", "average", "last empty to"],
        [
            [
                row.property_code,
                row.unit_code,
                str(row.gaps),
                str(row.days),
                str(row.longest_gap_days),
                str(row.average_gap_days),
                "" if row.last_empty_to is None else row.last_empty_to.isoformat(),
            ]
            for row in rows
        ],
    )
    if rows:
        repeat = sum(1 for row in rows if row.empties_often)
        body = section(body, f"{repeat} unit(s) stood empty more than once in the window")
    payload = [{**asdict(row), "empties_often": row.empties_often} for row in rows]
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "no unit stood empty in this window"
    )


GROUPS = ()
