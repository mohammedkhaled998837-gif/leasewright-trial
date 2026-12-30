"""A manager's own collection policy, read from their file.

The ladder is data so the policy can change without a code change; these tests
hold the parsing to the same rule the domain enforces, and prove the CLI reads a
real file instead of always using the built-in one.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.domain.dunning import DEFAULT_LADDER, Ladder
from leasewright.errors import LeasewrightError
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.dunning import DunningStore

POLICY = """# our collection policy
7 friendly reminder
21 second reminder
45 formal notice
"""


def test_a_policy_file_numbers_its_own_levels() -> None:
    ladder = Ladder.from_text(POLICY)
    assert [step.level for step in ladder.steps] == [1, 2, 3]
    assert [step.days_past_due for step in ladder.steps] == [7, 21, 45]
    assert ladder.steps[0].label == "friendly reminder"
    assert ladder.top_level == 3


def test_comments_and_blank_lines_are_not_steps() -> None:
    ladder = Ladder.from_text("\n\n# a note\n3 chase\n\n")
    assert len(ladder.steps) == 1
    assert ladder.steps[0].days_past_due == 3


def test_a_ladder_round_trips_through_its_own_file() -> None:
    assert Ladder.from_text(DEFAULT_LADDER.to_text()) == DEFAULT_LADDER


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "no steps"),
        ("# only a comment\n", "no steps"),
        ("soon chase\n", "whole days past due"),
        ("14\n", "needs a label"),
        ("10 first\n10 second\n", "must increase strictly"),
    ],
)
def test_a_malformed_policy_is_refused_with_its_reason(text: str, reason: str) -> None:
    with pytest.raises(LeasewrightError) as caught:
        Ladder.from_text(text, source="policy.txt")
    assert reason in str(caught.value)


def test_the_ladder_a_chase_uses_comes_from_the_file(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A policy of 2 days means a two-day-late invoice has earned level one."""
    stamp = "2026-01-05T09:00:00+02:00"
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=stamp
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=stamp)
    as_of = invoice.due_date + timedelta(days=3)

    eager = Ladder.from_text("2 chase\n30 notice\n")
    patient = Ladder.from_text("90 notice\n")
    chased = DunningStore(database, audit, ladder=eager).assess_portfolio(today=as_of)
    waited = DunningStore(database, audit, ladder=patient).assess_portfolio(today=as_of)
    assert chased and chased[0].earned_level == 1
    assert waited == []


def test_a_refusal_names_the_file_a_manager_has_to_fix() -> None:
    with pytest.raises(LeasewrightError) as caught:
        Ladder.from_text("10 first\n5 second\n", source="acme-policy.txt")
    assert "acme-policy.txt" in str(caught.value)


def test_the_cli_shows_the_ladder_it_will_use(tmp_path: Path) -> None:
    policy = tmp_path / "policy.txt"
    policy.write_text(POLICY, encoding="utf-8")
    result = CliRunner().invoke(main, ["dunning", "ladder", "--ladder", str(policy)])
    assert result.exit_code == 0, result.output
    assert "friendly reminder" in result.output
    assert "45" in result.output


def test_the_cli_shows_the_default_ladder_without_a_file() -> None:
    result = CliRunner().invoke(main, ["dunning", "ladder"])
    assert result.exit_code == 0, result.output
    assert "final notice" in result.output


def test_a_broken_policy_fails_before_anything_is_chased(tmp_path: Path) -> None:
    policy = tmp_path / "policy.txt"
    policy.write_text("10 first\n5 second\n", encoding="utf-8")
    result = CliRunner().invoke(main, ["dunning", "ladder", "--ladder", str(policy)])
    assert result.exit_code != 0
