"""Etapa 4 — RF-21: traceability, invalidation and approval. TEST DATA only."""

from __future__ import annotations

import json
import sqlite3

import pytest

from test_stage2c import _service
from test_stage3b import _balance, setup  # noqa: F401 — fixture reused
from test_stage3d import ctx  # noqa: F401 — fixture reused

REVIEWER = dict(reviewer_name="Revisor de prueba", reviewer_role="Ingeniero electricista (prueba)",
                scope="Dimensionamiento de strings y compatibilidad del inversor (prueba)")


def _latest(client, pid, method):
    return client.ok("calc.list_runs", project_id=pid, method_id=method)["runs"][0]["run_id"]


def _states(client, pid, run_ids=None):
    params = {"project_id": pid} if run_ids is None else {"project_id": pid, "run_ids": run_ids}
    return {r["method_id"]: r for r in client.ok("trace.check_runs", **params)["runs"]}


def _db(client):
    conn = sqlite3.connect(client.workspace / "ases.sqlite")
    conn.row_factory = sqlite3.Row
    return conn


def test_each_run_stores_command_parameters_and_rule_versions(client, ctx):
    run_id = _latest(client, ctx["pid"], "string_configuration_check")
    with _db(client) as conn:
        row = conn.execute("SELECT * FROM calc_runs WHERE id = ?", (run_id,)).fetchone()
    assert row["command"] == "calc.string_check"
    assert json.loads(row["request_json"])["module_id"] == ctx["mod"]
    assert json.loads(row["rules_json"]) == {"equipment_params": "0.2.0", "survey_catalog": "0.1.0"}
    assert row["project_revision"] == 1


def test_acceptance_changing_voc_invalidates_strings_and_dependants(client, ctx):
    before = _states(client, ctx["pid"])
    assert {m: r["state"] for m, r in before.items()} == {
        "string_configuration_check": "current", "inverter_supply_compatibility": "current", "module_grid_layout": "current"}
    client.ok("catalog.revise", equipment_id=ctx["mod"], changes={"voc": {"value": 53.0, "unit": "V"}},
              source="Ficha corregida (tests)", change_reason="Errata de Voc")
    after = _states(client, ctx["pid"])
    assert after["string_configuration_check"]["state"] == "stale"
    assert "cambiaron" in after["string_configuration_check"]["reasons"][0]
    assert after["module_grid_layout"]["state"] == "stale"          # same module, new revision
    assert after["inverter_supply_compatibility"]["state"] == "current"


def test_a_corrected_measurement_invalidates_the_inverter_check(client, ctx):
    client.ok("measurement.record", project_id=ctx["pid"], parameter="service.frequency", value=50, unit="Hz",
              provenance="documentary")
    assert _states(client, ctx["pid"])["inverter_supply_compatibility"]["state"] == "stale"


def test_staleness_propagates_through_dependent_runs(client, setup):
    s = setup("on_grid")
    bal = _balance(client, s)
    econ = client.ok("calc.economics", project_id=s["pid"], currency="DOP", horizon_years=5, discount_rate_percent=10,
                     capex_items=[{"description": "Sistema", "amount": 1000}], savings_basis="tariff",
                     balance_run_id=bal["run_id"], tariff={
                         "name": "T", "source": "Prueba", "valid_from": "2020-01-01", "currency": "DOP",
                         "block_mode": "incremental", "energy_blocks": [{"up_to_kwh": None, "price_per_kwh": 10}]})
    ids = [s["pv"]["run_id"], bal["run_id"], econ["run_id"]]
    assert {r["state"] for r in _states(client, s["pid"], ids).values()} == {"current"}
    # A second load changes the estimated profile → the load-profile run, the balance and the economics go stale.
    load = client.ok("load.add", project_id=s["pid"], name="Otra", power_w=500, quantity=1, hours_per_day=2,
                     utilization_factor=1.0, provenance="measured")
    client.ok("load.set_schedule", load_id=load["load_id"], windows=[{"from": "18:00", "to": "20:00"}])
    states = _states(client, s["pid"], ids)
    assert states["pv_hourly_simulation"]["state"] == "current"
    assert states["hourly_energy_balance"]["state"] == "stale"
    assert states["economic_evaluation"]["state"] == "stale"
    assert any("Depende de un cálculo no vigente" in r for r in states["economic_evaluation"]["reasons"])


def test_checking_writes_nothing(client, ctx):
    with _db(client) as conn:
        before = conn.execute("SELECT COUNT(*) FROM calc_runs").fetchone()[0]
    _states(client, ctx["pid"])
    with _db(client) as conn:
        assert conn.execute("SELECT COUNT(*) FROM calc_runs").fetchone()[0] == before


def test_run_that_cannot_be_repeated_is_stale_and_legacy_runs_are_unverifiable(client, ctx):
    run_id = _latest(client, ctx["pid"], "string_configuration_check")
    with _db(client) as conn:
        row = dict(conn.execute("SELECT * FROM calc_runs WHERE id = ?", (run_id,)).fetchone())
        legacy = {**row, "id": "11111111-1111-4111-8111-111111111111", "request_json": None, "command": None}
        conn.execute(f"INSERT INTO calc_runs ({', '.join(legacy)}) VALUES ({', '.join('?' * len(legacy))})",
                     tuple(legacy.values()))
        broken = {**row, "id": "22222222-2222-4222-8222-222222222222",
                  "request_json": json.dumps({**json.loads(row["request_json"]),
                                              "module_id": "33333333-3333-4333-8333-333333333333"})}
        conn.execute(f"INSERT INTO calc_runs ({', '.join(broken)}) VALUES ({', '.join('?' * len(broken))})",
                     tuple(broken.values()))
    runs = client.ok("trace.check_runs", project_id=ctx["pid"], run_ids=[legacy["id"], broken["id"]])["runs"]
    assert runs[0]["state"] == "unverifiable"
    assert runs[1]["state"] == "stale" and "ya no se puede repetir" in runs[1]["reasons"][0]


def test_stored_results_cannot_be_modified(client, ctx):
    with _db(client) as conn, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE calc_runs SET status = 'valid'")


# --- approval ------------------------------------------------------------------------------------------

def test_approval_records_reviewer_date_scope_and_locks_the_revision(client, ctx):
    runs = [_latest(client, ctx["pid"], m) for m in ("string_configuration_check", "inverter_supply_compatibility")]
    res = client.call("project.approve", project_id=ctx["pid"], run_ids=runs, statement="Revisado (prueba)", **REVIEWER)
    assert res["status"] == "ok"
    a = res["data"]
    assert a["reviewer_name"] == "Revisor de prueba" and a["project_revision"] == 1 and a["approved_at"]
    assert "no sustituye la firma" in a["legal_note"]
    assert {r["run_id"] for r in a["runs"]} == set(runs)
    assert any(w["code"] == "approved_with_preliminary_results" for w in res["warnings"])   # alerts stay visible
    assert client.ok("project.get", project_id=ctx["pid"])["state"] == "approved"
    client.fail("project.update", "revision_locked", project_id=ctx["pid"], changes={"name": "Otro nombre"})
    client.fail("project.approve", "revision_locked", project_id=ctx["pid"], run_ids=runs, **REVIEWER)
    assert client.ok("project.approvals", project_id=ctx["pid"])["approvals"][0]["approval_id"] == a["approval_id"]


def test_acceptance_critical_block_prevents_approval(client, ctx):
    client.ok("calc.diagnosis", project_id=ctx["pid"])          # grounding not verified → blocking finding
    run = _latest(client, ctx["pid"], "string_configuration_check")
    err = client.fail("project.approve", "approval_blocked", project_id=ctx["pid"], run_ids=[run], **REVIEWER)
    assert any(b["code"] == "blocking_finding" for b in err["details"]["blockers"])
    assert client.ok("project.get", project_id=ctx["pid"])["state"] != "approved"


def test_stale_or_not_computable_runs_cannot_be_approved(client, ctx):
    run = _latest(client, ctx["pid"], "string_configuration_check")
    client.ok("catalog.revise", equipment_id=ctx["mod"], changes={"voc": {"value": 53.0, "unit": "V"}},
              source="Ficha corregida", change_reason="Errata")
    err = client.fail("project.approve", "approval_blocked", project_id=ctx["pid"], run_ids=[run], **REVIEWER)
    assert err["details"]["blockers"][0]["code"] == "run_stale"
    nc = client.ok("calc.string_check", project_id=ctx["pid"], module_id=ctx["mod"], inverter_id=ctx["inv"])
    err = client.fail("project.approve", "approval_blocked", project_id=ctx["pid"], run_ids=[nc["run_id"]], **REVIEWER)
    assert err["details"]["blockers"][0]["code"] == "run_not_computable"


def test_acceptance_historical_revision_keeps_its_results(client, ctx):
    run = _latest(client, ctx["pid"], "string_configuration_check")
    stored = client.ok("calc.list_runs", project_id=ctx["pid"], method_id="string_configuration_check")["runs"][0]
    client.ok("project.approve", project_id=ctx["pid"], run_ids=[run], **REVIEWER)
    rev2 = client.ok("project.new_revision", project_id=ctx["pid"], reason="Cambio de módulo solicitado por el cliente")
    assert (rev2["revision"], rev2["state"]) == (2, "draft")
    client.ok("catalog.revise", equipment_id=ctx["mod"], changes={"voc": {"value": 53.0, "unit": "V"}},
              source="Ficha corregida", change_reason="Errata")
    new = client.ok("calc.string_check", project_id=ctx["pid"], module_id=ctx["mod"], inverter_id=ctx["inv"], t_min_c=5,
                    t_max_cell_c=70, temperature_source="Prueba")
    history = client.ok("calc.list_runs", project_id=ctx["pid"], method_id="string_configuration_check")["runs"]
    old = next(r for r in history if r["run_id"] == run)
    assert old["outputs"] == stored["outputs"]                   # revision 1 result unchanged
    assert new["run_id"] != run
    approval = client.ok("project.approvals", project_id=ctx["pid"])["approvals"][0]
    assert approval["project_revision"] == 1 and approval["runs"][0]["run_id"] == run
    with _db(client) as conn:
        revs = dict(conn.execute("SELECT id, project_revision FROM calc_runs WHERE id IN (?, ?)", (run, new["run_id"])))
    assert revs == {run: 1, new["run_id"]: 2}


def test_new_revision_only_from_an_approved_revision(client, ctx):
    client.fail("project.new_revision", "invalid_state", project_id=ctx["pid"], reason="Prueba")
    client.ok("project.archive", project_id=ctx["pid"])
    client.fail("project.new_revision", "project_archived", project_id=ctx["pid"], reason="Prueba")


def test_check_runs_rejects_runs_of_another_project(client, ctx):
    other = client.ok("project.create", name="Otro", client={"name": "C"})["project_id"]
    _service(client, other)
    run = _latest(client, ctx["pid"], "string_configuration_check")
    client.fail("trace.check_runs", "not_found", project_id=other, run_ids=[run])
    client.fail("trace.check_runs", "not_found", project_id=other, run_ids=["44444444-4444-4444-8444-444444444444"])
