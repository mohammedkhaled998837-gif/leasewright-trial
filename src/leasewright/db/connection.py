"""The one place a SQLite connection is opened, configured and transacted on.

Two rules live here and nowhere else:

* Every write happens inside ``BEGIN IMMEDIATE``, so a check-then-write rule
  re-reads its rows under the write lock instead of racing another process.
  Nested ``transaction()`` calls join the outer one rather than opening a
  second, which keeps a command's multi-row work atomic.
* The database file is created ``0600``. A rent roll names tenants and money;
  the file is not world-readable by accident.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType
from typing import Any

from leasewright.errors import EnvironmentProblem

DEFAULT_BUSY_TIMEOUT_MS = 5000
PRIVATE_FILE_MODE = 0o600


class Database:
    """A configured SQLite connection with an explicit transaction boundary."""

    def __init__(self, connection: sqlite3.Connection, path: str) -> None:
        self._connection = connection
        self._path = path
        self._depth = 0
        self._write_guard: Callable[[str, Any], None] | None = None

    @classmethod
    def open(cls, path: str | Path) -> Database:
        """Open (or create) a database file, keeping it private to the owner."""
        location = str(path)
        if location != ":memory:":
            parent = Path(location).expanduser().resolve().parent
            if not parent.is_dir():
                raise EnvironmentProblem(
                    f"directory for the database does not exist: {parent}",
                    path=str(parent),
                )
        try:
            connection = sqlite3.connect(location, isolation_level=None, timeout=5.0)
        except sqlite3.Error as exc:
            raise EnvironmentProblem(f"cannot open the database: {exc}", path=location) from exc
        connection.row_factory = sqlite3.Row
        database = cls(connection, location)
        try:
            database._configure()
            if location != ":memory:":
                os.chmod(location, PRIVATE_FILE_MODE)
            return database
        except BaseException:
            database.close()
            raise

    def _configure(self) -> None:
        cursor = self._connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute(f"PRAGMA busy_timeout = {DEFAULT_BUSY_TIMEOUT_MS}")
        if self._path != ":memory:":
            cursor.execute("PRAGMA journal_mode = WAL")
        cursor.execute("PRAGMA synchronous = NORMAL")
        cursor.close()

    @property
    def path(self) -> str:
        return self._path

    @property
    def in_transaction(self) -> bool:
        return self._depth > 0

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run a block atomically; nested blocks join the outer transaction."""
        if self._depth == 0:
            self._connection.execute("BEGIN IMMEDIATE")
        self._depth += 1
        try:
            yield
        except BaseException:
            self._depth -= 1
            if self._depth == 0:
                self._connection.execute("ROLLBACK")
            raise
        self._depth -= 1
        if self._depth == 0:
            self._connection.execute("COMMIT")

    def execute(self, sql: str, parameters: Sequence[Any] | dict[str, Any] = ()) -> None:
        """Run a statement that returns nothing."""
        try:
            self._connection.execute(sql, parameters)
        except sqlite3.IntegrityError as exc:
            raise EnvironmentProblem(f"database refused the write: {exc}") from exc

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        """Run one statement over many bound rows inside the caller's transaction."""
        try:
            self._connection.executemany(sql, rows)
        except sqlite3.IntegrityError as exc:
            raise EnvironmentProblem(f"database refused the write: {exc}") from exc

    def set_write_guard(self, guard: Callable[[str, Any], None] | None) -> None:
        """Install the one check every insert passes before it lands.

        The closed-period rule lives here rather than in each command, so a new
        money path inherits it instead of having to remember it.
        """
        self._write_guard = guard

    def insert(self, sql: str, parameters: Sequence[Any] | dict[str, Any]) -> int:
        """Run an insert and return the new row id."""
        if self._write_guard is not None:
            self._write_guard(sql, parameters)
        try:
            cursor = self._connection.execute(sql, parameters)
        except sqlite3.IntegrityError as exc:
            raise EnvironmentProblem(f"database refused the write: {exc}") from exc
        return int(cursor.lastrowid or 0)

    def query(self, sql: str, parameters: Sequence[Any] | dict[str, Any] = ()) -> list[sqlite3.Row]:
        """Run a read and return every row."""
        cursor = self._connection.execute(sql, parameters)
        return cursor.fetchall()

    def query_one(
        self, sql: str, parameters: Sequence[Any] | dict[str, Any] = ()
    ) -> sqlite3.Row | None:
        """Run a read that should return at most one row."""
        cursor = self._connection.execute(sql, parameters)
        row: sqlite3.Row | None = cursor.fetchone()
        return row

    def scalar(self, sql: str, parameters: Sequence[Any] | dict[str, Any] = ()) -> Any:
        """Return the first column of the first row, or ``None``."""
        row = self.query_one(sql, parameters)
        return None if row is None else row[0]

    def close(self) -> None:
        # SQLite rolls back pending work on close. close() itself is idempotent,
        # while reading in_transaction after an early restore close would raise.
        self._connection.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
