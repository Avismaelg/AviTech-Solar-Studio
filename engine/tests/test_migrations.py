"""RI-04 / RNF-08 / RNF-12 — Migrations and durability."""

from __future__ import annotations

import sqlite3

import pytest

from ases_engine import db
from ases_engine.engine import Engine
from ases_engine.errors import EngineError


def test_fresh_workspace_is_at_latest_schema(tmp_path):
    engine = Engine(tmp_path)
    try:
        assert db.schema_version(engine.conn) == db.load_migrations()[-1][0]
        assert engine.conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert engine.conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        engine.close()


def test_reopening_does_not_reapply_or_back_up(tmp_path):
    Engine(tmp_path).close()
    engine = Engine(tmp_path)
    engine.close()
    assert list(tmp_path.glob("*.bak")) == []


def test_database_newer_than_engine_is_refused_untouched(tmp_path):
    Engine(tmp_path).close()
    conn = sqlite3.connect(tmp_path / "ases.sqlite")
    conn.execute("PRAGMA user_version = 999")
    conn.close()
    with pytest.raises(EngineError) as exc:
        Engine(tmp_path)
    assert exc.value.code == "schema_too_new"


def test_existing_database_is_backed_up_before_migrating(tmp_path):
    path = tmp_path / "ases.sqlite"
    conn = db.connect(path)
    base = db.load_migrations()
    db.migrate(conn, path, base)
    conn.execute("INSERT INTO audit_log (at, actor, entity, entity_id, operation) VALUES ('t', 'a', 'e', '1', 'op')")
    extra = [*base, (len(base) + 1, "9999_test.sql", "CREATE TABLE extra (x INTEGER);")]
    assert db.migrate(conn, path, extra) == ["9999_test.sql"]
    conn.close()

    backups = list(tmp_path.glob("ases.pre-v*.bak"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as old:
        assert old.execute("PRAGMA user_version").fetchone()[0] == len(base)
        assert old.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 1


def test_failing_migration_is_rolled_back(tmp_path):
    path = tmp_path / "ases.sqlite"
    conn = db.connect(path)
    base = db.load_migrations()
    db.migrate(conn, path, base)
    broken = [*base, (len(base) + 1, "9999_broken.sql", "CREATE TABLE half (x INTEGER); SELECT * FROM no_such_table;")]
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(conn, path, broken)
    assert db.schema_version(conn) == len(base)
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'half'").fetchone() is None
    conn.close()


def test_confirmed_write_survives_abrupt_process_exit(tmp_path):
    """RNF-08 (partial): a committed command is present after the process is killed without closing.

    The full trial of 20 interruptions is [PENDIENTE] (CP-11)."""
    import subprocess
    import sys
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src"
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from ases_engine.engine import Engine;"
        "e = Engine(sys.argv[2]);"
        "e.handle({'contract_version':'1.0','request_id':'1','command':'project.create',"
        "'params':{'name':'Sobrevive','client':{'name':'C'}}});"
        "import os; os._exit(1)"
    )
    proc = subprocess.run([sys.executable, "-c", script, str(src), str(tmp_path)], timeout=60)
    assert proc.returncode == 1
    engine = Engine(tmp_path)
    try:
        response = engine.handle({"contract_version": "1.0", "request_id": "2", "command": "project.list", "params": {}})
        assert [p["name"] for p in response["data"]["projects"]] == ["Sobrevive"]
    finally:
        engine.close()
