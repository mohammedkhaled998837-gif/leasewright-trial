"""The documented settings actually reach the command.

Every one of these variables used to be read from nowhere: the commands took their
own flags with hardcoded defaults, so setting the variable changed nothing. These
tests pin the wiring, and refuse a value that is not a number by naming it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from leasewright.cli.context import build_context
from leasewright.config import AppConfig
from leasewright.errors import UnusableInput


def test_the_settings_are_read_from_the_environment() -> None:
    config = AppConfig.from_env(
        database_path=":memory:",
        actor="trial",
        environ={
            "LEASEWRIGHT_TAX_RATE_BP": "1400",
            "LEASEWRIGHT_LATE_FEE_GRACE_DAYS": "7",
            "LEASEWRIGHT_LATE_FEE_BP": "250",
            "LEASEWRIGHT_LATE_FEE_FLAT_CENTS": "1500",
            "LEASEWRIGHT_LATE_FEE_CAP_CENTS": "9000",
        },
    )
    assert config.tax_rate_bp == 1400
    assert config.late_fee_grace_days == 7
    assert config.late_fee_bp == 250
    assert config.late_fee_flat_cents == 1500
    assert config.late_fee_cap_cents == 9000


def test_an_empty_environment_keeps_the_documented_defaults() -> None:
    config = AppConfig.from_env(database_path=":memory:", actor="trial", environ={})
    assert (config.tax_rate_bp, config.late_fee_grace_days) == (0, 5)
    assert config.late_fee_cap_cents is None


def test_a_value_that_is_not_a_number_names_its_variable() -> None:
    with pytest.raises(UnusableInput) as caught:
        AppConfig.from_env(
            database_path=":memory:",
            actor="trial",
            environ={"LEASEWRIGHT_LATE_FEE_BP": "two percent"},
        )
    assert "LEASEWRIGHT_LATE_FEE_BP" in str(caught.value)


def test_a_cap_below_the_flat_fee_is_refused_at_startup() -> None:
    with pytest.raises(UnusableInput):
        AppConfig.from_env(
            database_path=":memory:",
            actor="trial",
            environ={
                "LEASEWRIGHT_LATE_FEE_FLAT_CENTS": "5000",
                "LEASEWRIGHT_LATE_FEE_CAP_CENTS": "1000",
            },
        )


def test_the_command_context_carries_the_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The context the commands get is the one the environment describes."""
    monkeypatch.setenv("LEASEWRIGHT_TAX_RATE_BP", "1400")
    monkeypatch.setenv("LEASEWRIGHT_LATE_FEE_FLAT_CENTS", "2500")
    context = build_context(
        database_path=str(tmp_path / "settings.db"), actor="trial", json_mode=False
    )
    assert context.config.tax_rate_bp == 1400
    assert context.config.late_fee_flat_cents == 2500
    context.database.close()
