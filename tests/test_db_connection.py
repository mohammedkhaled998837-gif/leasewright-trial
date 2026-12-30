"""Connection setup: privacy, pragmas, and the transaction boundary."""

from __future__ import annotations

import os
import sqlite3
import stat
from pathlib import Path

import pytest

from leasewright.db.connection import Database
from leasewright.errors import EnvironmentProblem


def test_open_creates_a_private_file(tmp_path: Path) -> None:
    path = tmp_path / "roll.db"
    database = Database.open(path)
    try:
        if os.name != "nt":  # Windows has no owner-only mode bits
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        database.close()


def test_open_refuses_a_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(EnvironmentProblem):
        Database.open(tmp_path / "absent" / "roll.db")


def test_foreign_keys_are_enforced(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        database.execute(
            "CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL "
            "REFERENCES parent (id))"
        )
        with pytest.raises(EnvironmentProblem):
            database.execute("INSERT INTO child (parent_id) VALUES (99)")
    finally:
        database.close()


def test_transaction_commits_on_success(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        with database.transaction():
            database.execute("INSERT INTO t (id) VALUES (1)")
        assert database.scalar("SELECT count(*) FROM t") == 1
    finally:
        database.close()


def test_transaction_rolls_back_on_failure(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        with pytest.raises(RuntimeError), database.transaction():
            database.execute("INSERT INTO t (id) VALUES (1)")
            raise RuntimeError("boom")
        assert database.scalar("SELECT count(*) FROM t") == 0
    finally:
        database.close()


def test_nested_transaction_joins_the_outer_one(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        with pytest.raises(RuntimeError), database.transaction():
            database.execute("INSERT INTO t (id) VALUES (1)")
            with database.transaction():
                database.execute("INSERT INTO t (id) VALUES (2)")
            raise RuntimeError("outer fails")
        assert database.scalar("SELECT count(*) FROM t") == 0
    finally:
        database.close()


def test_nested_transaction_commits_with_the_outer_one(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        with database.transaction():
            database.execute("INSERT INTO t (id) VALUES (1)")
            with database.transaction():
                database.execute("INSERT INTO t (id) VALUES (2)")
        assert database.scalar("SELECT count(*) FROM t") == 2
    finally:
        database.close()


def test_in_transaction_flag_tracks_depth(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        assert not database.in_transaction
        with database.transaction():
            assert database.in_transaction
        assert not database.in_transaction
    finally:
        database.close()


def test_integrity_errors_surface_as_environment_problems(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        database.execute("INSERT INTO t (id) VALUES (1)")
        with pytest.raises(EnvironmentProblem):
            database.execute("INSERT INTO t (id) VALUES (1)")
    finally:
        database.close()


def test_query_helpers_return_rows_and_scalars(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
        database.insert("INSERT INTO t (name) VALUES (?)", ("a",))
        database.insert("INSERT INTO t (name) VALUES (?)", ("b",))
        assert [row["name"] for row in database.query("SELECT name FROM t ORDER BY id")] == [
            "a",
            "b",
        ]
        single = database.query_one("SELECT name FROM t WHERE id = 1")
        assert single is not None
        assert single["name"] == "a"
        assert database.query_one("SELECT name FROM t WHERE id = 99") is None
        assert database.scalar("SELECT count(*) FROM t") == 2
        assert database.scalar("SELECT name FROM t WHERE id = 99") is None
    finally:
        database.close()


def test_executemany_writes_every_row(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
        database.executemany("INSERT INTO t (name) VALUES (?)", [("a",), ("b",), ("c",)])
        assert database.scalar("SELECT count(*) FROM t") == 3
    finally:
        database.close()


def test_close_rolls_back_an_open_transaction(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    database.execute("BEGIN IMMEDIATE")
    database.execute("INSERT INTO t (id) VALUES (1)")
    database.close()
    reopened = Database.open(tmp_path / "roll.db")
    try:
        assert reopened.scalar("SELECT count(*) FROM t") == 0
    finally:
        reopened.close()


def test_parameter_values_are_bound_not_interpolated(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "roll.db")
    try:
        database.execute("CREATE TABLE t (name TEXT)")
        hostile = "Robert'); DROP TABLE t;--"
        database.insert("INSERT INTO t (name) VALUES (?)", (hostile,))
        assert database.scalar("SELECT name FROM t") == hostile
    finally:
        database.close()


def test_context_manager_closes(tmp_path: Path) -> None:
    with Database.open(tmp_path / "roll.db") as database:
        database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    with pytest.raises(sqlite3.ProgrammingError):
        database.execute("SELECT 1")
