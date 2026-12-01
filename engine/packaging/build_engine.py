"""Build the self-contained engine for the Windows installer (RNF-13) and smoke-test it.

    .venv\\Scripts\\python.exe engine\\packaging\\build_engine.py

Output: app/src-tauri/engine-dist/ases-engine/ (onedir; bundled by Tauri as the `engine` resource).
Onedir is used instead of onefile: onefile unpacks to a temp folder on every start, which slows the
first response (RNF-01) and leaves temp files behind if the process is killed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
DIST = ROOT / "app" / "src-tauri" / "engine-dist"
WORK = ENGINE / "build" / "pyinstaller"
NAME = "ases-engine"


def build() -> Path:
    shutil.rmtree(DIST / NAME, ignore_errors=True)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir", "--console",
        "--name", NAME,
        "--distpath", str(DIST),
        "--workpath", str(WORK),
        "--specpath", str(WORK),
        "--paths", str(ENGINE / "src"),
        # Package data the engine reads at run time.
        "--collect-data", "ases_engine",          # contract schemas, migrations, survey catalog
        "--collect-submodules", "ases_engine",
        "--collect-data", "pint",                 # unit definitions (default_en.txt)
        "--collect-data", "jsonschema_specifications",
        "--collect-data", "tzdata",               # IANA zones: Windows has no system tz database
        str(ENGINE / "packaging" / "entry.py"),
    ]
    # --collect-data resolves packages inside PyInstaller's own process: engine/src must be importable there.
    env = dict(os.environ, PYTHONPATH=str(ENGINE / "src"))
    subprocess.run(cmd, check=True, cwd=ENGINE, env=env)
    exe = DIST / NAME / f"{NAME}.exe"
    if not exe.is_file():
        raise SystemExit(f"build did not produce {exe}")
    bundled = DIST / NAME / "_internal" / "ases_engine"
    for rel in ("migrations/0001_initial.sql", "contracts/v1/commands.schema.json", "rules/survey_catalog.json"):
        if not (bundled / rel).is_file():
            raise SystemExit(f"package data missing from the build: {rel}")
    return exe


def smoke_test(exe: Path) -> dict:
    """Run the packaged engine on a throw-away workspace through the real JSON Lines interface."""
    requests = [
        {"command": "project.create", "params": {"name": "Prueba de empaquetado", "client": {"name": "C"}}},
        {"command": "survey.catalog", "params": {}},
        {"command": "measurement.record", "params": {"parameter": "service.frequency", "value": 60, "unit": "Hz",
                                                     "provenance": "estimated"}},
        {"command": "calc.diagnosis", "params": {}},
        {"command": "profile.import_csv", "params": {"timezone": "America/Santo_Domingo", "resolution_minutes": 60,
                                                     "quantity": "power", "unit": "kW",
                                                     "timestamp_convention": "interval_start",
                                                     "provenance": "measured"}},
        # Lazily imported modules (pandas, pvlib) must also be in the build: run a whole simulation. TEST DATA only.
        {"command": "catalog.add", "save": "module", "params": {
            "category": "pv_module", "manufacturer": "Prueba", "model": "M", "source": "Datos de prueba", "params": {
                "pmax": {"value": 500, "unit": "W"}, "voc": {"value": 50, "unit": "V"}, "vmp": {"value": 42, "unit": "V"},
                "isc": {"value": 12, "unit": "A"}, "imp": {"value": 11.9, "unit": "A"},
                "temp_coeff_voc": {"value": -0.25, "unit": "%/°C"}, "temp_coeff_pmax": {"value": -0.3, "unit": "%/°C"},
                "length": {"value": 2, "unit": "m"}, "width": {"value": 1, "unit": "m"},
                "max_system_voltage": {"value": 1500, "unit": "V"}}}},
        {"command": "catalog.add", "save": "inverter", "params": {
            "category": "inverter", "manufacturer": "Prueba", "model": "I", "source": "Datos de prueba", "params": {
                "type": {"value": "grid_tie"}, "phases": {"value": "single_phase"},
                "ac_nominal_power": {"value": 3, "unit": "kW"}, "ac_voltage": {"value": 240, "unit": "V"},
                "frequency": {"value": 60, "unit": "Hz"}, "max_dc_voltage": {"value": 600, "unit": "V"},
                "mppt_min_voltage": {"value": 100, "unit": "V"}, "mppt_max_voltage": {"value": 500, "unit": "V"},
                "start_voltage": {"value": 120, "unit": "V"}, "mppt_count": {"value": 1},
                "max_input_current_per_mppt": {"value": 15, "unit": "A"},
                "max_short_circuit_current_per_mppt": {"value": 20, "unit": "A"},
                "weighted_efficiency": {"value": 96, "unit": "%"}}}},
        {"command": "weather.import", "save": "weather", "params": {
            "file_format": "csv", "kind": "historical", "source_description": "Datos sintéticos de prueba",
            "provenance": "documentary", "latitude_deg": 18.47, "longitude_deg": -69.9, "elevation_m": 14,
            "timezone": "America/Santo_Domingo", "timestamp_convention": "interval_start"}},
        {"command": "calc.pv_simulation", "params": {
            "weather_id": "$weather", "module_id": "$module", "inverter_id": "$inverter", "modules_count": 6,
            "tilt_deg": 15, "azimuth_deg": 180, "orientation_provenance": "estimated", "albedo": 0.2,
            "albedo_source": "Prueba", "mounting": "open_rack_glass_glass", "system_losses_percent": 10,
            "losses_source": "Prueba"}},
    ]
    saved: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / "perfil.csv"
        csv_path.write_text("timestamp,value\n2026-11-01T00:00,1.5\n2026-11-01T01:00,2.0\n", encoding="utf-8")
        requests[4]["params"]["source_path"] = str(csv_path)
        weather_path = Path(tmp) / "clima.csv"
        ghi = [0] * 6 + [50, 200, 400, 600, 750, 850, 880, 850, 750, 600, 400, 200, 50] + [0] * 5
        weather_path.write_text("timestamp,ghi,dni,dhi,temp_air,wind_speed\n" + "".join(
            f"2026-03-{1 + h // 24:02d}T{h % 24:02d}:00,{ghi[h % 24]},{ghi[h % 24] * 0.8:.0f},{ghi[h % 24] * 0.2:.0f},27,2\n"
            for h in range(48)), encoding="utf-8")
        requests[7]["params"]["source_path"] = str(weather_path)
        start = time.perf_counter()
        proc = subprocess.Popen([str(exe), "--workspace", str(Path(tmp) / "ws")],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin and proc.stdout
        responses = []
        project_id = None
        for i, req in enumerate(requests, start=1):
            params = {k: saved[v[1:]] if isinstance(v, str) and v.startswith("$") else v
                      for k, v in req["params"].items()}
            if project_id and req["command"] not in ("survey.catalog", "catalog.add"):
                params["project_id"] = project_id
            line = json.dumps({"contract_version": "1.0", "request_id": str(i), "command": req["command"],
                               "params": params})
            proc.stdin.write((line + "\n").encode("utf-8"))
            proc.stdin.flush()
            response = json.loads(proc.stdout.readline().decode("utf-8"))
            if i == 1:
                first_response_s = time.perf_counter() - start
                project_id = response["data"]["project_id"]
            if response["status"] != "ok":
                proc.kill()
                proc.wait(timeout=30)
                raise SystemExit(f"{req['command']} failed: {response}")
            if "save" in req:
                saved[req["save"]] = response["data"].get("equipment_id") or response["data"]["weather_id"]
            responses.append(response)
        proc.stdin.close()
        proc.wait(timeout=30)
        # The profile import resolved an IANA zone, so tzdata is bundled; check the UTC conversion too.
        if responses[4]["data"]["first_interval_start_utc"] != "2026-11-01T04:00:00+00:00":
            raise SystemExit(f"time zone conversion wrong: {responses[4]['data']}")
        sim = responses[-1]["data"]
        energy = {o["name"]: o["value"] for o in sim["outputs"]}.get("period_ac_energy", 0)
        if sim["status"] != "preliminary" or not energy > 0:
            raise SystemExit(f"packaged simulation failed: {sim['status']} {sim['errors']}")
    size = sum(f.stat().st_size for f in (DIST / NAME).rglob("*") if f.is_file())
    return {"first_response_s": round(first_response_s, 2), "size_mb": round(size / 1e6, 1),
            "commands_ok": [r["request_id"] for r in responses]}


if __name__ == "__main__":
    exe = build()
    print(json.dumps(smoke_test(exe), indent=2))
