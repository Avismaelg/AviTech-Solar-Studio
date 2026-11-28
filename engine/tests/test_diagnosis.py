"""RF-06 — Installation diagnosis."""

from __future__ import annotations

import json

from ases_engine.contract import validate_calc_result

MEASURED = dict(provenance="measured", measured_at="2026-11-20T10:00:00-04:00", method="multímetro en tablero",
                instrument="Instrumento de prueba", operator="Técnico 1")


def _rec(client, pid, parameter, value, unit, **kw):
    return client.ok("measurement.record", project_id=pid, parameter=parameter, value=value, unit=unit, **{**MEASURED, **kw})


def _diag(client, pid):
    result = client.ok("calc.diagnosis", project_id=pid)
    validate_calc_result(result)
    return result


def _by_code(result):
    out: dict[str, list[dict]] = {}
    for f in result["findings"]:
        out.setdefault(f["code"], []).append(f)
    return out


def _out(result):
    return {o["name"]: o["value"] for o in result["outputs"]}


def test_unverified_grounding_blocks_electrical_approval(client, project):
    result = _diag(client, project["project_id"])
    blocking = _by_code(result)["grounding_unverified"]
    assert blocking[0]["severity"] == "blocking" and blocking[0]["evidence_request"] is True
    assert _out(result)["electrical_approval_blocked"] is True


def test_estimated_or_unknown_grounding_still_blocks(client, project):
    pid = project["project_id"]
    client.ok("measurement.record", project_id=pid, parameter="grounding.resistance", value=5.0, unit="ohm",
              provenance="estimated")
    client.ok("measurement.record", project_id=pid, parameter="grounding.inspection", provenance="unknown",
              unknown_reason="varilla no accesible")
    result = _diag(client, pid)
    assert "grounding_unverified" in _by_code(result)
    assert "unknown_value" in _by_code(result)


def test_documentary_grounding_needs_available_evidence(client, project, pdf_file):
    pid = project["project_id"]
    client.ok("measurement.record", project_id=pid, parameter="grounding.inspection",
              value_text="certificado de puesta a tierra", provenance="documentary")
    assert "grounding_unverified" in _by_code(_diag(client, pid))
    ev = client.ok("evidence.add", project_id=pid, source_path=str(pdf_file), kind="document")
    client.ok("measurement.record", project_id=pid, parameter="grounding.inspection",
              value_text="certificado de puesta a tierra", provenance="documentary", evidence_id=ev["evidence_id"])
    codes = _by_code(_diag(client, pid))
    assert "grounding_unverified" not in codes
    assert codes["grounding_value_not_assessed"][0]["severity"] == "info"


def test_measured_grounding_unblocks_but_value_is_not_judged(client, project):
    pid = project["project_id"]
    _rec(client, pid, "grounding.resistance", 4.2, "ohm")
    result = _diag(client, pid)
    assert "grounding_unverified" not in _by_code(result)
    assert _out(result)["electrical_approval_blocked"] is False
    assert "grounding_value_not_assessed" in _by_code(result)


def test_phase_difference_requests_review_not_conclusive(client, project):
    pid = project["project_id"]
    for v in (121.0, 120.0):
        _rec(client, pid, "service.voltage.l1_n", v, "V")
    for v in (114.0, 115.0):
        _rec(client, pid, "service.voltage.l2_n", v, "V")
    f = _by_code(_diag(client, pid))["phase_voltage_difference"][0]
    assert f["severity"] == "warning"  # never blocking, never a diagnosis
    assert f["evidence_request"] is True
    assert "no es un diagnóstico concluyente" in f["message"]
    assert f["details"]["spread_v"] == 7.0
    assert f["details"]["readings_v"] == {"L1": [121.0, 120.0], "L2": [114.0, 115.0]}


def test_units_are_converted_before_comparing(client, project):
    pid = project["project_id"]
    _rec(client, pid, "service.voltage.l1_n", 0.12, "kV")
    _rec(client, pid, "service.voltage.l2_n", 120.0, "V")
    assert "phase_voltage_difference" not in _by_code(_diag(client, pid))


def test_single_reading_asks_for_more(client, project):
    pid = project["project_id"]
    _rec(client, pid, "service.voltage.l1_n", 120.0, "V")
    single = _by_code(_diag(client, pid))["single_reading"]
    assert single[0]["details"]["phase"] == "L1" and single[0]["evidence_request"] is True


def test_missing_voltage_is_requested(client, project):
    assert _by_code(_diag(client, project["project_id"]))["missing_service_voltage"][0]["evidence_request"] is True


def test_wrong_dimension_is_rejected_at_entry_and_flagged_if_present(client, project):
    pid = project["project_id"]
    client.fail("measurement.record", "invalid_measurement", project_id=pid, parameter="service.voltage.l1_n",
                value=10.0, unit="A", **MEASURED)
    # Defence in depth: a reading stored before the catalog existed is still flagged by the diagnosis.
    import uuid
    mid = str(uuid.uuid4())
    conn = client.engine.conn
    conn.execute("INSERT INTO measurements VALUES (?, ?, 'service.voltage.l1_n', '2026-01-01')", (mid, pid))
    conn.execute("INSERT INTO measurement_versions (measurement_id, version, value_num, unit, provenance, recorded_at)"
                 " VALUES (?, 1, 10.0, 'A', 'estimated', '2026-01-01')", (mid,))
    assert "unit_mismatch" in _by_code(_diag(client, pid))


def test_current_above_breaker_rating_is_incoherent(client, project):
    pid = project["project_id"]
    client.ok("measurement.record", project_id=pid, parameter="main_breaker.rating", value=60.0, unit="A",
              provenance="documentary")
    _rec(client, pid, "service.current.l1", 72.0, "A")
    _rec(client, pid, "service.current.l2", 40.0, "A")
    found = _by_code(_diag(client, pid))["current_exceeds_breaker_rating"]
    assert len(found) == 1 and found[0]["details"]["current_a"] == 72.0


def test_missing_and_inconsistent_breaker_rating(client, project):
    pid = project["project_id"]
    _rec(client, pid, "service.current.l1", 30.0, "A")
    assert "missing_breaker_rating" in _by_code(_diag(client, pid))
    client.ok("measurement.record", project_id=pid, parameter="main_breaker.rating", value=60.0, unit="A", provenance="documentary")
    client.ok("measurement.record", project_id=pid, parameter="main_breaker.rating", value=70.0, unit="A", provenance="documentary")
    assert "inconsistent_breaker_rating" in _by_code(_diag(client, pid))


def test_unavailable_evidence_is_a_finding(client, project, png_file):
    from ases_engine import evidence as evidence_module

    pid = project["project_id"]
    ev = client.ok("evidence.add", project_id=pid, source_path=str(png_file), kind="photo")
    _rec(client, pid, "grounding.resistance", 4.2, "ohm", evidence_id=ev["evidence_id"])
    row = client.engine.conn.execute("SELECT stored_relpath FROM evidence WHERE id = ?", (ev["evidence_id"],)).fetchone()
    (evidence_module.store_dir(client.workspace) / row["stored_relpath"]).unlink()
    assert "evidence_unavailable" in _by_code(_diag(client, pid))


def test_diagnosis_is_always_preliminary_and_findings_are_persisted(client, project):
    pid = project["project_id"]
    first = _diag(client, pid)
    assert first["status"] == "preliminary"
    assert [a["code"] for a in first["assumptions"]] == ["rules_not_reviewed"]
    second = _diag(client, pid)
    rows = client.engine.conn.execute(
        "SELECT run_id, status, details_json FROM findings WHERE project_id = ?", (pid,)
    ).fetchall()
    assert {r["status"] for r in rows if r["run_id"] == first["run_id"]} == {"superseded"}
    assert {r["status"] for r in rows if r["run_id"] == second["run_id"]} == {"open"}
    assert all(isinstance(json.loads(r["details_json"]), dict) for r in rows)
