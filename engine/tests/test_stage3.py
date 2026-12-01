"""Etapa 3 — RF-16: weather import and hourly PV simulation.

The weather used here is SYNTHETIC TEST DATA: a clear-sky year (Ineichen model with the Linke turbidity
climatology shipped with pvlib) at test coordinates near Santo Domingo, constant 27 °C and 2 m/s. It is not a
TMY, does not represent the site climate and must never be used for a real project."""

from __future__ import annotations

import functools

import pandas as pd
import pvlib
import pytest

from ases_engine.contract import validate_calc_result
from test_stage2 import TEST_INVERTER, TEST_MODULE, _out
from test_stage2b import _equipment

LAT, LON, ELEV, TZ_HOURS = 18.47, -69.90, 14.0, -4.0
INVERTER_SIM = {**TEST_INVERTER, "weighted_efficiency": {"value": 96.5, "unit": "%"},
                "weighted_efficiency_basis": {"value": "cec"}}
EPW_COLUMNS = 35


@functools.cache
def clear_sky_year(year: int = 2005) -> pd.DataFrame:
    """Hourly means indexed by local standard-time interval start (TEST DATA)."""
    starts = pd.date_range(f"{year}-01-01 00:00", periods=8760, freq="h", tz="Etc/GMT+4")
    site = pvlib.location.Location(LAT, LON, tz="Etc/GMT+4", altitude=ELEV)
    cs = site.get_clearsky(starts + pd.Timedelta(minutes=30), model="ineichen").set_axis(starts).clip(lower=0).round(0)
    return pd.DataFrame({"ghi": cs["ghi"], "dni": cs["dni"], "dhi": cs["dhi"], "temp_air": 27.0, "wind_speed": 2.0})


def write_epw(path, frame=None, *, rows=None, header_lat=LAT):
    frame = clear_sky_year() if frame is None else frame
    lines = [
        f"LOCATION,Prueba,DN,DOM,DATOS DE PRUEBA SINTETICOS,000000,{header_lat},{LON},{TZ_HOURS},{ELEV}",
        "DESIGN CONDITIONS,0", "TYPICAL/EXTREME PERIODS,0", "GROUND TEMPERATURES,0",
        "HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0", "COMMENTS 1,Datos sinteticos de cielo despejado para pruebas",
        "COMMENTS 2,", "DATA PERIODS,1,1,Data,Sunday, 1/ 1,12/31",
    ]
    for ts, r in frame.iterrows():
        f = ["0"] * EPW_COLUMNS
        f[0:6] = [str(ts.year), str(ts.month), str(ts.day), str(ts.hour + 1), "60", "?9?9?9?9E0?9?9?9"]
        f[6], f[13], f[14], f[15], f[21] = (str(r["temp_air"]), str(r["ghi"]), str(r["dni"]), str(r["dhi"]),
                                            str(r["wind_speed"]))
        lines.append(",".join(f))
    if rows is not None:
        lines = lines[:8] + lines[8:][rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_csv(path, frame, *, convention="interval_start", fmt=lambda ts: ts.strftime("%Y-%m-%dT%H:%M")):
    shift = pd.Timedelta(hours=1) if convention == "interval_end" else pd.Timedelta(0)
    lines = ["timestamp,ghi,dni,dhi,temp_air,wind_speed"]
    lines += [f"{fmt(ts + shift)},{r.ghi},{r.dni},{r.dhi},{r.temp_air},{r.wind_speed}" for ts, r in frame.iterrows()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _import_epw(client, project, path, **kw):
    return client.ok("weather.import", project_id=project["project_id"], source_path=str(path), file_format="epw",
                     kind="typical_year", source_description="Datos sintéticos de prueba (tests)",
                     provenance="documentary", **kw)


CSV_SITE = dict(latitude_deg=LAT, longitude_deg=LON, elevation_m=ELEV, timezone="America/Santo_Domingo")


def _import_csv(client, project, path, kind="historical", convention="interval_start"):
    return client.call("weather.import", project_id=project["project_id"], source_path=str(path), file_format="csv",
                       kind=kind, source_description="Datos sintéticos de prueba (tests)", provenance="documentary",
                       timestamp_convention=convention, **CSV_SITE)


# --- weather import ----------------------------------------------------------------------------------

def test_epw_typical_year_is_imported_with_header_location(client, project, tmp_path):
    ds = _import_epw(client, project, write_epw(tmp_path / "prueba.epw"))
    assert ds["interval_count"] == 8760
    assert (ds["latitude_deg"], ds["longitude_deg"], ds["elevation_m"], ds["utc_offset_hours"]) == (LAT, LON, ELEV, -4.0)
    assert ds["nominal_year"] == 2023
    assert ds["first_interval_start_utc"] == "2023-01-01T04:00:00+00:00"   # 00:00 at UTC−4
    expected = clear_sky_year()["ghi"].sum() / 1000
    assert ds["ghi_insolation_kwh_m2"] == pytest.approx(expected, abs=1e-3)
    assert client.ok("weather.list", project_id=project["project_id"])["datasets"][0]["weather_id"] == ds["weather_id"]


@pytest.mark.parametrize(("rows", "message"), [
    (slice(0, 8759), "incompleto"),                          # one hour missing at the end
    (slice(1, None), "incompleto"),                          # first hour missing
])
def test_acceptance_incomplete_typical_year_is_rejected(client, project, tmp_path, rows, message):
    err = client.fail("weather.import", "invalid_file", project_id=project["project_id"],
                      source_path=str(write_epw(tmp_path / "corto.epw", rows=rows)), file_format="epw",
                      kind="typical_year", source_description="Prueba", provenance="documentary")
    assert message in err["message"]
    assert client.ok("weather.list", project_id=project["project_id"])["datasets"] == []


@pytest.mark.parametrize(("field", "value"), [("ghi", 9999), ("temp_air", 99.9), ("wind_speed", 999)])
def test_epw_missing_value_markers_are_rejected_not_filled(client, project, tmp_path, field, value):
    frame = clear_sky_year().copy()
    frame.iloc[4000, frame.columns.get_loc(field)] = value
    err = client.fail("weather.import", "invalid_file", project_id=project["project_id"],
                      source_path=str(write_epw(tmp_path / "hueco.epw", frame)), file_format="epw",
                      kind="typical_year", source_description="Prueba", provenance="documentary")
    assert err["details"]["field"] == field


def test_epw_location_cannot_be_overridden(client, project, tmp_path):
    client.fail("weather.import", "invalid_params", project_id=project["project_id"],
                source_path=str(write_epw(tmp_path / "p.epw")), file_format="epw", kind="typical_year",
                source_description="Prueba", provenance="documentary", latitude_deg=10)


@pytest.mark.parametrize("content", ["no es un epw", "LOCATION,x\nbasura"])
def test_malformed_epw_is_rejected(client, project, tmp_path, content):
    path = tmp_path / "malo.epw"
    path.write_text(content, encoding="utf-8")
    client.fail("weather.import", "invalid_file", project_id=project["project_id"], source_path=str(path),
                file_format="epw", kind="typical_year", source_description="Prueba", provenance="documentary")


def test_csv_historical_series_keeps_real_calendar(client, project, tmp_path):
    frame = clear_sky_year(2024).iloc[24 * 58: 24 * 60]   # 28 Feb and 29 Feb 2024 (leap day kept)
    res = _import_csv(client, project, write_csv(tmp_path / "h.csv", frame, convention="interval_end"),
                      convention="interval_end")
    assert res["status"] == "ok", res
    ds = res["data"]
    assert ds["interval_count"] == 48
    assert ds["first_interval_start_utc"] == "2024-02-28T04:00:00+00:00"
    assert ds["timezone"] == "America/Santo_Domingo" and ds["utc_offset_hours"] == -4.0
    assert ds["nominal_year"] is None


@pytest.mark.parametrize(("mutate", "message"), [
    (lambda f: f.drop(f.index[10]), "contigua"),
    (lambda f: pd.concat([f, f.iloc[[5]]]), "duplicado"),
    (lambda f: f.iloc[:10], "al menos"),
])
def test_csv_gaps_duplicates_and_short_series_are_rejected(client, project, tmp_path, mutate, message):
    frame = mutate(clear_sky_year(2024).iloc[:48])
    res = _import_csv(client, project, write_csv(tmp_path / "h.csv", frame))
    assert res["status"] == "error" and message in res["error"]["message"]


@pytest.mark.parametrize(("text", "message"), [
    ("ts,ghi\n", "encabezado"),
    ("timestamp,ghi,dni,dhi,temp_air,wind_speed\n2024-01-01T00:00,1,2,3\n", "columnas"),
    ("timestamp,ghi,dni,dhi,temp_air,wind_speed\n2024-01-01T00:00,\"1,5\",0,0,25,1\n", "punto decimal"),
    ("timestamp,ghi,dni,dhi,temp_air,wind_speed\n2024-01-01T00:00,,0,0,25,1\n", "no se rellena"),
    ("timestamp,ghi,dni,dhi,temp_air,wind_speed\n2024-01-01T00:00,-5,0,0,25,1\n", "fuera de rango"),
    ("timestamp,ghi,dni,dhi,temp_air,wind_speed\n2024-01-01T00:30,0,0,0,25,1\n", "hora en punto"),
    ("timestamp,ghi,dni,dhi,temp_air,wind_speed\nayer,0,0,0,25,1\n", "ISO 8601"),
    ("timestamp,ghi,dni,dhi,temp_air,wind_speed\n", "no contiene datos"),
])
def test_csv_format_errors(client, project, tmp_path, text, message):
    path = tmp_path / "w.csv"
    path.write_text(text, encoding="utf-8")
    res = _import_csv(client, project, path)
    assert res["status"] == "error" and message in res["error"]["message"]


def test_csv_typical_year_must_start_on_january_first(client, project, tmp_path):
    frame = clear_sky_year(2023)
    shifted = frame.set_axis(frame.index + pd.Timedelta(hours=1))
    res = _import_csv(client, project, write_csv(tmp_path / "t.csv", shifted), kind="typical_year")
    assert res["status"] == "error" and "1 de enero" in res["error"]["message"]
    ok = _import_csv(client, project, write_csv(tmp_path / "t2.csv", frame), kind="typical_year")
    assert ok["data"]["nominal_year"] == 2023


def test_csv_requires_site_data_and_known_timezone(client, project, tmp_path):
    path = write_csv(tmp_path / "w.csv", clear_sky_year(2024).iloc[:48])
    client.fail("weather.import", "invalid_params", project_id=project["project_id"], source_path=str(path),
                file_format="csv", kind="historical", source_description="Prueba", provenance="documentary")
    client.fail("weather.import", "invalid_params", project_id=project["project_id"], source_path=str(path),
                file_format="csv", kind="historical", source_description="Prueba", provenance="documentary",
                timestamp_convention="interval_start", **{**CSV_SITE, "timezone": "Marte/Base"})


@pytest.mark.parametrize("name", ["w.txt", "missing.epw"])
def test_weather_file_path_checks(client, project, tmp_path, name):
    path = tmp_path / name
    if name.endswith(".txt"):
        path.write_text("x", encoding="utf-8")
    client.fail("weather.import", "invalid_file", project_id=project["project_id"], source_path=str(path),
                file_format="epw", kind="typical_year", source_description="Prueba", provenance="documentary")


# --- simulation ---------------------------------------------------------------------------------------

def _setup(client, project, tmp_path, inverter=INVERTER_SIM):
    ds = _import_epw(client, project, write_epw(tmp_path / "prueba.epw"))
    mod = _equipment(client, "pv_module", TEST_MODULE, "Mod")
    inv = _equipment(client, "inverter", inverter, "Inv")
    return ds, mod, inv


SIM = dict(modules_count=10, tilt_deg=15, azimuth_deg=180, orientation_provenance="measured", albedo=0.2,
           albedo_source="Valor de prueba (tests)", mounting="close_mount_glass_glass", system_losses_percent=10,
           losses_source="Valor de prueba (tests)")


def _simulate(client, project, ds, mod, inv, **kw):
    return client.ok("calc.pv_simulation", project_id=project["project_id"], weather_id=ds["weather_id"],
                     module_id=mod, inverter_id=inv, **{**SIM, **kw})


def test_acceptance_annual_energy_is_the_hourly_sum_and_night_is_zero(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path)
    result = _simulate(client, project, ds, mod, inv)
    validate_calc_result(result)
    assert result["status"] == "preliminary"   # model assumptions and estimated losses: never "valid"
    out = _out(result)
    hourly = result["details"]["hourly"]["pv_ac_kwh"]
    assert len(hourly) == 8760 == out["simulated_hours"]
    assert out["annual_ac_energy"] == pytest.approx(sum(hourly), abs=1e-3)
    assert sum(out[f"ac_energy_month_{m:02d}"] for m in range(1, 13)) == pytest.approx(out["annual_ac_energy"], abs=0.01)
    ghi = clear_sky_year()["ghi"].to_numpy()
    assert all(e == 0 for e, g in zip(hourly, ghi) if g == 0)          # no PV power at night
    assert any(e > 0 for e in hourly)
    assert out["dc_nameplate_power"] == 5.8 and out["ac_nominal_power"] == 6.0
    assert 0 < out["performance_ratio"] < 1
    assert out["specific_yield"] == pytest.approx(out["annual_ac_energy"] / 5.8, abs=1e-3)


def test_acceptance_matches_pvlib_modelchain_with_equivalent_inputs(client, project, tmp_path):
    """Independent path: pvlib ModelChain with the same models and inputs must give the same annual energy."""
    ds, mod, inv = _setup(client, project, tmp_path)
    ours = _out(_simulate(client, project, ds, mod, inv))["annual_ac_energy"]

    frame = clear_sky_year()
    mid = (frame.index + pd.Timedelta(minutes=30)).tz_convert("UTC")
    weather = frame.set_axis(mid)
    eta = 0.965
    system = pvlib.pvsystem.PVSystem(
        surface_tilt=15, surface_azimuth=180, albedo=0.2,
        module_parameters={"pdc0": 5800.0, "gamma_pdc": -0.003},
        inverter_parameters={"pdc0": 6000.0 / eta, "eta_inv_nom": eta},
        temperature_model_parameters=pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"]["close_mount_glass_glass"],
        losses_parameters={k: 0 for k in ("shading", "snow", "mismatch", "wiring", "connections", "lid",
                                          "nameplate_rating", "age", "availability")} | {"soiling": 10},
    )
    mc = pvlib.modelchain.ModelChain(system, pvlib.location.Location(LAT, LON, altitude=ELEV), aoi_model="no_loss",
                                     spectral_model="no_loss", transposition_model="perez", losses_model="pvwatts")
    mc.run_model(weather)
    reference = float(mc.results.ac.clip(lower=0).sum() / 1000)
    assert ours == pytest.approx(reference, rel=5e-3)


def test_dc_ac_ratio_above_one_reports_clipping(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path)
    result = _simulate(client, project, ds, mod, inv, modules_count=14)   # 8.12 kWp on 6 kW
    out = _out(result)
    assert out["hours_at_ac_limit"] > 0
    assert out["peak_ac_power"] == pytest.approx(6.0)
    assert any(w["code"] == "ac_clipping" for w in result["warnings"])


def test_more_modules_produce_more_energy(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path)
    small = _out(_simulate(client, project, ds, mod, inv, modules_count=5))["annual_ac_energy"]
    large = _out(_simulate(client, project, ds, mod, inv, modules_count=10))["annual_ac_energy"]
    assert small < large


def test_inverter_without_efficiency_is_not_simulated(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path, inverter=TEST_INVERTER)
    result = _simulate(client, project, ds, mod, inv)
    assert result["status"] == "not_computable" and result["outputs"] == []
    assert result["errors"][0]["code"] == "missing_inverter_efficiency"


def test_max_efficiency_is_used_with_explicit_assumption(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path, inverter={**TEST_INVERTER, "max_efficiency": {"value": 97.6, "unit": "%"}})
    result = _simulate(client, project, ds, mod, inv)
    assert {a["code"] for a in result["assumptions"]} >= {"max_efficiency_used"}


def test_weighted_efficiency_without_basis_is_flagged(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path,
                          inverter={**TEST_INVERTER, "weighted_efficiency": {"value": 96, "unit": "%"}})
    assert "efficiency_basis_unknown" in {a["code"] for a in _simulate(client, project, ds, mod, inv)["assumptions"]}


def test_efficiency_above_hundred_percent_is_rejected(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path, inverter={**TEST_INVERTER, "max_efficiency": {"value": 120, "unit": "%"}})
    assert _simulate(client, project, ds, mod, inv)["errors"][0]["code"] == "invalid_inverter_efficiency"


def test_sources_are_mandatory_and_equipment_must_match(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path)
    codes = {e["code"] for e in _simulate(client, project, ds, mod, inv, albedo_source=" ", losses_source="")["errors"]}
    assert codes == {"missing_source"}
    swapped = _simulate(client, project, ds, inv, mod)
    assert {e["code"] for e in swapped["errors"]} == {"wrong_category"}
    incomplete = _equipment(client, "pv_module", {k: v for k, v in TEST_MODULE.items() if k != "temp_coeff_voc"}, "Inc")
    assert _simulate(client, project, ds, incomplete, inv)["errors"][0]["code"] == "incomplete_equipment"


def test_weather_of_another_project_is_refused(client, project, tmp_path):
    ds, mod, inv = _setup(client, project, tmp_path)
    other = client.ok("project.create", name="Otro", client={"name": "C"})
    result = client.ok("calc.pv_simulation", project_id=other["project_id"], weather_id=ds["weather_id"],
                       module_id=mod, inverter_id=inv, **SIM)
    assert result["errors"][0]["code"] == "weather_from_other_project"


def test_historical_series_simulates_its_own_period(client, project, tmp_path):
    frame = clear_sky_year(2024).iloc[24 * 58: 24 * 60]
    ds = _import_csv(client, project, write_csv(tmp_path / "h.csv", frame))["data"]
    mod = _equipment(client, "pv_module", TEST_MODULE, "Mod")
    inv = _equipment(client, "inverter", INVERTER_SIM, "Inv")
    out = _out(_simulate(client, project, ds, mod, inv))
    assert out["simulated_hours"] == 48 and out["period_ac_energy"] > 0
    assert "annual_ac_energy" not in out and "ac_energy_month_01" not in out
    assert not any(a["code"] == "nominal_year" for a in _simulate(client, project, ds, mod, inv)["assumptions"])


def test_night_only_series_has_no_performance_ratio(client, project, tmp_path):
    frame = clear_sky_year(2024).iloc[:48].assign(ghi=0.0, dni=0.0, dhi=0.0)
    ds = _import_csv(client, project, write_csv(tmp_path / "n.csv", frame))["data"]
    mod = _equipment(client, "pv_module", TEST_MODULE, "Mod")
    inv = _equipment(client, "inverter", INVERTER_SIM, "Inv")
    result = _simulate(client, project, ds, mod, inv)
    assert _out(result)["period_ac_energy"] == 0 and "performance_ratio" not in _out(result)
    assert any(w["code"] == "no_irradiance" for w in result["warnings"])
