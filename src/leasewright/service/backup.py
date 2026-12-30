"""Backup and restore.

A backup is a consistent copy taken through SQLite's own backup API, written
``0600`` like the database it copies. A restore verifies the source with
``integrity_check`` and refuses a file that is not a leasewright database, so a
half-copied file cannot quietly replace a working one.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

from leasewright.db.connection import PRIVATE_FILE_MODE, Database
from leasewright.db.migrations import MIGRATIONS, current_version
from leasewright.errors import EnvironmentProblem, UnusableInput


def backup(database: Database, target: str | Path) -> Path:
    """Copy the live database to ``target`` and return the path written."""
    destination = Path(target).expanduser()
    if destination.exists():
        raise UnusableInput(
            f"refusing to overwrite an existing file: {destination}", path=str(destination)
        )
    if not destination.parent.is_dir():
        raise EnvironmentProblem(
            f"backup directory does not exist: {destination.parent}", path=str(destination.parent)
        )
    source = sqlite3.connect(database.path)
    try:
        copy = sqlite3.connect(str(destination))
        try:
            with copy:
                source.backup(copy)
        finally:
            copy.close()
    except sqlite3.Error as exc:
        raise EnvironmentProblem(f"backup failed: {exc}", path=str(destination)) from exc
    finally:
        source.close()
    os.chmod(destination, PRIVATE_FILE_MODE)
    return destination


def verify(source: str | Path) -> int:
    """Check a candidate backup and return the schema version it carries."""
    path = Path(source).expanduser()
    if not path.is_file():
        raise EnvironmentProblem(f"no such file: {path}", path=str(path))
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        try:
            result = connection.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError as exc:
            raise EnvironmentProblem(f"not a readable database: {path}", path=str(path)) from exc
        if result is None or result[0] != "ok":
            raise EnvironmentProblem(f"backup failed its integrity check: {path}", path=str(path))
        try:
            version = connection.execute("SELECT max(version) FROM schema_migrations").fetchone()
        except sqlite3.Error as exc:
            raise EnvironmentProblem(f"not a leasewright database: {path}", path=str(path)) from exc
        if version is None or version[0] is None:
            raise EnvironmentProblem(f"not a leasewright database: {path}", path=str(path))
        found = int(version[0])
    finally:
        connection.close()
    known = {migration.version for migration in MIGRATIONS}
    if found not in known:
        raise EnvironmentProblem(
            f"backup is on schema version {found}, which this build does not know",
            version=found,
            known=sorted(known),
        )
    return found


def restore(source: str | Path, target: str | Path) -> tuple[Path, int]:
    """Replace ``target`` with a verified backup, keeping a copy of the old file."""
    verified = verify(source)
    destination = Path(target).expanduser()
    rescue = destination.with_suffix(destination.suffix + ".pre-restore")
    existing = destination.exists()
    if existing and rescue.exists():
        raise UnusableInput(
            f"refusing to overwrite the pre-restore copy: {rescue}", path=str(rescue)
        )

    # Prepare the complete file on the same filesystem before touching the live path.
    descriptor, name = tempfile.mkstemp(dir=destination.parent)
    staged = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output, Path(source).expanduser().open("rb") as stream:
            shutil.copyfileobj(stream, output)
        os.chmod(staged, PRIVATE_FILE_MODE)
        # A hard link preserves the old file without ever removing the live name.
        # It also fails safely if someone else just created the rescue file.
        if existing:
            os.link(destination, rescue)
        try:
            os.replace(staged, destination)
        except BaseException:
            if existing:
                rescue.unlink()
            raise
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return destination, verified


def schema_version_of(database: Database) -> int:
    return current_version(database)
