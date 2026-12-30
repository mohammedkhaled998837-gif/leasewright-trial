"""The command line: parse, call, format.

Every command follows the same shape. It builds an :class:`AppContext`, calls
one store or domain function, and renders the result. Failures are caught in
one place and turned into the documented exit status, so no command can invent
its own.
"""

from __future__ import annotations

import functools
import os
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import click

from leasewright.cli.context import ACTOR_ENV_VAR, AppContext, build_context, resolve_actor
from leasewright.cli.render import as_json
from leasewright.errors import (
    EXIT_ANSWERED,
    EXIT_NEGATIVE,
    EXIT_UNUSABLE,
    LeasewrightError,
)
from leasewright.observability import (
    capture_exception,
    command_span,
    configure_logging,
    init_error_tracking,
)
from leasewright.version import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--db",
    "database_path",
    default="leasewright.db",
    envvar="LEASEWRIGHT_DB",
    show_default=True,
    help="Path to the leasewright database file. Defaults to $LEASEWRIGHT_DB.",
)
@click.option(
    "--actor",
    default=None,
    help=f"Who is making the change. Defaults to ${ACTOR_ENV_VAR}.",
)
@click.option("--json", "json_mode", is_flag=True, help="Emit machine-readable JSON.")
@click.version_option(__version__, "--version", prog_name="leasewright")
@click.pass_context
def main(ctx: click.Context, database_path: str, actor: str | None, json_mode: bool) -> None:
    """Lease administration and rent-roll engine."""
    ctx.ensure_object(dict)
    ctx.obj["database_path"] = database_path
    ctx.obj["actor"] = resolve_actor(actor)
    ctx.obj["json"] = json_mode
    # Logging is configured once, here, so every command's log line has the same
    # shape and stderr never carries a stray print. Error reporting is switched on in
    # the same place: it reads $LEASEWRIGHT_SENTRY_DSN per run and stays off without one.
    configure_logging()
    init_error_tracking()


def context_for(ctx: click.Context) -> AppContext:
    """Open the database for one command, closing it when the command ends."""
    parent = ctx.find_object(dict)
    if parent is None:
        raise click.ClickException("the command must run under the leasewright group")
    existing = parent.get("app_context")
    if isinstance(existing, AppContext):
        return existing
    built = build_context(parent["database_path"], parent["actor"], bool(parent.get("json", False)))
    ctx.call_on_close(built.database.close)
    parent["app_context"] = built
    return built


def actor_for_logging(ctx: click.Context) -> str | None:
    parent = ctx.find_object(dict)
    actor = parent.get("actor") if parent else None
    return actor or None


def wants_json(ctx: click.Context) -> bool:
    parent = ctx.find_object(dict)
    return bool(parent and parent.get("json"))


def pass_app(body: Callable[..., tuple[int, str]]) -> Callable[..., tuple[int, str]]:
    """Run a command body with the application context and the exit mapping.

    Commands write ``def show(app: AppContext, code: str) -> tuple[int, str]`` and
    decorate with ``@pass_app``; this wrapper supplies ``app`` and hands the
    result to :func:`run`, so no command repeats that wiring.
    """

    @functools.wraps(body)
    def wrapper(*args: Any, **kwargs: Any) -> tuple[int, str]:
        ctx = click.get_current_context()
        return run(ctx, lambda app: body(app, *args, **kwargs))

    return wrapper


def run(ctx: click.Context, action: Callable[[AppContext], tuple[int, str]]) -> tuple[int, str]:
    """Execute a command body, mapping every failure to its exit status.

    Opening the database and building the config happen inside the same guard:
    a missing actor or an unreadable database is an unusable-input failure with
    exit status 2, not a crash with a traceback.
    """
    command = " ".join(ctx.command_path.split()[1:]) or ctx.command_path
    try:
        with command_span(command, actor=actor_for_logging(ctx)):
            app = context_for(ctx)
            status, output = action(app)
    except LeasewrightError as error:
        if wants_json(ctx):
            click.echo(as_json(error.to_payload()), err=True)
        else:
            click.echo(f"error: {error}", err=True)
        sys.exit(error.exit_status)
    except Exception as error:
        # An unexpected crash is the one thing nobody is watching for: it goes into
        # the install's own journal and, when a DSN is configured, to Sentry.
        record_unexpected(command, error, database_path_for(ctx))
        raise
    if output:
        click.echo(output)
    sys.exit(status)


def database_path_for(ctx: click.Context) -> str:
    """The database this run was pointed at, read the same way the command reads it.

    The journal used to read only $LEASEWRIGHT_DB, so a run given ``--db`` journalled its
    crash into whichever database the variable named, or into a new file beside the
    working directory. The crash belongs in the database that crashed.
    """
    parent = ctx.find_object(dict)
    chosen = parent.get("database_path") if parent else None
    if isinstance(chosen, str) and chosen:
        return chosen
    return os.environ.get("LEASEWRIGHT_DB", "leasewright.db")


def record_unexpected(command: str, error: BaseException, database_path: str) -> None:
    """Write a crash to the journal, then report it, without masking the crash."""
    capture_exception(error)
    try:
        from leasewright.audit import AuditTrail
        from leasewright.db.connection import Database
        from leasewright.error_journal import ErrorJournal

        with Database.open(database_path) as database:
            ErrorJournal(database, AuditTrail(database)).record(
                occurred_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                command=command,
                error_code=type(error).__name__,
                message=str(error),
                error=error,
            )
    except Exception:
        return


def register_commands() -> None:
    """Attach every command group. Imported here so the groups can import this module."""
    _attach_groups(_command_modules())
    # A module that attaches its own commands to another module's group registers on import,
    # so importing it is the registration; there is nothing else to add here.


def _command_modules() -> tuple[Any, ...]:
    """Every CLI module, imported here because each of them imports this module back."""
    from leasewright.cli import (
        abatement_billed_cmd,
        abatement_stack_cmd,
        adjust_heavy_cmd,
        adjustment_register_cmd,
        admin_cmd,
        admin_ops_cmd,
        aging_cmd,
        allocation_spread_cmd,
        arrears_cmd,
        arrears_intensity_cmd,
        arrears_velocity_cmd,
        audit_trail_cmd,
        bad_debt_rate_cmd,
        billing_cmd,
        billing_gaps_cmd,
        billing_lag_cmd,
        billing_months_cmd,
        cam_allocated_cmd,
        cam_budget_gap_cmd,
        cam_burden_cmd,
        cam_cmd,
        cam_lease_cover_cmd,
        cam_recovery_cmd,
        cam_report_cmd,
        cam_true_up_queue_cmd,
        cam_year_cmd,
        cash_before_bill_cmd,
        cash_cross_lease_cmd,
        cash_forecast_cmd,
        charge_code_cmd,
        charge_idle_cmd,
        charge_register_cmd,
        charge_unposted_cmd,
        charge_vs_line_cmd,
        charge_window_gap_cmd,
        close_check_cmd,
        collection_days_cmd,
        contracted_income_cmd,
        correction_rate_cmd,
        cost_ratio_cmd,
        coverage_cmd,
        data_audit_cmd,
        deposit_after_end_cmd,
        deposit_gap_cmd,
        deposit_hold_gap_cmd,
        deposit_interest_cmd,
        deposit_movements_cmd,
        deposit_open_cmd,
        deposit_refund_queue_cmd,
        deposit_return_cmd,
        deposit_runway_cmd,
        deposit_shortfall_cmd,
        dunning_cmd,
        escalation_calendar_cmd,
        escalation_gap_cmd,
        escalation_missing_cmd,
        escalation_unbilled_cmd,
        expiry_ladder_cmd,
        exposure_report_cmd,
        fee_yield_cmd,
        first_bill_cmd,
        guarantee_cover_cmd,
        guarantee_expiry_cmd,
        guarantee_expiry_gap_cmd,
        holdover_report_cmd,
        income_density_cmd,
        insurance_expiry_cmd,
        insurance_gap_cmd,
        invoice_adjust_cmd,
        invoice_balance_cmd,
        invoice_unissued_cmd,
        invoice_zero_cmd,
        late_fee_report_cmd,
        lease_abstract_cmd,
        lease_backlog_cmd,
        lease_cmd,
        lease_concessions_cmd,
        lease_costs_cmd,
        lease_deposit_cmd,
        lease_file_cmd,
        lease_option_cmd,
        lease_overlap_cmd,
        lease_percentage_rent_cmd,
        lease_renewal_cmd,
        lease_status_gap_cmd,
        lease_terms_cmd,
        ledger_cmd,
        no_security_cmd,
        notice_compliance_cmd,
        notice_deadlines_cmd,
        notice_exposure_cmd,
        notice_vs_term_cmd,
        notices_cmd,
        occupancy_trend_cmd,
        open_ended_cmd,
        owner_cmd,
        party_cmd,
        party_contact_cmd,
        party_duplicate_cmd,
        payment_balance_cmd,
        payment_behaviour_cmd,
        payment_cmd,
        payment_no_reference_cmd,
        percentage_rent_report_cmd,
        period_cmd,
        portfolio_cmd,
        provision_cmd,
        refund_lag_cmd,
        refund_open_bills_cmd,
        register_cmd,
        renewal_capture_cmd,
        renewal_flight_cmd,
        renewal_report_cmd,
        renewal_uplift_cmd,
        rent_at_risk_cmd,
        rent_drift_cmd,
        rent_free_value_cmd,
        rent_gap_cmd,
        rent_per_area_cmd,
        rent_vs_market_cmd,
        rent_yield_cmd,
        report_bad_debt_cmd,
        report_cmd,
        report_lease_terms_cmd,
        report_money_cmd,
        report_owner_cmd,
        report_statement_cmd,
        revenue_mix_cmd,
        roll_movement_cmd,
        scheduled_growth_cmd,
        scorecard_cmd,
        tax_flag_gap_cmd,
        tax_missing_cmd,
        tenancy_length_cmd,
        tenant_concentration_cmd,
        tenant_no_contact_cmd,
        tenant_value_cmd,
        term_billed_cmd,
        turnover_cmd,
        unit_market_zero_cmd,
        unit_occupancy_cmd,
        unit_status_drift_cmd,
        unit_vacancy_cmd,
        vacancy_cost_cmd,
        vacancy_report_cmd,
        vacant_since_cmd,
        write_off_recovery_cmd,
    )

    # These modules attach their commands to a group on import and export none.
    _ = (
        notice_deadlines_cmd,
        deposit_after_end_cmd,
        deposit_gap_cmd,
        deposit_hold_gap_cmd,
        deposit_refund_queue_cmd,
        renewal_uplift_cmd,
        rent_per_area_cmd,
        deposit_interest_cmd,
        abatement_billed_cmd,
        abatement_stack_cmd,
        adjust_heavy_cmd,
        adjustment_register_cmd,
        audit_trail_cmd,
        billing_gaps_cmd,
        cam_recovery_cmd,
        cam_true_up_queue_cmd,
        cash_before_bill_cmd,
        cash_cross_lease_cmd,
        cash_forecast_cmd,
        charge_register_cmd,
        close_check_cmd,
        collection_days_cmd,
        contracted_income_cmd,
        coverage_cmd,
        arrears_velocity_cmd,
        notice_exposure_cmd,
        rent_yield_cmd,
        tenancy_length_cmd,
        tenant_no_contact_cmd,
        term_billed_cmd,
        vacancy_cost_cmd,
        bad_debt_rate_cmd,
        renewal_capture_cmd,
        cam_allocated_cmd,
        cam_budget_gap_cmd,
        cam_burden_cmd,
        cam_lease_cover_cmd,
        cost_ratio_cmd,
        arrears_intensity_cmd,
        billing_lag_cmd,
        billing_months_cmd,
        fee_yield_cmd,
        correction_rate_cmd,
        scheduled_growth_cmd,
        refund_lag_cmd,
        refund_open_bills_cmd,
        rent_drift_cmd,
        rent_vs_market_cmd,
        rent_free_value_cmd,
        allocation_spread_cmd,
        deposit_shortfall_cmd,
        first_bill_cmd,
        income_density_cmd,
        guarantee_cover_cmd,
        guarantee_expiry_gap_cmd,
        tenant_value_cmd,
        write_off_recovery_cmd,
        escalation_gap_cmd,
        escalation_missing_cmd,
        escalation_unbilled_cmd,
        no_security_cmd,
        notice_compliance_cmd,
        notice_vs_term_cmd,
        insurance_gap_cmd,
        rent_at_risk_cmd,
        deposit_runway_cmd,
        tenant_concentration_cmd,
        data_audit_cmd,
        deposit_movements_cmd,
        deposit_open_cmd,
        deposit_return_cmd,
        escalation_calendar_cmd,
        expiry_ladder_cmd,
        exposure_report_cmd,
        guarantee_expiry_cmd,
        late_fee_report_cmd,
        lease_abstract_cmd,
        lease_backlog_cmd,
        ledger_cmd,
        notices_cmd,
        occupancy_trend_cmd,
        open_ended_cmd,
        payment_behaviour_cmd,
        provision_cmd,
        register_cmd,
        rent_gap_cmd,
        revenue_mix_cmd,
        roll_movement_cmd,
        scorecard_cmd,
        tax_flag_gap_cmd,
        tax_missing_cmd,
        turnover_cmd,
        unit_market_zero_cmd,
        unit_occupancy_cmd,
        unit_status_drift_cmd,
        unit_vacancy_cmd,
        vacant_since_cmd,
    )

    return (
        admin_cmd,
        admin_ops_cmd,
        billing_cmd,
        cam_cmd,
        cam_report_cmd,
        cam_year_cmd,
        charge_code_cmd,
        charge_idle_cmd,
        charge_unposted_cmd,
        charge_vs_line_cmd,
        charge_window_gap_cmd,
        dunning_cmd,
        holdover_report_cmd,
        insurance_expiry_cmd,
        invoice_adjust_cmd,
        invoice_balance_cmd,
        invoice_unissued_cmd,
        invoice_zero_cmd,
        lease_cmd,
        lease_status_gap_cmd,
        lease_concessions_cmd,
        lease_deposit_cmd,
        lease_file_cmd,
        lease_option_cmd,
        lease_overlap_cmd,
        lease_percentage_rent_cmd,
        lease_renewal_cmd,
        lease_terms_cmd,
        owner_cmd,
        party_cmd,
        payment_balance_cmd,
        payment_no_reference_cmd,
        party_contact_cmd,
        party_duplicate_cmd,
        payment_cmd,
        percentage_rent_report_cmd,
        period_cmd,
        portfolio_cmd,
        renewal_flight_cmd,
        renewal_report_cmd,
        report_bad_debt_cmd,
        report_cmd,
        report_lease_terms_cmd,
        aging_cmd,
        lease_costs_cmd,
        arrears_cmd,
        report_money_cmd,
        report_owner_cmd,
        report_statement_cmd,
        vacancy_report_cmd,
    )


def _attach_groups(modules: tuple[Any, ...]) -> None:
    """Attach the groups each module exports; a module with none only registers on import."""
    for module in modules:
        for group in getattr(module, "GROUPS", ()):
            main.add_command(group)


register_commands()

__all__ = [
    "EXIT_ANSWERED",
    "EXIT_NEGATIVE",
    "EXIT_UNUSABLE",
    "AppContext",
    "as_json",
    "context_for",
    "main",
    "pass_app",
    "run",
    "wants_json",
]
