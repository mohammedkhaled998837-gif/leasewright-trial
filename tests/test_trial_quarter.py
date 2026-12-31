"""The October to December desk trial, with the later corrections on their own days."""

from __future__ import annotations

import shlex
from pathlib import Path

import pytest

from desk_day import desk_now
from leasewright.cli import main
from leasewright.db.connection import Database
from test_statement_agreement import Book

QUARTER = "--from 2026-10-01 --to 2026-12-31"
JANUARY = "--from 2027-01-01 --to 2027-01-31"
STEP = "lease escalation add L1 --effective 2026-12-16 --kind fixed_percent --percent-bp 300"


def text(book: Book, command: str) -> str:
    result = book.runner.invoke(main, ["--db", str(book.path), *shlex.split(command)])
    assert result.exit_code == 0, result.output
    return result.output


@pytest.fixture
def roll(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Book:
    book = Book(tmp_path / "trial.db", monkeypatch)
    book.day = desk_now().date().replace(month=10, day=1).isoformat()
    for n, area, rent, deposit in [
        (1, 100, 300000, 600000),
        (2, 60, 200000, 0),
        (3, 40, 150000, 150000),
    ]:
        book.run(
            f"unit create --property P1 --code A{n} --area-milli-sqm {area * 1000} "
            f"--market-rent-cents {rent}"
        )
        book.run(f"party create --code T{n} --legal-name Shop{n} --email t{n}@example.test")
        start = "15 --proration thirty_360" if n == 2 else "01"
        book.run(
            f"lease create --code L{n} --property P1 --unit A{n} --tenant T{n} "
            f"--start 2026-10-{start} --end 2027-09-30 --base-rent-cents {rent} "
            f"--deposit-cents {deposit}"
        )
        book.run(f"lease activate L{n}")
        if deposit:
            book.run(f"lease deposit hold L{n} --amount-cents {deposit} --on 2026-10-01")
    book.run(STEP)
    book.run("charge-code create --code PARK --name Parking --kind other --taxable")
    book.run(
        "lease charge add L1 --charge-code PARK --amount-cents 25000 "
        "--frequency monthly --start 2026-10-01"
    )
    return book


def bill_quarter(book: Book) -> None:
    for month in ("10", "11", "12"):
        book.day = f"2026-{month}-15"
        book.run(f"invoice generate-all --day {book.day} --tax-rate-bp 1000")
        book.run("invoice issue-all")
    book.day = "2026-12-20"
    book.run("lease terminate L3 --on 2026-12-20 --reason moved")
    book.day = "2027-01-02"


@pytest.fixture
def quarter(roll: Book) -> Book:
    # The trial payments were made against exempt rent and taxable parking.
    bill_quarter(roll)
    for lease, amount, day in [
        (1, 327500, "10-30"),
        (2, 106667, "11-10"),
        (3, 150000, "10-29"),
        (1, 327500, "11-28"),
        (2, 200000, "11-30"),
        (3, 150000, "11-30"),
        (1, 332145, "12-28"),
        (3, 96774, "12-28"),
    ]:
        roll.run(
            f"payment record --lease L{lease} --received-on 2026-{day} "
            f"--amount-cents {amount} --reference R{lease}{day}"
        )
    for month in ("10", "11", "12"):
        roll.run(f"period close --month 2026-{month}")
    return roll


def test_taxable_rent_and_first_bill_terms(roll: Book) -> None:
    roll.run("charge-code update --code RENT --taxable")
    bill_quarter(roll)
    # L2 16/30 x 2000 = 1066.67. December L1 adds 16/31 x 90 to 3000.
    for number, gross in [
        ("L1/2026-10", 357500),
        ("L2/2026-10", 117334),
        ("L3/2026-10", 165000),
        ("L2/2026-11", 220000),
        ("L1/2026-12", 362610),
        ("L3/2026-12", 106451),
    ]:
        assert roll.run(f"invoice show {number}")["invoice"]["total_cents"] == gross
    assert roll.run("report tax-flag-gap")["total"] == {
        "lines": 13,
        "disagreeing": 0,
        "amount_cents": 0,
    }
    roll.run("charge-code update --code RENT --exempt")
    roll.run("lease update L2 --tax-rate-bp 2000")
    roll.run("invoice void L2/2026-11")
    bill = roll.run("invoice generate --lease L2 --day 2026-11-15")
    assert bill["invoice"]["issue_date"] == roll.day
    assert bill["invoice"]["tax_cents"] == 20000
    assert bill["lines"][0]["taxable"]
    roll.run("invoice issue-all")
    roll.run("invoice credit-note L1/2026-10 --amount-cents 35750 --reason return")
    assert roll.report("tax-summary", JANUARY)[0]["tax_cents"] == -3250


def test_an_issued_exemption_survives_a_rebill_after_the_flag_changes(roll: Book) -> None:
    roll.day = "2026-11-01"
    roll.run("invoice generate --lease L3 --day 2026-11-01 --tax-rate-bp 1000")
    roll.run("invoice issue-all")
    roll.day = "2027-01-02"
    roll.run("charge-code update --code RENT --taxable")
    assert roll.run("invoice show L3/2026-11")["invoice"]["total_cents"] == 150000
    roll.run("invoice void L3/2026-11")
    replacement = roll.run("invoice generate --lease L3 --day 2026-11-01")
    assert replacement["invoice"]["total_cents"] == 150000
    assert not replacement["lines"][0]["taxable"]


def test_abatement_returns_rent_tax(roll: Book) -> None:
    roll.run("charge-code update --code RENT --taxable")
    roll.run("lease abatement add L3 --from 2026-10-01 --to 2026-10-31 --percent 50 --reason fit")
    doc = roll.run("invoice generate --lease L3 --day 2026-10-01 --tax-rate-bp 1000")
    assert [(line["amount_cents"], line["taxable"]) for line in doc["lines"]] == [
        (150000, True),
        (-75000, True),
    ]
    assert doc["invoice"]["total_cents"] == 82500


def create_pool(book: Book, name: str = "Roof") -> None:
    book.run(
        f"cam create --property P1 --year 2026 --name {name} "
        "--total-cents 1200000 --budget-cents 1200000"
    )


def test_cam_uses_the_day_before_both_departures(quarter: Book) -> None:
    quarter.day = "2027-01-12"
    quarter.run("lease terminate L2 --on 2027-01-10 --reason moved")
    create_pool(quarter)
    rows = quarter.run("cam allocate 1 --as-of 2026-11-30")["allocations"]
    # 100, 60 and 40 out of 200 sqm. November's budget is 1000.
    assert [r["amount_cents"] for r in rows] == [600000, 360000, 240000]
    estimates = quarter.run("cam estimates --property P1 --year 2026 --month 2026-11")
    assert [r["estimate_cents"] for r in estimates["rows"]] == [50000, 30000, 20000]
    assert len(quarter.run("cam allocate 1 --as-of 2026-12-20")["allocations"]) == 3
    assert len(quarter.run("cam allocate 1 --as-of 2026-12-21")["allocations"]) == 2


def test_two_pools_raise_separate_bills_once_for_departed_tenants(quarter: Book) -> None:
    before = quarter.report("register", QUARTER)
    quarter.day = "2027-02-01"
    for pool, name in enumerate(("Roof", "Lift"), 1):
        create_pool(quarter, name)
        quarter.run(f"cam allocate {pool} --as-of 2026-11-30")
        quarter.run(f"cam post {pool}")
        assert quarter.run(f"cam reconcile {pool}")["true_up_cents"] == 1200000
        assert not any(row["applied"] for row in quarter.run(f"cam true-up {pool}"))
        rows = quarter.run(f"cam true-up {pool} --apply --tax-rate-bp 0")
        assert [r["difference_cents"] for r in rows] == [600000, 360000, 240000]
        left = quarter.run("invoice show " + rows[2]["invoice_number"])["invoice"]
        assert (left["issue_date"], left["status"], left["total_cents"]) == (
            "2027-02-01",
            "issued",
            240000,
        )
        assert quarter.run(f"cam reconcile {pool}")["true_up_cents"] == 0
        assert not any(row["applied"] for row in quarter.run(f"cam true-up {pool} --apply"))
        quarter.run(f"cam close {pool}")
    assert quarter.report("register", QUARTER) == before
    assert len(quarter.run("invoice list --lease L3")) == 5
    quarter.run("invoice generate --lease L1 --day 2027-02-01")
    quarter.run("admin doctor")


def test_reconcile_json_and_table_agree(quarter: Book) -> None:
    create_pool(quarter)
    quarter.run("cam allocate 1 --as-of 2026-12-31")
    assert [r["true_up_cents"] for r in quarter.run("cam reconcile 1")["rows"]] == [750000, 450000]
    assert "7500.00" in text(quarter, "cam reconcile 1")


def test_vacancy_after_handback_and_before_next_let(quarter: Book) -> None:
    quarter.day = "2027-01-12"
    quarter.run("lease terminate L2 --on 2027-01-10 --reason moved")
    for report in ("vacant-since", "vacant-units"):
        rows = quarter.run(f"report {report}")
        if report == "vacant-since":
            rows = rows["units"]
        assert [(r["last_end"], r["days_vacant"]) for r in rows] == [
            ("2027-01-10", 2),
            ("2026-12-20", 23),
        ]
    assert quarter.report("vacancy", QUARTER)[0]["days"] == 11
    assert quarter.report("unit-vacancy", QUARTER)[0]["days"] == 11
    # 11 x 1500 x 12 / 365, in cents, truncated by the vacancy-cost report.
    assert quarter.report("vacancy-cost", QUARTER)["properties"][0]["lost_cents"] == 54246
    assert quarter.run("report unit-occupancy")["total"]["disagreeing"] == 0
    assert quarter.run("report unit-status-drift")["total"]["drifted"] == 0


def test_future_termination_releases_only_on_handback(roll: Book) -> None:
    roll.run("lease terminate L3 --on 2026-12-20 --reason moved")
    for day, status in [("2026-12-19", "occupied"), ("2026-12-20", "vacant")]:
        roll.day = day
        assert roll.run("unit list")[2]["status"] == status
        assert roll.run("report unit-status-drift")["total"]["drifted"] == 0
    earlier = roll.run("report unit-occupancy --as-of 2026-11-30")
    assert earlier["total"]["disagreeing"] == 0
    roll.run("unit update 3 --status occupied")
    assert roll.run("report unit-occupancy")["total"]["marked_let"] == 1
    assert roll.run("report unit-status-drift")["total"]["drifted"] == 1


def test_billing_and_roll_follow_a_holdover_until_its_handback(roll: Book) -> None:
    roll.day = "2027-10-01"
    roll.run("lease holdover L3")
    roll.day = "2027-11-20"
    roll.run("lease terminate L3 --on 2027-11-20 --reason moved")
    assert (
        roll.run("invoice generate --lease L3 --day 2027-10-15")["invoice"]["total_cents"] == 150000
    )
    assert (
        roll.run("invoice generate --lease L3 --day 2027-11-15")["invoice"]["total_cents"] == 100000
    )
    assert len(roll.run("report rent-roll --as-of 2027-11-20")["rows"]) == 1
    assert not roll.run("report rent-roll --as-of 2027-11-21")["rows"]


def test_owner_and_cash_include_net_tax_on_both_sides(quarter: Book) -> None:
    reports = ("owner-statement --property P1", "cash --property P1")
    for report in reports:
        # 18905.86 gross less 16905.86 applied.
        assert quarter.report(report, QUARTER)["uncollected_cents"] == 200000
        assert "including tax" in text(quarter, f"report {report} {QUARTER}")
    quarter.run("invoice generate-all --day 2027-01-02 --tax-rate-bp 1000")
    quarter.run("invoice issue-all")
    quarter.run("payment record --lease L1 --received-on 2027-01-02 --amount-cents 336500")
    quarter.day = "2027-01-12"
    quarter.run("payment unapply 4 --reason wrong")
    quarter.run("invoice credit-note L1/2026-11 --amount-cents 10000 --reason wrong")
    quarter.run("payment apply 4")
    quarter.run("invoice adjust L1/2026-10 --amount-cents 5000 --exempt --reason short")
    quarter.run("invoice void L2/2026-12")
    quarter.run("invoice generate --lease L2 --day 2026-12-15 --tax-rate-bp 1000")
    quarter.run("invoice issue-all")
    quarter.day = "2027-01-14"
    quarter.run("payment reverse 7 --reason bounced")
    quarter.run("payment record --lease L2 --received-on 2027-01-14 --amount-cents 400000")
    for report in reports:
        # Net 5290.76 plus 24.24 tax, less 3943.55 applied.
        assert quarter.report(report, JANUARY)["uncollected_cents"] == 137145
        assert quarter.report(report, QUARTER)["uncollected_cents"] == 200000


def test_month_names(quarter: Book) -> None:
    assert [r["period"] for r in quarter.report("tax-summary --by-month", QUARTER)] == [
        "2026-10",
        "2026-11",
        "2026-12",
    ]


def test_runway_is_months_not_percent(quarter: Book) -> None:
    # 7500 / 5000
    assert "1.50 months" in text(quarter, "report deposit-runway")


def test_register_footer_uses_quarter_end(quarter: Book) -> None:
    register = quarter.report("register", QUARTER)
    assert register["months"][0]["outstanding_cents"] == 106667
    assert register["totals"]["outstanding_cents"] == 200000


def test_drift_stops_when_the_step_is_billed(quarter: Book) -> None:
    quarter.run("invoice generate-all --day 2027-01-02")
    quarter.run("invoice issue-all")
    quarter.day = "2027-01-12"
    quarter.run(
        "lease escalation add L1 --effective 2027-01-01 --kind fixed_percent --percent-bp 500"
    )
    assert quarter.run("report rent-drift")["total"]["under_cents"] == 15450
    quarter.run("invoice adjust L1/2027-01 --amount-cents 15450 --reason step")
    assert quarter.run("report rent-drift")["total"]["drifted"] == 0
    assert quarter.run("report rent-drift --as-of 2027-01-11")["total"]["under_cents"] == 15450
    quarter.run("invoice credit-note L1/2027-01 --amount-cents 10000 --reason concession")
    assert quarter.run("report rent-drift")["total"]["drifted"] == 0


def test_income_area_is_the_space_let_during_the_window(quarter: Book) -> None:
    before = quarter.report("income-density", QUARTER)
    assert before[0]["area_milli_sqm"] == 200000
    quarter.day = "2027-01-12"
    quarter.run("lease terminate L2 --on 2027-01-10 --reason left")
    assert quarter.report("income-density", QUARTER) == before


@pytest.mark.parametrize(
    "report", ["rent-at-risk", "tenant-concentration", "occupancy", "escalation-gap"]
)
def test_running_rent_includes_the_three_percent_step(quarter: Book, report: str) -> None:
    answer = quarter.run("report " + report)
    if report == "occupancy":
        assert answer[0]["contracted_rent_cents"] == 509000
    else:
        key = "leases" if report == "escalation-gap" else "tenants"
        assert {row["tenant"]: row["rent_cents"] for row in answer[key]}["Shop1"] == 309000


def test_a_corrupt_rent_line_trips_both_checks(quarter: Book) -> None:
    assert quarter.run("report rent-drift")["total"]["drifted"] == 0
    assert quarter.run("report tax-flag-gap")["total"]["disagreeing"] == 0
    with Database.open(quarter.path) as db:
        db.execute(
            "UPDATE invoice_lines SET amount_cents=amount_cents+1,taxable=1 "
            "WHERE source='rent' AND invoice_id=(SELECT id FROM invoices WHERE number='L2/2026-12')"
        )
    assert quarter.run("report rent-drift")["total"]["over_cents"] == 1
    assert quarter.run("report tax-flag-gap")["total"]["disagreeing"] == 1


def test_billing_day_and_explicit_cam_basis(roll: Book) -> None:
    roll.day = "2026-11-30"
    roll.run("lease update L1 --billing-day 15")
    doc = roll.run("invoice generate --lease L1 --day 2026-11-30")["invoice"]
    assert doc["issue_date"] == "2026-11-15"
    assert doc["due_date"] == "2026-12-15"
    roll.run("charge-code update --code CAM --allocation equal")
    create_pool(roll)
    assert [r["amount_cents"] for r in roll.run("cam allocate 1")["allocations"]] == [400000] * 3
    assert [r["amount_cents"] for r in roll.run("cam allocate 1 --basis area")["allocations"]] == [
        600000,
        360000,
        240000,
    ]


def test_cam_year_uses_the_property_start_month(roll: Book) -> None:
    with Database.open(roll.path) as db:
        db.execute("UPDATE properties SET fiscal_year_start_month=10 WHERE code='P1'")
    roll.day = "2027-02-01"
    roll.run(
        "lease charge add L1 --charge-code CAM --amount-cents 50000 "
        "--frequency one_off --start 2027-02-01"
    )
    roll.run("invoice generate --lease L1 --day 2027-02-01 --tax-rate-bp 1000")
    roll.run("invoice issue-all")
    roll.run("lease update L1 --tax-rate-bp 2000")
    create_pool(roll)
    roll.run("cam allocate 1 --as-of 2026-11-30")
    roll.run("cam post 1")
    row = roll.run("cam reconcile 1")["rows"][0]
    assert row["true_up_cents"] == 550000
    settled = roll.run("cam true-up 1 --apply --tax-rate-bp 2000")
    assert settled[0]["invoice_number"] == "L1/2027-02"
    # 3090 exempt plus 250 parking and 6000 CAM, both taxed at the original 10%.
    assert roll.run("invoice show L1/2027-02")["invoice"]["total_cents"] == 996500
    roll.run("cam close 1")


def test_taxable_sales_reassessment_uses_first_rate_and_net_base(roll: Book) -> None:
    roll.run("charge-code create --code PR --kind percentage_rent --name Sales --taxable")
    roll.run("lease update L1 --tax-rate-bp 1000")
    roll.run("lease percentage-rent set L1 --breakpoint-cents 10000000 --rate-bp 600")
    roll.day = "2027-02-03"
    sales = "L1 --from 2027-01-01 --to 2027-01-31"
    roll.run(f"lease percentage-rent report {sales} --sales-cents 15000000")
    bill = "lease percentage-rent bill L1 --day 2027-01-31 --apply"
    number = roll.run(bill)["invoice_number"]
    assert roll.run(f"invoice show {number}")["invoice"]["total_cents"] == 330000
    roll.run("lease update L1 --tax-rate-bp 2000")
    roll.run(f"lease percentage-rent correct-sales {sales} --sales-cents 14000000 --reason audit")
    roll.run(bill)
    assert roll.run(f"invoice show {number}")["invoice"]["total_cents"] == 264000
    assert roll.run(bill)["adjustment_cents"] == 0


def test_cam_recovery_counts_only_the_paid_share_of_cam(roll: Book) -> None:
    roll.day = "2026-11-30"
    create_pool(roll)
    roll.run("cam allocate 1 --as-of 2026-11-30")
    roll.run(
        "lease charge add L1 --charge-code CAM --amount-cents 600000 "
        "--frequency one_off --start 2026-11-01"
    )
    roll.run("invoice generate --lease L1 --day 2026-11-01 --tax-rate-bp 1000")
    roll.run("invoice issue-all")
    # 3000 exempt + 6250 taxable + 625 tax = 9875. Half covers 3000 of the CAM.
    for day, expected in [(29, 300000), (30, 600000)]:
        roll.run(f"payment record --lease L1 --received-on 2026-11-{day} --amount-cents 493750")
        row = roll.run("report cam-recovery --year 2026")[0]
        assert row["billed_cents"] == 600000
        assert row["collected_cents"] == expected


def test_guarantees_and_tenant_cover_show_months_until_expiry(roll: Book) -> None:
    roll.run("party create --code G --legal-name Guarantor")
    roll.run("lease guarantor add L1 --party G --cap-cents 900000 --expires 2026-11-30")
    roll.day = "2026-11-30"
    assert "3.00 months" in text(roll, "report guarantee-cover")
    assert "5.0 m" in text(roll, "report coverage --by-tenant")
    roll.day = "2026-12-01"
    assert roll.run("report guarantee-cover")["total"]["capped_cents"] == 0
    assert "5.0 m" not in text(roll, "report coverage --by-tenant")


def test_a_clean_month_reports_zero_corrections(roll: Book) -> None:
    roll.run("invoice generate --lease L1 --day 2026-10-01")
    roll.run("invoice issue-all")
    report = "report correction-rate " + QUARTER
    assert "corrections per 100 invoices  0.00" in text(roll, report)
    roll.run("invoice adjust L1/2026-10 --amount-cents 1 --reason short")
    assert "corrections per 100 invoices  100.00" in text(roll, report)


def test_a_separate_shared_cost_bill_needs_a_rate(roll: Book) -> None:
    roll.run("charge-code update --code CAM --taxable")
    roll.day = "2027-01-14"
    create_pool(roll)
    roll.run("cam allocate 1 --as-of 2026-11-30")
    roll.run("cam post 1")
    assert all("--tax-rate-bp" in row["note"] for row in roll.run("cam true-up 1"))
    roll.run("cam true-up 1 --apply", refuse="l1, l2, l3: no tax rate is known")
    first = roll.run("cam true-up 1 --apply --tax-rate-bp 0")
    for row in first:
        assert roll.run("invoice show " + row["invoice_number"])["invoice"]["tax_cents"] == 0
        roll.run("invoice void " + row["invoice_number"])
    again = roll.run("cam true-up 1 --apply --tax-rate-bp 1000")
    assert [row["note"] for row in again] == ["applied"] * 3
    totals = [
        roll.run("invoice show " + row["invoice_number"])["invoice"]["total_cents"] for row in again
    ]
    # 6000, 3600 and 2400 with 10%.
    assert totals == [660000, 396000, 264000]
    kept = roll.run("cam true-ups --pool 1")
    assert [row["voided"] for row in kept] == [False] * 3 + [True] * 3
    roll.run("cam close 1")
    roll.run("invoice void " + again[0]["invoice_number"], refuse="invoice credit-note")


def test_a_separate_sales_bill_needs_a_rate(roll: Book) -> None:
    roll.run("charge-code create --code PR --kind percentage_rent --name Sales --taxable")
    roll.run("lease percentage-rent set L1 --breakpoint-cents 10000000 --rate-bp 600")
    roll.day = "2027-02-03"
    roll.run(
        "lease percentage-rent report L1 --from 2027-01-01 --to 2027-01-31 --sales-cents 15000000"
    )
    bill = "lease percentage-rent bill L1 --day 2027-01-31 --apply"
    assert "--tax-rate-bp" in roll.run(bill.removesuffix(" --apply"))["note"]
    roll.run(bill, refuse="l1: no tax rate is known")
    first = roll.run(bill + " --tax-rate-bp 0")
    assert roll.run("invoice show " + first["invoice_number"])["invoice"]["tax_cents"] == 0
    roll.run("invoice void " + first["invoice_number"])
    again = roll.run(bill + " --tax-rate-bp 1000")
    assert "--tax-rate-bp" not in again["note"]
    # 6% of the 50000 over the breakpoint is 3000, and 300 of tax.
    shown = roll.run("invoice show " + again["invoice_number"])["invoice"]
    assert (shown["tax_cents"], shown["total_cents"]) == (30000, 330000)


def test_a_rate_typed_for_a_replacement_corrects_a_wrong_one(roll: Book) -> None:
    roll.run("charge-code update --code RENT --taxable")
    roll.day = "2026-11-01"
    roll.run("invoice generate --lease L3 --day 2026-11-01 --tax-rate-bp 1000")
    roll.run("invoice issue-all")
    roll.day = "2026-11-10"
    roll.run("invoice void L3/2026-11")
    replacement = roll.run("invoice generate --lease L3 --day 2026-11-01 --tax-rate-bp 2000")
    assert replacement["invoice"]["total_cents"] == 180000
    roll.run("invoice void L3/2026-11-R")
    # Without a typed rate the first bill of the chain decides again.
    replacement = roll.run("invoice generate --lease L3 --day 2026-11-01")
    assert replacement["invoice"]["total_cents"] == 165000
