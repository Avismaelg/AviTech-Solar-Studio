"""RF-05 — Load profiles: estimated typical day and measured CSV import."""

from __future__ import annotations

import pytest

from ases_engine import profiles as profiles_module
from ases_engine.contract import validate_calc_result


def _load(client, pid, **kw):
    params = dict(project_id=pid, name="Carga", power_w=1000, quantity=1, hours_per_day=3,
                  utilization_factor=1.0, provenance="measured")
    params.update(kw)
    return client.ok("load.add", **params)


def _hourly(result):
    return [o["value"] for o in result["outputs"] if o["name"].startswith("hourly_energy_h")]


def _out(result):
    return {o["name"]: o["value"] for o in result["outputs"]}


# --- estimated profile ------------------------------------------------------------------------------

def test_profile_integrates_the_expected_total(client, project):
    """ERS RF-05: 2 × 1 kW × 3 h = 6 kWh and the hourly profile integrates the same total."""
    pid = project["project_id"]
    a = _load(client, pid, name="Carga 1")
    b = _load(client, pid, name="Carga 2")
    client.ok("load.set_schedule", load_id=a["load_id"], windows=[{"from": "18:00", "to": "21:00"}])
    client.ok("load.set_schedule", load_id=b["load_id"], windows=[{"from": "07:30", "to": "09:00"},
                                                                   {"from": "19:00", "to": "20:30"}])
    result = client.ok("calc.estimated_profile", project_id=pid)
    validate_calc_result(result)
    hourly = _hourly(result)
    assert len(hourly) == 24
    assert sum(hourly) == pytest.approx(6.0)
    assert _out(result)["daily_energy"] == pytest.approx(6.0)
    assert hourly[7] == pytest.approx(0.5) and hourly[8] == pytest.approx(1.0)
    assert hourly[18] == pytest.approx(1.0) and hourly[19] == pytest.approx(2.0) and hourly[20] == pytest.approx(1.5)
    assert _out(result)["peak_hourly_average_power"] == pytest.approx(2.0)
    assert result["status"] == "preliminary"  # an estimate is never "valid"


def test_profile_matches_inventory_energy_with_factors(client, project):
    pid = project["project_id"]
    fridge = _load(client, pid, name="Nevera", power_w=150, hours_per_day=24, utilization_factor=0.4)
    client.ok("load.set_schedule", load_id=fridge["load_id"], windows=[{"from": "00:00", "to": "24:00"}])
    profile = client.ok("calc.estimated_profile", project_id=pid)
    energy = client.ok("calc.load_energy", project_id=pid)
    assert _out(profile)["daily_energy"] == pytest.approx(_out(energy)["daily_energy"]) == pytest.approx(1.44)
    assert all(v == pytest.approx(0.06) for v in _hourly(profile))


def test_window_crossing_midnight(client, project):
    pid = project["project_id"]
    ac = _load(client, pid, name="Aire", power_w=1200, hours_per_day=4)
    client.ok("load.set_schedule", load_id=ac["load_id"], windows=[{"from": "22:00", "to": "02:00"}])
    hourly = _hourly(client.ok("calc.estimated_profile", project_id=pid))
    assert [round(hourly[h], 9) for h in (22, 23, 0, 1)] == [1.2, 1.2, 1.2, 1.2]
    assert sum(hourly) == pytest.approx(4.8)


def test_fractional_hours_are_distributed_exactly(client, project):
    pid = project["project_id"]
    shower = _load(client, pid, name="Ducha", power_w=4500, hours_per_day=0.5)
    client.ok("load.set_schedule", load_id=shower["load_id"], windows=[{"from": "06:45", "to": "07:15"}])
    hourly = _hourly(client.ok("calc.estimated_profile", project_id=pid))
    assert hourly[6] == pytest.approx(1.125) and hourly[7] == pytest.approx(1.125)


def test_load_without_schedule_is_not_invented(client, project):
    pid = project["project_id"]
    a = _load(client, pid, name="Con horario")
    _load(client, pid, name="Sin horario")
    client.ok("load.set_schedule", load_id=a["load_id"], windows=[{"from": "18:00", "to": "21:00"}])
    result = client.ok("calc.estimated_profile", project_id=pid)
    assert result["status"] == "not_computable" and result["outputs"] == []
    assert [e["code"] for e in result["errors"]] == ["missing_schedule"]


def test_no_loads_is_not_computable(client, project):
    result = client.ok("calc.estimated_profile", project_id=project["project_id"])
    assert result["status"] == "not_computable" and result["errors"][0]["code"] == "no_loads"


@pytest.mark.parametrize(
    ("windows", "why"),
    [
        ([{"from": "18:00", "to": "20:00"}], "2 h for a 3 h load"),
        ([{"from": "18:00", "to": "21:00"}, {"from": "20:00", "to": "20:00"}], "zero-length window"),
        ([{"from": "18:00", "to": "20:00"}, {"from": "19:00", "to": "20:00"}], "overlap"),
        ([{"from": "25:00", "to": "04:00"}], "bad hour"),
        ([{"from": "18:70", "to": "21:00"}], "bad minute"),
    ],
)
def test_invalid_schedules_are_rejected(client, project, windows, why):
    load = _load(client, project["project_id"])
    client.fail("load.set_schedule", "invalid_schedule", load_id=load["load_id"], windows=windows)
    assert client.ok("load.list", project_id=project["project_id"])["loads"][0]["operating_windows"] is None, why


def test_schedule_is_copied_when_duplicating(client, project):
    load = _load(client, project["project_id"])
    client.ok("load.set_schedule", load_id=load["load_id"], windows=[{"from": "18:00", "to": "21:00"}])
    dup = client.ok("project.duplicate", project_id=project["project_id"])
    assert client.ok("load.list", project_id=dup["project_id"])["loads"][0]["operating_windows"] == [
        {"from": "18:00", "to": "21:00"}]


# --- measured CSV import ----------------------------------------------------------------------------

def _csv(tmp_path, rows, name="perfil.csv", header="timestamp,value"):
    path = tmp_path / name
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def _import(client, pid, path, **kw):
    params = dict(project_id=pid, source_path=str(path), timezone="America/Santo_Domingo", resolution_minutes=60,
                  quantity="power", unit="kW", timestamp_convention="interval_start", provenance="measured")
    params.update(kw)
    return client.call("profile.import_csv", **params)


def test_import_hourly_power_profile(client, project, tmp_path):
    rows = [f"2026-11-01T{h:02d}:00,{v}" for h, v in enumerate([0.5] * 18 + [2.0] * 4 + [0.5] * 2)]
    response = _import(client, project["project_id"], _csv(tmp_path, rows))
    assert response["status"] == "ok" and response["warnings"] == []
    s = response["data"]
    assert s["interval_count"] == 24
    assert s["first_interval_start_utc"] == "2026-11-01T04:00:00+00:00"  # UTC−4, no DST
    assert s["total_energy_kwh"] == pytest.approx(20 * 0.5 + 4 * 2.0)
    assert s["covered_days"] == 1
    assert s["peak_interval_average_power_kw"] == 2.0


def test_import_energy_in_wh_at_15_minutes_with_interval_end(client, project, tmp_path):
    rows = ["2026-11-01T00:15,250", "2026-11-01T00:30,250", "2026-11-01T00:45,500", "2026-11-01T01:00,0"]
    s = _import(client, project["project_id"], _csv(tmp_path, rows), resolution_minutes=15, quantity="energy",
                unit="Wh", timestamp_convention="interval_end")["data"]
    assert s["first_interval_start_utc"] == "2026-11-01T04:00:00+00:00"
    assert s["total_energy_kwh"] == pytest.approx(1.0)
    assert s["peak_interval_average_power_kw"] == pytest.approx(2.0)  # 0.5 kWh in 15 min


def test_gaps_are_reported_not_filled(client, project, tmp_path):
    rows = ["2026-11-01T00:00,1", "2026-11-01T01:00,1", "2026-11-01T04:00,1"]
    response = _import(client, project["project_id"], _csv(tmp_path, rows))
    assert [w["code"] for w in response["warnings"]] == ["profile_gap"]
    s = response["data"]
    assert s["interval_count"] == 3 and s["total_energy_kwh"] == 3
    assert s["gaps"][0]["missing_intervals"] == 2


def test_dst_ambiguous_and_nonexistent_local_times_are_rejected(client, project, tmp_path):
    pid = project["project_id"]
    nonexistent = _csv(tmp_path, ["2026-03-08T02:00,1"], name="a.csv")
    assert _import(client, pid, nonexistent, timezone="America/New_York")["error"]["code"] == "invalid_file"
    ambiguous = _csv(tmp_path, ["2026-11-01T01:00,1"], name="b.csv")
    assert _import(client, pid, ambiguous, timezone="America/New_York")["error"]["code"] == "invalid_file"
    explicit = _csv(tmp_path, ["2026-11-01T01:00-04:00,1", "2026-11-01T01:00-05:00,1"], name="c.csv")
    assert _import(client, pid, explicit, timezone="America/New_York")["status"] == "ok"


@pytest.mark.parametrize(
    ("rows", "header", "kw"),
    [
        (["2026-11-01T00:00,1", "2026-11-01T00:00,2"], "timestamp,value", {}),       # duplicate
        (["2026-11-01T00:30,1"], "timestamp,value", {}),                             # misaligned
        (["2026-11-01T00:00,-1"], "timestamp,value", {}),                            # negative
        (["2026-11-01T00:00,\"1,5\""], "timestamp,value", {}),                       # decimal comma
        (["ayer,1"], "timestamp,value", {}),                                          # bad timestamp
        (["2026-11-01T00:00,1"], "fecha,kw", {}),                                     # header
        (["2026-11-01T00:00,1,3"], "timestamp,value", {}),                           # extra column
        ([], "timestamp,value", {}),                                                  # empty
    ],
)
def test_invalid_profile_files_save_nothing(client, project, tmp_path, rows, header, kw):
    pid = project["project_id"]
    response = _import(client, pid, _csv(tmp_path, rows, header=header), **kw)
    assert response["status"] == "error" and response["error"]["code"] == "invalid_file"
    assert client.ok("profile.list", project_id=pid)["profiles"] == []


def test_invalid_import_parameters(client, project, tmp_path):
    pid = project["project_id"]
    path = _csv(tmp_path, ["2026-11-01T00:00,1"])
    assert _import(client, pid, path, timezone="Caribe/Inventado")["error"]["code"] == "invalid_params"
    assert _import(client, pid, path, unit="kWh")["error"]["code"] == "invalid_unit"  # energy unit for power
    assert _import(client, pid, path, resolution_minutes=7)["error"]["code"] == "invalid_params"


def test_import_size_limit(client, project, tmp_path, monkeypatch):
    monkeypatch.setattr(profiles_module, "MAX_PROFILE_CSV_BYTES", 10)
    response = _import(client, project["project_id"], _csv(tmp_path, ["2026-11-01T00:00,1"]))
    assert response["error"]["code"] == "invalid_file"


def test_profiles_persist_and_list(client, project, tmp_path):
    _import(client, project["project_id"], _csv(tmp_path, ["2026-11-01T00:00,1"]), name="Registrador tablero")
    reopened = client.reopen()
    try:
        listed = reopened.ok("profile.list", project_id=project["project_id"])["profiles"]
        assert [p["name"] for p in listed] == ["Registrador tablero"]
        assert len(listed[0]["source_sha256"]) == 64
    finally:
        reopened.close()
