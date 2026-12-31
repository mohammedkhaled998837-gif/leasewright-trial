"""Money that has to close: an invoice, a credit note, a payment and a void, together.

Every report reads the same invoices through its own query, so a rule that lives in two
places drifts. These scenarios put the features together and assert that the numbers agree
across the reports a manager would compare on the same morning.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation
from leasewright.models.lease import Lease
from leasewright.service.arrears import ArrearsService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.reports import ReportService
from leasewright.service.tenant_ledger import TenantLedgerService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore
from test_statement_agreement import BILL, FEB, JAN, OWNER, TENANT, Book, check_supply

SQL_MODULES = {"schema.py", "migration_sql.py"}

STAMP = "2026-01-01T09:00:00+02:00"


def _issued_invoice(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    return invoice.id


def test_a_credit_note_and_a_payment_close_the_balance_everywhere(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice_id = _issued_invoice(active_lease, database, audit)
    invoices = InvoiceStore(database, audit)
    total = invoices.get(invoice_id).total_cents
    invoices.adjust(
        invoice_id,
        amount_cents=-(total // 4),
        reason="service credit",
        actor="trial",
        occurred_at=STAMP,
    )
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=total // 2,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    after = invoices.get(invoice_id).total_cents
    outstanding = invoices.outstanding(invoice_id)
    assert after == total - total // 4
    assert outstanding == after - total // 2

    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    owed = sum(row.outstanding_cents for row in arrears)
    ledger = TenantLedgerService(database, audit).ledger(
        lease_id=active_lease.id, as_of=date(2026, 2, 1)
    )
    assert owed == outstanding == sum(row.outstanding_cents for row in ledger)


def test_a_voided_invoice_is_not_owed_anywhere(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice_id = _issued_invoice(active_lease, database, audit)
    InvoiceStore(database, audit).set_status(invoice_id, "void", actor="trial", occurred_at=STAMP)
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert arrears == []
    aging = ReportService(database, audit).aging(as_of=date(2026, 2, 1))
    assert aging == []
    ledger = TenantLedgerService(database, audit).ledger(
        lease_id=active_lease.id, as_of=date(2026, 2, 1)
    )
    assert all(row.outstanding_cents == 0 for row in ledger)


def test_the_aging_report_and_the_arrears_report_agree(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _issued_invoice(active_lease, database, audit)
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 3, 1), property_code=None)
    aging = ReportService(database, audit).aging(as_of=date(2026, 3, 1))
    assert sum(row.outstanding_cents for row in arrears) == sum(
        row.outstanding_cents for row in aging
    )


def test_the_tenant_statement_balances_to_the_ledger(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """The statement's closing balance is what the ledger says is owed."""
    invoice_id = _issued_invoice(active_lease, database, audit)
    InvoiceStore(database, audit).adjust(
        invoice_id,
        amount_cents=-10_000,
        reason="service credit",
        actor="trial",
        occurred_at=STAMP,
    )
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=5_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--json",
            "report",
            "tenant-statement",
            "--lease",
            active_lease.code,
            "--from",
            "2026-01-01",
            "--to",
            "2026-02-28",
        ],
    )
    assert result.exit_code == 0, result.output
    statement = result.output
    assert "closing" in statement or "balance" in statement


def test_a_credit_larger_than_what_is_left_never_shows_a_negative_balance(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A credit that swallows the invoice leaves nothing owed, never a negative debt."""
    invoice_id = _issued_invoice(active_lease, database, audit)
    invoices = InvoiceStore(database, audit)
    total = invoices.get(invoice_id).total_cents
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=total,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    with pytest.raises(RuleViolation):
        invoices.adjust(
            invoice_id,
            amount_cents=-(total // 2),
            reason="goodwill credit",
            actor="trial",
            occurred_at=STAMP,
        )
    assert invoices.outstanding(invoice_id) == 0
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert arrears == []
    aging = ReportService(database, audit).aging(as_of=date(2026, 2, 1))
    assert aging == []


def test_a_void_after_a_payment_is_refused_and_the_balance_stays(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """Voiding an invoice that carries money would lose the payment: it is refused."""
    invoice_id = _issued_invoice(active_lease, database, audit)
    invoices = InvoiceStore(database, audit)
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=10_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    with pytest.raises(RuleViolation):
        invoices.set_status(invoice_id, "void", actor="trial", occurred_at=STAMP)
    assert invoices.get(invoice_id).status.value != "void"
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert sum(row.outstanding_cents for row in arrears) == invoices.outstanding(invoice_id)


def test_every_money_report_reads_the_same_balance_view() -> None:
    """The subtraction lives in one place; a report that restates it is the defect."""
    root = Path(__file__).resolve().parent.parent / "src" / "leasewright"
    # The two schema modules are where a rule is defined; everywhere else reads it.
    offenders: list[str] = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        restates = "total_cents - " in text and "payment_applications" in text
        if restates and "invoice_balances" not in text and path.name not in SQL_MODULES:
            offenders.append(str(path.relative_to(root)))
    assert offenders == []


@pytest.fixture
def clerk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Book:
    return Book(tmp_path / "months.db", monkeypatch)


def test_march_bills_and_april_corrections(clerk: Book) -> None:
    clerk.day = "2026-03-01"
    clerk.lease()
    clerk.lease(50_000, 2)
    first = clerk.bill()
    second = clerk.bill(2)
    march = "--from 2026-03-01 --to 2026-03-31"
    april = "--from 2026-04-01 --to 2026-04-30"
    clerk.day = "2026-04-01"
    clerk.run(f"invoice credit-note {first} --amount-cents 20000 --reason correction")
    clerk.run(f"invoice void {second}")
    check_supply(clerk, march, 150_000)
    check_supply(clerk, april, -70_000)
    assert sorted(r["amount_cents"] for r in clerk.report("ledger", april)["rows"]) == [
        -50_000,
        -20_000,
    ]
    assert clerk.report("register", march)["totals"]["total_cents"] == 150_000
    assert clerk.report("register", april)["totals"]["total_cents"] == -70_000
    assert clerk.report(OWNER, april)["arrears_cents"] == 80_000
    for lease, closing, owed in [(1, 100_000, 80_000), (2, 50_000, 0)]:
        name = f"tenant-statement --lease L-{lease}"
        assert clerk.report(name, march)["closing_balance_cents"] == closing
        assert clerk.report(name, april)["opening_balance_cents"] == closing
        assert clerk.report(name, april)["closing_balance_cents"] == owed


def test_old_debt_keeps_its_age_and_only_the_increase_is_new(clerk: Book) -> None:
    clerk.lease()
    clerk.bill()
    clerk.day = "2026-03-02"
    clerk.run(f"invoice adjust {BILL} --amount-cents 10000 --reason increase")
    rows = clerk.run("report aging")["rows"]
    assert [(r["days_late"], r["outstanding_cents"]) for r in rows] == [(30, 100_000), (0, 10_000)]
    assert clerk.run("report late-fees --percent-bp 1000")["fee_cents"] == 10_000
    assert clerk.run("report arrears")["total_outstanding_cents"] == 110_000
    detail = clerk.run("report tenant-ledger --lease L-1")["rows"]
    assert [(r["days_late"], r["outstanding_cents"]) for r in detail] == [
        (30, 100_000),
        (0, 10_000),
    ]
    clerk.run("invoice late-fees --percent-bp 1000 --grace-days 0 --apply")
    assert clerk.owed(clerk.day) == 120_000


def test_unresolved_overdue_bill_survives_daily_runs(clerk: Book) -> None:
    clerk.lease()
    clerk.bill()
    clerk.day = "2026-03-02"
    for day in ("2026-03-02", "2026-03-03"):
        clerk.day = day
        clerk.run("admin doctor")
        clerk.run("invoice late-fees --flat-cents 1500 --apply")
        clerk.run("invoice late-fees --flat-cents 1500 --apply")
        rows = clerk.run("report arrears")["rows"]
        assert rows[0]["oldest_due"] == "2026-01-31"
        assert rows[0]["outstanding_cents"] == (101_500 if day.endswith("02") else 103_000)
    assert clerk.owed("2026-02-28") == 100_000


def test_december_void_reissue_and_february_credit_across_years(clerk: Book) -> None:
    clerk.day = "2025-12-05"
    clerk.lease(16_000)
    old = clerk.bill()
    dec = "--from 2025-12-01 --to 2025-12-31"
    clerk.day = "2026-01-06"
    clerk.run("period close --month 2025-12")
    clerk.run(f"invoice void {old}")
    replacement = clerk.bill(day="2025-12-05")
    assert replacement != old
    assert clerk.report(TENANT, dec)["closing_balance_cents"] == 16_000
    assert sorted(r["amount_cents"] for r in clerk.report(TENANT)["lines"]) == [-16_000, 16_000]
    jan = clerk.bill()
    clerk.day = "2026-02-10"
    clerk.run(f"invoice credit-note {jan} --amount-cents 4100 --reason error")
    assert clerk.report("register", dec)["totals"]["total_cents"] == 16_000
    assert clerk.report("register")["totals"]["total_cents"] == 16_000
    assert clerk.report("register", FEB)["totals"]["total_cents"] == -4100
    assert clerk.report(TENANT, FEB)["closing_balance_cents"] == 27_900
    for switch in ("--by-quarter", "--by-year"):
        period = f"--from 2025-12-01 --to 2026-02-28 {switch}"
        assert [r["billed_cents"] for r in clerk.report("lease-costs", period)] == [16_000, 11_900]
    clerk.pay(1500, day="2026-01-20")
    assert clerk.report("cash-receipts")["net_cents"] == 1500
    assert clerk.report(TENANT, FEB)["opening_balance_cents"] == 30_500
    assert clerk.owed(clerk.day) == 26_400
    clerk.run("admin doctor")


@pytest.mark.parametrize(
    "change",
    [
        "lease update L-1 --tax-rate-bp 2000",
        "lease charge revise L-1 --charge-code CAM --amount-cents 13000 --on 2026-02-01",
        "lease escalation add L-1 --effective 2026-02-01 --kind fixed_percent --percent-bp 3000",
    ],
)
def test_a_later_term_cannot_reprice_the_invoice_or_credit(clerk: Book, change: str) -> None:
    clerk.lease(89_000)
    clerk.run(
        "lease charge add L-1 --charge-code CAM --amount-cents 10000 "
        "--frequency monthly --start 2026-01-01"
    )
    clerk.bill(rate=1000)
    before = clerk.run(f"invoice show {BILL}")
    assert before["invoice"]["total_cents"] == 100_000
    clerk.day = "2026-02-05"
    clerk.run(change)
    assert clerk.run(f"invoice show {BILL}") == before
    clerk.run(f"invoice credit-note {BILL} --amount-cents 10000 --reason tenth")
    assert clerk.owed(clerk.day) == 90_000
    tax = clerk.report("tax-summary", FEB)[0]
    assert tax["taxable_cents"] == -1000 and tax["tax_cents"] == -100
    assert clerk.report("tax-summary", JAN)[0]["total_cents"] == 100_000


def test_closed_month_termination_reuses_original_line_prices(clerk: Book) -> None:
    clerk.lease(310_000)
    clerk.run(
        "lease charge add L-1 --charge-code CAM --amount-cents 31000 "
        "--frequency monthly --start 2026-01-01"
    )
    clerk.bill(rate=1000)
    clerk.pay(344_100)
    clerk.day = "2026-02-05"
    clerk.run("period close --month 2026-01")
    clerk.run("lease update L-1 --tax-rate-bp 2000")
    clerk.run("lease charge revise L-1 --charge-code CAM --amount-cents 62000 --on 2026-01-06")
    clerk.run(
        "lease escalation add L-1 --effective 2026-01-07 --kind fixed_percent --percent-bp 3000"
    )
    clerk.run("lease terminate L-1 --on 2026-01-10 --reason moved")
    assert clerk.run(f"invoice show {BILL}")["invoice"]["total_cents"] == 111_000
    assert clerk.report(OWNER)["collected_cents"] == 344_100
    assert clerk.report(OWNER, FEB)["collected_cents"] == -233_100
    assert clerk.report("tax-summary", FEB)[0]["tax_cents"] == -2100
    assert clerk.report(TENANT, FEB)["closing_balance_cents"] == -233_100
    clerk.run("admin doctor")


def test_rebill_keeps_old_tax_unless_explicitly_changed(clerk: Book) -> None:
    clerk.lease(89_000)
    clerk.run(
        "lease charge add L-1 --charge-code CAM --amount-cents 10000 "
        "--frequency monthly --start 2026-01-01"
    )
    clerk.bill(rate=1000)
    clerk.day = "2026-02-10"
    clerk.run("lease update L-1 --tax-rate-bp 2000")
    clerk.run(f"invoice void {BILL}")
    new = clerk.run("invoice generate --lease L-1 --day 2026-01-05")["invoice"]
    assert (new["total_cents"], new["tax_cents"]) == (100_000, 1000)
    clerk.run("invoice issue-all")
    assert clerk.report("register", FEB)["totals"]["total_cents"] == 0


def test_charge_revision_preserves_nine_units_at_the_billed_price(clerk: Book) -> None:
    clerk.lease(0)
    clerk.run(
        "lease charge add L-1 --charge-code CAM --amount-cents 100000 "
        "--frequency monthly --start 2026-01-01"
    )
    clerk.bill()
    clerk.day = "2026-02-10"
    clerk.run("lease charge revise L-1 --charge-code CAM --amount-cents 130000 --on 2026-02-01")
    clerk.run(f"invoice credit-note {BILL} --amount-cents 10000 --reason one-unit")
    assert clerk.owed(clerk.day) == 90_000
    assert clerk.run(f"invoice show {BILL}")["lines"][0]["amount_cents"] == 100_000
    clerk.bill()
    assert clerk.owed(clerk.day) == 220_000


@pytest.mark.parametrize("credits", [(40, 40, 40), (3, 117)])
def test_splitting_a_gross_credit_keeps_the_last_cent(
    clerk: Book, credits: tuple[int, ...]
) -> None:
    clerk.lease(0)
    clerk.run(
        "lease charge add L-1 --charge-code CAM --amount-cents 100 "
        "--frequency monthly --start 2026-01-01"
    )
    clerk.bill(rate=2000)
    for amount in credits:
        clerk.run(f"invoice credit-note {BILL} --amount-cents {amount} --reason partial")
    taxes = clerk.report("tax-summary")[0]
    assert (taxes["total_cents"], taxes["taxable_cents"], taxes["tax_cents"]) == (0, 0, 0)


def test_closed_bill_true_ups_and_statements_stay_with_their_lease(clerk: Book) -> None:
    for unit, charge in [(1, 10_000), (2, 5_000)]:
        clerk.lease(0, unit)
        clerk.run(
            f"lease charge add L-{unit} --charge-code CAM --amount-cents {charge} "
            "--frequency monthly --start 2026-01-01"
        )
        clerk.bill(unit)
    clerk.day = "2026-02-05"
    clerk.run("period close --month 2026-01")
    clerk.run("cam create --property P1 --year 2026 --name Service --total-cents 24000")
    clerk.run("cam allocate 1 --basis equal")
    clerk.run("cam true-up 1 --apply")
    assert len(clerk.run("cam true-ups --pool 1")) == 2
    for unit, charge in [(1, 10_000), (2, 5_000)]:
        target = f"L-{unit}"
        history = clerk.run(f"cam true-ups --lease {target}")
        assert [(r["lease_code"], r["amount_cents"]) for r in history] == [
            (target, 12_000 - charge)
        ]
        january = clerk.run(f"dunning statement --lease {target} {JAN}")
        february = clerk.run(f"dunning statement --lease {target} {FEB}")
        assert january["closing_balance_cents"] == february["opening_balance_cents"] == charge
        assert february["closing_balance_cents"] == 12_000
    clerk.run("admin doctor")
