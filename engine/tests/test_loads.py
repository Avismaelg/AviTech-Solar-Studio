"""RF-05 / CP-02 — Load inventory and daily energy."""

from __future__ import annotations

import json

from ases_engine.contract import validate_calc_result


def _outputs(result: dict) -> dict:
    return {o["name"]: (o["value"], o["unit"]) for o in result["outputs"]}


def _add(client, pid, **kw):
    params = dict(project_id=pid, name="Carga", power_w=1000, quantity=1, hours_per_day=3,
                  utilization_factor=1.0, provenance="measured")
    params.update(kw)
    return client.ok("load.add", **params)


def test_cp02_two_1kw_loads_for_3h_is_6kwh(client, project):
    pid = project["project_id"]
    _add(client, pid, name="Carga 1")
    _add(client, pid, name="Carga 2")
    result = client.ok("calc.load_energy", project_id=pid)
    validate_calc_result(result)
    assert _outputs(result)["daily_energy"] == (6.0, "kWh/d")
    assert result["status"] == "valid"


def test_quantity_counts_like_separate_loads(client, project):
    _add(client, project["project_id"], quantity=2)
    assert _outputs(client.ok("calc.load_energy", project_id=project["project_id"]))["daily_energy"] == (6.0, "kWh/d")


def test_peak_power_is_reported_separately_from_energy(client, project):
    pid = project["project_id"]
    _add(client, pid, name="Ducha", power_w=4500, hours_per_day=0.5)
    _add(client, pid, name="Nevera", power_w=150, hours_per_day=24, utilization_factor=0.4)
    out = _outputs(client.ok("calc.load_energy", project_id=pid))
    assert out["installed_power"] == (4.65, "kW")
    assert out["daily_energy"] == (2.25 + 1.44, "kWh/d")


def test_missing_utilization_factor_is_an_explicit_assumption(client, project):
    _add(client, project["project_id"], utilization_factor=None)
    result = client.ok("calc.load_energy", project_id=project["project_id"])
    assert result["status"] == "preliminary"
    assert [a["code"] for a in result["assumptions"]] == ["utilization_factor_assumed"]
    assert _outputs(result)["daily_energy"] == (3.0, "kWh/d")


def test_estimated_input_makes_result_preliminary(client, project):
    _add(client, project["project_id"], provenance="estimated")
    assert client.ok("calc.load_energy", project_id=project["project_id"])["status"] == "preliminary"


def test_no_loads_is_not_computable_and_never_zero(client, project):
    result = client.ok("calc.load_energy", project_id=project["project_id"])
    assert result["status"] == "not_computable"
    assert result["outputs"] == []
    assert result["errors"][0]["code"] == "no_loads"


def test_invalid_load_values_are_rejected(client, project):
    pid = project["project_id"]
    for bad in ({"power_w": 0}, {"power_w": -5}, {"hours_per_day": 25}, {"quantity": 0},
                {"utilization_factor": 0}, {"utilization_factor": 1.2}):
        params = dict(project_id=pid, name="X", power_w=100, quantity=1, hours_per_day=1, provenance="measured")
        params.update(bad)
        client.fail("load.add", "invalid_params", **params)
    assert client.ok("load.list", project_id=pid)["loads"] == []


def test_runs_are_persisted_and_reproducible(client, project):
    """RNF-07: same inputs and method version give the same input hash and outputs."""
    pid = project["project_id"]
    _add(client, pid)
    first = client.ok("calc.load_energy", project_id=pid)
    second = client.ok("calc.load_energy", project_id=pid)
    assert first["run_id"] != second["run_id"]
    assert first["input_hash"] == second["input_hash"]
    assert first["outputs"] == second["outputs"]
    rows = client.engine.conn.execute(
        "SELECT result_json FROM calc_runs WHERE project_id = ? ORDER BY created_at", (pid,)
    ).fetchall()
    assert [json.loads(r["result_json"])["run_id"] for r in rows] == [first["run_id"], second["run_id"]]

    _add(client, pid, name="Otra")
    assert client.ok("calc.load_energy", project_id=pid)["input_hash"] != first["input_hash"]


def test_result_cites_method_and_sources(client, project):
    _add(client, project["project_id"])
    result = client.ok("calc.load_energy", project_id=project["project_id"])
    assert result["method"]["id"] == "load_inventory_daily_energy"
    assert result["method"]["version"] == "1.0.0"
    assert result["sources"] and result["constraints"]
