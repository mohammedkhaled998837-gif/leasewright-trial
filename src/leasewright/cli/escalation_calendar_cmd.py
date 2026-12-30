"""Every rent step the portfolio takes inside a window, priced either side of the step."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    escalation_calendar_csv,
    step_audit_by_code_csv,
    step_audit_by_property_csv,
    step_audit_csv,
    steps_by_month_csv,
    steps_by_property_csv,
    steps_by_tenant_csv,
    steps_by_year_csv,
)
from leasewright.service.escalation_calendar import (
    EscalationCalendarService,
    EscalationStep,
    StepAuditService,
    steps_by_property,
)
from leasewright.service.escalation_calendar import by_tenant as steps_by_tenant
from leasewright.service.escalation_calendar import by_year as steps_by_year
from leasewright.service.step_totals import steps_by_month

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("escalations")
@click.option("--from", "from_date", required=True, type=DAY, help="First step date to include.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last step date to include.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the steps up per property instead of listing every lease.",
)
@click.option(
    "--by-year",
    "by_year_flag",
    is_flag=True,
    help="Add the steps up per year they take effect in instead of listing every step.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the steps up per tenant instead of listing every step.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the steps up per month they take effect in instead of listing every lease.",
)
@csv_option("Write the same steps to a spreadsheet instead of printing them.")
@pass_app
def report_escalations(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_month_flag: bool,
    by_tenant_flag: bool,
    by_year_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Every agreed rent step dated in the window, with the rent it lands on."""
    service = EscalationCalendarService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_year_flag:
        years = steps_by_year(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, steps_by_year_csv(years), unit="years")
        body = table(
            ["year", "steps", "a month"],
            [[item.year, str(item.steps), money_column(item.step_cents)] for item in years],
        )
        return EXIT_ANSWERED, choose(app.json_mode, years, body or "no rent step in this window")
    if by_tenant_flag:
        tenants = steps_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, steps_by_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "steps", "a month"],
            [[item.tenant, str(item.steps), money_column(item.step_cents)] for item in tenants],
        )
        return EXIT_ANSWERED, choose(app.json_mode, tenants, body or "no rent step in this window")
    if by_month_flag:
        months = steps_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, steps_by_month_csv(months), unit="months")
        body = table(
            ["month", "steps", "leases", "a month"],
            [
                [item.month, str(item.steps), str(item.leases), money_column(item.step_cents)]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, months, body or "no rent step in this window")
    if by_property_flag:
        totals = steps_by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, steps_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "steps", "leases", "a month"],
            [
                [
                    item.property_code,
                    str(item.steps),
                    str(item.leases),
                    money_column(item.step_cents),
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "steps": item.steps,
                    "leases": item.leases,
                    "step_cents": item.step_cents,
                }
                for item in totals
            ],
            body or "nothing steps up in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, escalation_calendar_csv(rows), unit="steps")
    count, added, reductions = service.totals(rows)
    body = table(
        ["effective", "lease", "tenant", "property", "kind", "change", "before", "after", "step"],
        [
            [
                step.effective_date.isoformat(),
                step.lease_code,
                step.tenant,
                step.property_code,
                step.kind,
                stated_change(step),
                money_column(step.rent_before_cents),
                money_column(step.rent_after_cents),
                money_column(step.step_cents),
            ]
            for step in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{count} step(s)  {money_column(added)} a month  {reductions} go the other way",
        )
    payload = {
        "steps": [
            {**asdict(step), "step_cents": step.step_cents, "step_bp": step.step_bp}
            for step in rows
        ],
        "step_cents": added,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "nothing steps up in this window")


@report_group.command("step-audit")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the findings per property instead of listing every lease.",
)
@click.option(
    "--by-code",
    "by_code_flag",
    is_flag=True,
    help="Count the findings by kind instead of listing every lease.",
)
@csv_option("Write the same findings to a spreadsheet instead of printing them.")
@pass_app
def report_step_audit(
    app: AppContext,
    as_of: object,
    property_code: str | None,
    by_property_flag: bool,
    by_code_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """The rent steps that cannot be billed, and the ones nobody can explain."""
    service = StepAuditService(app.database, app.audit)
    findings = service.findings(as_of=app.day_of(as_of), property_code=property_code)  # type: ignore[arg-type]
    if by_code_flag:
        codes = service.by_code(findings)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, step_audit_by_code_csv(codes), unit="kinds")
        body = table(
            ["code", "findings", "cannot be billed"],
            [[item.code, str(item.findings), str(item.high)] for item in codes],
        )
        return EXIT_ANSWERED, choose(app.json_mode, codes, body or "every rent step can be billed")
    if by_property_flag:
        totals = service.by_property(findings)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, step_audit_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "findings", "cannot be billed"],
            [[total.property_code, str(total.findings), str(total.high)] for total in totals],
        )
        return EXIT_ANSWERED, choose(app.json_mode, totals, body or "every rent step can be billed")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, step_audit_csv(findings), unit="findings")
    count, high = service.totals(findings)
    body = table(
        ["code", "lease", "tenant", "property", "what is wrong"],
        [
            [
                finding.code,
                finding.lease_code,
                finding.tenant,
                finding.property_code,
                finding.detail,
            ]
            for finding in findings
        ],
    )
    if findings:
        body = section(
            body,
            f"{count} finding(s)  {high} of them mean the rent cannot be priced from its steps",
        )
    payload = {
        "findings": [{**asdict(finding), "is_high": finding.is_high} for finding in findings],
        "high": high,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "every rent step can be billed")


def stated_change(step: EscalationStep) -> str:
    """What was agreed, as a percent or as an amount, whichever the escalation carries."""
    if step.percent_bp is not None:
        return f"{step.percent_bp / 100:.2f}%"
    if step.amount_cents is not None:
        return money_column(step.amount_cents)
    return "cpi"


GROUPS = ()
