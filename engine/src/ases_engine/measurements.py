"""RF-03 — Field readings with provenance and an immutable correction history."""

from __future__ import annotations

import math
import sqlite3
import uuid
from datetime import datetime

from . import evidence, projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError
from .units import validate_unit

_VERSION_FIELDS = [
    "value", "value_text", "unit", "measured_at", "method", "instrument", "operator",
    "provenance", "unknown_reason", "evidence_id", "notes",
]


def _bad(message: str, **details: object) -> EngineError:
    return EngineError("invalid_measurement", message, dict(details))


def _validate(ctx: Context, project_id: str, v: dict) -> None:
    """Rules of RF-03 / RI-02. Raises on errors, adds warnings for recommended fields."""
    value, text, unit, prov = v.get("value"), v.get("value_text"), v.get("unit"), v["provenance"]
    if value is not None and text is not None:
        raise _bad("Indique un valor numérico o un valor de texto, no ambos.")
    has_value = value is not None or text is not None
    if prov == "unknown":
        if has_value:
            raise _bad("Un dato «desconocido» no puede llevar valor.")
        if not (v.get("unknown_reason") or "").strip():
            raise _bad("Un dato desconocido exige registrar el motivo.")
    elif not has_value:
        raise _bad("Falta el valor. Si no se conoce, registre procedencia «desconocido» con su motivo.")
    if value is not None:
        if not math.isfinite(value):
            raise _bad("El valor debe ser un número finito.")
        if not unit:
            raise _bad("Un valor numérico exige unidad.")
        validate_unit(unit)
    elif unit:
        raise _bad("Solo los valores numéricos llevan unidad.")
    if v.get("measured_at"):
        try:
            datetime.fromisoformat(v["measured_at"])
        except ValueError as exc:
            raise _bad("Fecha de medición no válida (use ISO 8601).", measured_at=v["measured_at"]) from exc
    if prov == "measured":
        if not v.get("measured_at"):
            raise _bad("Una medición exige fecha y hora.")
        if not v.get("method"):
            raise _bad("Una medición exige el método empleado.")
        for key, label in (("instrument", "instrumento"), ("operator", "operador")):
            if not v.get(key):
                ctx.warn("missing_recommended_field", f"Medición sin {label} registrado.", field=key)
    if prov == "documentary" and not v.get("evidence_id"):
        ctx.warn("missing_evidence", "Dato documental sin evidencia asociada.")
    if v.get("evidence_id"):
        row = evidence.fetch(ctx.conn, project_id, v["evidence_id"])
        if evidence.availability(ctx.workspace, row) != "available":
            raise EngineError(
                "evidence_unavailable",
                "La evidencia indicada no está disponible; no puede respaldar el dato.",
                {"evidence_id": v["evidence_id"]},
            )


def _insert_version(conn: sqlite3.Connection, measurement_id: str, version: int, v: dict, reason: str | None) -> None:
    conn.execute(
        "INSERT INTO measurement_versions (measurement_id, version, value_num, value_text, unit, measured_at, method,"
        " instrument, operator, provenance, unknown_reason, evidence_id, notes, change_reason, recorded_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (measurement_id, version, v.get("value"), v.get("value_text"), v.get("unit"), v.get("measured_at"),
         v.get("method"), v.get("instrument"), v.get("operator"), v["provenance"], v.get("unknown_reason"),
         v.get("evidence_id"), v.get("notes"), reason, utcnow()),
    )


def _version_to_api(row: sqlite3.Row) -> dict:
    return {
        "version": row["version"],
        "value": row["value_num"],
        "value_text": row["value_text"],
        "unit": row["unit"],
        "measured_at": row["measured_at"],
        "method": row["method"],
        "instrument": row["instrument"],
        "operator": row["operator"],
        "provenance": row["provenance"],
        "unknown_reason": row["unknown_reason"],
        "evidence_id": row["evidence_id"],
        "notes": row["notes"],
        "change_reason": row["change_reason"],
        "recorded_at": row["recorded_at"],
    }


def _fetch_measurement(conn: sqlite3.Connection, measurement_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM measurements WHERE id = ?", (measurement_id,)).fetchone()
    if row is None:
        raise EngineError("not_found", "La medición no existe.", {"measurement_id": measurement_id})
    return row


def _versions(conn: sqlite3.Connection, measurement_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM measurement_versions WHERE measurement_id = ? ORDER BY version", (measurement_id,)
    ).fetchall()


def _to_api(ctx: Context, m: sqlite3.Row) -> dict:
    versions = _versions(ctx.conn, m["id"])
    current = _version_to_api(versions[-1])
    evidence_status = None
    if current["evidence_id"]:
        ev = evidence.fetch(ctx.conn, m["project_id"], current["evidence_id"])
        evidence_status = evidence.availability(ctx.workspace, ev)
        if evidence_status != "available":
            evidence.warn_if_unavailable(ctx, evidence.to_api(ctx, ev))
    return {
        "measurement_id": m["id"],
        "project_id": m["project_id"],
        "parameter": m["parameter"],
        "current": current,
        "version_count": len(versions),
        "evidence_availability": evidence_status,
        "created_at": m["created_at"],
    }


def record(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.require_editable(ctx.conn, project_id)
    v = {k: params.get(k) for k in _VERSION_FIELDS}
    _validate(ctx, project_id, v)
    measurement_id = str(uuid.uuid4())
    ctx.conn.execute(
        "INSERT INTO measurements (id, project_id, parameter, created_at) VALUES (?, ?, ?, ?)",
        (measurement_id, project_id, params["parameter"], utcnow()),
    )
    _insert_version(ctx.conn, measurement_id, 1, v, None)
    item = _to_api(ctx, _fetch_measurement(ctx.conn, measurement_id))
    audit(ctx.conn, "measurement", measurement_id, "create", new=item["current"])
    return item


def correct(ctx: Context, params: dict) -> dict:
    """Append a new version; fields not given keep their previous value. The prior version is kept."""
    m = _fetch_measurement(ctx.conn, params["measurement_id"])
    projects.require_editable(ctx.conn, m["project_id"])
    previous = _version_to_api(_versions(ctx.conn, m["id"])[-1])
    v = {k: previous[k] for k in _VERSION_FIELDS}
    v.update({k: params[k] for k in _VERSION_FIELDS if k in params})
    if v == {k: previous[k] for k in _VERSION_FIELDS}:
        raise EngineError("invalid_params", "La corrección no cambia ningún campo.")
    _validate(ctx, m["project_id"], v)
    _insert_version(ctx.conn, m["id"], previous["version"] + 1, v, params["change_reason"])
    item = _to_api(ctx, m)
    audit(ctx.conn, "measurement", m["id"], "correct", old=previous, new=item["current"], reason=params["change_reason"])
    return item


def list_(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    rows = ctx.conn.execute(
        "SELECT * FROM measurements WHERE project_id = ? ORDER BY created_at, id", (params["project_id"],)
    ).fetchall()
    return {"measurements": [_to_api(ctx, r) for r in rows]}


def history(ctx: Context, params: dict) -> dict:
    m = _fetch_measurement(ctx.conn, params["measurement_id"])
    return {
        "measurement_id": m["id"],
        "parameter": m["parameter"],
        "versions": [_version_to_api(r) for r in _versions(ctx.conn, m["id"])],
    }
