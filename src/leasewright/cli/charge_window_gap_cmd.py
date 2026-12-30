"""The days between one charge ending and the next one starting."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import charge_window_gap_csv
from leasewright.service.charge_window_gap import ChargeWindowGapService


@report_group.command("charge-window-gap")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_charge_window_gap(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Where one charge ended and the next began, leaving days nothing bills."""
    service = ChargeWindowGapService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, charge_window_gap_csv(rows), unit="gaps")
    body = table(
        ["lease", "property", "code", "gap", "days"],
        [
            [
                row.lease_code,
                row.property_code,
                row.charge_code,
                f"{row.gap_start} to {row.gap_end}",
                str(row.days),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.gaps} holes across {total.windows} charge windows, {total.days} days nothing "
        "bills",
    )
    payload = {
        "gaps": [{**asdict(row), "days": row.days} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no charge has a hole")
