"""Etapa 3 — RF-17: hourly energy balance, battery and outages. Weather, equipment and loads are TEST DATA."""

from __future__ import annotations

import pytest

from ases_engine.contract import validate_calc_result
from test_stage2 import TEST_MODULE, _out
from test_stage2b import _equipment
from test_stage3 import INVERTER_SIM, SIM, write_epw

TEST_BATTERY = {  # TEST DATA — not a real product
    "chemistry": {"value": "lfp"}, "nominal_energy": {"value": 10, "unit": "kWh"},
    "nominal_voltage": {"value": 51.2, "unit": "V"}, "max_depth_of_discharge": {"value": 90, "unit": "%"},
    "max_continuous_discharge_current": {"value": 100, "unit": "A"},
    "max_continuous_charge_current": {"value": 100, "unit": "A"}, "bms": {"value": True},
    "round_trip_efficiency": {"value": 95, "unit": "%"},
}
DAILY_LOAD_KWH = 24.0   # 1 kW constant, 24 h


@pytest.fixture
def setup(client, tmp_path):
    """Factory: project of a given topology with a PV simulation run and a constant 1 kW estimated load."""
    def make(topology="hybrid", loads=True):
        extra = {"topology": topology} if topology else {}
        pid = client.ok("project.create", name="P", client={"name": "C"}, **extra)["project_id"]
        path = tmp_path / f"{pid}.epw"
        ds = client.ok("weather.import", project_id=pid, source_path=str(write_epw(path)), file_format="epw",
                       kind="typical_year", source_description="Datos sintéticos de prueba", provenance="documentary")
        mod = _equipment(client, "pv_module", TEST_MODULE, f"Mod {pid[:8]}")
        inv = _equipment(client, "inverter", INVERTER_SIM, f"Inv {pid[:8]}")
        pv = client.ok("calc.pv_simulation", project_id=pid, weather_id=ds["weather_id"], module_id=mod,
                       inverter_id=inv, **SIM)
        load_run = None
        if loads:
            load = client.ok("load.add", project_id=pid, name="Carga constante", power_w=1000, quantity=1,
                             hours_per_day=24, utilization_factor=1.0, provenance="measured")
            client.ok("load.set_schedule", load_id=load["load_id"], windows=[{"from": "00:00", "to": "24:00"}])
            load_run = client.ok("calc.estimated_profile", project_id=pid)["run_id"]
        return {"pid": pid, "pv": pv, "load_run": load_run}
    return make


def _balance(client, s, **kw):
    params = dict(project_id=s["pid"], pv_run_id=s["pv"]["run_id"], load_run_id=s["load_run"],
                  dispatch_strategy="self_consumption", export_allowed=True)
    params.update(kw)
    return client.ok("calc.energy_balance", **{k: v for k, v in params.items() if v is not None})


def _battery(client, params=TEST_BATTERY, model="Batería de prueba"):
    return _equipment(client, "battery", params, model)


def test_acceptance_energy_is_conserved_and_totals_match_inputs(client, setup):
    s = setup("hybrid")
    result = _balance(client, s, battery_id=_battery(client))
    validate_calc_result(result)
    assert result["status"] == "preliminary"
    o = _out(result)
    assert o["load_energy"] == pytest.approx(DAILY_LOAD_KWH * 365, abs=1e-3)
    assert o["pv_energy"] == pytest.approx(_out(s["pv"])["annual_ac_energy"], abs=1e-2)
    assert o["pv_energy"] == pytest.approx(o["pv_self_consumed"] + o["grid_export"] + o["pv_curtailed"], abs=1e-2)
    pv_to_load = o["pv_self_consumed"] - o["battery_charge"]
    assert o["load_energy"] == pytest.approx(pv_to_load + o["battery_discharge"] + o["grid_import"]
                                             + o["unserved_energy"], abs=1e-2)
    assert o["battery_losses"] == pytest.approx(o["battery_charge"] * (1 - 0.95), rel=0.05)   # ≈ (1 − η_rt) · E_in
    assert any(w["code"] == "no_outages_declared" for w in result["warnings"])


def test_acceptance_soc_never_leaves_its_limits(client, setup):
    s = setup("hybrid")
    result = _balance(client, s, battery_id=_battery(client), initial_soc_percent=50, max_soc_percent=95,
                      daily_outage_windows=[{"from": "19:00", "to": "23:00"}], outage_source="Prueba")
    soc = result["details"]["hourly"]["soc_percent"]
    assert len(soc) == 8760
    assert min(soc) >= 10 - 1e-6 and max(soc) <= 95 + 1e-6   # DoD 90 % → SOC mínimo 10 %
    o = _out(result)
    assert o["soc_min_reached"] == pytest.approx(min(min(soc), 50), abs=1e-2)
    assert o["soc_max_reached"] == pytest.approx(max(soc), abs=1e-2)
    assert o["battery_equivalent_cycles"] > 0


def test_acceptance_outage_without_backup_leaves_load_unserved(client, setup):
    s = setup("on_grid")
    result = _balance(client, s, daily_outage_windows=[{"from": "10:00", "to": "12:00"}], outage_source="Programa de prueba")
    o = _out(result)
    assert o["outage_hours"] == 2 * 365 == o["unserved_hours"]
    assert o["unserved_energy"] == pytest.approx(2 * 365, abs=1e-6)       # 1 kW × 2 h × 365 d
    assert o["pv_curtailed"] > 0                                            # anti-islanding: midday PV is lost
    assert any(a["code"] == "no_island_operation" for a in result["assumptions"])
    assert any(w["code"] == "unserved_energy" for w in result["warnings"])


def test_battery_backup_reduces_unserved_energy(client, setup):
    s = setup("hybrid")
    outage = dict(daily_outage_windows=[{"from": "18:00", "to": "22:00"}], outage_source="Programa de prueba")
    without = _out(_balance(client, s, **outage))["unserved_energy"]
    with_battery = _out(_balance(client, s, battery_id=_battery(client), **outage))["unserved_energy"]
    assert without == pytest.approx(4 * 365, abs=1e-6)
    assert with_battery < without


def test_export_not_allowed_curtails_surplus(client, setup):
    s = setup("on_grid")
    allowed, blocked = _out(_balance(client, s)), _out(_balance(client, s, export_allowed=False))
    assert allowed["grid_export"] > 0 and allowed["pv_curtailed"] == 0
    assert blocked["grid_export"] == 0 and blocked["pv_curtailed"] == pytest.approx(allowed["grid_export"], abs=1e-3)
    assert blocked["self_consumption"] < 100


def test_off_grid_needs_a_battery_and_never_uses_the_grid(client, setup):
    s = setup("off_grid")
    blocked = _balance(client, s)
    assert blocked["status"] == "not_computable" and blocked["errors"][0]["code"] == "off_grid_requires_battery"
    o = _out(_balance(client, s, battery_id=_battery(client), battery_count=2))
    assert o["grid_import"] == 0 and o["grid_export"] == 0
    assert o["unserved_energy"] > 0      # 24 kWh/d on 5.8 kWp with constant load: nights exceed storage


def test_specific_outage_events_in_local_time(client, setup):
    s = setup("on_grid")
    o = _out(_balance(client, s, outage_events=[{"start": "2023-06-01T08:00", "end": "2023-06-01T12:00"}],
                      outage_source="Registro de prueba"))
    assert o["outage_hours"] == 4 and o["unserved_energy"] == pytest.approx(4, abs=1e-6)


@pytest.mark.parametrize(("kw", "code"), [
    ({"daily_outage_windows": [{"from": "18:30", "to": "20:00"}], "outage_source": "x"}, "invalid_schedule"),
    ({"daily_outage_windows": [{"from": "25:00", "to": "20:00"}], "outage_source": "x"}, "invalid_schedule"),
    ({"outage_events": [{"start": "2023-06-01T12:00", "end": "2023-06-01T08:00"}], "outage_source": "x"}, "invalid_schedule"),
    ({"outage_events": [{"start": "ayer por la tarde", "end": "2023-06-01T08:00"}], "outage_source": "x"}, "invalid_schedule"),
])
def test_invalid_outages_are_rejected(client, setup, kw, code):
    s = setup("on_grid")
    params = dict(project_id=s["pid"], pv_run_id=s["pv"]["run_id"], load_run_id=s["load_run"],
                  dispatch_strategy="self_consumption", export_allowed=True, **kw)
    client.fail("calc.energy_balance", code, **params)


def test_outages_need_a_source(client, setup):
    s = setup("on_grid")
    result = _balance(client, s, daily_outage_windows=[{"from": "18:00", "to": "20:00"}])
    assert result["errors"][0]["code"] == "missing_source"


@pytest.mark.parametrize(("battery", "code"), [
    ({k: v for k, v in TEST_BATTERY.items() if k != "round_trip_efficiency"}, "missing_battery_efficiency"),
    ({k: v for k, v in TEST_BATTERY.items() if k != "bms"}, "incomplete_equipment"),
    ({**TEST_BATTERY, "round_trip_efficiency": {"value": 130, "unit": "%"}}, "invalid_battery_data"),
])
def test_battery_datasheet_gaps_block_the_balance(client, setup, battery, code):
    s = setup("hybrid")
    assert _balance(client, s, battery_id=_battery(client, battery))["errors"][0]["code"] == code


def test_wrong_equipment_and_invalid_soc(client, setup):
    s = setup("hybrid")
    module = _equipment(client, "pv_module", TEST_MODULE, "Otro módulo")
    assert _balance(client, s, battery_id=module)["errors"][0]["code"] == "wrong_category"
    assert _balance(client, s, battery_id=_battery(client), initial_soc_percent=5)["errors"][0]["code"] == "invalid_soc"


def test_measured_profile_is_reduced_to_a_typical_day(client, setup, tmp_path):
    s = setup("on_grid", loads=False)
    rows = [f"2026-11-{1 + h // 24:02d}T{h % 24:02d}:00,2.0" for h in range(48)]
    full = tmp_path / "medido.csv"
    full.write_text("timestamp,value\n" + "\n".join(rows) + "\n", encoding="utf-8")
    common = dict(project_id=s["pid"], timezone="America/Santo_Domingo", resolution_minutes=60, quantity="power",
                  unit="kW", timestamp_convention="interval_start", provenance="measured")
    prof = client.ok("profile.import_csv", source_path=str(full), **common)
    o = _out(_balance(client, s, load_run_id=None, load_profile_id=prof["profile_id"]))
    assert o["load_energy"] == pytest.approx(2 * 8760, abs=1e-3)

    half = tmp_path / "parcial.csv"
    half.write_text("timestamp,value\n" + "\n".join(rows[:12]) + "\n", encoding="utf-8")
    partial = client.ok("profile.import_csv", source_path=str(half), **common)
    result = _balance(client, s, load_run_id=None, load_profile_id=partial["profile_id"])
    assert result["errors"][0]["code"] == "load_profile_incomplete"
    assert result["errors"][0]["details"]["missing_hours"] == list(range(12, 24))


def test_load_source_and_run_checks(client, setup):
    s = setup("hybrid")
    base = dict(project_id=s["pid"], pv_run_id=s["pv"]["run_id"], dispatch_strategy="self_consumption", export_allowed=True)
    client.fail("calc.energy_balance", "invalid_params", **base)                             # no load source
    client.fail("calc.energy_balance", "invalid_params", **base, load_run_id=s["load_run"],
                load_profile_id=s["load_run"])                                                # both
    client.fail("calc.energy_balance", "invalid_params", **{**base, "pv_run_id": s["load_run"]},
                load_run_id=s["load_run"])                                                    # wrong method
    other = setup("hybrid")
    client.fail("calc.energy_balance", "not_found", **base, load_run_id=other["load_run"])  # other project


def test_project_without_topology_is_not_computable(client, setup):
    s = setup(None)
    result = _balance(client, s)
    assert {e["code"] for e in result["errors"]} == {"missing_topology"}


def test_runs_can_be_listed_by_method_without_hourly_series(client, setup):
    s = setup("hybrid")
    _balance(client, s)
    runs = client.ok("calc.list_runs", project_id=s["pid"], method_id="pv_hourly_simulation")["runs"]
    assert [r["run_id"] for r in runs] == [s["pv"]["run_id"]]
    assert "details" not in runs[0] and runs[0]["outputs"]
    every = client.ok("calc.list_runs", project_id=s["pid"])["runs"]
    assert [r["method"]["id"] for r in every][:2] == ["hourly_energy_balance", "estimated_daily_load_profile"]
