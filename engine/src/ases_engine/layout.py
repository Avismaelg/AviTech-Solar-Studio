"""RF-09 — Preliminary module layout on a surface.

Rectangular grid aligned with the surface axes. Each candidate rectangle is kept only if it lies
entirely inside the usable region (outline reduced by the edge setback, minus every exclusion), so no
module invades an obstacle or a border. Both orientations and a few grid offsets are tried; the
arrangement with most modules wins (ties: first tried). This is a heuristic, not an optimum (RF-23).
"""

from __future__ import annotations

from shapely.geometry import box
from shapely.prepared import prep

from . import calc_runs, catalog, geometry
from .context import Context
from .errors import EngineError

# Grid offsets tried along each axis, as fractions of the pitch. Design parameter of the heuristic.
_OFFSETS = (0.0, 0.25, 0.5, 0.75)
_DECIMALS = 4  # coordinates rounded to 0.1 mm
MAX_MODULES = 5000

LAYOUT_METHOD = {
    "id": "module_grid_layout",
    "version": "1.0.0",
    "description": (
        "Cuadrícula alineada con los ejes de la superficie: paso = dimensión del módulo + separación. "
        "Se conserva cada módulo cuyo rectángulo queda contenido en (contorno reducido − exclusiones). "
        "Se prueban orientación vertical y horizontal y desplazamientos de 0, ¼, ½ y ¾ del paso."
    ),
}
LAYOUT_SOURCES = [
    "ERS ASES Rev. 0.1, RF-09: «Ningún módulo invade obstáculo o borde excluido; cambiar modelo recalcula distribución. "
    "Área suficiente por sí sola no implica que todos los módulos caben».",
    "Dimensiones del módulo tomadas de la revisión vigente de su ficha en el catálogo (RF-08).",
]


def _grid(region, prepared, x0, y0, x1, y1, w, h, gap_x, gap_y, off_x, off_y):
    pitch_x, pitch_y = w + gap_x, h + gap_y
    modules = []
    y = y0 + off_y * pitch_y
    while y + h <= y1 + 1e-9:
        x = x0 + off_x * pitch_x
        while x + w <= x1 + 1e-9:
            rect = box(x, y, x + w, y + h)
            if prepared.contains(rect):
                modules.append(rect)
                if len(modules) > MAX_MODULES:
                    raise EngineError("too_many_modules", f"La distribución supera {MAX_MODULES} módulos.")
            x += pitch_x
        y += pitch_y
    return modules


def calc_module_layout(ctx: Context, params: dict) -> dict:
    surface, _outline, _reduced, _excl, usable = geometry.usable_region(ctx.conn, params["surface_id"])
    eq_row, eq_params, revision = catalog.current_params(ctx.conn, params["equipment_id"])
    gap_x, gap_y = params["column_spacing_m"], params["row_spacing_m"]
    orientations = params.get("orientations") or ["portrait", "landscape"]

    errors: list[dict] = []
    if eq_row["category"] != "pv_module":
        errors.append({"code": "not_a_module", "message": "El equipo indicado no es un módulo FV."})
    missing = catalog.missing_required(eq_row["category"], eq_params) if eq_row["category"] == "pv_module" else []
    if missing:
        errors.append({"code": "incomplete_equipment",
                       "message": "La ficha del módulo está incompleta; no participa en una distribución validada.",
                       "details": {"missing": missing}})
    inputs = [
        {"name": "surface", "value": surface["id"], "unit": None, "provenance": surface["provenance"], "ref": surface["id"]},
        {"name": "module_equipment", "value": f"{eq_row['manufacturer']} {eq_row['model']} rev. {revision}", "unit": None,
         "provenance": "documentary", "ref": eq_row["id"]},
        {"name": "column_spacing", "value": gap_x, "unit": "m", "provenance": "estimated"},
        {"name": "row_spacing", "value": gap_y, "unit": "m", "provenance": "estimated"},
        {"name": "orientations", "value": ",".join(orientations), "unit": None, "provenance": "estimated"},
    ]
    outputs: list[dict] = []
    warnings: list[dict] = []
    details: dict | None = None
    if not errors:
        length = catalog.quantity(eq_params, "length", "m")
        width = catalog.quantity(eq_params, "width", "m")
        pmax_kw = catalog.quantity(eq_params, "pmax", "kW")
        prepared = prep(usable)
        x0, y0, x1, y1 = usable.bounds
        best: tuple[list, str] = ([], orientations[0])
        for orientation in orientations:
            w, h = (width, length) if orientation == "portrait" else (length, width)
            for oy in _OFFSETS:
                for ox in _OFFSETS:
                    mods = _grid(usable, prepared, x0, y0, x1, y1, w, h, gap_x, gap_y, ox, oy)
                    if len(mods) > len(best[0]):
                        best = (mods, orientation)
        modules, orientation = best
        count = len(modules)
        outputs = [
            {"name": "module_count", "value": count, "unit": None, "provenance": "computed"},
            {"name": "orientation", "value": orientation, "unit": None, "provenance": "computed"},
            {"name": "modules_area", "value": round(count * length * width, 4), "unit": "m²", "provenance": "computed"},
            {"name": "usable_area", "value": round(usable.area, 4), "unit": "m²", "provenance": "computed"},
            {"name": "installed_dc_power", "value": round(count * pmax_kw, 6), "unit": "kWp", "provenance": "computed"},
        ]
        required = params.get("required_modules")
        if required is not None:
            inputs.append({"name": "required_modules", "value": required, "unit": None, "provenance": "estimated"})
            if count < required:
                warnings.append({"code": "modules_do_not_fit",
                                 "message": f"Caben {count} de los {required} módulos requeridos en esta superficie.",
                                 "details": {"fit": count, "required": required}})
        if count == 0:
            warnings.append({"code": "no_module_fits", "message": "No cabe ningún módulo con estas dimensiones y separaciones."})
        details = {"modules": [[[round(x, _DECIMALS), round(y, _DECIMALS)] for x, y in list(m.exterior.coords)[:4]]
                               for m in modules]}
    return calc_runs.finish(
        ctx, surface["project_id"], LAYOUT_METHOD, inputs, outputs,
        sources=LAYOUT_SOURCES,
        assumptions=[
            {"code": "shading_not_modelled", "message": "Sombras no modeladas: la distribución tiene incertidumbre por sombreado."},
            {"code": "structure_pending_validation", "message": "Estructura y anclajes pendientes de validación."},
        ],
        warnings=warnings, errors=errors,
        constraints=[
            "Heurística de cuadrícula alineada a los ejes; no garantiza la distribución óptima (RF-23, fase 2).",
            "Separaciones indicadas por el usuario; no incluye pasillos de mantenimiento ni normativa de bomberos salvo que se dibujen como exclusiones.",
        ],
        details=details,
    )

