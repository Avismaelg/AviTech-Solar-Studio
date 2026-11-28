"""RF-01 — Project dossier: create, open, update, duplicate, archive and search."""

from __future__ import annotations

import sqlite3
import uuid

from .context import Context
from .db import audit, utcnow
from .errors import EngineError

# API path -> column
_FIELD_MAP = {
    ("name",): "name",
    ("client", "name"): "client_name",
    ("client", "contact"): "client_contact",
    ("location", "address"): "location_address",
    ("location", "municipality"): "location_municipality",
    ("location", "province"): "location_province",
    ("location", "latitude"): "latitude",
    ("location", "longitude"): "longitude",
    ("objective",): "objective",
    ("responsible",): "responsible",
    ("topology",): "topology",
}
_COPIED_COLUMNS = list(_FIELD_MAP.values())


def _flatten(payload: dict) -> dict:
    columns = {}
    for path, column in _FIELD_MAP.items():
        node: object = payload
        for key in path:
            if not isinstance(node, dict) or key not in node:
                break
            node = node[key]
        else:
            columns[column] = node
    return columns


def to_api(row: sqlite3.Row) -> dict:
    return {
        "project_id": row["id"],
        "name": row["name"],
        "client": {"name": row["client_name"], "contact": row["client_contact"]},
        "location": {
            "address": row["location_address"],
            "municipality": row["location_municipality"],
            "province": row["location_province"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
        },
        "objective": row["objective"],
        "responsible": row["responsible"],
        "topology": row["topology"],
        "state": row["state"],
        "revision": row["revision"],
        "duplicated_from": row["duplicated_from"],
        "archived": row["archived_at"] is not None,
        "archived_at": row["archived_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def fetch(conn: sqlite3.Connection, project_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise EngineError("not_found", "El proyecto no existe.", {"project_id": project_id})
    return row


def require_editable(conn: sqlite3.Connection, project_id: str) -> sqlite3.Row:
    row = fetch(conn, project_id)
    if row["archived_at"] is not None:
        raise EngineError("project_archived", "El proyecto está archivado y no admite cambios.", {"project_id": project_id})
    if row["state"] == "approved":
        raise EngineError(
            "revision_locked",
            "La revisión aprobada es inmutable; cree una nueva revisión para modificarla.",
            {"project_id": project_id, "revision": row["revision"]},
        )
    return row


def _insert(conn: sqlite3.Connection, columns: dict) -> str:
    project_id = str(uuid.uuid4())
    now = utcnow()
    values = {**columns, "id": project_id, "created_at": now, "updated_at": now}
    names = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    conn.execute(f"INSERT INTO projects ({names}) VALUES ({marks})", tuple(values.values()))
    return project_id


def create(ctx: Context, params: dict) -> dict:
    project_id = _insert(ctx.conn, _flatten(params))
    project = to_api(fetch(ctx.conn, project_id))
    audit(ctx.conn, "project", project_id, "create", new=project)
    return project


def get(ctx: Context, params: dict) -> dict:
    return to_api(fetch(ctx.conn, params["project_id"]))


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_(ctx: Context, params: dict) -> dict:
    sql = "SELECT * FROM projects WHERE 1 = 1"
    args: list = []
    if not params.get("include_archived", False):
        sql += " AND archived_at IS NULL"
    query = (params.get("query") or "").strip()
    if query:
        pattern = f"%{_escape_like(query)}%"
        searchable = ["name", "client_name", "location_address", "location_municipality", "location_province", "responsible"]
        sql += " AND (" + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in searchable) + ")"
        args.extend([pattern] * len(searchable))
    sql += " ORDER BY updated_at DESC, rowid DESC"
    return {"projects": [to_api(r) for r in ctx.conn.execute(sql, args)]}


def update(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    old = to_api(require_editable(ctx.conn, project_id))
    columns = _flatten(params["changes"])
    if not columns:
        raise EngineError("invalid_params", "No hay cambios que aplicar.")
    assignments = ", ".join(f"{c} = ?" for c in columns)
    ctx.conn.execute(
        f"UPDATE projects SET {assignments}, updated_at = ? WHERE id = ?",
        (*columns.values(), utcnow(), project_id),
    )
    new = to_api(fetch(ctx.conn, project_id))
    audit(ctx.conn, "project", project_id, "update", old=old, new=new, reason=params.get("reason"))
    return new


def duplicate(ctx: Context, params: dict) -> dict:
    """New UUID, state draft, revision 1. Copies loads and the current version of each measurement;
    evidence rows point to the same content-addressed files. History stays with the original."""
    source_id = params["project_id"]
    source = fetch(ctx.conn, source_id)
    columns = {c: source[c] for c in _COPIED_COLUMNS}
    columns["name"] = (source["name"] + " (copia)")[:200]
    columns["duplicated_from"] = source_id
    new_id = _insert(ctx.conn, columns)
    now = utcnow()

    evidence_map: dict[str, str] = {}
    for ev in ctx.conn.execute("SELECT * FROM evidence WHERE project_id = ? ORDER BY rowid", (source_id,)).fetchall():
        new_ev = str(uuid.uuid4())
        evidence_map[ev["id"]] = new_ev
        ctx.conn.execute(
            "INSERT INTO evidence (id, project_id, kind, original_name, stored_relpath, sha256, size_bytes,"
            " media_type, description, added_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_ev, new_id, ev["kind"], ev["original_name"], ev["stored_relpath"], ev["sha256"],
             ev["size_bytes"], ev["media_type"], ev["description"], now),
        )

    current_versions = ctx.conn.execute(
        "SELECT m.parameter, v.* FROM measurements m JOIN measurement_versions v ON v.measurement_id = m.id"
        " WHERE m.project_id = ? AND v.version = (SELECT MAX(version) FROM measurement_versions"
        " WHERE measurement_id = m.id) ORDER BY m.rowid",
        (source_id,),
    ).fetchall()
    for v in current_versions:
        new_m = str(uuid.uuid4())
        ctx.conn.execute(
            "INSERT INTO measurements (id, project_id, parameter, created_at) VALUES (?, ?, ?, ?)",
            (new_m, new_id, v["parameter"], now),
        )
        ctx.conn.execute(
            "INSERT INTO measurement_versions (measurement_id, version, value_num, value_text, unit, measured_at,"
            " method, instrument, operator, provenance, unknown_reason, evidence_id, notes, change_reason, recorded_at)"
            " VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_m, v["value_num"], v["value_text"], v["unit"], v["measured_at"], v["method"], v["instrument"],
             v["operator"], v["provenance"], v["unknown_reason"], evidence_map.get(v["evidence_id"]),
             v["notes"], f"Copiada del proyecto {source_id}", now),
        )

    load_cols = ["name", "power_w", "quantity", "hours_per_day", "utilization_factor", "simultaneity_factor",
                 "phase", "criticality", "provenance", "notes", "operating_windows"]
    for load in ctx.conn.execute("SELECT * FROM loads WHERE project_id = ? ORDER BY rowid", (source_id,)).fetchall():
        ctx.conn.execute(
            f"INSERT INTO loads (id, project_id, {', '.join(load_cols)}, created_at)"
            f" VALUES (?, ?, {', '.join('?' for _ in load_cols)}, ?)",
            (str(uuid.uuid4()), new_id, *(load[c] for c in load_cols), now),
        )

    inv_cols = ["previous_reading_date", "current_reading_date", "energy_kwh", "demand_kw", "reading_type",
                "tariff_code", "charges_total", "currency", "notes"]
    for inv in ctx.conn.execute("SELECT * FROM invoices WHERE project_id = ? ORDER BY rowid", (source_id,)).fetchall():
        ctx.conn.execute(
            f"INSERT INTO invoices (id, project_id, {', '.join(inv_cols)}, evidence_id, created_at)"
            f" VALUES (?, ?, {', '.join('?' for _ in inv_cols)}, ?, ?)",
            (str(uuid.uuid4()), new_id, *(inv[c] for c in inv_cols), evidence_map.get(inv["evidence_id"]), now),
        )

    project = to_api(fetch(ctx.conn, new_id))
    audit(ctx.conn, "project", new_id, "duplicate", new=project, reason=f"Duplicado de {source_id}")
    return project


def archive(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    row = fetch(ctx.conn, project_id)
    if row["archived_at"] is not None:
        raise EngineError("conflict", "El proyecto ya está archivado.", {"project_id": project_id})
    now = utcnow()
    ctx.conn.execute("UPDATE projects SET archived_at = ?, updated_at = ? WHERE id = ?", (now, now, project_id))
    project = to_api(fetch(ctx.conn, project_id))
    audit(ctx.conn, "project", project_id, "archive", old=to_api(row), new=project, reason=params.get("reason"))
    return project
