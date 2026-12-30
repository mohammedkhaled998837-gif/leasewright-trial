"""Commands for a lease's money terms: escalations, charges and percentage rent."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.import_view import run_import
from leasewright.cli.lease_cmd import lease_group
from leasewright.cli.options import AMOUNT_CENTS_OPTION, csv_option
from leasewright.cli.render import choose, key_values, money_column, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.domain.billing import double_rent_message, rent_charge_overlaps_base_rent
from leasewright.io.csv_charges import import_charges
from leasewright.io.exports import escalations_csv, lease_charges_csv
from leasewright.models.enums import EscalationKind, Frequency
from leasewright.observability import log
from leasewright.service.disposition import DispositionService
from leasewright.service.renewals import RenewalService
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import EscalationStore, LeaseChargeStore


@lease_group.group("escalation")
def escalation_group() -> None:
    """Manage rent escalations."""


@escalation_group.command("add")
@click.argument("lease_code")
@click.option("--effective", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option(
    "--kind", required=True, type=click.Choice([member.value for member in EscalationKind])
)
@click.option("--percent-bp", default=None, type=int, help="Basis points, so 3% is 300.")
@click.option("--amount-cents", default=None, type=int)
@click.option("--floor-bp", default=None, type=int, help="CPI floor in basis points.")
@click.option("--cap-bp", default=None, type=int, help="CPI cap in basis points.")
@click.option("--note", default=None)
@pass_app
def escalation_add(
    app: AppContext,
    lease_code: str,
    effective: datetime,
    kind: str,
    percent_bp: int | None,
    amount_cents: int | None,
    floor_bp: int | None,
    cap_bp: int | None,
    note: str | None,
) -> tuple[int, str]:
    """Add an escalation step to a lease."""

    lease = app.lease(lease_code)
    record = EscalationStore(app.database, app.audit).add(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        effective_date=effective.date(),
        kind=kind,
        percent_bp=percent_bp,
        amount_cents=amount_cents,
        floor_bp=floor_bp,
        cap_bp=cap_bp,
        note=note,
    )
    text = key_values(
        [
            ("lease", lease_code),
            ("effective", record.effective_date.isoformat()),
            ("kind", record.kind.value),
            ("percent bp", str(record.percent_bp) if record.percent_bp is not None else "-"),
            (
                "amount",
                money_column(record.amount_cents) if record.amount_cents is not None else "-",
            ),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, text)


@escalation_group.command("list")
@click.argument("lease_code")
@csv_option("Write the same steps to a spreadsheet instead of printing them.")
@pass_app
def escalation_list(app: AppContext, lease_code: str, csv_path: str | None) -> tuple[int, str]:
    """List a lease's escalation steps and the rent schedule they produce."""

    lease = app.lease(lease_code)
    steps = EscalationStore(app.database, app.audit).all(lease.id)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, escalations_csv(steps), unit="steps")
    return answer_table(
        app,
        ["effective", "kind", "percent bp", "amount", "floor", "cap"],
        [
            [
                step.effective_date.isoformat(),
                step.kind.value,
                str(step.percent_bp) if step.percent_bp is not None else "-",
                money_column(step.amount_cents) if step.amount_cents is not None else "-",
                str(step.floor_bp) if step.floor_bp is not None else "-",
                str(step.cap_bp) if step.cap_bp is not None else "-",
            ]
            for step in steps
        ],
        payload=steps,
        empty="no escalation steps",
    )


@escalation_group.command("remove")
@click.argument("escalation_id", type=int)
@pass_app
def escalation_remove(app: AppContext, escalation_id: int) -> tuple[int, str]:
    """Take back a rent step that has not taken effect yet."""
    EscalationStore(app.database, app.audit).remove(
        escalation_id, **app.stamp_kwargs(), today=app.day_of(None)
    )
    text = key_values([("removed", str(escalation_id)), ("steps left", "none billed on it")])
    return EXIT_ANSWERED, choose(app.json_mode, {"removed": escalation_id}, text)


@lease_group.group("charge")
def charge_group() -> None:
    """Manage recurring lease charges."""


@charge_group.command("add")
@click.argument("lease_code")
@click.option("--charge-code", required=True)
@AMOUNT_CENTS_OPTION
@click.option(
    "--frequency", required=True, type=click.Choice([member.value for member in Frequency])
)
@click.option("--start", "start_date", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--end", "end_date", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@pass_app
def charge_add(
    app: AppContext,
    lease_code: str,
    charge_code: str,
    amount_cents: int,
    frequency: str,
    start_date: datetime,
    end_date: datetime | None,
) -> tuple[int, str]:
    """Attach a recurring charge to a lease."""

    lease = app.lease(lease_code)
    code = ChargeCodeStore(app.database, app.audit).by_code(charge_code)
    record = LeaseChargeStore(app.database, app.audit).add(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        charge_code_id=code.id,
        amount_cents=amount_cents,
        frequency=frequency,
        start_date=start_date.date(),
        end_date=None if end_date is None else end_date.date(),
    )
    text = key_values(
        [
            ("lease", lease_code),
            ("charge code", charge_code),
            ("amount", money_column(record.amount_cents)),
            ("frequency", record.frequency.value),
            ("from", record.start_date.isoformat()),
            ("to", record.end_date.isoformat() if record.end_date else "open ended"),
        ]
    )
    warning = (
        double_rent_message(lease, code) if rent_charge_overlaps_base_rent(lease, code) else None
    )
    if warning is not None:
        # Logged as well as printed: the person who reviews the invoice is not the
        # person who added the charge, so the warning has to survive the terminal.
        log().warning("rent charge on a lease that bills base rent", lease=lease.code)
        text = f"{text}\n\nwarning: {warning}"
    return EXIT_ANSWERED, choose(app.json_mode, {"charge": record, "warning": warning}, text)


@charge_group.command("list")
@click.argument("lease_code")
@csv_option("Write the same charges to a spreadsheet instead of printing them.")
@pass_app
def charge_list(app: AppContext, lease_code: str, csv_path: str | None) -> tuple[int, str]:
    """List a lease's recurring charges."""

    lease = app.lease(lease_code)
    records = LeaseChargeStore(app.database, app.audit).all(lease.id)
    # The listing speaks the codes a person typed, not the ids the table stores.
    codes = {code.id: code.code for code in ChargeCodeStore(app.database, app.audit).all()}
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, lease_charges_csv(records, codes), unit="charges")
    return answer_table(
        app,
        ["charge code", "amount", "frequency", "from", "to"],
        [
            [
                codes.get(record.charge_code_id, str(record.charge_code_id)),
                money_column(record.amount_cents),
                record.frequency.value,
                record.start_date.isoformat(),
                record.end_date.isoformat() if record.end_date else "open",
            ]
            for record in records
        ],
        payload=records,
        empty="no recurring charges",
    )


@lease_group.group("option")
def option_group() -> None:
    """Manage renewal, termination and purchase options."""


@charge_group.command("revise")
@click.argument("lease_code")
@click.option("--charge-code", required=True, help="The code the charge runs on.")
@AMOUNT_CENTS_OPTION
@click.option(
    "--on",
    "on_date",
    required=True,
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="The first day the new amount bills.",
)
@pass_app
def charge_revise(
    app: AppContext, lease_code: str, charge_code: str, amount_cents: int, on_date: datetime
) -> tuple[int, str]:
    """Change what a running charge bills, in one step and with no gap."""
    lease = app.lease(lease_code)
    code = ChargeCodeStore(app.database, app.audit).by_code(charge_code)
    previous, current = LeaseChargeStore(app.database, app.audit).revise(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        charge_code_id=code.id,
        amount_cents=amount_cents,
        on_date=on_date.date(),
    )
    text = key_values(
        [
            ("lease", lease_code),
            ("charge code", charge_code),
            ("was", money_column(previous.amount_cents)),
            ("now", money_column(current.amount_cents)),
            ("from", current.start_date.isoformat()),
            ("previous ended", previous.end_date.isoformat() if previous.end_date else "open"),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, {"previous": previous, "current": current}, text)


@charge_group.command("end")
@click.argument("lease_code")
@click.option("--charge-code", required=True, help="The code the charge runs on.")
@click.option(
    "--on",
    "end_date",
    required=True,
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="The last day the charge bills.",
)
@pass_app
def charge_end(
    app: AppContext, lease_code: str, charge_code: str, end_date: datetime
) -> tuple[int, str]:
    """Stop a recurring charge, keeping every line it already billed."""
    lease = app.lease(lease_code)
    code = ChargeCodeStore(app.database, app.audit).by_code(charge_code)
    record = LeaseChargeStore(app.database, app.audit).end(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        charge_code_id=code.id,
        end_date=end_date.date(),
    )
    text = key_values(
        [
            ("lease", lease_code),
            ("charge code", charge_code),
            ("amount", money_column(record.amount_cents)),
            ("frequency", record.frequency.value),
            ("from", record.start_date.isoformat()),
            ("to", record.end_date.isoformat() if record.end_date else "open ended"),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, text)


@charge_group.command("import")
@click.argument("source", type=click.Path(exists=True, dir_okay=False, readable=True))
@pass_app
def charge_import(app: AppContext, source: str) -> tuple[int, str]:
    """Create recurring charges from a CSV file, reporting any rows refused."""

    return run_import(app, source, import_charges, noun="charge")


@lease_group.command("renew")
@click.argument("lease_code")
@click.option("--on", "on", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--end", "end_date", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--bump-bp", default=0, show_default=True, type=click.IntRange(min=0))
@click.option("--option", "option_id", default=None, type=int)
@click.option(
    "--carry-charges",
    is_flag=True,
    help="Copy the old lease's recurring charges onto the successor.",
)
@click.option(
    "--carry-escalations",
    is_flag=True,
    help="Copy the escalation steps that fall inside the new term.",
)
@click.option(
    "--carry-abatements",
    is_flag=True,
    help="Copy the concession windows that run into the new term.",
)
@pass_app
def lease_renew(
    app: AppContext,
    lease_code: str,
    on: datetime,
    end_date: datetime,
    bump_bp: int,
    option_id: int | None,
    carry_charges: bool,
    carry_escalations: bool,
    carry_abatements: bool,
) -> tuple[int, str]:
    """Exercise a renewal option and create the successor lease."""
    result = RenewalService(app.database, app.audit).renew(
        lease_code=lease_code,
        on=on.date(),
        end_date=end_date.date(),
        **app.stamp_kwargs(),
        rent_bump_bp=bump_bp,
        option_id=option_id,
        carry_charges=carry_charges,
        carry_escalations=carry_escalations,
        carry_abatements=carry_abatements,
    )
    text = key_values(
        [
            ("current lease", lease_code),
            ("successor", result.successor.code),
            ("new term", f"{result.successor.start_date} to {result.successor.end_date}"),
            ("new rent", money_column(result.rent_cents)),
            ("option", str(result.exercised_option.id) if option_id is not None else "none"),
            ("charges carried", str(result.carried_charges)),
            ("escalations carried", str(result.carried_escalations)),
            ("abatements carried", str(result.carried_abatements)),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "successor": result.successor,
            "rent_cents": result.rent_cents,
            "option": result.exercised_option,
            "carried_charges": result.carried_charges,
            "carried_escalations": result.carried_escalations,
            "carried_abatements": result.carried_abatements,
        },
        text,
    )


@lease_group.command("disposition")
@click.argument("lease_code")
@click.option(
    "--apply",
    "apply_now",
    is_flag=True,
    default=False,
    help="Record it: the deposit pays the arrears and the balance is refunded.",
)
@click.option("--on", "settled_on", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@pass_app
def lease_disposition(
    app: AppContext, lease_code: str, apply_now: bool, settled_on: datetime | None
) -> tuple[int, str]:
    """Final accounting for a terminated lease: arrears against the deposit.

    Without ``--apply`` it only reports. With it, the deposit is applied to the
    open invoices as a payment from the deposit, the deduction and the refund are
    recorded against the deposit ledger, and the disposition is printed again as
    it stands after settling.
    """
    service = DispositionService(app.database, app.audit)
    if apply_now:
        result = service.settle(
            lease_code=lease_code,
            settled_on=app.today if settled_on is None else settled_on.date(),
            **app.stamp_kwargs(),
        )
    else:
        result = service.build(lease_code=lease_code)
    text = key_values(
        [
            ("lease", result.lease_code),
            ("tenant", result.tenant),
            ("terminated", result.terminated_on.isoformat()),
            ("arrears", money_column(result.arrears_cents)),
            ("deposit held", money_column(result.deposit_held_cents)),
            ("deducted", money_column(result.deposit_deducted_cents)),
            ("deposit balance", money_column(result.deposit_balance_cents)),
            ("refund due", money_column(result.refund_due_cents)),
            ("tenant owes", money_column(result.tenant_owes_cents)),
            ("guaranteed", money_column(result.guaranteed_cents)),
        ]
    )
    if result.guarantees:
        text += "\n\n" + table(
            ["guarantor", "cap", "expires", "covers", "limited by"],
            [
                [
                    coverage.name,
                    "-" if coverage.cap_cents is None else money_column(coverage.cap_cents),
                    "-" if coverage.expires_on is None else coverage.expires_on.isoformat(),
                    money_column(coverage.covered_cents),
                    coverage.limited_by,
                ]
                for coverage in result.guarantees
            ],
        )
    if result.arrears:
        text += "\n\n" + table(
            ["invoice", "due", "outstanding"],
            [
                [line.number, line.due_date.isoformat(), money_column(line.outstanding_cents)]
                for line in result.arrears
            ],
        )
    return EXIT_ANSWERED, choose(app.json_mode, result, text)


GROUPS = (lease_group,)
