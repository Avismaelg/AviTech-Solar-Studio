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
    ]
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / "perfil.csv"
        csv_path.write_text("timestamp,value\n2026-11-01T00:00,1.5\n2026-11-01T01:00,2.0\n", encoding="utf-8")
        requests[-1]["params"]["source_path"] = str(csv_path)
        start = time.perf_counter()
        proc = subprocess.Popen([str(exe), "--workspace", str(Path(tmp) / "ws")],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin and proc.stdout
        responses = []
        project_id = None
        for i, req in enumerate(requests, start=1):
            params = dict(req["params"])
            if project_id and req["command"] != "survey.catalog":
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
                raise SystemExit(f"{req['command']} failed: {response}")
            responses.append(response)
        proc.stdin.close()
        proc.wait(timeout=30)
        # The profile import resolved an IANA zone, so tzdata is bundled; check the UTC conversion too.
        if responses[-1]["data"]["first_interval_start_utc"] != "2026-11-01T04:00:00+00:00":
            raise SystemExit(f"time zone conversion wrong: {responses[-1]['data']}")
    size = sum(f.stat().st_size for f in (DIST / NAME).rglob("*") if f.is_file())
    return {"first_response_s": round(first_response_s, 2), "size_mb": round(size / 1e6, 1),
            "commands_ok": [r["request_id"] for r in responses]}


if __name__ == "__main__":
    exe = build()
    print(json.dumps(smoke_test(exe), indent=2))
