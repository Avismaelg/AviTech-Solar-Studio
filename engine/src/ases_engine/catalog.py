"""RF-08 — Traceable equipment catalog with immutable revisions.

The catalog ships EMPTY: equipment comes only from real datasheets entered by the user, each revision
with its source. An incomplete revision is stored but never takes part in a validated selection.
"""

from __future__ import annotations

import json
import math
import sqlite3
import uuid
from functools import cache
from importlib import resources

import pint

from . import evidence
from .context import Context
from .db import audit, utcnow
from .errors import EngineError
from .units import ureg


@cache
def param_rules() -> dict:
    doc = json.loads((resources.files("ases_engine") / "rules" / "equipment_params.json").read_text(encoding="utf-8"))
    for category, defs in doc["categories"].items():
        keys = [d["key"] for d in defs]
        if len(keys) != len(set(keys)):
            raise RuntimeError(f"equipment_params: duplicate key in {category}")
        for d in defs:
            if d["kind"] == "quantity":
                ureg.parse_units(d["unit_hint"])
    return doc


def _defs(category: str) -> dict[str, dict]:
    return {d["key"]: d for d in param_rules()["categories"][category]}


def _bad(message: str, **details: object) -> EngineError:
    return EngineError("invalid_equipment", message, dict(details))


def _validate_params(category: str, params: dict) -> None:
    defs = _defs(category)
    unknown = sorted(set(params) - set(defs))
    if unknown:
        raise _bad("Parámetros no reconocidos para esta categoría.", unknown=unknown, allowed=sorted(defs))
    for key, item in params.items():
        d = defs[key]
        if not isinstance(item, dict):
            raise _bad(f"«{d['label']}» debe ser un objeto {{value, unit}}.", key=key)
        value = item.get("value")
        label = d["label"]
        if d["kind"] in ("quantity", "fixed_unit"):
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                raise _bad(f"«{label}» requiere un valor numérico.", key=key)
            unit = item.get("unit")
            if d["kind"] == "fixed_unit":
                if unit != d["unit"]:
                    raise _bad(f"«{label}» se expresa en {d['unit']}.", key=key, unit=unit)
            else:
                try:
                    ureg.Quantity(1, unit).to(d["unit_hint"])
                except (pint.errors.PintError, TypeError, AttributeError) as exc:
                    raise _bad(f"«{label}»: la unidad «{unit}» no es compatible con {d['unit_hint']}.", key=key) from exc
        elif d["kind"] == "integer":
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise _bad(f"«{label}» requiere un entero positivo.", key=key)
        elif d["kind"] == "enum":
            if value not in d["options"]:
                raise _bad(f"«{label}» admite solo: {', '.join(d['options'])}.", key=key)
        elif d["kind"] == "boolean":
            if not isinstance(value, bool):
                raise _bad(f"«{label}» requiere sí o no.", key=key)
        if set(item) - {"value", "unit"}:
            raise _bad(f"«{label}»: solo se admiten «value» y «unit».", key=key)


def missing_required(category: str, params: dict) -> list[str]:
    return [d["key"] for d in param_rules()["categories"][category] if d["required"] and d["key"] not in params]


def quantity(params: dict, key: str, unit: str) -> float | None:
    """A catalog parameter converted to `unit`, or None if absent. For use by engineering checks."""
    item = params.get(key)
    if item is None:
        return None
    return float(ureg.Quantity(item["value"], item["unit"]).to(unit).magnitude)


def store_dir(workspace) -> object:
    return workspace / "catalog"


def _equipment(conn: sqlite3.Connection, equipment_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM equipment WHERE id = ?", (equipment_id,)).fetchone()
    if row is None:
        raise EngineError("not_found", "El equipo no existe en el catálogo.", {"equipment_id": equipment_id})
    return row


def _revisions(conn: sqlite3.Connection, equipment_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM equipment_revisions WHERE equipment_id = ? ORDER BY revision",
                        (equipment_id,)).fetchall()


def _revision_to_api(row: sqlite3.Row, category: str) -> dict:
    params = json.loads(row["params_json"])
    missing = missing_required(category, params)
    return {
        "revision": row["revision"], "params": params, "source": row["source"],
        "datasheet_sha256": row["datasheet_sha256"], "change_reason": row["change_reason"],
        "recorded_at": row["recorded_at"], "complete": not missing, "missing_required": missing,
    }


def to_api(conn: sqlite3.Connection, row: sqlite3.Row, all_revisions: bool = False) -> dict:
    revs = _revisions(conn, row["id"])
    item = {"equipment_id": row["id"], "category": row["category"], "manufacturer": row["manufacturer"],
            "model": row["model"], "created_at": row["created_at"],
            "current": _revision_to_api(revs[-1], row["category"]), "revision_count": len(revs)}
    if all_revisions:
        item["revisions"] = [_revision_to_api(r, row["category"]) for r in revs]
    return item


def current_params(conn: sqlite3.Connection, equipment_id: str) -> tuple[sqlite3.Row, dict, int]:
    row = _equipment(conn, equipment_id)
    rev = _revisions(conn, equipment_id)[-1]
    return row, json.loads(rev["params_json"]), rev["revision"]


def _insert_revision(ctx: Context, equipment_id: str, revision: int, params: dict, source: str,
                     datasheet_path: str | None, reason: str | None) -> None:
    relpath = sha = None
    if datasheet_path:
        f = evidence.ingest_file(store_dir(ctx.workspace), datasheet_path)
        relpath, sha = f["relpath"], f["sha256"]
    ctx.conn.execute(
        "INSERT INTO equipment_revisions (equipment_id, revision, params_json, source, datasheet_relpath,"
        " datasheet_sha256, change_reason, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (equipment_id, revision, json.dumps(params, sort_keys=True, ensure_ascii=False), source, relpath, sha,
         reason, utcnow()),
    )


def add(ctx: Context, params: dict) -> dict:
    category = params["category"]
    _validate_params(category, params["params"])
    exists = ctx.conn.execute("SELECT id FROM equipment WHERE category = ? AND manufacturer = ? AND model = ?",
                              (category, params["manufacturer"], params["model"])).fetchone()
    if exists:
        raise EngineError("conflict", "Ese equipo ya está en el catálogo; registre una revisión nueva.",
                          {"equipment_id": exists["id"]})
    equipment_id = str(uuid.uuid4())
    ctx.conn.execute("INSERT INTO equipment (id, category, manufacturer, model, created_at) VALUES (?, ?, ?, ?, ?)",
                     (equipment_id, category, params["manufacturer"], params["model"], utcnow()))
    _insert_revision(ctx, equipment_id, 1, params["params"], params["source"], params.get("datasheet_path"), None)
    item = to_api(ctx.conn, _equipment(ctx.conn, equipment_id))
    if not item["current"]["complete"]:
        ctx.warn("incomplete_equipment", "Ficha incompleta: el equipo no participará en selecciones validadas.",
                 missing=item["current"]["missing_required"])
    audit(ctx.conn, "equipment", equipment_id, "create", new=item)
    return item


def revise(ctx: Context, params: dict) -> dict:
    """New immutable revision: given keys replace the previous ones, `null` removes a key."""
    row, previous, revision = current_params(ctx.conn, params["equipment_id"])
    merged = dict(previous)
    for key, item in params["changes"].items():
        if item is None:
            merged.pop(key, None)
        else:
            merged[key] = item
    _validate_params(row["category"], merged)
    if merged == previous and not params.get("datasheet_path"):
        raise EngineError("invalid_params", "La revisión no cambia ningún parámetro.")
    _insert_revision(ctx, row["id"], revision + 1, merged, params["source"], params.get("datasheet_path"),
                     params["change_reason"])
    item = to_api(ctx.conn, row)
    audit(ctx.conn, "equipment", row["id"], "revise", old={"revision": revision, "params": previous},
          new={"revision": revision + 1, "params": merged}, reason=params["change_reason"])
    return item


def list_(ctx: Context, params: dict) -> dict:
    sql, args = "SELECT * FROM equipment WHERE 1 = 1", []
    if params.get("category"):
        sql += " AND category = ?"
        args.append(params["category"])
    query = (params.get("query") or "").strip()
    if query:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sql += " AND (manufacturer LIKE ? ESCAPE '\\' OR model LIKE ? ESCAPE '\\')"
        args += [like, like]
    rows = ctx.conn.execute(sql + " ORDER BY category, manufacturer, model", args).fetchall()
    items = [to_api(ctx.conn, r) for r in rows]
    if params.get("complete_only"):
        items = [i for i in items if i["current"]["complete"]]
    return {"equipment": items}


def get(ctx: Context, params: dict) -> dict:
    return to_api(ctx.conn, _equipment(ctx.conn, params["equipment_id"]), all_revisions=True)


def get_rules(ctx: Context, params: dict) -> dict:
    return param_rules()
