"""Renewals exercised but not yet running: the queue that would otherwise stop billing."""

from __future__ import annotations

from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.models.enums import LeaseStatus, OptionKind
from leasewright.models.lease import Lease
from leasewright.service.health import HealthService
from leasewright.service.renewal_cancel import RenewalCancelService
from leasewright.service.renewal_forecast import RenewalForecastService
from leasewright.service.renewal_gaps import RenewalGapService
from leasewright.service.renewal_months import RenewalMonthService
from leasewright.service.renewal_pipeline import RenewalPipelineService
from leasewright.service.renewals import RenewalService
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import AbatementStore, EscalationStore, LeaseChargeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.options import OptionStore

STAMP = "2026-01-01T09:00:00+02:00"
WINDOW = Period(date(2026, 7, 1), date(2026, 9, 30))


def _renew(lease: Lease, database: Database, audit: AuditTrail) -> None:
    """Exercise the lease's renewal option, leaving the successor in draft."""
    option = OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    RenewalService(database, audit).renew(
        lease_code=lease.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
    )


def test_a_renewal_with_a_draft_successor_is_waiting(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    rows = RenewalPipelineService(database, audit).pending(as_of=date(2026, 10, 1))
    assert len(rows) == 1
    assert rows[0].successor_code == f"{active_lease.code}-R2027"
    assert rows[0].successor_status == "draft"
    assert rows[0].successor_start == date(2027, 1, 1)
    assert rows[0].days_until_start > 0
    assert not rows[0].is_late


def test_a_successor_that_should_have_started_is_late(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    rows = RenewalPipelineService(database, audit).pending(as_of=date(2027, 1, 5))
    assert rows[0].is_late


def test_activating_the_successor_clears_it_from_the_queue(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    store = LeaseStore(database, audit)
    successor = store.by_code(f"{active_lease.code}-R2027")
    store.set_status(successor.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    assert RenewalPipelineService(database, audit).pending(as_of=date(2027, 1, 5)) == []


def test_a_lease_whose_option_is_still_open_is_not_in_the_queue(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    assert RenewalPipelineService(database, audit).pending(as_of=date(2026, 10, 1)) == []


def test_an_open_option_inside_the_horizon_is_a_decision_due(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=30,
    )
    service = RenewalPipelineService(database, audit)
    due = service.due(as_of=date(2026, 8, 1), within_days=90)
    assert len(due) == 1
    assert due[0].lease_code == active_lease.code
    assert due[0].tenant == "Acme Ltd"
    assert due[0].decide_by == date(2026, 8, 31)
    assert due[0].days_left == 30
    assert service.due(as_of=date(2026, 8, 1), within_days=10) == []


def test_the_pipeline_puts_the_decision_and_the_waiting_successor_together(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    other = LeaseStore(database, audit)
    second = other.create(
        actor="trial",
        occurred_at=STAMP,
        code="L2",
        unit_id=active_lease.unit_id,
        party_id=active_lease.party_id,
        start_date=date(2028, 1, 1),
        end_date=date(2028, 12, 31),
        base_rent_cents=300_000,
        proration_basis=active_lease.proration_basis,
        billing_day=1,
        deposit_cents=0,
        notice_days=0,
    )
    other.set_status(second.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=second.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=30,
    )
    rows = RenewalPipelineService(database, audit).pipeline(as_of=date(2026, 8, 1), within_days=90)
    assert [row.stage for row in rows] == ["decide", "waiting"]
    assert rows[0].lease_code == "L2"
    assert rows[1].lease_code == active_lease.code


def test_the_pipeline_marks_an_overdue_successor_late(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    rows = RenewalPipelineService(database, audit).pipeline(as_of=date(2027, 1, 5), within_days=90)
    assert [row.stage for row in rows] == ["late"]


def test_the_cli_pipeline_says_when_it_is_empty(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    empty = CliRunner().invoke(main, ["--db", database.path, "report", "renewal-pipeline"])
    assert empty.exit_code == 0, empty.output
    assert "nothing in the renewal pipeline" in empty.output


def test_options_expiring_names_the_lease_not_its_id(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=30,
    )
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "report",
            "options-expiring",
            "--as-of",
            "2026-08-01",
            "--within-days",
            "90",
        ],
    )
    assert result.exit_code == 0, result.output
    assert active_lease.code in result.output
    assert "Acme Ltd" in result.output


def test_the_cli_prints_the_queue_and_says_when_it_is_empty(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    empty = CliRunner().invoke(main, ["--db", database.path, "report", "renewals-pending"])
    assert empty.exit_code == 0, empty.output
    assert "no renewals waiting" in empty.output

    _renew(active_lease, database, audit)
    listed = CliRunner().invoke(
        main,
        ["--db", database.path, "report", "renewals-pending", "--as-of", "2027-01-05"],
    )
    assert listed.exit_code == 0, listed.output
    assert active_lease.code in listed.output
    assert "yes" in listed.output


def test_the_health_check_fails_when_a_successor_should_be_running(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A tenant who stopped being billed must fail the nightly check, not just a report."""
    _renew(active_lease, database, audit)
    waiting = HealthService(database, audit).check(today=date(2026, 10, 1))
    assert waiting.healthy
    late = HealthService(database, audit).check(today=date(2027, 1, 5))
    assert not late.healthy
    assert [check.name for check in late.failures] == ["renewals"]
    assert active_lease.code in late.failures[0].detail


def test_the_health_check_is_quiet_when_the_successor_is_running(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    store = LeaseStore(database, audit)
    store.set_status(
        store.by_code(f"{active_lease.code}-R2027").id,
        LeaseStatus.ACTIVE,
        actor="trial",
        occurred_at=STAMP,
    )
    assert HealthService(database, audit).check(today=date(2027, 1, 5)).healthy


def test_a_renewal_can_carry_the_old_leases_recurring_charges(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A CAM pool sits on the lease, so a renewal that copies only the rent drops it."""
    cam = ChargeCodeStore(database, audit).by_code("CAM")
    charges = LeaseChargeStore(database, audit)
    charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=cam.id,
        amount_cents=150_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    option = OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    result = RenewalService(database, audit).renew(
        lease_code=active_lease.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
        carry_charges=True,
    )
    assert result.carried_charges == 1
    copied = charges.all(result.successor.id)
    assert [(charge.charge_code_id, charge.amount_cents) for charge in copied] == [
        (cam.id, 150_000)
    ]
    assert copied[0].start_date == date(2027, 1, 1)


def test_a_charge_that_ends_before_the_new_term_is_not_carried(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    parking = ChargeCodeStore(database, audit).by_code("CAM")
    charges = LeaseChargeStore(database, audit)
    charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=parking.id,
        amount_cents=40_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 6, 30),
    )
    option = OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    result = RenewalService(database, audit).renew(
        lease_code=active_lease.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
        carry_charges=True,
    )
    assert result.carried_charges == 0
    assert charges.all(result.successor.id) == []


def test_a_successor_that_inherited_nothing_reports_the_gap(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """The charges and the escalation still to come sit on the lease, not the tenant."""
    cam = ChargeCodeStore(database, audit).by_code("CAM")
    LeaseChargeStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=cam.id,
        amount_cents=150_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    EscalationStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        effective_date=date(2027, 1, 1),
        kind="fixed_percent",
        percent_bp=300,
    )
    _renew(active_lease, database, audit)
    gaps = RenewalGapService(database, audit).gaps()
    assert len(gaps) == 1
    assert gaps[0].successor_code == f"{active_lease.code}-R2027"
    assert gaps[0].missing_charges == ("CAM",)
    assert gaps[0].missing_escalations == 1
    assert gaps[0].has_gap


def test_a_renewal_that_carried_everything_has_no_gap(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    cam = ChargeCodeStore(database, audit).by_code("CAM")
    charges = LeaseChargeStore(database, audit)
    charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=cam.id,
        amount_cents=150_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    option = OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    RenewalService(database, audit).renew(
        lease_code=active_lease.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
        carry_charges=True,
    )
    gaps = RenewalGapService(database, audit).gaps()
    assert [gap.has_gap for gap in gaps] == [False]


def test_the_cli_gap_report_says_when_there_is_nothing_to_show(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    empty = CliRunner().invoke(main, ["--db", database.path, "report", "renewal-gaps"])
    assert empty.exit_code == 0, empty.output
    assert "no renewal left a term behind" in empty.output


def test_a_renewal_can_carry_the_escalation_steps_and_the_concession(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A step dated after the new term start still has to happen; a window may straddle it."""
    EscalationStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        effective_date=date(2027, 1, 1),
        kind="fixed_percent",
        percent_bp=300,
    )
    EscalationStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        effective_date=date(2026, 7, 1),
        kind="fixed_percent",
        percent_bp=200,
    )
    abatements = AbatementStore(database, audit)
    abatements.create(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        start_date=date(2026, 11, 1),
        end_date=date(2027, 2, 28),
        percent_bp=5_000,
        reason="fit-out concession",
    )
    option = OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    result = RenewalService(database, audit).renew(
        lease_code=active_lease.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
        carry_escalations=True,
        carry_abatements=True,
    )
    assert result.carried_escalations == 1
    steps = EscalationStore(database, audit).all(result.successor.id)
    assert [step.effective_date for step in steps] == [date(2027, 1, 1)]
    windows = abatements.all(result.successor.id)
    assert [(item.start_date, item.end_date) for item in windows] == [
        (date(2027, 1, 1), date(2027, 2, 28))
    ]
    assert windows[0].percent_bp == 5_000


def test_renewing_twice_says_the_renewal_is_already_on_the_books(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A second renew must not surface the database's own UNIQUE message."""
    _renew(active_lease, database, audit)
    with pytest.raises(Conflict) as refused:
        _renew(active_lease, database, audit)
    assert "already renewed" in refused.value.message


def test_the_carry_is_explained_in_the_audit_trail(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """Each carried row already writes an add entry; this one says why it appeared."""
    cam = ChargeCodeStore(database, audit).by_code("CAM")
    LeaseChargeStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=cam.id,
        amount_cents=150_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    option = OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    result = RenewalService(database, audit).renew(
        lease_code=active_lease.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
        carry_charges=True,
    )
    entries = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--json",
            "report",
            "audit",
            "--entity",
            "lease",
            "--entity-id",
            str(result.successor.id),
        ],
    )
    assert entries.exit_code == 0, entries.output
    assert "lease.renewal.carried" in entries.output
    assert active_lease.code in entries.output


def test_the_month_report_lists_the_renewal_that_was_exercised(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    rows = RenewalMonthService(database, audit).month(month="2026-07")
    assert [row.outcome for row in rows] == ["exercised"]
    assert rows[0].lease_code == active_lease.code
    assert rows[0].when == date(2026, 7, 1)
    assert f"{active_lease.code}-R2027" in rows[0].detail


def test_the_month_report_lists_an_option_that_lapsed(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=30,
    )
    rows = RenewalMonthService(database, audit).month(month="2026-08")
    assert [row.outcome for row in rows] == ["lapsed"]
    assert rows[0].when == date(2026, 8, 31)


def test_the_month_report_says_when_a_month_has_nothing(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    rows = RenewalMonthService(database, audit).month(month="2026-07")
    assert rows == []
    result = CliRunner().invoke(
        main, ["--db", database.path, "report", "renewals-month", "--month", "2026-07"]
    )
    assert result.exit_code == 0, result.output
    assert "no renewal in 2026-07" in result.output


def test_the_month_report_refuses_a_month_that_is_not_one(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(UnusableInput):
        RenewalMonthService(database, audit).month(month="2026-13")


def test_the_forecast_prices_the_successor_and_flags_a_month_already_billed(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A month invoiced on the unit before the successor is activated bills twice."""
    _renew(active_lease, database, audit)
    database.execute(
        "INSERT INTO invoices (number, lease_id, period_start, period_end, issue_date, "
        "due_date, status, subtotal_cents, tax_cents, total_cents, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "INV-CLASH",
            active_lease.id,
            "2027-01-01",
            "2027-01-31",
            "2027-01-01",
            "2027-01-15",
            "issued",
            300_000,
            0,
            300_000,
            STAMP,
            STAMP,
        ),
    )
    forecast = RenewalForecastService(database, audit).forecast(months=3)
    assert len(forecast) == 1
    assert [month.month for month in forecast[0].months] == ["2027-01", "2027-02", "2027-03"]
    assert forecast[0].months[0].rent_cents == 300_000
    assert forecast[0].clashes == ("2027-01",)
    assert forecast[0].total_cents == 900_000


def test_the_forecast_says_nothing_when_no_successor_is_waiting(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    assert RenewalForecastService(database, audit).forecast(months=12) == []
    result = CliRunner().invoke(main, ["--db", database.path, "report", "renewal-forecast"])
    assert result.exit_code == 0, result.output
    assert "no successor is waiting" in result.output


def test_cancelling_a_renewal_puts_the_lease_and_the_option_back(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """The tenant never took possession: the successor closes, the option reopens."""
    _renew(active_lease, database, audit)
    result = RenewalCancelService(database, audit).cancel(
        successor_code=f"{active_lease.code}-R2027",
        reason="tenant never took possession",
        actor="trial",
        occurred_at=STAMP,
    )
    assert result.successor.status is LeaseStatus.TERMINATED
    assert result.restored_end == active_lease.end_date
    store = LeaseStore(database, audit)
    assert store.by_code(active_lease.code).end_date == active_lease.end_date
    assert OptionStore(database, audit).for_lease(active_lease.id)[0].status.value == "open"


def test_cancelling_is_refused_once_the_successor_has_billed(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    successor = LeaseStore(database, audit).by_code(f"{active_lease.code}-R2027")
    database.execute(
        "INSERT INTO invoices (number, lease_id, period_start, period_end, issue_date, "
        "due_date, status, subtotal_cents, tax_cents, total_cents, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "INV-1",
            successor.id,
            "2027-01-01",
            "2027-01-31",
            "2027-01-01",
            "2027-01-15",
            "issued",
            300_000,
            0,
            300_000,
            STAMP,
            STAMP,
        ),
    )
    with pytest.raises(RuleViolation):
        RenewalCancelService(database, audit).cancel(
            successor_code=successor.code,
            reason="changed our mind",
            actor="trial",
            occurred_at=STAMP,
        )


def test_cancelling_needs_a_reason(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _renew(active_lease, database, audit)
    with pytest.raises(UnusableInput):
        RenewalCancelService(database, audit).cancel(
            successor_code=f"{active_lease.code}-R2027",
            reason="  ",
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_cancelled_renewal_leaves_every_report(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A successor that was cancelled is not waiting, is not forecast and fails nothing."""
    _renew(active_lease, database, audit)
    RenewalCancelService(database, audit).cancel(
        successor_code=f"{active_lease.code}-R2027",
        reason="tenant never took possession",
        actor="trial",
        occurred_at=STAMP,
    )
    assert RenewalPipelineService(database, audit).pending(as_of=date(2027, 1, 5)) == []
    assert (
        RenewalPipelineService(database, audit).pipeline(as_of=date(2027, 1, 5), within_days=90)
        == []
    )
    assert RenewalForecastService(database, audit).forecast(months=12) == []
    assert RenewalGapService(database, audit).gaps() == []
    assert HealthService(database, audit).check(today=date(2027, 1, 5)).healthy
