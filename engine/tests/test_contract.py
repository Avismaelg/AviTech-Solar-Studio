"""RI-04 — Versioned contract: invalid contracts are rejected; responses always match the schema."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from ases_engine import contract
from ases_engine.contract import validate_response
from ases_engine.engine import HANDLERS


def test_every_command_in_schema_has_a_handler_and_vice_versa():
    assert sorted(HANDLERS) == contract.command_names()


def test_unsupported_contract_version_is_rejected(client):
    response = client.engine.handle({"contract_version": "2.0", "request_id": "x", "command": "project.list", "params": {}})
    assert response["status"] == "error"
    assert response["error"]["code"] == "unsupported_contract_version"
    assert validate_response(response) == []


def test_missing_envelope_field_is_rejected(client):
    response = client.engine.handle({"contract_version": "1.0", "command": "project.list", "params": {}})
    assert response["error"]["code"] == "invalid_request"
    assert response["request_id"] is None


def test_unknown_command_is_rejected(client):
    client.fail("project.explode", "unknown_command")


def test_unexpected_param_is_rejected(client):
    err = client.fail("project.create", "invalid_params", name="A", client={"name": "B"}, color="rojo")
    assert err["details"]["violations"]


def test_wrong_type_is_rejected(client, project):
    client.fail("load.add", "invalid_params", project_id=project["project_id"], name="Nevera",
                power_w="150", quantity=1, hours_per_day=24, provenance="documentary")


def test_non_json_and_nan_are_rejected(client):
    for line in ("{no es json", '{"contract_version":"1.0","request_id":"a","command":"load.add","params":{"power_w":NaN}}'):
        response = json.loads(client.engine.handle_line(line))
        assert response["status"] == "error"
        assert response["error"]["code"] == "invalid_json"
        assert validate_response(response) == []


def test_non_object_request_is_rejected(client):
    response = json.loads(client.engine.handle_line("[1, 2, 3]"))
    assert response["error"]["code"] == "invalid_request"


def test_sidecar_speaks_json_lines(tmp_path: Path):
    """End-to-end through the real process boundary used by the Tauri shell."""
    engine_src = Path(__file__).resolve().parents[1] / "src"
    requests = [
        {"contract_version": "1.0", "request_id": "1", "command": "project.create",
         "params": {"name": "Casa Ñame", "client": {"name": "Cliente"}}},
        {"contract_version": "1.0", "request_id": "2", "command": "project.list", "params": {}},
    ]
    stdin = "\n".join(json.dumps(r, ensure_ascii=False) for r in requests) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "ases_engine", "--workspace", str(tmp_path / "ws")],
        input=stdin.encode("utf-8"), capture_output=True, timeout=60,
        env={"PYTHONPATH": str(engine_src), "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")},
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    lines = proc.stdout.decode("utf-8").splitlines()
    assert len(lines) == 2
    first, second = (json.loads(line) for line in lines)
    assert [first["request_id"], second["request_id"]] == ["1", "2"]
    assert first["status"] == "ok" and first["data"]["name"] == "Casa Ñame"
    assert [p["name"] for p in second["data"]["projects"]] == ["Casa Ñame"]
