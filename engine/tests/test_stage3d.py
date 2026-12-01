"""Etapa 3 — RF-19: alternatives, derived BOM and comparison. Equipment and prices are TEST DATA.

Electrical fixture (see test_stage2b): valid strings 4 to 9 modules in series, 1 string per MPPT, 2 MPPT per inverter;
a 10 m × 8 m roof holds 40 modules of 2 m × 1 m."""

from __future__ import annotations

import pytest

from ases_engine.contract import validate_calc_result
from test_stage2 import TEST_INVERTER, rect
from test_stage2b import MODULE_2x1, _equipment
from test_stage2c import _service
from test_stage3b import TEST_BATTERY

INVERTER = {**TEST_INVERTER, "anti_islanding": {"value": True}, "battery_voltage_min": {"value": 40, "unit": "V"},
            "battery_voltage_max": {"value": 60, "unit": "V"}}
PRICES = {"module": {"unit_cost": 7000, "source": "Cotización de prueba"},
          "inverter": {"unit_cost": 60000, "source": "Cotización de prueba"}}


@pytest.fixture
def ctx(client):
    """Hybrid project with the three checks recorded: strings, inverter vs supply and layout."""
    pid = client.ok("project.create", name="P", client={"name": "C"}, topology="hybrid")["project_id"]
    _service(client, pid)
    mod = _equipment(client, "pv_module", MODULE_2x1, "Módulo")
    inv = _equipment(client, "inverter", INVERTER, "Inversor")
    client.ok("calc.string_check", project_id=pid, module_id=mod, inverter_id=inv, t_min_c=5, t_max_cell_c=70,
              temperature_source="Temperaturas de prueba")
    assert client.ok("calc.inverter_check", project_id=pid, inverter_id=inv)["outputs"][0]["value"] == "compatible"
    s = client.ok("surface.add", project_id=pid, name="Techo", outline=rect(0, 0, 10, 8), provenance="measured")
    client.ok("calc.module_layout", surface_id=s["surface_id"], equipment_id=mod, row_spacing_m=0, column_spacing_m=0)
    return {"pid": pid, "mod": mod, "inv": inv}


def _cfg(c, **kw):
    cfg = dict(currency="DOP", module_id=c["mod"], module_count=16, inverter_id=c["inv"], inverter_count=1,
               prices=PRICES, accessories=[])
    cfg.update(kw)
    return cfg


def _add(client, c, name, **kw):
    return client.ok("alternative.add", project_id=c["pid"], name=name, config=_cfg(c, **kw))


def _compare(client, c):
    result = client.ok("calc.alternatives", project_id=c["pid"])
    validate_calc_result(result)
    return {a["name"]: a for a in result["details"]["alternatives"]}, result


def test_three_alternatives_are_compared_with_bom_and_metrics(client, ctx):
    _add(client, ctx, "A 16 módulos")
    _add(client, ctx, "B 18 módulos", module_count=18)
    _add(client, ctx, "C 19 módulos", module_count=19)
    alts, result = _compare(client, ctx)
    assert [o["value"] for o in result["outputs"]] == [3, 2, 0, 1]
    a = alts["A 16 módulos"]
    assert a["feasibility"] == "feasible" and a["issues"] == []
    assert a["metrics"]["dc_power_kwp"] == pytest.approx(16 * 0.58)
    assert a["metrics"]["known_cost"] == 16 * 7000 + 60000 and a["metrics"]["cost_complete"]
    assert a["metrics"]["cost_per_wp"] == pytest.approx((16 * 7000 + 60000) / (16 * 580), abs=1e-4)
    assert {"modules_in_series": 8, "strings": 2} in a["metrics"]["string_arrangements"]
    assert [(line["item"], line["quantity"]) for line in a["bom"]] == [("module", 16), ("inverter", 1)]
    c = alts["C 19 módulos"]                                   # 19 is prime: no equal valid strings
    assert c["feasibility"] == "infeasible" and c["issues"][0]["code"] == "no_string_arrangement"
    assert result["status"] == "preliminary"


def test_acceptance_changing_module_count_updates_bom_power_and_cost(client, ctx):
    alt = _add(client, ctx, "A")
    before = _compare(client, ctx)[0]["A"]
    client.ok("alternative.update", alternative_id=alt["alternative_id"], config=_cfg(ctx, module_count=10),
              reason="Menos módulos")
    after = _compare(client, ctx)[0]["A"]
    assert before["bom"][0]["quantity"] == 16 and after["bom"][0]["quantity"] == 10
    assert after["metrics"]["dc_power_kwp"] == pytest.approx(10 * 0.58)
    assert after["metrics"]["known_cost"] == before["metrics"]["known_cost"] - 6 * 7000


def test_acceptance_incompatible_configuration_cannot_be_recommended(client, ctx):
    bad = _add(client, ctx, "Inviable", module_count=19)
    err = client.fail("alternative.set_recommended", "not_recommendable", project_id=ctx["pid"],
                      alternative_id=bad["alternative_id"])
    assert err["details"]["feasibility"] == "infeasible"
    good = _add(client, ctx, "Factible")
    client.ok("alternative.set_recommended", project_id=ctx["pid"], alternative_id=good["alternative_id"])
    listed = {a["name"]: a["recommended"] for a in client.ok("alternative.list", project_id=ctx["pid"])["alternatives"]}
    assert listed == {"Inviable": False, "Factible": True}
    # Changing a recommended alternative withdraws the recommendation until it is evaluated again.
    client.ok("alternative.update", alternative_id=good["alternative_id"], config=_cfg(ctx, module_count=19))
    assert not client.ok("alternative.list", project_id=ctx["pid"])["alternatives"][1]["recommended"]
    client.ok("alternative.set_recommended", project_id=ctx["pid"], alternative_id=None)


def test_recommendation_is_withdrawn_when_an_alternative_stops_being_feasible(client, ctx):
    good = _add(client, ctx, "A")
    client.ok("alternative.set_recommended", project_id=ctx["pid"], alternative_id=good["alternative_id"])
    # A new datasheet revision makes the earlier string check stale → unverified → not recommended any more.
    client.ok("catalog.revise", equipment_id=ctx["mod"], changes={"voc": {"value": 52.5, "unit": "V"}},
              source="Ficha corregida (tests)", change_reason="Errata")
    alts, result = _compare(client, ctx)
    assert alts["A"]["feasibility"] == "unverified" and not alts["A"]["recommended"]
    assert any(w["code"] == "recommendation_withdrawn" for w in result["warnings"])
    assert "strings_not_checked" in {i["code"] for i in alts["A"]["issues"]}


@pytest.mark.parametrize(("kw", "code"), [
    ({"module_count": 30, "inverter_count": 2}, "no_string_arrangement"),
    ({"module_count": 48, "inverter_count": 3}, "modules_do_not_fit"),          # 48 = 8 × 6 strings, roof holds 40
])
def test_blocking_issues(client, ctx, kw, code):
    _add(client, ctx, "X", **kw)
    alt = _compare(client, ctx)[0]["X"]
    assert alt["feasibility"] == "infeasible" and code in {i["code"] for i in alt["issues"]}


def test_missing_checks_leave_the_alternative_unverified(client):
    pid = client.ok("project.create", name="P", client={"name": "C"}, topology="hybrid")["project_id"]
    mod = _equipment(client, "pv_module", MODULE_2x1, "M")
    inv = _equipment(client, "inverter", INVERTER, "I")
    client.ok("alternative.add", project_id=pid, name="Sin comprobar",
              config=dict(currency="DOP", module_id=mod, module_count=16, inverter_id=inv, inverter_count=1))
    result = client.ok("calc.alternatives", project_id=pid)
    alt = result["details"]["alternatives"][0]
    assert alt["feasibility"] == "unverified"
    assert {i["code"] for i in alt["issues"]} == {"strings_not_checked", "inverter_not_checked", "layout_not_checked"}
    assert not alt["metrics"]["cost_complete"]                       # no prices declared
    assert {line["status"] for line in alt["bom"]} == {"price_pending"}
    assert any(w["code"] == "fewer_than_three" for w in result["warnings"])


def test_battery_checks_and_pending_accessories(client, ctx):
    bat = _equipment(client, "battery", TEST_BATTERY, "Batería")       # 51.2 V
    low = _equipment(client, "battery", {**TEST_BATTERY, "nominal_voltage": {"value": 12.8, "unit": "V"}}, "Batería 12 V")
    accessories = [{"description": "Estructura de montaje", "quantity": 1, "unit": "lote", "status": "pending"},
                   {"description": "Cable solar 6 mm²", "quantity": 50, "unit": "m", "status": "explicit",
                    "unit_cost": 120, "cost_source": "Lista de precios de prueba"}]
    _add(client, ctx, "Con batería", battery_id=bat, battery_count=2, accessories=accessories)
    _add(client, ctx, "Batería 12 V", battery_id=low, battery_count=1)
    alts = _compare(client, ctx)[0]
    ok = alts["Con batería"]
    assert ok["metrics"]["battery_energy_kwh"] == 20
    assert [line["status"] for line in ok["bom"]] == ["priced", "priced", "price_pending", "item_pending", "priced"]
    assert ok["bom"][-1]["subtotal"] == 6000 and not ok["metrics"]["cost_complete"]
    assert ok["feasibility"] == "feasible"                       # pending items affect cost, not electrical feasibility
    assert alts["Batería 12 V"]["issues"][0]["code"] == "battery_voltage_out_of_range"


def test_inverter_datasheet_limits(client, ctx):
    small = _equipment(client, "inverter", {**INVERTER, "max_dc_power": {"value": 5, "unit": "kW"}, "type": {"value": "grid_tie"}},
                       "Inversor pequeño")
    no_range = _equipment(client, "inverter", TEST_INVERTER, "Inversor sin rango de batería")
    bat = _equipment(client, "battery", TEST_BATTERY, "Batería")
    _add(client, ctx, "Pequeño", inverter_id=small, battery_id=bat, battery_count=1)
    _add(client, ctx, "Sin rango", inverter_id=no_range, battery_id=bat, battery_count=1)
    alts = _compare(client, ctx)[0]
    codes = {i["code"] for i in alts["Pequeño"]["issues"]}
    assert {"dc_power_above_inverter_max", "battery_on_grid_tie_inverter"} <= codes
    assert "battery_voltage_unknown" in {i["code"] for i in alts["Sin rango"]["issues"]}


def test_incomplete_datasheet_blocks(client, ctx):
    partial = _equipment(client, "pv_module", {k: v for k, v in MODULE_2x1.items() if k != "voc"}, "Incompleto")
    _add(client, ctx, "Incompleto", module_id=partial)
    alt = _compare(client, ctx)[0]["Incompleto"]
    assert alt["feasibility"] == "infeasible" and alt["issues"][0]["code"] == "incomplete_equipment"


def test_off_grid_alternative_without_battery_is_infeasible(client, ctx):
    pid = client.ok("project.create", name="Aislado", client={"name": "C"}, topology="off_grid")["project_id"]
    client.ok("alternative.add", project_id=pid, name="Sin batería", config=_cfg(ctx))
    alt = client.ok("calc.alternatives", project_id=pid)["details"]["alternatives"][0]
    assert "off_grid_without_battery" in {i["code"] for i in alt["issues"]}


def test_inverter_review_or_exclusion_is_reflected(client, ctx):
    single = _equipment(client, "inverter", {**INVERTER, "phases": {"value": "single_phase"}}, "Monofásico")
    client.ok("calc.inverter_check", project_id=ctx["pid"], inverter_id=single)
    client.ok("calc.string_check", project_id=ctx["pid"], module_id=ctx["mod"], inverter_id=single, t_min_c=5,
              t_max_cell_c=70, temperature_source="Prueba")
    three = _equipment(client, "inverter", {**INVERTER, "phases": {"value": "three_phase"}}, "Trifásico")
    client.ok("calc.inverter_check", project_id=ctx["pid"], inverter_id=three)
    _add(client, ctx, "Revisión", inverter_id=single)
    _add(client, ctx, "Excluido", inverter_id=three)
    alts = _compare(client, ctx)[0]
    assert alts["Revisión"]["feasibility"] == "unverified"
    assert "inverter_review_required" in {i["code"] for i in alts["Revisión"]["issues"]}
    assert "inverter_incompatible" in {i["code"] for i in alts["Excluido"]["issues"]}


def test_matching_simulation_adds_energy_metrics(client, ctx, tmp_path):
    from test_stage3 import SIM, write_epw
    inv_sim = _equipment(client, "inverter", {**INVERTER, "weighted_efficiency": {"value": 96, "unit": "%"}}, "Inv sim")
    client.ok("calc.string_check", project_id=ctx["pid"], module_id=ctx["mod"], inverter_id=inv_sim, t_min_c=5,
              t_max_cell_c=70, temperature_source="Prueba")
    ds = client.ok("weather.import", project_id=ctx["pid"], source_path=str(write_epw(tmp_path / "w.epw")),
                   file_format="epw", kind="typical_year", source_description="Sintético", provenance="documentary")
    sim = client.ok("calc.pv_simulation", project_id=ctx["pid"], weather_id=ds["weather_id"], module_id=ctx["mod"],
                    inverter_id=inv_sim, **{**SIM, "modules_count": 16})
    _add(client, ctx, "Simulada", inverter_id=inv_sim)
    _add(client, ctx, "Otra cantidad", inverter_id=inv_sim, module_count=18)
    alts = _compare(client, ctx)[0]
    assert alts["Simulada"]["metrics"]["simulation_run_id"] == sim["run_id"]
    assert alts["Simulada"]["metrics"]["annual_ac_energy_kwh"] > 0
    assert "annual_ac_energy_kwh" not in alts["Otra cantidad"]["metrics"]


@pytest.mark.parametrize(("config_kw", "message"), [
    ({"battery_count": 1}, "batería y su cantidad"),
    ({"prices": {"module": {"unit_cost": 1, "source": " "}}}, "necesita fuente"),
    ({"accessories": [{"description": "Cable", "quantity": 1, "unit": "m", "status": "explicit", "unit_cost": 5}]},
     "precio sin fuente"),
])
def test_invalid_configs_are_rejected(client, ctx, config_kw, message):
    err = client.fail("alternative.add", "invalid_params", project_id=ctx["pid"], name="X", config=_cfg(ctx, **config_kw))
    assert message in err["message"]


def test_wrong_category_duplicates_and_limits(client, ctx):
    client.fail("alternative.add", "invalid_params", project_id=ctx["pid"], name="X", config=_cfg(ctx, module_id=ctx["inv"]))
    _add(client, ctx, "A")
    client.fail("alternative.add", "duplicate", project_id=ctx["pid"], name="A", config=_cfg(ctx))
    b = _add(client, ctx, "B")
    client.fail("alternative.update", "duplicate", alternative_id=b["alternative_id"], name="A", config=_cfg(ctx))
    for i in range(8):
        _add(client, ctx, f"Extra {i}")
    client.fail("alternative.add", "limit_reached", project_id=ctx["pid"], name="Once", config=_cfg(ctx))
    client.fail("alternative.update", "not_found", alternative_id="00000000-0000-4000-8000-000000000000", config=_cfg(ctx))
    other = client.ok("project.create", name="Otro", client={"name": "C"})["project_id"]
    client.fail("alternative.set_recommended", "not_found", project_id=other, alternative_id=b["alternative_id"])


def test_comparison_without_alternatives_is_not_computable(client, ctx):
    result = client.ok("calc.alternatives", project_id=ctx["pid"])
    assert result["status"] == "not_computable" and result["errors"][0]["code"] == "no_alternatives"
