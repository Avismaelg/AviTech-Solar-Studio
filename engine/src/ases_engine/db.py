"""SQLite access: connection settings, atomic transactions and versioned migrations (RNF-08, RNF-12)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path

from .errors import EngineError

MIGRATIONS_DIR = "migrations"  # package data inside ases_engine (no import needed; works frozen)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def load_migrations() -> list[tuple[int, str, str]]:
    """Return (number, filename, sql) sorted; numbers must be 1..N without gaps."""
    root = resources.files("ases_engine") / MIGRATIONS_DIR
    found = []
    for entry in root.iterdir():
        if entry.name.endswith(".sql"):
            number = int(entry.name.split("_", 1)[0])
            found.append((number, entry.name, entry.read_text(encoding="utf-8")))
    found.sort()
    if [n for n, _, _ in found] != list(range(1, len(found) + 1)):
        raise RuntimeError("Migrations must be numbered consecutively from 0001")
    return found


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)  # explicit transactions only
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")  # durability of confirmed writes (RNF-08)
    return conn


@contextlib.contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(
    conn: sqlite3.Connection,
    db_path: Path | None = None,
    migrations: list[tuple[int, str, str]] | None = None,
) -> list[str]:
    """Apply pending migrations atomically, backing up an existing database first.

    Returns the filenames applied.
    """
    migrations = load_migrations() if migrations is None else migrations
    current = schema_version(conn)
    latest = migrations[-1][0] if migrations else 0
    if current > latest:
        raise EngineError(
            "schema_too_new",
            "La base de datos fue creada por una versión más reciente de ASES; no se modificó.",
            {"database_version": current, "engine_version": latest},
        )
    pending = [m for m in migrations if m[0] > current]
    if pending and current > 0 and db_path is not None:
        backup_path = db_path.with_name(
            f"{db_path.stem}.pre-v{latest}.{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.bak"
        )
        with contextlib.closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
    applied = []
    for number, name, sql in pending:
        try:
            conn.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        applied.append(name)
    return applied


def audit(
    conn: sqlite3.Connection,
    entity: str,
    entity_id: str,
    operation: str,
    old: dict | None = None,
    new: dict | None = None,
    reason: str | None = None,
    actor: str = "local_user",
) -> None:
    """Append an audit record (ERS Appendix A: Auditoría / Revisión)."""

    def dump(value: dict | None) -> str | None:
        return None if value is None else json.dumps(value, ensure_ascii=False, sort_keys=True)

    conn.execute(
        "INSERT INTO audit_log (at, actor, entity, entity_id, operation, old_value, new_value, reason)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (utcnow(), actor, entity, entity_id, operation, dump(old), dump(new), reason),
    )
