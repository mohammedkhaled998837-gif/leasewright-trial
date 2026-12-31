"""The two statements for the same month tell the same story.

A tenant's statement and the owner's statement answer different questions about the same
money: what this lease owes, and what this property collected. On a one-lease property they
must agree on the three figures they share - billed, credited and paid - or one of them is
wrong. This pins the agreement so a future change to either report breaks here first.
"""

from __future__ import annotations

import json
import shlex
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.cli.context import AppContext
from leasewright.config import AppConfig
from leasewright.db.connection import Database
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.service.statements import StatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


def test_a_credit_and_a_payment_read_the_same_on_both_statements(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    InvoiceStore(database, audit).adjust(
        invoice.id,
        amount_cents=-20_000,
        reason="part of the bill was wrong",
        actor="trial",
        occurred_at=STAMP,
    )
    payment = PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=200_000,
        method=PaymentMethod.BANK_TRANSFER,
    )
    PaymentStore(database, audit).apply(
        payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20)
    )

    tenant = StatementService(database, audit).build(lease_code=active_lease.code, period=JANUARY)
    owner = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )

    assert tenant.billed_cents == owner.billed_cents == 300_000
    assert tenant.credited_cents == owner.credited_cents == 20_000
    assert tenant.paid_cents == owner.collected_cents == 200_000
    assert tenant.closing_balance_cents == owner.uncollected_cents == 80_000


def test_a_reversed_payment_leaves_both_statements_agreeing(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    payment = PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=300_000,
        method=PaymentMethod.BANK_TRANSFER,
    )
    PaymentStore(database, audit).apply(
        payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20)
    )
    PaymentStore(database, audit).reverse(
        payment.id, actor="trial", occurred_at=STAMP, reason="cheque bounced"
    )

    tenant = StatementService(database, audit).build(lease_code=active_lease.code, period=JANUARY)
    owner = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    assert tenant.paid_cents == owner.collected_cents == 0
    assert tenant.closing_balance_cents == owner.uncollected_cents


JAN = "--from 2026-01-01 --to 2026-01-31"
FEB = "--from 2026-02-01 --to 2026-02-28"
BILL = "L-1/2026-01"
TENANT = "tenant-statement --lease L-1"
OWNER = "owner-statement --property P1"


class Book:
    """A clerk running the commands on a chosen business day."""

    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch, *, seed: bool = True) -> None:
        self.path = path
        self.day = "2026-01-05"
        self.time = "10:00:00+02:00"
        self.runner = CliRunner()
        monkeypatch.setattr(AppContext, "stamp", lambda _: f"{self.day}T{self.time}")
        monkeypatch.setattr(AppConfig, "now_date", lambda _: date.fromisoformat(self.day))
        if not seed:
            return
        self.run(
            "property create --code P1 --name N --street Main --city S "
            "--country-code EG --timezone Africa/Cairo"
        )
        self.run("charge-code create --code RENT --name Rent --kind rent")
        self.run("charge-code create --code CAM --name Cam --kind cam --taxable")

    def run(self, command: str, *extra: str, refuse: str | None = None) -> Any:
        args = ["--db", str(self.path), "--actor", "clerk", "--json", *shlex.split(command), *extra]
        result = self.runner.invoke(main, args)
        if refuse:
            assert result.exit_code != 0 and refuse in result.output.lower(), (
                command,
                result.output,
            )
            return None
        assert result.exit_code == 0, (command, result.output, result.exception)
        return json.loads(result.output)

    def lease(self, rent: int = 100_000, unit: int = 1) -> None:
        self.run(
            f"unit create --property P1 --code A{unit} --area-milli-sqm 100000 "
            f"--market-rent-cents {rent}"
        )
        self.run(f"party create --code T{unit} --legal-name Shop{unit}")
        self.run(
            f"lease create --code L-{unit} --property P1 --unit A{unit} --tenant T{unit} "
            f"--start {self.day[:7]}-01 --end 2027-12-31 --base-rent-cents {rent} "
            "--deposit-cents 0"
        )
        self.run(f"lease activate L-{unit}")

    def bill(self, unit: int = 1, rate: int = 0, day: str | None = None) -> str:
        doc = self.run(
            f"invoice generate --lease L-{unit} --day {day or self.day} --tax-rate-bp {rate}"
        )["invoice"]
        self.run(f"invoice issue {doc['number']}")
        return str(doc["number"])

    def pay(self, amount: int, options: str = "", day: str | None = None) -> int:
        answer = self.run(
            f"payment record --lease L-1 --amount-cents {amount} "
            f"--received-on {day or self.day} {options}"
        )
        return int(answer["payment"]["id"])

    def report(self, name: str, window: str = JAN) -> Any:
        return self.run(f"report {name} {window}")

    def snapshot(self) -> dict[str, Any]:
        result = {
            name: self.report(name)
            for name in (
                "ledger",
                "register",
                "revenue-mix",
                "tax-summary",
                "cash-receipts",
                TENANT,
                OWNER,
                "adjustments",
                "lease-costs",
                "bad-debt",
                "income",
                "deposit-movements",
            )
        }
        result["aging"] = self.run("report aging --as-of 2026-01-31")
        return result

    def owed(self, day: str) -> int:
        rows = self.run(f"report aging --as-of {day} --lease L-1")["rows"]
        return sum(int(r["outstanding_cents"]) for r in rows)


@pytest.fixture
def book(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Book:
    return Book(tmp_path / "money.db", monkeypatch)


@pytest.fixture
def mixed(book: Book) -> Book:
    book.lease()
    book.run(
        "lease charge add L-1 --charge-code CAM --amount-cents 10000 "
        "--frequency monthly --start 2026-01-01"
    )
    assert book.bill(rate=2000) == BILL
    assert book.run(f"invoice show {BILL}")["invoice"]["total_cents"] == 112_000
    return book


def check_supply(book: Book, window: str, amount: int) -> None:
    assert sum(r["amount_cents"] for r in book.report("ledger", window)["rows"]) == amount
    assert book.report("revenue-mix", window)["billed_cents"] == amount
    assert sum(r["billed_cents"] for r in book.report("lease-costs", window)) == amount
    assert (
        sum(r["taxable_cents"] + r["exempt_cents"] for r in book.report("income", window)["rows"])
        == amount
    )


def test_void_posts_the_opposite_in_february(mixed: Book) -> None:
    original = mixed.snapshot()
    check_supply(mixed, JAN, 110_000)
    assert original["register"]["totals"]["outstanding_cents"] == 112_000
    assert original["tax-summary"][0]["tax_cents"] == 2000
    assert original[OWNER]["arrears_cents"] == original[TENANT]["closing_balance_cents"] == 112_000
    mixed.day = "2026-02-10"
    mixed.run(f"invoice void {BILL}")
    assert mixed.snapshot() == original
    check_supply(mixed, FEB, -110_000)
    months = mixed.report("income --monthly", "--from 2026-01-01 --to 2026-02-28")["months"]
    assert months == [["2026-01", 110_000], ["2026-02", -110_000]]
    assert mixed.report("tax-summary", FEB)[0]["tax_cents"] == -2000
    assert mixed.report("register", FEB)["totals"]["total_cents"] == -112_000
    assert mixed.report(TENANT, FEB)["closing_balance_cents"] == mixed.owed(mixed.day) == 0
    shown = mixed.run(f"invoice show {BILL}")
    assert shown["invoice"]["voided_on"] == mixed.day
    assert shown["outstanding_cents"] == 0


def test_a_replacement_names_the_previous_bill_and_posts_today(mixed: Book) -> None:
    mixed.day = "2026-02-10"
    mixed.run("period close --month 2026-01")
    mixed.run(f"invoice void {BILL}")
    new = mixed.bill(day="2026-01-05", rate=2000)
    assert new != BILL
    doc = mixed.run(f"invoice show {new}")["invoice"]
    assert doc["replaces"] == BILL and doc["issue_date"] == mixed.day
    assert mixed.report("register")["totals"]["total_cents"] == 112_000
    assert mixed.report("register", FEB)["totals"]["total_cents"] == 0
    assert mixed.owed(mixed.day) == 112_000
    mixed.run("invoice generate --lease L-1 --day 2026-01-05", refuse="already has invoice")
    mixed.run("admin doctor")


@pytest.mark.parametrize("close", [False, True])
def test_bounce_is_a_second_cash_movement(mixed: Book, close: bool) -> None:
    mixed.day = "2026-01-20"
    mixed.pay(40_000)
    original = mixed.snapshot()
    assert original["cash-receipts"]["net_cents"] == original[OWNER]["collected_cents"] == 40_000
    assert original[TENANT]["closing_balance_cents"] == 72_000
    mixed.day = "2026-02-05"
    if close:
        mixed.run("period close --month 2026-01")
    mixed.run("payment reverse 1 --reason bounced")
    assert original == mixed.snapshot()
    assert mixed.report("cash-receipts", FEB)["net_cents"] == -40_000
    assert mixed.report(OWNER, FEB)["collected_cents"] == -40_000
    assert mixed.report(TENANT, FEB)["closing_balance_cents"] == 112_000
    mixed.run("admin doctor")


@pytest.mark.parametrize(
    ("correction", "owed"),
    [
        ("credit-note L-1/2026-01 --amount-cents 11200 --reason error", 100_800),
        ("void L-1/2026-01", 0),
        ("write-off L-1/2026-01 --amount-cents 5000 --reason loss", 107_000),
        ("adjust L-1/2026-01 --amount-cents 5000 --exempt --reason increase", 117_000),
    ],
)
def test_close_only_blocks_the_posting_month(mixed: Book, correction: str, owed: int) -> None:
    mixed.day = "2026-02-05"
    mixed.run("period close --month 2026-01")
    mixed.run("invoice " + correction)
    assert mixed.owed(mixed.day) == owed
    assert mixed.owed("2026-01-31") == 112_000
    mixed.run("admin doctor")
    mixed.run("period close --month 2026-02")
    mixed.run("invoice " + correction, refuse="closed")


def test_february_credit_cannot_rewrite_january(mixed: Book) -> None:
    original = mixed.snapshot()
    mixed.day = "2026-02-12"
    mixed.run(f"invoice credit-note {BILL} --amount-cents 11200 --reason error")
    assert original == mixed.snapshot()
    assert mixed.report("tax-summary")[0]["total_cents"] == 112_000
    assert mixed.report("tax-summary")[0]["tax_cents"] == 2000
    assert mixed.report(TENANT, FEB)["closing_balance_cents"] == 100_800


def test_gross_credit_reverses_one_tenth_of_each_base(mixed: Book) -> None:
    mixed.day = "2026-02-12"
    mixed.run(f"invoice credit-note {BILL} --amount-cents 11200 --reason error")
    tax = mixed.report("tax-summary", FEB)[0]
    assert (tax["taxable_cents"], tax["tax_cents"], tax["total_cents"]) == (-1000, -200, -11200)
    check_supply(mixed, FEB, -11_000)
    assert mixed.report("register", FEB)["totals"]["subtotal_cents"] == -11_000


def test_three_february_changes_leave_the_january_balance_alone(mixed: Book) -> None:
    mixed.day = "2026-02-08"
    mixed.pay(7200)
    mixed.run(f"invoice write-off {BILL} --amount-cents 5000 --reason gone")
    mixed.run(f"invoice credit-note {BILL} --amount-cents 11200 --reason error")
    assert mixed.owed("2026-01-31") == 112_000
    assert mixed.report("register")["totals"]["outstanding_cents"] == 112_000
    assert mixed.report(OWNER)["arrears_cents"] == 112_000
    assert mixed.owed(mixed.day) == mixed.report(OWNER, FEB)["arrears_cents"] == 88_600
    mixed.day = "2026-03-01"
    mixed.run(f"invoice write-off-reverse {BILL} --reason recovered")
    assert mixed.owed("2026-02-28") == 88_600
    assert mixed.owed(mixed.day) == 93_600


def test_future_receipt_cannot_reduce_ageing(mixed: Book) -> None:
    mixed.day = "2026-01-20"
    mixed.run(
        "payment record --lease L-1 --received-on 2026-03-20 --amount-cents 40000 --apply",
        refuse="future",
    )
    assert mixed.owed("2026-01-31") == 112_000
    assert mixed.report("cash-receipts")["net_cents"] == 0


def test_surplus_cannot_be_refunded_twice_or_applied(mixed: Book) -> None:
    mixed.pay(113_500)
    refund = "payment refund 1 --amount-cents 1500 --reason surplus"
    mixed.run(refund)
    mixed.run(refund, refuse="unapplied")
    mixed.run("payment reverse 1 --reason bounce", refuse="refunded")
    mixed.day = "2026-02-01"
    mixed.bill(rate=2000)
    mixed.run("payment apply 1", refuse="nothing")
    assert mixed.report("cash-receipts")["net_cents"] == 112_000
    assert mixed.owed(mixed.day) == 112_000


def test_midnight_belongs_to_only_one_month(mixed: Book) -> None:
    mixed.day = "2026-01-31"
    mixed.time = "23:59:59.999999+02:00"
    mixed.run(f"invoice adjust {BILL} --amount-cents -100 --reason january")
    mixed.day = "2026-02-01"
    mixed.time = "00:00:00+02:00"
    mixed.run(f"invoice adjust {BILL} --amount-cents -200 --reason february")
    assert mixed.report(TENANT)["closing_balance_cents"] == 111_900
    assert mixed.report(TENANT, FEB)["opening_balance_cents"] == 111_900
    assert mixed.report(TENANT, FEB)["closing_balance_cents"] == 111_700
    assert mixed.report("register", FEB)["totals"]["total_cents"] == -200


def test_closed_and_future_cash_are_refused_while_terms_can_be_planned(mixed: Book) -> None:
    mixed.pay(1000, "--no-apply")
    mixed.day = "2026-02-05"
    mixed.run("period close --month 2026-01")
    for day, reason in [("2026-01-25", "closed"), ("2026-03-20", "future")]:
        mixed.run(f"payment record --lease L-1 --received-on {day} --amount-cents 1", refuse=reason)
        mixed.run(f"payment apply 1 --applied-on {day}", refuse=reason)
        mixed.run(f"lease deposit hold L-1 --amount-cents 1000 --on {day}", refuse=reason)
    mixed.run("lease charge revise L-1 --charge-code CAM --amount-cents 13000 --on 2026-03-01")
    mixed.run("invoice generate --lease L-1 --day 2026-03-01", refuse="future")
    assert mixed.owed(mixed.day) == 112_000


def test_partial_receipts_reconcile_individually(mixed: Book) -> None:
    for amount, owed in [(40_000, 72_000), (30_000, 42_000)]:
        payment = mixed.pay(amount)
        rows = mixed.run(f"payment applications {payment}")["applications"]
        assert sum(r["amount_cents"] for r in rows) == amount
        assert mixed.owed(mixed.day) == mixed.report(TENANT)["closing_balance_cents"] == owed
    mixed.run("payment reverse 1 --reason bounced")
    assert mixed.owed(mixed.day) == 82_000
    assert mixed.report(OWNER)["collected_cents"] == 30_000


def test_a_released_match_and_refund_keep_their_days(mixed: Book) -> None:
    mixed.pay(40_000)
    before = mixed.snapshot()
    mixed.day = "2026-02-01"
    mixed.run("period close --month 2026-01")
    mixed.run("payment unapply 1 --reason wrong")
    mixed.run("payment refund 1 --amount-cents 40000 --reason returned")
    assert mixed.snapshot() == before
    assert mixed.report(OWNER, FEB)["collected_cents"] == -40_000
    assert mixed.report("cash-receipts", FEB)["net_cents"] == -40_000
    assert mixed.report(TENANT, FEB)["closing_balance_cents"] == 112_000


def test_lease_filters_also_apply_before_grouping(mixed: Book) -> None:
    mixed.lease(50_000, 2)
    mixed.bill(2)
    mixed.run("lease deposit hold L-2 --amount-cents 1500 --on 2026-01-05")
    mixed.day = "2026-03-02"
    for group in ["", "--by-bucket", "--by-property", "--by-tenant"]:
        data = mixed.run(f"report aging --lease L-1 {group}")
        rows = data if group else data["rows"]
        assert sum(row["outstanding_cents"] for row in rows) == 112_000
    for report in (
        TENANT,
        "tenant-ledger --lease L-1",
        "late-fees --percent-bp 1000 --lease L-1",
        "deposits --lease L-1",
        "deposits --by-tenant --lease L-1",
    ):
        result = str(mixed.report(report, "" if report != TENANT else JAN))
        assert "Shop2" not in result and "L-2" not in result
    assert mixed.report(TENANT)["closing_balance_cents"] == 112_000
    path = mixed.path.with_suffix(".csv")
    mixed.run("report aging-export --lease L-1", str(path))
    sheet = path.read_text(encoding="utf8")
    assert "Shop1" in sheet and "Shop2" not in sheet and "L-2" not in sheet
    mixed.run("payment record --lease L-2 --amount-cents 1000 --received-on 2026-03-02")
    assert mixed.run("payment list --lease L-1") == []
    assert [r["invoice"]["number"] for r in mixed.run("invoice list --lease L-1")] == [BILL]
    mixed.run(
        "lease charge add L-2 --charge-code CAM --amount-cents 5000 "
        "--frequency monthly --start 2026-03-01"
    )
    for option, lease in enumerate(("L-1", "L-2"), 1):
        mixed.run(f"lease option add {lease} --kind renewal --from 2026-03-01 --to 2027-12-31")
        mixed.run(f"lease renew {lease} --on 2026-03-02 --end 2028-12-31 --option {option}")
    assert len(mixed.run("report renewal-gaps")) == 2
    assert len(mixed.run("report renewal-gaps --lease L-1")) == 1
    assert mixed.run("report renewal-gaps --lease L-1 --by-property")[0]["renewals"] == 1


def test_backup_restore_and_cairo_clock_changes(mixed: Book, tmp_path: Path) -> None:
    zone = ZoneInfo("Africa/Cairo")
    for day, hours in [("2026-04-24", 23), ("2026-10-29", 25)]:
        midnight = datetime.fromisoformat(day).replace(tzinfo=zone)
        assert (midnight + timedelta(days=1)).timestamp() - midnight.timestamp() == hours * 3600
        clock = midnight.replace(hour=23, minute=30)
        mixed.day = day
        mixed.time = clock.isoformat().split("T")[1]
        mixed.pay(1500, f"--reference {day}")
        mixed.time = clock.replace(fold=1).isoformat().split("T")[1]
        mixed.run(
            f"payment record --lease L-1 --received-on {day} --amount-cents 1500 --reference {day}",
            refuse="already",
        )
    assert mixed.owed(mixed.day) == 109_000
    year = "--from 2026-01-01 --to 2026-12-31"
    before = [mixed.report(name, year) for name in (TENANT, OWNER, "cash-receipts", "register")]
    backup = str(tmp_path / "export.db")
    mixed.run("admin backup", backup)
    mixed.path = tmp_path / "empty.db"
    mixed.run("admin restore", backup)
    assert before == [
        mixed.report(name, year) for name in (TENANT, OWNER, "cash-receipts", "register")
    ]
    assert mixed.owed(mixed.day) == 109_000


def test_register_closes_each_month_in_a_longer_window(mixed: Book) -> None:
    mixed.day = "2026-02-01"
    mixed.pay(40_000)
    mixed.run(f"invoice credit-note {BILL} --amount-cents 11200 --reason correction")
    window = "--from 2026-01-01 --to 2026-02-28"
    rows = mixed.report("register", window)["months"]
    assert [(r["total_cents"], r["outstanding_cents"]) for r in rows] == [
        (112_000, 112_000),
        (-11_200, 0),
    ]
    assert mixed.owed(mixed.day) == 60_800


def test_a_later_void_leaves_the_month_end_draft_queue_intact(book: Book) -> None:
    book.lease()
    book.run("invoice generate --lease L-1 --day 2026-01-05")
    book.day = "2026-02-10"
    book.run(f"invoice void {BILL}")
    january = book.run("report invoice-unissued --as-of 2026-01-31")
    assert january["total"]["total_cents"] == 100_000
    assert book.run("report invoice-unissued --as-of 2026-02-10")["total"]["drafts"] == 0
