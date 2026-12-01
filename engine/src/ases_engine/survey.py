"""RF-02 — Adaptive technical survey driven by a versioned catalog (rules separated from code, RNF-12).

Requirement conditions are evaluated with three-valued logic: a field is required (True), not required
(False) or indeterminate (None) while a question it depends on is still unanswered, unknown or contradictory.
"""

from __future__ import annotations

import json
import sqlite3
from functools import cache
from importlib import resources

import pint

from . import projects
from .context import Context
from .errors import EngineError
from .units import ureg

BOOLEAN_OPTIONS = ("yes", "no")
_KINDS = {"quantity", "enum", "boolean", "text", "virtual"}


@cache
def catalog() -> dict:
    doc = json.loads((resources.files("ases_engine") / "rules" / "survey_catalog.json").read_text(encoding="utf-8"))
    _check_catalog(doc)
    return doc


def catalog_version() -> str:
    return catalog()["version"]


def fields_by_key() -> dict[str, dict]:
    return {f["key"]: f for f in catalog()["fields"]}


def _referenced(cond: dict) -> set[str]:
    if "all" in cond or "any" in cond:
        return set().union(*(_referenced(c) for c in cond.get("all", cond.get("any", []))))
    return {cond["field"]} if "field" in cond else set()


def _check_catalog(doc: dict) -> None:
    keys = [f["key"] for f in doc["fields"]]
    if len(keys) != len(set(keys)):
        raise RuntimeError("survey catalog: duplicate keys")
    for f in doc["fields"]:
        if f["kind"] not in _KINDS:
            raise RuntimeError(f"survey catalog: bad kind in {f['key']}")
        if f["kind"] == "quantity":
            ureg.parse_units(f["unit_hint"])
        if f["kind"] == "enum" and not f.get("options"):
            raise RuntimeError(f"survey catalog: enum without options in {f['key']}")
        unknown = _referenced(f["required_when"]) - set(keys)
        if unknown:
            raise RuntimeError(f"survey catalog: {f['key']} depends on unknown fields {unknown}")


def validate_value(parameter: str, value: float | None, value_text: str | None, unit: str | None) -> None:
    """Check a catalog parameter's value against its kind. Parameters outside the catalog are free-form."""
    field = fields_by_key().get(parameter)
    if field is None or field.get("source") in ("project", "loads"):
        if field is not None:
            raise EngineError("invalid_measurement", f"«{parameter}» no se registra como medición.", {"parameter": parameter})
        return
    if value is None and value_text is None:
        return  # unknown: allowed for every field, with its reason
    kind = field["kind"]

    def bad(message: str) -> EngineError:
        return EngineError("invalid_measurement", message, {"parameter": parameter, "kind": kind})

    if kind == "quantity":
        if value is None:
            raise bad(f"«{field['label']}» requiere un valor numérico con unidad.")
        try:
            ureg.Quantity(1, unit).to(field["unit_hint"])
        except pint.errors.DimensionalityError as exc:
            raise bad(f"«{field['label']}»: la unidad «{unit}» no es compatible con {field['unit_hint']}.") from exc
        return
    if value is not None:
        raise bad(f"«{field['label']}» requiere un valor de texto, no numérico.")
    if kind == "boolean" and value_text not in BOOLEAN_OPTIONS:
        raise bad(f"«{field['label']}» admite solo: yes, no.")
    if kind == "enum" and value_text not in field["options"]:
        raise bad(f"«{field['label']}» admite solo: {', '.join(field['options'])}.")


# --- state of each field ---------------------------------------------------------------------------

def _measurement_states(conn: sqlite3.Connection, project_id: str) -> dict[str, list[sqlite3.Row]]:
    rows = conn.execute(
        "SELECT m.id AS measurement_id, m.parameter, v.value_num, v.value_text, v.unit, v.provenance, v.unknown_reason"
        " FROM measurements m JOIN measurement_versions v ON v.measurement_id = m.id"
        " WHERE m.project_id = ? AND v.version = (SELECT MAX(version) FROM measurement_versions"
        " WHERE measurement_id = m.id) ORDER BY m.rowid",
        (project_id,),
    ).fetchall()
    out: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        out.setdefault(r["parameter"], []).append(r)
    return out


def _field_state(field: dict, project: sqlite3.Row, readings: dict[str, list[sqlite3.Row]],
                 critical_loads: int) -> dict:
    """Return {'status', 'value', 'measurement_ids', ...}. 'value' is None unless status == 'recorded'."""
    key = field["key"]
    if key == "project.topology":
        return {"status": "recorded" if project["topology"] else "missing", "value": project["topology"], "measurement_ids": []}
    if key == "project.location":
        located = any(project[c] for c in ("location_address", "location_municipality", "location_province")) or (
            project["latitude"] is not None and project["longitude"] is not None)
        return {"status": "recorded" if located else "missing", "value": "yes" if located else None, "measurement_ids": []}
    if key == "loads.critical":
        return {"status": "recorded" if critical_loads else "missing", "value": critical_loads or None,
                "measurement_ids": [], "critical_load_count": critical_loads}

    rows = readings.get(key, [])
    ids = [r["measurement_id"] for r in rows]
    known = [r for r in rows if r["provenance"] != "unknown"]
    if not rows:
        return {"status": "missing", "value": None, "measurement_ids": ids}
    if not known:
        return {"status": "unknown", "value": None, "measurement_ids": ids,
                "unknown_reasons": [r["unknown_reason"] for r in rows]}
    if field["kind"] in ("enum", "boolean"):
        values = {r["value_text"] for r in known}
        if len(values) > 1:
            return {"status": "conflicting", "value": None, "measurement_ids": ids, "values": sorted(values)}
        return {"status": "recorded", "value": values.pop(), "measurement_ids": ids}
    last = known[-1]
    return {"status": "recorded", "value": last["value_num"] if last["value_num"] is not None else last["value_text"],
            "unit": last["unit"], "measurement_ids": ids}


def evaluate(cond: dict, values: dict[str, object]) -> tuple[bool | None, set[str]]:
    """Three-valued evaluation. Returns (result, unresolved fields)."""
    if "always" in cond:
        return bool(cond["always"]), set()
    if "all" in cond or "any" in cond:
        parts = [evaluate(c, values) for c in cond.get("all", cond.get("any", []))]
        results = [r for r, _ in parts]
        unresolved = set().union(*(u for _, u in parts)) if parts else set()
        if "all" in cond:
            if False in results:
                return False, set()
            return (None, unresolved) if None in results else (True, set())
        if True in results:
            return True, set()
        return (None, unresolved) if None in results else (False, set())
    value = values.get(cond["field"])
    if value is None:
        return None, {cond["field"]}
    if "equals" in cond:
        return value == cond["equals"], set()
    return value in cond["in"], set()


def requirements(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    project = projects.fetch(ctx.conn, project_id)
    readings = _measurement_states(ctx.conn, project_id)
    critical = ctx.conn.execute(
        "SELECT COUNT(*) FROM loads WHERE project_id = ? AND criticality = 'critical'", (project_id,)
    ).fetchone()[0]
    fields = catalog()["fields"]
    states = {f["key"]: _field_state(f, project, readings, critical) for f in fields}
    values = {k: (s["value"] if s["status"] == "recorded" else None) for k, s in states.items()}

    required_map = {f["key"]: evaluate(f["required_when"], values) for f in fields}
    # A field that only waits on unanswered questions which are themselves not required does not apply
    # (e.g. battery capacity when the battery question is not required). Iterate for chains.
    changed = True
    while changed:
        changed = False
        for key, (req, unresolved) in required_map.items():
            if req is None and all(
                required_map[d][0] is False and states[d]["status"] == "missing" for d in unresolved
            ):
                required_map[key] = (False, set())
                changed = True

    items = []
    for f in fields:
        required, unresolved = required_map[f["key"]]
        state = states[f["key"]]
        item = {
            "key": f["key"], "section": f["section"], "label": f["label"], "kind": f["kind"],
            "required": required, "required_note": f["required_note"], "depends_on": sorted(unresolved),
            **state,
        }
        for extra in ("options", "unit_hint"):
            if extra in f:
                item[extra] = f[extra]
        if f["kind"] == "boolean":
            item["options"] = list(BOOLEAN_OPTIONS)
        items.append(item)

    missing = [i["key"] for i in items if i["required"] is True and i["status"] == "missing"]
    unknown = [i["key"] for i in items if i["required"] is True and i["status"] == "unknown"]
    conflicting = [i["key"] for i in items if i["status"] == "conflicting"]
    indeterminate = [i["key"] for i in items if i["required"] is None]
    for key in conflicting:
        ctx.warn("conflicting_survey_value", f"Hay registros contradictorios para «{key}».", key=key)
    for key in unknown:
        ctx.warn("required_value_unknown", f"Dato obligatorio registrado como desconocido: «{key}».", key=key)
    return {
        "catalog": {"id": catalog()["catalog_id"], "version": catalog()["version"], "status": catalog()["status"]},
        "complete": not (missing or conflicting or indeterminate),
        "missing_required": missing,
        "unknown_required": unknown,
        "conflicting": conflicting,
        "indeterminate": indeterminate,
        "fields": items,
    }


def get_catalog(ctx: Context, params: dict) -> dict:
    return catalog()
