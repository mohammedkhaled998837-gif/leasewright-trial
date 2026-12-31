"""Money that came in and went back out again.

A refund is not a reversal. A reversal says the money never really arrived - a bounced cheque,
a returned transfer. A refund says it arrived, sat unapplied, and was sent back to the tenant.
Recording a refund as a reversal loses the payment from the history; recording nothing leaves
the portfolio holding cash it has already returned.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from leasewright.cli.context import AppContext
from test_cli import run_cli, seed

STAMP_DAY = "2026-02-01"


def _paid_in(runner: CliRunner, db_path: str) -> str:
    seed(runner, db_path)
    recorded = run_cli(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        STAMP_DAY,
        "--amount-cents",
        "100000",
        "--method",
        "cash",
    )
    assert recorded.exit_code == 0, recorded.output
    return str(json.loads(recorded.output)["payment"]["id"])


def test_a_refund_leaves_the_unapplied_cash(tmp_path: Path) -> None:
    """The portfolio no longer holds the money it sent back."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    payment_id = _paid_in(runner, db_path)

    with patch.object(AppContext, "stamp", return_value="2026-03-01T10:00:00+02:00"):
        refunded = run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "40000",
            "--reason",
            "tenant overpaid",
        )
    assert refunded.exit_code == 0, refunded.output

    report = run_cli(runner, db_path, "--json", "report", "unapplied-cash", "--as-of", STAMP_DAY)
    assert report.exit_code == 0, report.output
    assert [r["unapplied_cents"] for r in json.loads(report.output)["rows"]] == [100_000]
    current = run_cli(
        runner, db_path, "--json", "report", "unapplied-cash", "--as-of", "2026-03-01"
    )
    rows = json.loads(current.output)["rows"]
    assert [(row["payment_id"], row["unapplied_cents"]) for row in rows] == [
        (int(payment_id), 60000)
    ]


def test_a_refund_larger_than_what_is_left_is_refused(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    payment_id = _paid_in(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "40000",
            "--reason",
            "tenant overpaid",
        ).exit_code
        == 0
    )
    too_much = run_cli(
        runner,
        db_path,
        "payment",
        "refund",
        payment_id,
        "--amount-cents",
        "70000",
        "--reason",
        "again",
    )
    assert too_much.exit_code != 0
    assert "60000" in too_much.output


def test_a_refunded_payment_is_still_in_the_history(tmp_path: Path) -> None:
    """The payment arrived; the refund is a second fact, not an erasure of the first."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    payment_id = _paid_in(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "100000",
            "--reason",
            "returned in full",
        ).exit_code
        == 0
    )
    listed = run_cli(runner, db_path, "--json", "payment", "list")
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.output)
    payment = next(row for row in rows if row["id"] == int(payment_id))
    assert payment["amount_cents"] == 100000
    assert payment["unapplied_cents"] == 0


def test_a_refund_of_unapplied_cash_leaves_what_was_collected_alone(tmp_path: Path) -> None:
    """Collected means applied to a bill. Refunding the surplus changes the surplus, not that.

    An overpayment sits unapplied after the invoice is settled; sending the surplus back leaves
    the collected figure where it was and empties the unapplied queue, which is the only place
    the refund belongs.
    """
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-10"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0

    recorded = run_cli(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-20",
        "--amount-cents",
        "400000",
        "--method",
        "cash",
    )
    assert recorded.exit_code == 0, recorded.output
    payment_id = str(json.loads(recorded.output)["payment"]["id"])
    assert json.loads(recorded.output)["payment"]["unapplied_cents"] == 100_000

    with patch.object(AppContext, "stamp", return_value="2026-03-01T10:00:00+02:00"):
        refunded = run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "100000",
            "--reason",
            "tenant overpaid the quarter",
        )
    assert refunded.exit_code == 0, refunded.output

    statement = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "owner-statement",
        "--property",
        "P1",
        "--from",
        "2026-02-01",
        "--to",
        "2026-02-28",
    )
    assert statement.exit_code == 0, statement.output
    assert json.loads(statement.output)["collected_cents"] == 300_000

    unapplied = run_cli(
        runner, db_path, "--json", "report", "unapplied-cash", "--as-of", "2026-02-28"
    )
    assert [r["unapplied_cents"] for r in json.loads(unapplied.output)["rows"]] == [100_000]
    current = run_cli(
        runner, db_path, "--json", "report", "unapplied-cash", "--as-of", "2026-03-01"
    )
    assert json.loads(current.output)["rows"] == []


def test_the_cash_report_says_what_went_back(tmp_path: Path) -> None:
    """Cash received is not cash kept: the report that answers "what came in" must say so."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    payment_id = _paid_in(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "40000",
            "--reason",
            "tenant overpaid",
        ).exit_code
        == 0
    )
    report = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-receipts",
        "--from",
        "2026-02-01",
        "--to",
        "2026-12-31",
    )
    assert report.exit_code == 0, report.output
    figures = json.loads(report.output)
    assert figures["refunded_cents"] == 40_000
    assert figures["net_cents"] == 60_000


def test_payment_list_shows_what_was_refunded(tmp_path: Path) -> None:
    """A refunded payment reads as fully applied unless the list says otherwise."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    payment_id = _paid_in(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "40000",
            "--reason",
            "tenant overpaid",
        ).exit_code
        == 0
    )
    listed = run_cli(runner, db_path, "--json", "payment", "list")
    assert listed.exit_code == 0, listed.output
    row = next(item for item in json.loads(listed.output) if item["id"] == int(payment_id))
    assert row["refunded_cents"] == 40_000


def test_the_cash_sheet_shows_the_refund_too(tmp_path: Path) -> None:
    """The spreadsheet and the screen are the same report; one cannot hide what the other says."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    payment_id = _paid_in(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "40000",
            "--reason",
            "tenant overpaid",
        ).exit_code
        == 0
    )
    sheet = tmp_path / "receipts.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "cash-receipts",
        "--from",
        "2026-02-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "movement" in text
    assert "refunded" in text
    assert "40000" in text
    assert "tenant overpaid" in text


def test_the_property_cash_position_shows_money_that_went_back(tmp_path: Path) -> None:
    """A refund leaves the property; a position that ignores it overstates what is held."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    payment_id = _paid_in(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "payment",
            "refund",
            payment_id,
            "--amount-cents",
            "40000",
            "--reason",
            "tenant overpaid",
        ).exit_code
        == 0
    )
    position = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash",
        "--property",
        "P1",
        "--from",
        "2026-02-01",
        "--to",
        "2026-12-31",
    )
    assert position.exit_code == 0, position.output
    assert json.loads(position.output)["refunded_cents"] == 40_000


def test_the_same_reference_on_one_lease_is_refused(tmp_path: Path) -> None:
    """The same cheque entered twice is the commonest double count in a cash book."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    first = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
        "--reference",
        "CHQ-77",
    )
    assert first.exit_code == 0, first.output
    second = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-02",
        "--amount-cents",
        "100000",
        "--reference",
        "CHQ-77",
    )
    assert second.exit_code == 2, second.output
    assert "already has payment" in second.output
