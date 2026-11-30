"""Etapa 2 — RF-07 geometry, RF-08 catalog, RF-10 PV sizing, RF-15 battery sizing.

Equipment below is TEST DATA ("Fabricante de prueba"), isolated in a temporary workspace. It is not a
real product and never enters the production catalog, which ships empty.
"""

from __future__ import annotations

import sqlite3

import pytest

from ases_engine.contract import validate_calc_result


def _out(result):
    return {o["name"]: o["value"] for o in result["outputs"]}


def rect(x0, y0, w, h):
    return [[x0, y0], [x0 + w, y0], [x0 + w, y0 + h], [x0, y0 + h]]


def _surface(client, pid, **kw):
    params = dict(project_id=pid, name="Techo principal", outline=rect(0, 0, 10, 8), tilt_deg=10, azimuth_deg=180,
                  provenance="measured")
    params.update(kw)
    return client.ok("surface.add", **params)


# --- RF-07 / CP-03 -----------------------------------------------------------------------------------

def test_cp03_10x8_minus_2x3_is_74(client, project):
    s = _surface(client, project["project_id"])
    client.ok("surface.add_exclusion", surface_id=s["surface_id"], kind="excluded_zone", polygon=rect(1, 1, 2, 3))
    result = client.ok("calc.surface_area", surface_id=s["surface_id"])
    validate_calc_result(result)
    out = _out(result)
    assert out["gross_area"] == 80 and out["excluded_area"] == 6 and out["net_area"] == 74
    assert result["status"] == "preliminary"  # structure pending validation
    assert [a["code"] for a in result["assumptions"]] == ["structure_pending_validation"]


def test_overlapping_obstacles_are_not_subtracted_twice(client, project):
    s = _surface(client, project["project_id"])
    client.ok("surface.add_exclusion", surface_id=s["surface_id"], kind="obstacle", polygon=rect(1, 1, 2, 3))
    client.ok("surface.add_exclusion", surface_id=s["surface_id"], kind="obstacle", polygon=rect(2, 1, 2, 3))  # 1×3 overlap
    result = client.ok("calc.surface_area", surface_id=s["surface_id"])
    out = _out(result)
    assert out["excluded_area"] == 9          # 6 + 6 − 3
    assert out["net_area"] == 71
    assert [w["code"] for w in result["warnings"]] == ["overlapping_exclusions"]


def test_exclusion_outside_is_clipped_and_fully_outside_rejected(client, project):
    s = _surface(client, project["project_id"])
    response = client.call("surface.add_exclusion", surface_id=s["surface_id"], kind="obstacle", polygon=rect(9, 7, 2, 2))
    assert [w["code"] for w in response["warnings"]] == ["exclusion_clipped"]
    assert _out(client.ok("calc.surface_area", surface_id=s["surface_id"]))["excluded_area"] == 1
    client.fail("surface.add_exclusion", "invalid_geometry", surface_id=s["surface_id"], kind="obstacle",
                polygon=rect(20, 20, 1, 1))


def test_edge_setback_reduces_area(client, project):
    s = _surface(client, project["project_id"], edge_setback_m=0.5)
    out = _out(client.ok("calc.surface_area", surface_id=s["surface_id"]))
    assert out["net_area"] == 9 * 7
    assert out["setback_area"] == 80 - 63
    client.fail("surface.add", "invalid_geometry", project_id=project["project_id"], name="X", outline=rect(0, 0, 1, 1),
                edge_setback_m=0.6, provenance="measured")


@pytest.mark.parametrize("outline", [
    [[0, 0], [1, 0]],                                   # too few vertices
    [[0, 0], [2, 2], [2, 0], [0, 2]],                   # self-intersecting bow-tie
    [[0, 0], [1, 0], [2, 0]],                           # no area
])
def test_invalid_outlines_are_rejected(client, project, outline):
    code = "invalid_params" if len(outline) < 3 else "invalid_geometry"
    client.fail("surface.add", code, project_id=project["project_id"], name="X", outline=outline, provenance="measured")


def test_surfaces_persist_with_exclusions(client, project):
    s = _surface(client, project["project_id"])
    client.ok("surface.add_exclusion", surface_id=s["surface_id"], kind="walkway", polygon=rect(0, 3, 10, 0.6))
    listed = client.ok("surface.list", project_id=project["project_id"])["surfaces"]
    assert len(listed) == 1 and listed[0]["exclusions"][0]["kind"] == "walkway"
    assert listed[0]["structure_status"] == "pending_validation"


# --- RF-10 / CP-04 -----------------------------------------------------------------------------------

def test_cp04_20kwh_5hsp_pr08_gives_5kwp_and_9_modules(client, project):
    result = client.ok("calc.pv_sizing", project_id=project["project_id"], target_daily_energy_kwh=20, hsp=5,
                       performance_ratio=0.8, module_power_w=580)
    validate_calc_result(result)
    out = _out(result)
    assert out["required_dc_power"] == 5.0
    assert out["module_count"] == 9
    assert out["installed_dc_power"] == 5.22
    assert result["status"] == "preliminary"


def test_exact_division_does_not_add_a_module(client, project):
    out = _out(client.ok("calc.pv_sizing", project_id=project["project_id"], target_daily_energy_kwh=20, hsp=5,
                         performance_ratio=0.8, module_power_w=500))
    assert out["module_count"] == 10


@pytest.mark.parametrize("kw", [{"hsp": 0}, {"performance_ratio": 0}, {"performance_ratio": 1.2}, {"target_daily_energy_kwh": 0}])
def test_cp04_zero_hsp_or_pr_is_rejected_not_zero(client, project, kw):
    params = dict(project_id=project["project_id"], target_daily_energy_kwh=20, hsp=5, performance_ratio=0.8,
                  module_power_w=580)
    params.update(kw)
    result = client.ok("calc.pv_sizing", **params)
    assert result["status"] == "not_computable" and result["outputs"] == []


# --- RF-15 / CP-06 -----------------------------------------------------------------------------------

def test_cp06_1kw_4h_dod08_eff09_is_5_56_kwh(client, project):
    result = client.ok("calc.battery_sizing", project_id=project["project_id"], critical_power_w=1000, autonomy_h=4,
                       depth_of_discharge=0.8, efficiency=0.9, reserve_fraction=0.2)
    validate_calc_result(result)
    out = _out(result)
    assert out["useful_energy"] == 4.0
    assert round(out["nominal_energy_before_reserve"], 2) == 5.56
    assert out["nominal_energy_with_reserve"] == pytest.approx(5.555556 * 1.2, abs=1e-5)


def test_battery_from_critical_loads(client, project):
    pid = project["project_id"]
    client.ok("load.add", project_id=pid, name="Nevera", power_w=150, quantity=1, hours_per_day=24,
              utilization_factor=0.4, criticality="critical", provenance="measured")
    client.ok("load.add", project_id=pid, name="Router", power_w=20, quantity=1, hours_per_day=24,
              criticality="critical", provenance="documentary")
    client.ok("load.add", project_id=pid, name="Aire", power_w=1200, quantity=1, hours_per_day=6,
              criticality="non_critical", provenance="documentary")
    result = client.ok("calc.battery_sizing", project_id=pid, autonomy_h=10, depth_of_discharge=0.9, efficiency=0.95)
    out = _out(result)
    assert out["critical_power"] == pytest.approx(0.08)  # 150×0.4 + 20×1; the AC unit is not critical
    assert out["useful_energy"] == pytest.approx(0.8)
    assert "utilization_factor_assumed" in [a["code"] for a in result["assumptions"]]


@pytest.mark.parametrize("kw", [{"depth_of_discharge": 0}, {"efficiency": 0}, {"autonomy_h": 0}, {"efficiency": 1.5}])
def test_battery_invalid_inputs_not_computable(client, project, kw):
    params = dict(project_id=project["project_id"], critical_power_w=1000, autonomy_h=4, depth_of_discharge=0.8,
                  efficiency=0.9)
    params.update(kw)
    assert client.ok("calc.battery_sizing", **params)["status"] == "not_computable"


def test_battery_without_critical_loads_is_not_computable(client, project):
    result = client.ok("calc.battery_sizing", project_id=project["project_id"], autonomy_h=4,
                       depth_of_discharge=0.8, efficiency=0.9)
    assert [e["code"] for e in result["errors"]] == ["no_critical_loads"]


# --- RF-08 / CP-05 -----------------------------------------------------------------------------------

TEST_MODULE = {  # TEST DATA — not a real product
    "pmax": {"value": 580, "unit": "W"}, "voc": {"value": 52.0, "unit": "V"}, "vmp": {"value": 43.5, "unit": "V"},
    "isc": {"value": 14.0, "unit": "A"}, "imp": {"value": 13.3, "unit": "A"},
    "temp_coeff_voc": {"value": -0.25, "unit": "%/°C"}, "temp_coeff_pmax": {"value": -0.30, "unit": "%/°C"},
    "length": {"value": 2278, "unit": "mm"}, "width": {"value": 1134, "unit": "mm"},
    "max_system_voltage": {"value": 1500, "unit": "V"},
}


def _add_module(client, params=None, model="Módulo de prueba 580"):
    return client.call("catalog.add", category="pv_module", manufacturer="Fabricante de prueba", model=model,
                       params=params if params is not None else TEST_MODULE, source="Datos de prueba (tests)")


def test_catalog_ships_empty(client):
    assert client.ok("catalog.list")["equipment"] == []


def test_complete_module_is_selectable(client):
    response = _add_module(client)
    assert response["status"] == "ok" and response["warnings"] == []
    assert response["data"]["current"]["complete"] is True
    assert len(client.ok("catalog.list", complete_only=True)["equipment"]) == 1


def test_cp05_module_without_voc_does_not_take_part_in_validated_selection(client):
    params = {k: v for k, v in TEST_MODULE.items() if k != "voc"}
    response = _add_module(client, params)
    assert response["status"] == "ok"
    assert response["data"]["current"]["missing_required"] == ["voc"]
    assert [w["code"] for w in response["warnings"]] == ["incomplete_equipment"]
    assert client.ok("catalog.list", complete_only=True)["equipment"] == []


def test_inverter_without_mppt_range_is_incomplete(client):
    response = client.call("catalog.add", category="inverter", manufacturer="Fabricante de prueba", model="Inversor de prueba",
                           params={"type": {"value": "hybrid"}, "ac_nominal_power": {"value": 5, "unit": "kW"}},
                           source="Datos de prueba (tests)")
    missing = response["data"]["current"]["missing_required"]
    assert "mppt_min_voltage" in missing and "mppt_max_voltage" in missing


def test_editing_a_datasheet_creates_a_new_revision(client):
    eq = _add_module(client)["data"]
    revised = client.ok("catalog.revise", equipment_id=eq["equipment_id"],
                        changes={"voc": {"value": 52.3, "unit": "V"}, "max_series_fuse": {"value": 25, "unit": "A"}},
                        source="Ficha rev. B (prueba)", change_reason="Nueva revisión de la ficha")
    assert revised["revision_count"] == 2
    history = client.ok("catalog.get", equipment_id=eq["equipment_id"])["revisions"]
    assert [r["params"]["voc"]["value"] for r in history] == [52.0, 52.3]
    assert history[1]["change_reason"] == "Nueva revisión de la ficha"
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        client.engine.conn.execute("UPDATE equipment_revisions SET params_json = '{}'")


def test_removing_a_required_param_by_revision_makes_it_incomplete(client):
    eq = _add_module(client)["data"]
    revised = client.ok("catalog.revise", equipment_id=eq["equipment_id"], changes={"voc": None},
                        source="prueba", change_reason="error en la ficha")
    assert revised["current"]["complete"] is False


@pytest.mark.parametrize(("key", "item"), [
    ("voc", {"value": 52, "unit": "A"}),          # wrong dimension
    ("voc", {"value": "52", "unit": "V"}),        # not a number
    ("temp_coeff_voc", {"value": -0.25, "unit": "1/K"}),  # fixed unit
    ("color", {"value": "azul"}),                 # unknown parameter
])
def test_invalid_equipment_params_are_rejected(client, key, item):
    params = {**TEST_MODULE, key: item}
    assert _add_module(client, params)["error"]["code"] in ("invalid_equipment", "invalid_params")
    assert client.ok("catalog.list")["equipment"] == []


def test_duplicate_model_is_a_conflict(client):
    _add_module(client)
    assert _add_module(client)["error"]["code"] == "conflict"


def test_datasheet_file_is_stored_with_checksum(client, pdf_file):
    response = client.call("catalog.add", category="pv_module", manufacturer="Fabricante de prueba", model="Con ficha",
                           params=TEST_MODULE, source="Ficha PDF (prueba)", datasheet_path=str(pdf_file))
    assert len(response["data"]["current"]["datasheet_sha256"]) == 64


TEST_INVERTER = {  # TEST DATA — not a real product
    "type": {"value": "hybrid"}, "phases": {"value": "split_phase"}, "ac_nominal_power": {"value": 6, "unit": "kW"},
    "ac_voltage": {"value": 240, "unit": "V"}, "frequency": {"value": 60, "unit": "Hz"},
    "max_dc_voltage": {"value": 500, "unit": "V"}, "mppt_min_voltage": {"value": 120, "unit": "V"},
    "mppt_max_voltage": {"value": 430, "unit": "V"}, "start_voltage": {"value": 150, "unit": "V"},
    "mppt_count": {"value": 2}, "max_input_current_per_mppt": {"value": 16, "unit": "A"},
    "max_short_circuit_current_per_mppt": {"value": 20, "unit": "A"}, "export_capable": {"value": True},
}


@pytest.mark.parametrize(("key", "item"), [
    ("mppt_count", {"value": 0}),             # integer must be >= 1
    ("mppt_count", {"value": 1.5}),           # not an integer
    ("type", {"value": "microinverter"}),     # not an option
    ("export_capable", {"value": "sí"}),      # boolean
    ("ac_voltage", {"value": 240, "unit": "V", "extra": 1}),  # unexpected key
])
def test_inverter_param_kinds_are_validated(client, key, item):
    response = client.call("catalog.add", category="inverter", manufacturer="Fabricante de prueba", model="Inv",
                           params={**TEST_INVERTER, key: item}, source="prueba")
    assert response["error"]["code"] in ("invalid_equipment", "invalid_params")


def test_catalog_filters_and_lookup(client):
    _add_module(client)
    client.ok("catalog.add", category="inverter", manufacturer="Otra marca de prueba", model="Inversor 6k",
              params=TEST_INVERTER, source="prueba")
    assert [e["category"] for e in client.ok("catalog.list", category="inverter")["equipment"]] == ["inverter"]
    assert [e["model"] for e in client.ok("catalog.list", query="6k")["equipment"]] == ["Inversor 6k"]
    assert client.ok("catalog.list", query="100%")["equipment"] == []
    client.fail("catalog.get", "not_found", equipment_id="00000000-0000-4000-8000-000000000000")
    assert "pv_module" in client.ok("catalog.rules")["categories"]


def test_revision_without_changes_is_rejected(client):
    eq = _add_module(client)["data"]
    client.fail("catalog.revise", "invalid_params", equipment_id=eq["equipment_id"],
                changes={"voc": {"value": 52.0, "unit": "V"}}, source="prueba", change_reason="nada")


def test_quantity_helper_converts_units(client):
    from ases_engine import catalog
    eq = _add_module(client)["data"]
    _, params, revision = catalog.current_params(client.engine.conn, eq["equipment_id"])
    assert revision == 1
    assert catalog.quantity(params, "length", "m") == pytest.approx(2.278)
    assert catalog.quantity(params, "max_series_fuse", "A") is None
