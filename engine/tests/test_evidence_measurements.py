"""RF-03 / RNF-05 — Evidence and provenance."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from ases_engine import evidence as evidence_module

MEASURED = dict(provenance="measured", measured_at="2026-11-20T10:00:00-04:00", method="multímetro en tablero",
                instrument="Fluke 117", operator="Técnico 1")


def _stored(client, item) -> Path:
    row = client.engine.conn.execute("SELECT stored_relpath FROM evidence WHERE id = ?", (item["evidence_id"],)).fetchone()
    return evidence_module.store_dir(client.workspace) / row["stored_relpath"]


def test_evidence_png_and_pdf_accepted_with_checksum(client, project, png_file, pdf_file):
    import hashlib

    pid = project["project_id"]
    photo = client.ok("evidence.add", project_id=pid, source_path=str(png_file), kind="photo")
    invoice = client.ok("evidence.add", project_id=pid, source_path=str(pdf_file), kind="invoice")
    assert photo["media_type"] == "image/png" and invoice["media_type"] == "application/pdf"
    assert photo["sha256"] == hashlib.sha256(png_file.read_bytes()).hexdigest()
    assert photo["availability"] == "available"
    assert _stored(client, photo).read_bytes() == png_file.read_bytes()


def test_same_content_is_stored_once(client, project, png_file, tmp_path):
    copy = tmp_path / "otra.png"
    copy.write_bytes(png_file.read_bytes())
    a = client.ok("evidence.add", project_id=project["project_id"], source_path=str(png_file), kind="photo")
    b = client.ok("evidence.add", project_id=project["project_id"], source_path=str(copy), kind="photo")
    assert a["evidence_id"] != b["evidence_id"]
    assert _stored(client, a) == _stored(client, b)


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("programa.png", b"MZ\x90\x00 ejecutable disfrazado", "contenido"),
        ("foto.exe", b"\x89PNG\r\n\x1a\n....", "extensión no admitida"),
        ("foto.pdf", b"\x89PNG\r\n\x1a\n....", "extensión distinta del contenido"),
        ("vacia.png", b"", "vacío"),
    ],
)
def test_invalid_files_are_rejected_and_project_untouched(client, project, tmp_path, name, content, reason):
    bad = tmp_path / name
    bad.write_bytes(content)
    client.fail("evidence.add", "invalid_file", project_id=project["project_id"], source_path=str(bad), kind="photo")
    assert client.ok("evidence.list", project_id=project["project_id"])["evidence"] == []
    leftovers = list(evidence_module.store_dir(client.workspace).rglob("*")) if evidence_module.store_dir(client.workspace).exists() else []
    assert [p for p in leftovers if p.is_file()] == [], reason


def test_relative_and_missing_paths_are_rejected(client, project, tmp_path):
    client.fail("evidence.add", "invalid_file", project_id=project["project_id"], source_path="foto.png", kind="photo")
    client.fail("evidence.add", "invalid_file", project_id=project["project_id"],
                source_path=str(tmp_path / "no-existe.png"), kind="photo")


def test_oversized_file_is_rejected(client, project, tmp_path, monkeypatch):
    monkeypatch.setattr(evidence_module, "MAX_EVIDENCE_BYTES", 10)
    big = tmp_path / "grande.pdf"
    big.write_bytes(b"%PDF-" + b"x" * 100)
    client.fail("evidence.add", "invalid_file", project_id=project["project_id"], source_path=str(big), kind="plan")


def test_editing_a_measurement_keeps_the_previous_value(client, project):
    m = client.ok("measurement.record", project_id=project["project_id"], parameter="service.voltage",
                  value=118.0, unit="V", **MEASURED)
    corrected = client.ok("measurement.correct", measurement_id=m["measurement_id"], value=120.5,
                          change_reason="error de transcripción")
    assert corrected["current"]["value"] == 120.5
    assert corrected["version_count"] == 2
    versions = client.ok("measurement.history", measurement_id=m["measurement_id"])["versions"]
    assert [v["value"] for v in versions] == [118.0, 120.5]
    assert versions[1]["change_reason"] == "error de transcripción"
    assert versions[1]["instrument"] == "Fluke 117"  # unchanged fields carried over


def test_measurement_versions_cannot_be_overwritten_in_the_database(client, project):
    client.ok("measurement.record", project_id=project["project_id"], parameter="service.voltage",
              value=118.0, unit="V", **MEASURED)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        client.engine.conn.execute("UPDATE measurement_versions SET value_num = 0")


def test_deleted_evidence_raises_alert_and_is_not_available(client, project, png_file):
    pid = project["project_id"]
    ev = client.ok("evidence.add", project_id=pid, source_path=str(png_file), kind="photo")
    client.ok("measurement.record", project_id=pid, parameter="grounding.resistance", value=4.2, unit="ohm",
              evidence_id=ev["evidence_id"], **MEASURED)
    _stored(client, ev).unlink()

    response = client.call("measurement.list", project_id=pid)
    assert response["status"] == "ok"
    assert response["data"]["measurements"][0]["evidence_availability"] == "missing"
    assert [w["code"] for w in response["warnings"]] == ["evidence_unavailable"]

    listed = client.call("evidence.list", project_id=pid)
    assert listed["data"]["evidence"][0]["availability"] == "missing"
    assert listed["warnings"][0]["code"] == "evidence_unavailable"

    client.fail("measurement.record", "evidence_unavailable", project_id=pid, parameter="grounding.resistance",
                value=4.0, unit="ohm", evidence_id=ev["evidence_id"], **MEASURED)


def test_tampered_evidence_is_detected(client, project, png_file):
    ev = client.ok("evidence.add", project_id=project["project_id"], source_path=str(png_file), kind="photo")
    _stored(client, ev).write_bytes(b"\x89PNG\r\n\x1a\nmodificado")
    assert client.ok("evidence.list", project_id=project["project_id"])["evidence"][0]["availability"] == "corrupted"


def test_unknown_requires_reason_and_no_value(client, project):
    pid = project["project_id"]
    client.fail("measurement.record", "invalid_measurement", project_id=pid, parameter="grounding.resistance",
                provenance="unknown")
    client.fail("measurement.record", "invalid_measurement", project_id=pid, parameter="grounding.resistance",
                provenance="unknown", unknown_reason="sin telurómetro", value=0.0, unit="ohm")
    m = client.ok("measurement.record", project_id=pid, parameter="grounding.resistance",
                  provenance="unknown", unknown_reason="no se dispuso de telurómetro")
    assert m["current"]["value"] is None  # unknown is never stored as zero


def test_measured_requires_date_and_method_and_warns_without_instrument(client, project):
    pid = project["project_id"]
    client.fail("measurement.record", "invalid_measurement", project_id=pid, parameter="service.voltage",
                value=120.0, unit="V", provenance="measured", method="multímetro")
    client.fail("measurement.record", "invalid_measurement", project_id=pid, parameter="service.voltage",
                value=120.0, unit="V", provenance="measured", measured_at="2026-11-20T10:00:00")
    response = client.call("measurement.record", project_id=pid, parameter="service.voltage", value=120.0, unit="V",
                           provenance="measured", measured_at="2026-11-20T10:00:00", method="multímetro")
    assert response["status"] == "ok"
    assert {w["details"]["field"] for w in response["warnings"]} == {"instrument", "operator"}


def test_units_are_required_and_validated(client, project):
    pid = project["project_id"]
    base = dict(project_id=pid, parameter="service.voltage", provenance="estimated")
    client.fail("measurement.record", "invalid_measurement", value=120.0, **base)
    client.fail("measurement.record", "invalid_unit", value=120.0, unit="voltios-raros", **base)
    client.fail("measurement.record", "invalid_measurement", value_text="monofásica", unit="V", **base)
    client.fail("measurement.record", "invalid_measurement", value=1.0, value_text="uno", unit="V", **base)
    client.fail("measurement.record", "invalid_measurement", value=120.0, unit="V", measured_at="20-11-2026", **base)
    # Free-form parameter (outside the survey catalog) accepts text.
    assert client.ok("measurement.record", value_text="medidor en poste", **{**base, "parameter": "service.notes"})


def test_documentary_without_evidence_warns(client, project):
    response = client.call("measurement.record", project_id=project["project_id"], parameter="main_breaker.rating",
                           value=60.0, unit="A", provenance="documentary")
    assert response["status"] == "ok"
    assert [w["code"] for w in response["warnings"]] == ["missing_evidence"]


def test_correction_without_changes_is_rejected(client, project):
    m = client.ok("measurement.record", project_id=project["project_id"], parameter="service.voltage",
                  value=120.0, unit="V", provenance="estimated")
    client.fail("measurement.correct", "invalid_params", measurement_id=m["measurement_id"], value=120.0,
                change_reason="nada")


def test_evidence_from_another_project_is_rejected(client, project, png_file):
    other = client.ok("project.create", name="Otro", client={"name": "Otro"})
    ev = client.ok("evidence.add", project_id=other["project_id"], source_path=str(png_file), kind="photo")
    client.fail("measurement.record", "not_found", project_id=project["project_id"], parameter="service.voltage",
                value=120.0, unit="V", evidence_id=ev["evidence_id"], **MEASURED)
