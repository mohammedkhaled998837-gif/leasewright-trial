"""A bill counts from its issue, a correction upward carries its tax, and a year settles whole."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from test_statement_agreement import Book

JANUARY = "--from 2027-01-01 --to 2027-01-31"
MONEY_REPORTS = [
    f"report register {JANUARY}",
    f"report tax-summary {JANUARY}",
    f"report owner-statement --property P1 {JANUARY}",
    f"report cash --property P1 {JANUARY}",
    f"report revenue-mix {JANUARY}",
    f"report income {JANUARY}",
    f"report ledger {JANUARY}",
    f"report correction-rate {JANUARY}",
    f"report billing-lag {JANUARY}",
    f"report collection-days {JANUARY}",
    f"report tenant-statement --lease L1 {JANUARY}",
    "report tenant-value",
    "report aging --as-of 2027-01-31",
]


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Book:
    """Three taxed leases that pay monthly shared-cost estimates from October to December."""
    book = Book(tmp_path / "desk.db", monkeypatch)
    book.day = "2026-10-01"
    book.run("charge-code update --code RENT --taxable")
    for n, area, rent, estimate in [
        (1, 100, 300000, 30000),
        (2, 60, 200000, 0),
        (3, 40, 150000, 20000),
    ]:
        book.run(
            f"unit create --property P1 --code A{n} --area-milli-sqm {area * 1000} "
            f"--market-rent-cents {rent}"
        )
        book.run(f"party create --code T{n} --legal-name Shop{n}")
        book.run(
            f"lease create --code L{n} --property P1 --unit A{n} --tenant T{n} "
            f"--start 2026-10-01 --end 2027-09-30 --base-rent-cents {rent} --deposit-cents 0"
        )
        book.run(f"lease activate L{n}")
        if estimate:
            book.run(
                f"lease charge add L{n} --charge-code CAM --amount-cents {estimate} "
                "--frequency monthly --start 2026-10-01"
            )
    for month in ("10", "11", "12"):
        book.day = f"2026-{month}-15"
        book.run(f"invoice generate-all --day {book.day} --tax-rate-bp 1000")
        book.run("invoice issue-all")
        for n, total in [(1, 363000), (2, 220000), (3, 187000)]:
            book.run(
                f"payment record --lease L{n} --received-on {book.day} --amount-cents {total} "
                f"--reference R{n}{month}"
            )
    book.day = "2027-01-02"
    return book


def allocate(book: Book, total: int = 200000) -> None:
    book.run(f"cam create --property P1 --year 2026 --name Roof --total-cents {total}")
    book.run("cam allocate 1 --as-of 2026-11-30")
    book.run("cam post 1")


def invoice(book: Book, number: str) -> tuple[str, int, int]:
    shown = book.run(f"invoice show {number}")
    return shown["invoice"]["status"], shown["invoice"]["total_cents"], shown["outstanding_cents"]


def test_a_draft_changes_no_money_report(desk: Book) -> None:
    before = [desk.run(report) for report in MONEY_REPORTS]
    desk.run("invoice generate --lease L1 --day 2027-01-02 --tax-rate-bp 1000")
    desk.run("invoice adjust L1/2027-01 --amount-cents -1000 --reason typo")
    assert [desk.run(report) for report in MONEY_REPORTS] == before
    check = desk.run("report close-check --month 2027-01")["checks"][0]
    assert check["state"] == "attention"
    assert "1 still a draft" in check["detail"]
    assert desk.run("report invoice-unissued --as-of 2027-01-31")["total"]["drafts"] == 1
    desk.run("invoice void L1/2027-01")
    assert [desk.run(report) for report in MONEY_REPORTS] == before


def test_a_draft_counts_with_its_correction_from_the_day_it_is_issued(desk: Book) -> None:
    desk.run("invoice generate --lease L1 --day 2027-01-02 --tax-rate-bp 1000")
    desk.run("invoice adjust L1/2027-01 --amount-cents -11000 --reason typo")
    desk.day = "2027-01-20"
    desk.run("invoice issue L1/2027-01")
    # 3300.00 with 330.00 of tax, less the 110.00 taken off before it went out.
    tax = desk.report("tax-summary", JANUARY)[0]
    assert (tax["taxable_cents"], tax["tax_cents"]) == (320000, 32000)
    lines = desk.run(f"report tenant-statement --lease L1 {JANUARY}")["lines"]
    assert [(line["occurred_on"], line["amount_cents"]) for line in lines] == [
        ("2027-01-01", 363000),
        ("2027-01-20", -11000),
    ]


def test_an_added_amount_says_whether_it_is_taxed(desk: Book) -> None:
    add = "invoice adjust L2/2026-12 --amount-cents 15450 --reason step"
    desk.run(add, refuse="--taxable adds its tax on top")
    changed = desk.run(add + " --taxable")
    assert changed["adjustments"][-1]["amount_cents"] == 16995
    assert changed["adjustments"][-1]["tax_cents"] == 1545
    desk.run("invoice adjust L2/2026-12 --amount-cents 1000 --exempt --reason key")
    tax = desk.report("tax-summary", JANUARY)[0]
    assert (tax["taxable_cents"], tax["tax_cents"]) == (15450, 1545)
    assert invoice(desk, "L2/2026-12") == ("part_paid", 237995, 17995)
    down = "invoice adjust L2/2026-12 --amount-cents -100 --reason x"
    desk.run(down + " --taxable", refuse="a credit takes its tax from the bill")


def test_a_credit_gives_back_the_tax_of_an_added_amount(desk: Book) -> None:
    desk.run("invoice generate --lease L2 --day 2027-01-02 --tax-rate-bp 1000")
    desk.run("invoice issue-all")
    desk.run("invoice adjust L2/2027-01 --amount-cents 10000 --taxable --reason step")
    desk.run("invoice credit-note L2/2027-01 --amount-cents 231000 --reason all")
    tax = desk.report("tax-summary", JANUARY)[0]
    assert (tax["taxable_cents"], tax["tax_cents"]) == (0, 0)


def test_a_bill_without_a_rate_has_no_tax_to_add(desk: Book) -> None:
    desk.run("invoice generate --lease L2 --day 2027-01-02 --tax-rate-bp 0")
    desk.run("invoice issue-all")
    add = "invoice adjust L2/2027-01 --amount-cents 10000 --reason step"
    desk.run(add + " --taxable", refuse="without a tax rate")
    assert desk.run(add)["adjustments"][-1]["tax_cents"] == 0


def test_a_year_settles_for_everybody_and_frees_what_was_overpaid(desk: Book) -> None:
    allocate(desk)
    preview = desk.run("cam true-up 1")
    assert [row["difference_cents"] for row in preview] == [10000, 60000, -20000]
    assert "no tax rate is known" in preview[1]["note"]
    desk.run("cam true-up 1 --apply", refuse="l2: no tax rate is known")
    assert not desk.run("cam true-ups --pool 1")
    desk.run("cam true-up 1 --apply --tax-rate-bp 1000")
    assert invoice(desk, "L1/2026-12") == ("part_paid", 374000, 11000)
    assert invoice(desk, "L2/CAM-1-2027-01-02") == ("issued", 66000, 66000)
    # The credit is 200.00 and 20.00 of tax. The payment holds it until it is refunded.
    assert invoice(desk, "L3/2026-12") == ("paid", 165000, 0)
    assert [row["unapplied_cents"] for row in desk.run("payment list --lease L3")] == [22000, 0, 0]
    assert desk.run("cam reconcile 1")["true_up_cents"] == 0
    desk.run("cam close 1")


def test_a_large_credit_goes_on_to_the_earlier_bills(desk: Book) -> None:
    desk.run("invoice credit-note L3/2026-12 --amount-cents 1 --reason x", refuse="unapply")
    desk.run("payment unapply 9 --reason moved")
    desk.run("invoice credit-note L3/2026-12 --amount-cents 170500 --reason closed")
    # 1870.00 less 1705.00 leaves 150.00 before tax on December, so November takes the rest.
    allocate(desk, 100000)
    row = desk.run("cam true-up 1")[2]
    assert (row["difference_cents"], row["invoice_number"]) == (-40000, "L3/2026-12, L3/2026-11")
    desk.run("cam true-up 1 --apply --tax-rate-bp 1000")
    assert invoice(desk, "L3/2026-12") == ("paid", 0, 0)
    assert invoice(desk, "L3/2026-11") == ("paid", 159500, 0)
    assert desk.run("cam reconcile 1")["true_up_cents"] == 0


def test_a_draft_estimate_stops_the_settlement_and_is_named(desk: Book) -> None:
    desk.day = "2026-12-31"
    desk.run("payment unapply 9 --reason retype")
    desk.run("invoice void L3/2026-12")
    desk.run("invoice generate --lease L3 --day 2026-12-15 --tax-rate-bp 1000")
    allocate(desk)
    answer = desk.run("cam reconcile 1")
    assert answer["rows"][2]["billed_cents"] == 40000
    assert answer["drafts"] == ["L3/2026-12-R"]
    desk.run("cam true-up 1 --apply --tax-rate-bp 1000", refuse="l3/2026-12-r; issue or void")
    desk.run("cam close 1", refuse="l3/2026-12-r; issue or void")


def test_corrections_are_measured_with_their_tax(desk: Book) -> None:
    desk.run("payment unapply 9 --reason moved")
    desk.run("invoice credit-note L3/2026-12 --amount-cents 88355 --reason left")
    row = desk.run("report adjust-heavy")["invoices"][0]
    # 883.55 of the 1870.00 the tenant was billed.
    assert (row["billed_cents"], row["share_bp"]) == (187000, 4725)
    mix = desk.run(f"report revenue-mix {JANUARY}")
    assert mix["kinds"][0]["taxable_bp"] == 10000


def test_one_owner_is_not_handed_another_owners_distributions(desk: Book, tmp_path: Path) -> None:
    desk.run(
        "property create --code P2 --name N --street Main --city S --country-code EG "
        "--timezone Africa/Cairo"
    )
    desk.run("owner distribute --property P1 --start 2026-10-01 --end 2026-12-31 --reserve-cents 0")
    for code, count in (("P1", 1), ("P2", 0)):
        sheet = tmp_path / f"{code}.csv"
        desk.run(f"owner export --property {code}", "--path", str(sheet))
        with sheet.open(encoding="utf-8", newline="") as file:
            assert len(list(csv.DictReader(file))) == count
    desk.run("owner export --property P9", "--path", str(tmp_path / "x.csv"), refuse="p9")
