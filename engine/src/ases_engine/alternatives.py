"""RF-19 — Design alternatives, derived bill of materials and comparison.

Feasibility reuses the checks already recorded for the project (strings RF-11, inverter RF-12, layout RF-09): an
alternative is infeasible when a current check excludes it, and unverified when a check is missing or was made with
an older datasheet revision. Only a feasible alternative can be marked as recommended; the software approves nothing."""

from __future__ import annotations

import json
import sqlite3
import uuid

from . import calc_runs, catalog, projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError

MAX_ALTERNATIVES = 10  # design parameter; ERS RF-19 asks for «al menos tres»

COMPARE_METHOD = {
    "id": "alternatives_comparison",
    "version": "1.0.0",
    "description": (
        "Para cada alternativa: lista de materiales derivada (equipos del catálogo × cantidad + accesorios), costo = "
        "Σ cantidad × precio unitario declarado, P_dc = N_mód · P_max, P_ac = N_inv · P_ac,nom. Factibilidad a partir de "
        "las comprobaciones vigentes del proyecto: strings de igual longitud n ∈ series válidas con N_mód = n · S y "
        "S ≤ N_inv · MPPT · p_max; compatibilidad del inversor; módulos que caben según la distribución."
    ),
}
COMPARE_SOURCES = [
    "ERS ASES Rev. 0.1, RF-19: al menos tres alternativas con equipos reales, cantidades, costos y métricas; BOM "
    "derivada con accesorios explícitos y pendientes; marcar toda alternativa inviable; «una configuración "
    "incompatible no se marca como recomendada».",
    "Resultados registrados de RF-09 (distribución), RF-11 (strings) y RF-12 (inversor) del mismo proyecto.",
]
COMPARE_CONSTRAINTS = [
    "Solo strings de igual longitud; no evalúa combinaciones de longitudes distintas por MPPT.",
    "Las comprobaciones se toman como estaban al ejecutarse; si cambian los datos del levantamiento hay que repetirlas.",
    "Sin márgenes normativos ni protecciones (RF-14) en la factibilidad; ninguna alternativa queda aprobada.",
]


# --- storage ---------------------------------------------------------------------------------------------

def _validate_config(conn: sqlite3.Connection, config: dict) -> None:
    for key, category in (("module_id", "pv_module"), ("inverter_id", "inverter"), ("battery_id", "battery")):
        if config.get(key):
            row, _, _ = catalog.current_params(conn, config[key])
            if row["category"] != category:
                raise EngineError("invalid_params", f"El equipo de «{key}» no es de la categoría {category}.",
                                  {"equipment_id": config[key]})
    if bool(config.get("battery_id")) != bool(config.get("battery_count")):
        raise EngineError("invalid_params", "Indique la batería y su cantidad juntas.")
    for item in config.get("accessories") or []:
        if item["status"] == "explicit" and item.get("unit_cost") is not None and not (item.get("cost_source") or "").strip():
            raise EngineError("invalid_params", f"El accesorio «{item['description']}» tiene precio sin fuente.")
    for key, price in (config.get("prices") or {}).items():
        if not price["source"].strip():
            raise EngineError("invalid_params", f"El precio de «{key}» necesita fuente (cotización, lista de precios).")


def _summary(row: sqlite3.Row) -> dict:
    return {"alternative_id": row["id"], "project_id": row["project_id"], "name": row["name"],
            "config": json.loads(row["config_json"]), "recommended": bool(row["recommended"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def _fetch(conn: sqlite3.Connection, alternative_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM alternatives WHERE id = ?", (alternative_id,)).fetchone()
    if row is None:
        raise EngineError("not_found", "La alternativa no existe.", {"alternative_id": alternative_id})
    return row


def add(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.require_editable(ctx.conn, project_id)
    count = ctx.conn.execute("SELECT COUNT(*) FROM alternatives WHERE project_id = ?", (project_id,)).fetchone()[0]
    if count >= MAX_ALTERNATIVES:
        raise EngineError("limit_reached", f"Un proyecto admite como máximo {MAX_ALTERNATIVES} alternativas.")
    if ctx.conn.execute("SELECT 1 FROM alternatives WHERE project_id = ? AND name = ?",
                        (project_id, params["name"])).fetchone():
        raise EngineError("duplicate", "Ya existe una alternativa con ese nombre en el proyecto.")
    _validate_config(ctx.conn, params["config"])
    alt_id, now = str(uuid.uuid4()), utcnow()
    ctx.conn.execute("INSERT INTO alternatives (id, project_id, name, config_json, created_at, updated_at)"
                     " VALUES (?, ?, ?, ?, ?, ?)",
                     (alt_id, project_id, params["name"], json.dumps(params["config"], sort_keys=True, ensure_ascii=False),
                      now, now))
    audit(ctx.conn, "alternative", alt_id, "create", new={"name": params["name"], "config": params["config"]})
    return _summary(_fetch(ctx.conn, alt_id))


def update(ctx: Context, params: dict) -> dict:
    row = _fetch(ctx.conn, params["alternative_id"])
    projects.require_editable(ctx.conn, row["project_id"])
    _validate_config(ctx.conn, params["config"])
    name = params.get("name") or row["name"]
    if name != row["name"] and ctx.conn.execute("SELECT 1 FROM alternatives WHERE project_id = ? AND name = ?",
                                                (row["project_id"], name)).fetchone():
        raise EngineError("duplicate", "Ya existe una alternativa con ese nombre en el proyecto.")
    # A changed configuration must be evaluated again before it can be recommended.
    ctx.conn.execute("UPDATE alternatives SET name = ?, config_json = ?, recommended = 0, updated_at = ? WHERE id = ?",
                     (name, json.dumps(params["config"], sort_keys=True, ensure_ascii=False), utcnow(), row["id"]))
    audit(ctx.conn, "alternative", row["id"], "update", old={"name": row["name"], "config": json.loads(row["config_json"]),
                                                             "recommended": bool(row["recommended"])},
          new={"name": name, "config": params["config"], "recommended": False}, reason=params.get("reason"))
    return _summary(_fetch(ctx.conn, row["id"]))


def list_(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    rows = ctx.conn.execute("SELECT * FROM alternatives WHERE project_id = ? ORDER BY rowid", (params["project_id"],))
    return {"alternatives": [_summary(r) for r in rows]}


def set_recommended(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.require_editable(ctx.conn, project_id)
    current = ctx.conn.execute("SELECT id FROM alternatives WHERE project_id = ? AND recommended = 1",
                               (project_id,)).fetchone()
    alt_id = params.get("alternative_id")
    if alt_id:
        row = _fetch(ctx.conn, alt_id)
        if row["project_id"] != project_id:
            raise EngineError("not_found", "La alternativa no pertenece a este proyecto.", {"alternative_id": alt_id})
        evaluation = evaluate(ctx.conn, projects.fetch(ctx.conn, project_id), row)
        if evaluation["feasibility"] != "feasible":
            raise EngineError("not_recommendable",
                              "Solo se puede recomendar una alternativa factible con todas sus comprobaciones vigentes.",
                              {"feasibility": evaluation["feasibility"], "issues": evaluation["issues"]})
    ctx.conn.execute("UPDATE alternatives SET recommended = 0 WHERE project_id = ?", (project_id,))
    if alt_id:
        ctx.conn.execute("UPDATE alternatives SET recommended = 1 WHERE id = ?", (alt_id,))
    audit(ctx.conn, "project", project_id, "set_recommended_alternative",
          old={"alternative_id": current["id"] if current else None}, new={"alternative_id": alt_id},
          reason=params.get("reason"))
    return {"project_id": project_id, "recommended_alternative_id": alt_id}


# --- evaluation ------------------------------------------------------------------------------------------

def _label(row: sqlite3.Row, rev: int) -> str:
    return f"{row['manufacturer']} {row['model']} rev. {rev}"


def _latest(conn: sqlite3.Connection, project_id: str, method_id: str, match) -> dict | None:
    for (raw,) in conn.execute("SELECT result_json FROM calc_runs WHERE project_id = ? AND method_id = ?"
                               " ORDER BY rowid DESC", (project_id, method_id)):
        run = json.loads(raw)
        if match(run):
            return run
    return None


def _inputs(run: dict) -> dict:
    return {i["name"]: i for i in run["inputs"]}


def evaluate(conn: sqlite3.Connection, project: dict, row: sqlite3.Row) -> dict:
    cfg = json.loads(row["config_json"])
    pid = row["project_id"]
    issues: list[dict] = []
    prices = cfg.get("prices") or {}

    def issue(severity: str, code: str, message: str) -> None:
        issues.append({"severity": severity, "code": code, "message": message})

    equipment = {}
    for key, category in (("module", "pv_module"), ("inverter", "inverter"), ("battery", "battery")):
        if cfg.get(f"{key}_id"):
            eq_row, eq_params, rev = catalog.current_params(conn, cfg[f"{key}_id"])
            equipment[key] = (eq_row, eq_params, rev)
            missing = catalog.missing_required(category, eq_params)
            if missing:
                issue("blocking", "incomplete_equipment", f"Ficha incompleta de {_label(eq_row, rev)}: falta {', '.join(missing)}.")

    # Bill of materials.
    bom, cost_complete, cost = [], True, 0.0
    for key in ("module", "inverter", "battery"):
        if key not in equipment:
            continue
        eq_row, _, rev = equipment[key]
        qty = cfg[f"{key}_count"]
        price = prices.get(key)
        line = {"item": key, "description": _label(eq_row, rev), "equipment_id": eq_row["id"], "quantity": qty,
                "unit": "u", "status": "priced" if price else "price_pending"}
        if price:
            line.update(unit_cost=price["unit_cost"], subtotal=round(qty * price["unit_cost"], 2), cost_source=price["source"])
            cost += qty * price["unit_cost"]
        else:
            cost_complete = False
        bom.append(line)
    for acc in cfg.get("accessories") or []:
        line = {"item": "accessory", "description": acc["description"], "quantity": acc["quantity"], "unit": acc["unit"]}
        if acc["status"] == "pending":
            line["status"] = "item_pending"
            cost_complete = False
        elif acc.get("unit_cost") is None:
            line["status"] = "price_pending"
            cost_complete = False
        else:
            line.update(status="priced", unit_cost=acc["unit_cost"], subtotal=round(acc["quantity"] * acc["unit_cost"], 2),
                        cost_source=acc["cost_source"])
            cost += acc["quantity"] * acc["unit_cost"]
        bom.append(line)

    metrics: dict = {"cost_complete": cost_complete, "known_cost": round(cost, 2)}
    if not issues:
        mod_row, mod, mod_rev = equipment["module"]
        inv_row, inv, inv_rev = equipment["inverter"]
        n_mod, n_inv = cfg["module_count"], cfg["inverter_count"]
        pdc = n_mod * catalog.quantity(mod, "pmax", "kW")
        pac = n_inv * catalog.quantity(inv, "ac_nominal_power", "kW")
        metrics.update(dc_power_kwp=round(pdc, 4), ac_power_kw=round(pac, 4), dc_ac_ratio=round(pdc / pac, 4))
        if cost_complete and pdc > 0:
            metrics["cost_per_wp"] = round(cost / (pdc * 1000), 4)
        mod_label, inv_label = _label(mod_row, mod_rev), _label(inv_row, inv_rev)

        # Strings (RF-11): the latest check made with the current revisions of both datasheets.
        sc = _latest(conn, pid, "string_configuration_check",
                     lambda r: r["status"] != "not_computable" and _inputs(r).get("module", {}).get("value") == mod_label
                     and _inputs(r).get("inverter", {}).get("value") == inv_label)
        if sc is None:
            issue("unverified", "strings_not_checked",
                  "No hay una comprobación de strings vigente para este módulo e inversor (pestaña Eléctrico).")
        else:
            series, parallel = sc["details"]["valid_series"], sc["details"]["valid_parallel_per_mppt"]
            mppt = inv["mppt_count"]["value"] * n_inv
            fits = [n for n in series if n_mod % n == 0 and parallel and n_mod // n <= mppt * max(parallel)]
            if not fits:
                issue("blocking", "no_string_arrangement",
                      f"{n_mod} módulos no se reparten en strings iguales válidos (en serie: "
                      f"{f'{series[0]} a {series[-1]}' if series else 'ninguna longitud válida'}; "
                      f"hasta {max(parallel) if parallel else 0} strings por MPPT en {mppt} MPPT).")
            else:
                metrics["string_arrangements"] = [{"modules_in_series": n, "strings": n_mod // n} for n in fits]

        # Inverter vs supply and topology (RF-12).
        ic = _latest(conn, pid, "inverter_supply_compatibility",
                     lambda r: _inputs(r).get("inverter", {}).get("value") == inv_label)
        verdict = next((o["value"] for o in ic["outputs"] if o["name"] == "compatibility"), None) if ic else None
        if verdict == "incompatible":
            issue("blocking", "inverter_incompatible", "La comprobación del inversor lo excluye (RF-12).")
        elif verdict == "review_required":
            issue("unverified", "inverter_review_required", "El inversor requiere revisión técnica (RF-12).")
        elif verdict != "compatible":
            issue("unverified", "inverter_not_checked", "No hay una comprobación vigente del inversor frente a la acometida.")
        max_dc = catalog.quantity(inv, "max_dc_power", "kW")
        if max_dc is not None and pdc > max_dc * n_inv:
            issue("blocking", "dc_power_above_inverter_max",
                  f"P_dc {pdc:.2f} kWp supera la potencia DC máxima de la ficha ({max_dc * n_inv:.2f} kW).")

        # Battery against the inverter datasheet.
        if "battery" in equipment:
            _, bat, _ = equipment["battery"]
            if inv["type"]["value"] == "grid_tie":
                issue("blocking", "battery_on_grid_tie_inverter", "Un inversor de red sin baterías no admite la batería.")
            else:
                vmin, vmax = catalog.quantity(inv, "battery_voltage_min", "V"), catalog.quantity(inv, "battery_voltage_max", "V")
                vbat = catalog.quantity(bat, "nominal_voltage", "V")
                if vmin is None or vmax is None:
                    issue("unverified", "battery_voltage_unknown", "La ficha del inversor no da el rango de tensión de batería.")
                elif not vmin <= vbat <= vmax:
                    issue("blocking", "battery_voltage_out_of_range",
                          f"Batería de {vbat:g} V fuera del rango del inversor ({vmin:g}–{vmax:g} V).")
            metrics["battery_energy_kwh"] = round(catalog.quantity(bat, "nominal_energy", "kWh") * cfg["battery_count"], 3)
        if project["topology"] == "off_grid" and "battery" not in equipment:
            issue("blocking", "off_grid_without_battery", "Un sistema aislado necesita batería.")

        # Room on the surfaces (RF-09): latest layout of this module on each surface.
        capacity, seen = 0, set()
        for (raw,) in conn.execute("SELECT result_json FROM calc_runs WHERE project_id = ? AND method_id = ?"
                                   " AND status <> 'not_computable' ORDER BY rowid DESC", (pid, "module_grid_layout")):
            run = json.loads(raw)
            ins = _inputs(run)
            surface = ins["surface"]["value"]
            if ins.get("module_equipment", {}).get("value") == mod_label and surface not in seen:
                seen.add(surface)
                capacity += next(o["value"] for o in run["outputs"] if o["name"] == "module_count")
        if not seen:
            issue("unverified", "layout_not_checked", "No hay una distribución vigente de este módulo en las superficies.")
        elif capacity < n_mod:
            issue("blocking", "modules_do_not_fit", f"Caben {capacity} módulos en las superficies distribuidas; se piden {n_mod}.")
        else:
            metrics["layout_capacity_modules"] = capacity

        sim = _latest(conn, pid, "pv_hourly_simulation",
                      lambda r: r["status"] != "not_computable" and _inputs(r).get("module", {}).get("value") == mod_label
                      and _inputs(r).get("inverter", {}).get("value") == inv_label
                      and _inputs(r).get("modules_count", {}).get("value") == n_mod
                      and _inputs(r).get("inverter_count", {}).get("value") == n_inv)
        if sim:
            out = {o["name"]: o["value"] for o in sim["outputs"]}
            metrics["annual_ac_energy_kwh"] = out.get("annual_ac_energy")
            metrics["specific_yield"] = out.get("specific_yield")
            metrics["simulation_run_id"] = sim["run_id"]

    feasibility = ("infeasible" if any(i["severity"] == "blocking" for i in issues)
                   else "unverified" if issues else "feasible")
    return {"alternative_id": row["id"], "name": row["name"], "recommended": bool(row["recommended"]),
            "currency": cfg["currency"], "feasibility": feasibility, "issues": issues, "bom": bom, "metrics": metrics}


def calc_compare(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    project = projects.fetch(ctx.conn, project_id)
    rows = ctx.conn.execute("SELECT * FROM alternatives WHERE project_id = ? ORDER BY rowid", (project_id,)).fetchall()
    inputs = [{"name": "alternative", "value": f"{r['name']} ({r['updated_at']})", "unit": None, "provenance": "estimated",
               "ref": r["id"]} for r in rows]
    errors, warnings = [], []
    if not rows:
        errors.append({"code": "no_alternatives", "message": "El proyecto no tiene alternativas."})
    elif len(rows) < 3:
        warnings.append({"code": "fewer_than_three",
                         "message": f"Hay {len(rows)} alternativa(s); la ERS pide comparar al menos tres."})
    evaluations = [evaluate(ctx.conn, project, r) for r in rows]
    for e in evaluations:
        if e["recommended"] and e["feasibility"] != "feasible":
            ctx.conn.execute("UPDATE alternatives SET recommended = 0 WHERE id = ?", (e["alternative_id"],))
            audit(ctx.conn, "alternative", e["alternative_id"], "recommendation_withdrawn",
                  old={"recommended": True}, new={"recommended": False}, reason="La alternativa dejó de ser factible.")
            e["recommended"] = False
            warnings.append({"code": "recommendation_withdrawn",
                             "message": f"«{e['name']}» dejó de ser factible y ya no está recomendada."})
    outputs = [] if errors else [
        {"name": "alternatives_count", "value": len(rows), "unit": None, "provenance": "computed"},
        {"name": "feasible_count", "value": sum(e["feasibility"] == "feasible" for e in evaluations), "unit": None,
         "provenance": "computed"},
        {"name": "unverified_count", "value": sum(e["feasibility"] == "unverified" for e in evaluations), "unit": None,
         "provenance": "computed"},
        {"name": "infeasible_count", "value": sum(e["feasibility"] == "infeasible" for e in evaluations), "unit": None,
         "provenance": "computed"},
    ]
    assumptions = [{"code": "no_automatic_approval",
                    "message": "La comparación no aprueba ninguna alternativa; la recomendación es una decisión del usuario."}]
    return calc_runs.finish(ctx, project_id, COMPARE_METHOD, inputs, outputs, sources=COMPARE_SOURCES,
                            assumptions=assumptions, warnings=warnings, errors=errors, constraints=COMPARE_CONSTRAINTS,
                            details=None if errors else {"alternatives": evaluations})
