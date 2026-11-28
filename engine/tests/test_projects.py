"""RF-01 / CP-01 — Project dossier."""

from __future__ import annotations

import json
import sqlite3

import pytest

from ases_engine.errors import EngineError


def test_cp01_two_projects_persist_separately_after_reopen(client):
    a = client.ok("project.create", name="Residencia A", client={"name": "Cliente A"},
                  location={"municipality": "Santiago", "latitude": 19.45, "longitude": -70.69}, topology="on_grid")
    b = client.ok("project.create", name="Colmado B", client={"name": "Cliente B", "contact": "809-000-0000"},
                  topology="hybrid")
    client.ok("load.add", project_id=a["project_id"], name="Nevera", power_w=150, quantity=1,
              hours_per_day=24, provenance="documentary")

    reopened = client.reopen()
    try:
        got_a = reopened.ok("project.get", project_id=a["project_id"])
        got_b = reopened.ok("project.get", project_id=b["project_id"])
        assert got_a == a and got_b == b
        assert got_a["project_id"] != got_b["project_id"]
        assert len(reopened.ok("load.list", project_id=a["project_id"])["loads"]) == 1
        assert reopened.ok("load.list", project_id=b["project_id"])["loads"] == []
    finally:
        reopened.close()


def test_new_project_starts_as_draft_revision_1(project):
    assert project["state"] == "draft"
    assert project["revision"] == 1
    assert project["archived"] is False


def test_duplicate_gets_new_uuid_and_copies_data(client, project, png_file):
    pid = project["project_id"]
    ev = client.ok("evidence.add", project_id=pid, source_path=str(png_file), kind="photo")
    m = client.ok("measurement.record", project_id=pid, parameter="service.voltage", value=120.0, unit="V",
                  provenance="measured", measured_at="2026-11-20T10:00:00-04:00", method="multímetro en tablero",
                  instrument="Fluke 117", operator="Técnico 1", evidence_id=ev["evidence_id"])
    client.ok("measurement.correct", measurement_id=m["measurement_id"], value=121.0, change_reason="relectura")
    client.ok("load.add", project_id=pid, name="Bomba", power_w=750, quantity=1, hours_per_day=2, provenance="measured")

    dup = client.ok("project.duplicate", project_id=pid)
    assert dup["project_id"] != pid
    assert dup["duplicated_from"] == pid
    assert dup["name"] == "Proyecto de prueba (copia)"
    assert dup["state"] == "draft" and dup["revision"] == 1

    dup_m = client.ok("measurement.list", project_id=dup["project_id"])["measurements"]
    assert len(dup_m) == 1
    assert dup_m[0]["current"]["value"] == 121.0
    assert dup_m[0]["version_count"] == 1
    assert dup_m[0]["evidence_availability"] == "available"
    assert dup_m[0]["current"]["evidence_id"] != ev["evidence_id"]
    assert len(client.ok("load.list", project_id=dup["project_id"])["loads"]) == 1
    # The original keeps its full history.
    assert client.ok("measurement.list", project_id=pid)["measurements"][0]["version_count"] == 2


def test_archive_hides_from_default_list_and_blocks_edits(client, project):
    pid = project["project_id"]
    client.ok("project.archive", project_id=pid, reason="cliente desistió")
    assert client.ok("project.list")["projects"] == []
    assert [p["project_id"] for p in client.ok("project.list", include_archived=True)["projects"]] == [pid]
    client.fail("project.update", "project_archived", project_id=pid, changes={"name": "X"})
    client.fail("project.archive", "conflict", project_id=pid)


def test_search_matches_name_client_and_location(client):
    client.ok("project.create", name="Finca Jarabacoa", client={"name": "Pérez"})
    client.ok("project.create", name="Oficina", client={"name": "Gómez"}, location={"province": "La Vega"})
    names = lambda q: sorted(p["name"] for p in client.ok("project.list", query=q)["projects"])  # noqa: E731
    assert names("jarabacoa") == ["Finca Jarabacoa"]
    assert names("gómez") == ["Oficina"]
    assert names("Vega") == ["Oficina"]
    assert names("nada") == []


def test_search_treats_wildcards_literally(client):
    client.ok("project.create", name="100% solar", client={"name": "A"})
    client.ok("project.create", name="1000 solar", client={"name": "B"})
    assert [p["name"] for p in client.ok("project.list", query="0%")["projects"]] == ["100% solar"]
    assert [p["name"] for p in client.ok("project.list", query="_")["projects"]] == []


def test_update_is_audited_with_old_and_new_values(client, project):
    pid = project["project_id"]
    updated = client.ok("project.update", project_id=pid, changes={"client": {"contact": "correo@ejemplo.invalid"}},
                        reason="dato del cliente")
    assert updated["client"] == {"name": "Cliente de prueba", "contact": "correo@ejemplo.invalid"}
    row = client.engine.conn.execute(
        "SELECT * FROM audit_log WHERE entity_id = ? AND operation = 'update'", (pid,)
    ).fetchone()
    assert json.loads(row["old_value"])["client"]["contact"] is None
    assert json.loads(row["new_value"])["client"]["contact"] == "correo@ejemplo.invalid"
    assert row["reason"] == "dato del cliente"


def test_approved_revision_is_immutable(client, project):
    pid = project["project_id"]
    # No approval workflow exists yet (needs RF-21); set the state directly to test the lock.
    client.engine.conn.execute("UPDATE projects SET state = 'approved' WHERE id = ?", (pid,))
    client.fail("project.update", "revision_locked", project_id=pid, changes={"name": "otro"})
    client.fail("load.add", "revision_locked", project_id=pid, name="X", power_w=1, quantity=1,
                hours_per_day=1, provenance="estimated")


def test_unknown_project_is_not_found(client):
    client.fail("project.get", "not_found", project_id="00000000-0000-4000-8000-000000000000")


def test_audit_log_is_append_only(client, project):
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        client.engine.conn.execute("DELETE FROM audit_log")


def test_failed_command_leaves_no_partial_writes(client, project, monkeypatch):
    from ases_engine import projects as projects_module

    pid = project["project_id"]
    client.ok("load.add", project_id=pid, name="Bomba", power_w=750, quantity=1, hours_per_day=2, provenance="measured")

    def explode(*args, **kwargs):
        raise EngineError("simulated", "fallo simulado a mitad de la duplicación")

    monkeypatch.setattr(projects_module, "audit", explode)
    client.fail("project.duplicate", "simulated", project_id=pid)
    count = client.engine.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    loads = client.engine.conn.execute("SELECT COUNT(*) FROM loads").fetchone()[0]
    assert (count, loads) == (1, 1)
