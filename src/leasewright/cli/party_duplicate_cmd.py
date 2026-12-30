"""Parties entered twice under the same legal name."""

from __future__ import annotations

from dataclasses import asdict

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import party_duplicate_csv
from leasewright.service.party_duplicate import PartyDuplicateService


@report_group.command("party-duplicate")
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_party_duplicate(app: AppContext, csv_path: str | None) -> tuple[int, str]:
    """Which legal names are carried by more than one party code."""
    service = PartyDuplicateService(app.database, app.audit)
    rows, total = service.rows()
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, party_duplicate_csv(rows), unit="names")
    body = table(
        ["legal name", "codes", "code list", "as entered"],
        [[row.legal_name, str(row.codes), row.code_list, row.names] for row in rows],
    )
    answer = section(
        body,
        f"{total.repeated_names} legal names carry {total.extra_codes} extra party codes of "
        f"{total.parties}, so the same tenant is counted more than once",
    )
    payload = {"rows": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, answer or "every party code is a separate name"
    )
