"""RF-07 — Roof surfaces and usable area (2D, in the plane of the surface, metres).

Net area = (outline shrunk by the edge setback) − union(exclusions). The union guarantees that
overlapping obstacles are not subtracted twice; exclusions are clipped to the outline first.
"""

from __future__ import annotations

import json
import math
import sqlite3
import uuid

from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import calc_runs, projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError

# Area outputs are rounded to 1 cm² (1e-4 m²): finer digits are floating-point noise, not data.
_AREA_DECIMALS = 4

SURFACE_AREA_METHOD = {
    "id": "surface_net_area",
    "version": "1.0.0",
    "description": (
        "A_neta = área(contorno reducido por la distancia a bordes) − área(unión de exclusiones ∩ contorno reducido). "
        "Polígonos planos en el plano de la superficie; la unión evita restar dos veces zonas solapadas."
    ),
}
SURFACE_AREA_SOURCES = [
    "ERS ASES Rev. 0.1, RF-07: «Área de 10 × 8 m con zona excluida de 2 × 3 m = 74 m²; obstáculos solapados no se restan dos veces».",
    "Operaciones de geometría plana (unión, diferencia, reducción por distancia) con Shapely/GEOS.",
]


def _polygon(points: list[list[float]], what: str) -> Polygon:
    if len(points) < 3:
        raise EngineError("invalid_geometry", f"{what}: se necesitan al menos 3 vértices.")
    if any(len(p) != 2 or not all(isinstance(c, (int, float)) and math.isfinite(c) for c in p) for p in points):
        raise EngineError("invalid_geometry", f"{what}: cada vértice debe ser [x, y] en metros, con números finitos.")
    poly = Polygon(points)
    if not poly.is_valid:
        raise EngineError("invalid_geometry", f"{what}: el polígono se cruza consigo mismo o es inválido.")
    if poly.area <= 0:
        raise EngineError("invalid_geometry", f"{what}: el polígono no tiene área.")
    return poly


def _surface_row(conn: sqlite3.Connection, surface_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM surfaces WHERE id = ?", (surface_id,)).fetchone()
    if row is None:
        raise EngineError("not_found", "La superficie no existe.", {"surface_id": surface_id})
    return row


def _exclusions(conn: sqlite3.Connection, surface_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM surface_exclusions WHERE surface_id = ? ORDER BY rowid", (surface_id,)).fetchall()


def _to_api(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    return {
        "surface_id": row["id"], "project_id": row["project_id"], "name": row["name"],
        "outline": json.loads(row["outline_json"]), "tilt_deg": row["tilt_deg"], "azimuth_deg": row["azimuth_deg"],
        "height_m": row["height_m"], "edge_setback_m": row["edge_setback_m"],
        "structure_status": row["structure_status"], "provenance": row["provenance"], "notes": row["notes"],
        "exclusions": [
            {"exclusion_id": e["id"], "kind": e["kind"], "polygon": json.loads(e["polygon_json"]),
             "height_m": e["height_m"], "notes": e["notes"]}
            for e in _exclusions(conn, row["id"])
        ],
        "created_at": row["created_at"],
    }


def add_surface(ctx: Context, params: dict) -> dict:
    projects.require_editable(ctx.conn, params["project_id"])
    outline = _polygon(params["outline"], "Contorno")
    setback = params.get("edge_setback_m") or 0.0
    if setback and outline.buffer(-setback).is_empty:
        raise EngineError("invalid_geometry", "La distancia a bordes no deja área utilizable.", {"edge_setback_m": setback})
    surface_id = str(uuid.uuid4())
    ctx.conn.execute(
        "INSERT INTO surfaces (id, project_id, name, outline_json, tilt_deg, azimuth_deg, height_m, edge_setback_m,"
        " provenance, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (surface_id, params["project_id"], params["name"], json.dumps(params["outline"]), params.get("tilt_deg"),
         params.get("azimuth_deg"), params.get("height_m"), setback, params["provenance"], params.get("notes"), utcnow()),
    )
    item = _to_api(ctx.conn, _surface_row(ctx.conn, surface_id))
    audit(ctx.conn, "surface", surface_id, "create", new=item)
    return item


def add_exclusion(ctx: Context, params: dict) -> dict:
    surface = _surface_row(ctx.conn, params["surface_id"])
    projects.require_editable(ctx.conn, surface["project_id"])
    poly = _polygon(params["polygon"], "Exclusión")
    outline = Polygon(json.loads(surface["outline_json"]))
    if not poly.intersects(outline):
        raise EngineError("invalid_geometry", "La exclusión queda completamente fuera de la superficie.")
    exclusion_id = str(uuid.uuid4())
    ctx.conn.execute(
        "INSERT INTO surface_exclusions (id, surface_id, kind, polygon_json, height_m, notes, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (exclusion_id, surface["id"], params["kind"], json.dumps(params["polygon"]), params.get("height_m"),
         params.get("notes"), utcnow()),
    )
    audit(ctx.conn, "surface_exclusion", exclusion_id, "create", new=dict(params))
    if not outline.contains(poly):
        ctx.warn("exclusion_clipped", "La exclusión sobresale de la superficie; solo cuenta la parte interior.")
    return _to_api(ctx.conn, surface)


def list_surfaces(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    rows = ctx.conn.execute("SELECT * FROM surfaces WHERE project_id = ? ORDER BY rowid", (params["project_id"],)).fetchall()
    return {"surfaces": [_to_api(ctx.conn, r) for r in rows]}


def usable_region(conn: sqlite3.Connection, surface_id: str):
    """(surface row, usable polygon, union of exclusions inside the reduced outline). Shared with RF-09."""
    surface = _surface_row(conn, surface_id)
    outline = Polygon(json.loads(surface["outline_json"]))
    setback = surface["edge_setback_m"] or 0.0
    reduced = outline.buffer(-setback, join_style="mitre") if setback else outline
    excl = unary_union([Polygon(json.loads(e["polygon_json"])) for e in _exclusions(conn, surface_id)])
    excl_inside = excl.intersection(reduced) if not excl.is_empty else excl
    usable = reduced.difference(excl_inside) if not excl_inside.is_empty else reduced
    return surface, outline, reduced, excl_inside, usable


def calc_surface_area(ctx: Context, params: dict) -> dict:
    surface, outline, reduced, excl_inside, usable = usable_region(ctx.conn, params["surface_id"])
    exclusions = _exclusions(ctx.conn, surface["id"])
    raw_excluded = sum(Polygon(json.loads(e["polygon_json"])).intersection(reduced).area for e in exclusions)
    r = lambda a: round(a, _AREA_DECIMALS)  # noqa: E731
    inputs = [
        {"name": "outline", "value": surface["outline_json"], "unit": "m", "provenance": surface["provenance"], "ref": surface["id"]},
        {"name": "edge_setback", "value": surface["edge_setback_m"], "unit": "m", "provenance": surface["provenance"], "ref": surface["id"]},
    ] + [
        {"name": f"exclusion_{e['kind']}", "value": e["polygon_json"], "unit": "m", "provenance": surface["provenance"], "ref": e["id"]}
        for e in exclusions
    ]
    warnings = []
    if raw_excluded - excl_inside.area > 1e-9:
        warnings.append({"code": "overlapping_exclusions",
                         "message": f"Hay exclusiones solapadas: {r(raw_excluded - excl_inside.area)} m² se cuentan una sola vez."})
    return calc_runs.finish(
        ctx, surface["project_id"], SURFACE_AREA_METHOD, inputs,
        [
            {"name": "gross_area", "value": r(outline.area), "unit": "m²", "provenance": "computed"},
            {"name": "setback_area", "value": r(outline.area - reduced.area), "unit": "m²", "provenance": "computed"},
            {"name": "excluded_area", "value": r(excl_inside.area), "unit": "m²", "provenance": "computed"},
            {"name": "net_area", "value": r(usable.area), "unit": "m²", "provenance": "computed"},
        ],
        sources=SURFACE_AREA_SOURCES,
        assumptions=[{"code": "structure_pending_validation",
                      "message": "La capacidad estructural de la superficie está pendiente de validación por un profesional."}],
        warnings=warnings, errors=[],
        constraints=[
            "Área neta antes de la distribución de módulos: que el área alcance no implica que los módulos quepan (RF-09).",
            "No modela sombras de obstáculos; su altura se registra pero no se evalúa.",
        ],
    )
