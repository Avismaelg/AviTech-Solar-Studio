"""Etapa 2 — RF-09 module layout, RF-11 strings, RF-13 voltage drop.

Equipment is TEST DATA ("Fabricante de prueba") in a temporary workspace; expected values are worked
out by hand in the comments.
"""

from __future__ import annotations

import pytest
from shapely.geometry import Polygon
from shapely.ops import unary_union

from ases_engine.contract import validate_calc_result
from test_stage2 import TEST_INVERTER, TEST_MODULE, _out, rect


def _equipment(client, category, params, model):
    return client.ok("catalog.add", category=category, manufacturer="Fabricante de prueba", model=model,
                     params=params, source="Datos de prueba (tests)")["equipment_id"]


# --- RF-09 -------------------------------------------------------------------------------------------

MODULE_2x1 = {**TEST_MODULE, "length": {"value": 2.0, "unit": "m"}, "width": {"value": 1.0, "unit": "m"}}


def _layout(client, project, exclusions=(), **kw):
    s = client.ok("surface.add", project_id=project["project_id"], name="Techo", outline=rect(0, 0, 10, 8),
                  provenance="measured")
    for poly in exclusions:
        client.ok("surface.add_exclusion", surface_id=s["surface_id"], kind="obstacle", polygon=poly)
    module = _equipment(client, "pv_module", MODULE_2x1, "Módulo 2x1 de prueba")
    params = dict(surface_id=s["surface_id"], equipment_id=module, row_spacing_m=0, column_spacing_m=0)
    params.update(kw)
    return client.ok("calc.module_layout", **params)


def test_free_surface_holds_40_modules_of_2x1(client, project):
    result = _layout(client, project)
    validate_calc_result(result)
    out = _out(result)
    assert out["module_count"] == 40          # 10×8 m / (2×1 m), either orientation
    assert out["modules_area"] == 80
    assert out["installed_dc_power"] == pytest.approx(40 * 0.58)
    assert len(result["details"]["modules"]) == 40
    assert "shading_not_modelled" in [a["code"] for a in result["assumptions"]]


def test_no_module_invades_obstacles_or_overlaps(client, project):
    obstacle = rect(1, 1, 2, 3)
    result = _layout(client, project, exclusions=[obstacle], row_spacing_m=0.02, column_spacing_m=0.02)
    modules = [Polygon(m) for m in result["details"]["modules"]]
    outline, obs = Polygon(rect(0, 0, 10, 8)), Polygon(obstacle)
    assert modules
    assert all(outline.buffer(1e-6).contains(m) for m in modules)
    assert all(m.intersection(obs).area < 1e-9 for m in modules)
    assert unary_union(modules).area == pytest.approx(sum(m.area for m in modules))  # no overlaps


def test_enough_area_does_not_mean_the_modules_fit(client, project):
    # Net area 74 m² > 37 × 2 m², but the obstacle breaks the grid: fewer modules fit than requested.
    result = _layout(client, project, exclusions=[rect(1, 1, 2, 3)], required_modules=37)
    out = _out(result)
    assert out["module_count"] < 37
    assert [w["code"] for w in result["warnings"]] == ["modules_do_not_fit"]


def test_changing_the_model_recalculates(client, project):
    big = _layout(client, project)
    module = _equipment(client, "pv_module", TEST_MODULE, "Módulo grande de prueba")  # 2.278 × 1.134 m
    small_count = _out(client.ok("calc.module_layout", surface_id=big["inputs"][0]["ref"], equipment_id=module,
                                 row_spacing_m=0, column_spacing_m=0))["module_count"]
    assert small_count < _out(big)["module_count"]


def test_incomplete_module_is_not_laid_out(client, project):
    s = client.ok("surface.add", project_id=project["project_id"], name="T", outline=rect(0, 0, 10, 8), provenance="measured")
    module = _equipment(client, "pv_module", {k: v for k, v in MODULE_2x1.items() if k != "length"}, "Sin largo")
    result = client.ok("calc.module_layout", surface_id=s["surface_id"], equipment_id=module, row_spacing_m=0,
                       column_spacing_m=0)
    assert result["status"] == "not_computable" and "details" not in result


# --- RF-13 / CP-05 -----------------------------------------------------------------------------------

def _drop(client, project, **kw):
    params = dict(project_id=project["project_id"], topology="dc", length_one_way_m=20, current_a=10, material="copper",
                  cross_section_mm2=4, resistivity_ohm_mm2_per_m=0.0175, resistivity_source="ERS RF-13 (caso de prueba)")
    params.update(kw)
    return client.ok("calc.voltage_drop", **params)


def test_cp05_dc_20m_10a_4mm2_is_1_75_v(client, project):
    result = _drop(client, project, nominal_voltage_v=48)
    validate_calc_result(result)
    out = _out(result)
    assert out["voltage_drop"] == pytest.approx(1.75)
    assert out["loop_resistance"] == pytest.approx(0.175)
    assert out["voltage_drop_percent"] == pytest.approx(100 * 1.75 / 48, abs=1e-4)


def test_without_installation_method_ampacity_is_not_validated(client, project):
    result = _drop(client, project)
    assert _out(result)["ampacity_validated"] is False
    assert [w["code"] for w in result["warnings"]] == ["installation_method_missing"]
    with_method = _drop(client, project, installation_method="conduit")
    assert [w["code"] for w in with_method["warnings"]] == ["ampacity_table_pending"]


@pytest.mark.parametrize("kw", [{"cross_section_mm2": 0}, {"current_a": -1}, {"topology": "ac_three_phase"}])
def test_voltage_drop_not_computable_cases(client, project, kw):
    assert _drop(client, project, **kw)["status"] == "not_computable"


# --- RF-11 / CP-05 -----------------------------------------------------------------------------------
# Test module: Voc 52 V, Vmp 43.5 V, Isc 14 A, Imp 13.3 A, γVoc −0.25 %/°C, γPmax −0.30 %/°C (no γVmp, no γIsc).
# Test inverter: Vdc max 500 V, MPPT 120–430 V, start 150 V, 16 A in / 20 A Isc per MPPT.
# T_min 5 °C, T_max cell 70 °C:
#   Voc(5)  = 52 × (1 − 0.0025 × −20) = 54.6 V   → N ≤ 9 (491.4 V ≤ 500; 10 → 546 V)
#   Vmp(70) = 43.5 × (1 − 0.003 × 45) = 37.63 V  → N ≥ 4 for MPPT min 120 V
#   Vmp(5)  = 43.5 × 1.06 = 46.11 V              → N ≤ 9 for MPPT max 430 V
#   Voc(70) = 52 × 0.8875 = 46.15 V              → N ≥ 4 for start 150 V
#   P × 13.3 ≤ 16 and P × 14 ≤ 20                → P = 1

def _strings(client, project, **kw):
    module = _equipment(client, "pv_module", TEST_MODULE, "Módulo de prueba")
    inverter = _equipment(client, "inverter", TEST_INVERTER, "Inversor de prueba")
    params = dict(project_id=project["project_id"], module_id=module, inverter_id=inverter, t_min_c=5, t_max_cell_c=70,
                  temperature_source="Temperaturas de prueba (tests)")
    params.update(kw)
    return client.ok("calc.string_check", **params)


def test_valid_series_range_matches_hand_calculation(client, project):
    result = _strings(client, project)
    validate_calc_result(result)
    assert result["details"]["valid_series"] == [4, 5, 6, 7, 8, 9]
    assert result["details"]["valid_parallel_per_mppt"] == [1]
    out = _out(result)
    assert out["voc_module_t_min"] == pytest.approx(54.6)
    assert (out["series_min"], out["series_max"], out["parallel_max_per_mppt"]) == (4, 9, 1)
    codes = [a["code"] for a in result["assumptions"]]
    assert "vmp_coefficient_approximated" in codes and "isc_not_temperature_corrected" in codes


def test_cp05_string_above_absolute_voltage_is_rejected_with_equation(client, project):
    result = _strings(client, project, modules_in_series=10, strings_per_mppt=1)
    assert _out(result)["configuration_valid"] is False
    check = next(c for c in result["details"]["checks"] if c["test"] == "voc_cold_vs_inverter")
    assert check["pass"] is False and check["value"] == pytest.approx(546.0) and check["limit"] == 500
    assert "10 × 52.0 V" in check["equation"]
    assert "configuration_rejected" in [w["code"] for w in result["warnings"]]


def test_valid_configuration_passes_every_check(client, project):
    result = _strings(client, project, modules_in_series=9, strings_per_mppt=1)
    assert _out(result)["configuration_valid"] is True
    assert all(c["pass"] for c in result["details"]["checks"])


@pytest.mark.parametrize("kw", [{"t_min_c": None}, {"t_max_cell_c": None}, {"temperature_source": None},
                                {"t_min_c": 50, "t_max_cell_c": 40}])
def test_cp05_missing_temperature_prevents_validation(client, project, kw):
    result = _strings(client, project, **kw)
    assert result["status"] == "not_computable" and result["outputs"] == []


def test_incomplete_inverter_prevents_validation(client, project):
    module = _equipment(client, "pv_module", TEST_MODULE, "Módulo de prueba")
    inverter = _equipment(client, "inverter", {k: v for k, v in TEST_INVERTER.items() if k != "mppt_max_voltage"}, "Inv sin MPPT")
    result = client.ok("calc.string_check", project_id=project["project_id"], module_id=module, inverter_id=inverter,
                       t_min_c=5, t_max_cell_c=70, temperature_source="prueba")
    assert result["status"] == "not_computable"
    assert "mppt_max_voltage" in result["errors"][0]["message"]


def test_no_valid_series_is_reported_without_zeros(client, project):
    tiny = {**TEST_INVERTER, "max_dc_voltage": {"value": 50, "unit": "V"}}
    module = _equipment(client, "pv_module", TEST_MODULE, "Módulo de prueba")
    inverter = _equipment(client, "inverter", tiny, "Inversor diminuto de prueba")
    result = client.ok("calc.string_check", project_id=project["project_id"], module_id=module, inverter_id=inverter,
                       t_min_c=5, t_max_cell_c=70, temperature_source="prueba")
    names = [o["name"] for o in result["outputs"]]
    assert "series_min" not in names and "series_max" not in names
    assert "no_valid_series" in [w["code"] for w in result["warnings"]]
