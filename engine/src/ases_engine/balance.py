"""RF-17 — Hourly energy balance with battery, grid and outages (self-consumption dispatch).

Energies are AC kWh per one-hour interval. Inputs are earlier calculation runs (PV simulation, load profile), so
every balance points to the exact runs it used."""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import calc_runs, catalog, projects
from .context import Context
from .errors import EngineError

BALANCE_METHOD = {
    "id": "hourly_energy_balance",
    "version": "1.1.0",
    "description": (
        "Por hora, despacho de autoconsumo: FV → carga; excedente → batería (límites de potencia y SOC, η_c) → red si "
        "se permite exportar, si no se recorta; déficit → batería (límites de potencia, SOC y capacidad AC libre del "
        "inversor, η_d) → red si hay servicio, si no es energía no servida. La batería no se carga desde la red. En "
        "cada hora: FV = FV→carga + carga de batería + exportación + recorte y carga = FV→carga + descarga + "
        "importación + no servida."
    ),
}
BALANCE_SOURCES = [
    "ERS ASES Rev. 0.1, RF-17: consumo, generación, importación, exportación, carga/descarga, recorte y energía no "
    "servida por intervalo; límites de SOC, potencia y estrategia de despacho; on-grid sin respaldo deja de alimentar "
    "cargas durante apagones.",
    "Conservación de la energía en cada intervalo; SOC = energía almacenada / energía nominal.",
]
BALANCE_CONSTRAINTS = [
    "Una sola estrategia de despacho (autoconsumo); sin carga desde la red ni optimización por tarifa.",
    "Resolución horaria: no representa arranques, picos dentro de la hora ni la potencia instantánea de respaldo.",
    "Durante un apagón con respaldo se intenta alimentar toda la carga del perfil, no solo las cargas críticas.",
    "Sin degradación de la batería ni de los módulos (RF-18).",
]
ENERGY_TOLERANCE_KWH = 1e-9
SIM_METHOD_ID = "pv_hourly_simulation"
ESTIMATED_PROFILE_METHOD_ID = "estimated_daily_load_profile"


def _run(conn: sqlite3.Connection, run_id: str, project_id: str, method_id: str, what: str) -> dict:
    row = conn.execute("SELECT * FROM calc_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None or row["project_id"] != project_id:
        raise EngineError("not_found", f"No existe ese cálculo de {what} en este proyecto.", {"run_id": run_id})
    if row["method_id"] != method_id:
        raise EngineError("invalid_params", f"El cálculo indicado no es de {what}.",
                          {"run_id": run_id, "method_id": row["method_id"]})
    return json.loads(row["result_json"])


def _local(utc: datetime, tz: ZoneInfo | None, offset_hours: float) -> datetime:
    if tz is not None:
        return utc.astimezone(tz).replace(tzinfo=None)
    return (utc + timedelta(hours=offset_hours)).replace(tzinfo=None)


def _measured_typical_day(conn: sqlite3.Connection, profile_id: str, project_id: str) -> tuple[list[float], dict]:
    """Mean hourly energy by local hour over the measured profile (gaps are left out, not filled)."""
    p = conn.execute("SELECT * FROM load_profiles WHERE id = ?", (profile_id,)).fetchone()
    if p is None or p["project_id"] != project_id:
        raise EngineError("not_found", "No existe ese perfil medido en este proyecto.", {"profile_id": profile_id})
    tz = ZoneInfo(p["timezone"])
    per_hour = 60 // p["resolution_minutes"]
    sums, counts = [0.0] * 24, [0] * 24
    for r in conn.execute("SELECT interval_start_utc, energy_kwh FROM load_profile_points WHERE profile_id = ?",
                          (profile_id,)):
        h = datetime.fromisoformat(r[0]).astimezone(tz).hour
        sums[h] += r[1]
        counts[h] += 1
    return [sums[h] / counts[h] * per_hour if counts[h] else math.nan for h in range(24)], dict(p)


def _outage_mask(local_times: list[datetime], params: dict) -> list[bool]:
    windows = []
    for w in params.get("daily_outage_windows") or []:
        try:
            a, b = (datetime.strptime(w[k], "%H:%M") for k in ("from", "to"))
        except ValueError as exc:
            raise EngineError("invalid_schedule", "Hora no válida en una ventana de apagón (HH:MM).", {"window": w}) from exc
        if a.minute or b.minute or a == b:
            raise EngineError("invalid_schedule", "Las ventanas de apagón deben empezar y terminar en hora en punto y "
                                                  "no pueden durar cero horas (resolución horaria).", {"window": w})
        windows.append((a.hour, b.hour))
    events = []
    for e in params.get("outage_events") or []:
        try:
            a, b = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
        except ValueError as exc:
            raise EngineError("invalid_schedule", "Fecha no válida en un apagón (ISO 8601, hora local).", {"event": e}) from exc
        if a.tzinfo or b.tzinfo or a.minute or b.minute or a.second or b.second or b <= a:
            raise EngineError("invalid_schedule", "Cada apagón necesita inicio y fin en hora local en punto, con fin "
                                                  "posterior al inicio.", {"event": e})
        events.append((a, b))

    def out(t: datetime) -> bool:
        for a, b in windows:
            if (a < b and a <= t.hour < b) or (a > b and (t.hour >= a or t.hour < b)):
                return True
        return any(a <= t < b for a, b in events)

    return [out(t) for t in local_times]


def calc_energy_balance(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    project = projects.fetch(ctx.conn, project_id)
    topology = project["topology"]
    pv_run = _run(ctx.conn, params["pv_run_id"], project_id, SIM_METHOD_ID, "simulación FV")
    errors: list[dict] = []
    assumptions: list[dict] = [{
        "code": "typical_load_day",
        "message": "El consumo se representa con un día tipo de 24 h que se repite todos los días del período.",
    }]
    warnings: list[dict] = []
    inputs: list[dict] = [
        {"name": "pv_simulation_run", "value": params["pv_run_id"], "unit": None, "provenance": "computed",
         "ref": pv_run["input_hash"]},
        {"name": "topology", "value": topology or "unknown", "unit": None,
         "provenance": "documentary" if topology else "unknown"},
        {"name": "dispatch_strategy", "value": params["dispatch_strategy"], "unit": None, "provenance": "estimated"},
        {"name": "export_allowed", "value": params["export_allowed"], "unit": None, "provenance": "estimated"},
    ]
    if topology is None:
        errors.append({"code": "missing_topology",
                       "message": "El proyecto no tiene topología (red, híbrido o aislado): no se supone ninguna."})
    hourly = (pv_run.get("details") or {}).get("hourly")
    if pv_run["status"] == "not_computable" or not hourly or "utc_offset_hours" not in hourly:
        raise EngineError("invalid_params", "La simulación FV indicada no tiene serie horaria utilizable; vuelva a "
                                            "simular.", {"run_id": params["pv_run_id"]})

    # Load: an estimated-profile run or a measured profile, reduced to a typical day.
    if bool(params.get("load_run_id")) == bool(params.get("load_profile_id")):
        raise EngineError("invalid_params", "Indique un perfil de carga: un cálculo de perfil estimado o un perfil medido.")
    if params.get("load_run_id"):
        lrun = _run(ctx.conn, params["load_run_id"], project_id, ESTIMATED_PROFILE_METHOD_ID, "perfil de carga estimado")
        out = {o["name"]: o["value"] for o in lrun["outputs"]}
        if lrun["status"] == "not_computable":
            raise EngineError("invalid_params", "El perfil estimado indicado no es calculable.")
        day = [float(out[f"hourly_energy_h{h:02d}"]) for h in range(24)]
        inputs.append({"name": "load_profile", "value": "estimated_run", "unit": None, "provenance": "estimated",
                       "ref": params["load_run_id"]})
    else:
        day, prof = _measured_typical_day(ctx.conn, params["load_profile_id"], project_id)
        missing = [h for h, v in enumerate(day) if math.isnan(v)]
        if missing:
            errors.append({"code": "load_profile_incomplete",
                           "message": f"El perfil medido no tiene datos en las horas locales {missing}; no se rellenan.",
                           "details": {"missing_hours": missing}})
        assumptions.append({"code": "measured_profile_averaged",
                            "message": "El perfil medido se resume en la energía media de cada hora local."})
        inputs.append({"name": "load_profile", "value": prof["name"], "unit": None, "provenance": prof["provenance"],
                       "ref": f"sha256:{prof['source_sha256']}"})

    # Battery from the catalog.
    battery = None
    if params.get("battery_id"):
        row, bp, rev = catalog.current_params(ctx.conn, params["battery_id"])
        count = params.get("battery_count", 1)
        if row["category"] != "battery":
            errors.append({"code": "wrong_category", "message": "El equipo elegido como batería no es una batería."})
        elif catalog.missing_required("battery", bp):
            errors.append({"code": "incomplete_equipment", "message": "Ficha de batería incompleta: falta "
                           + ", ".join(catalog.missing_required("battery", bp)) + "."})
        elif "round_trip_efficiency" not in bp:
            errors.append({"code": "missing_battery_efficiency",
                           "message": "La ficha de la batería no da la eficiencia de ida y vuelta: no se simula."})
        else:
            q = catalog.quantity
            e_nom = q(bp, "nominal_energy", "kWh") * count
            v_nom = q(bp, "nominal_voltage", "V")
            dod = bp["max_depth_of_discharge"]["value"] / 100
            eta_rt = bp["round_trip_efficiency"]["value"] / 100
            if not (0 < dod <= 1 and 0 < eta_rt <= 1):
                errors.append({"code": "invalid_battery_data",
                               "message": "La profundidad de descarga y la eficiencia deben estar entre 0 y 100 %."})
            else:
                soc_min = 1 - dod
                soc_max = params.get("max_soc_percent", 100) / 100
                init = params.get("initial_soc_percent")
                if init is None:
                    init_soc = soc_min
                    assumptions.append({"code": "initial_soc_minimum",
                                        "message": "Sin SOC inicial declarado: se empieza con la batería en su mínimo."})
                else:
                    init_soc = init / 100
                if not soc_min <= init_soc <= soc_max or soc_max <= soc_min:
                    errors.append({"code": "invalid_soc",
                                   "message": f"El SOC inicial y el máximo deben estar entre el mínimo de la ficha "
                                              f"({soc_min * 100:g} %) y 100 %."})
                eta = math.sqrt(eta_rt)
                assumptions += [
                    {"code": "symmetric_battery_efficiency",
                     "message": f"La eficiencia de ida y vuelta ({eta_rt * 100:g} %) se reparte por igual entre carga "
                                f"y descarga (η = {eta:.4f} cada una)."},
                    {"code": "battery_power_from_current",
                     "message": "La potencia máxima de la batería se estima como corriente continua máxima × tensión "
                                "nominal de la ficha."},
                ]
                battery = {
                    "e_nom": e_nom, "soc_min": soc_min, "soc_max": soc_max, "soc0": init_soc, "eta": eta,
                    "p_charge": q(bp, "max_continuous_charge_current", "A") * v_nom / 1000 * count,
                    "p_discharge": q(bp, "max_continuous_discharge_current", "A") * v_nom / 1000 * count,
                }
                inputs.append({"name": "battery", "value": f"{row['manufacturer']} {row['model']} rev. {rev} × {count}",
                               "unit": None, "provenance": "documentary", "ref": row["id"]})
    if topology == "off_grid" and battery is None and not errors:
        errors.append({"code": "off_grid_requires_battery",
                       "message": "Un sistema aislado necesita una batería del catálogo para el balance."})

    has_outages = bool(params.get("daily_outage_windows") or params.get("outage_events"))
    if has_outages and not (params.get("outage_source") or "").strip():
        errors.append({"code": "missing_source", "message": "Indique la fuente de los apagones declarados."})
    if has_outages:
        inputs.append({"name": "outages", "value": json.dumps({"daily": params.get("daily_outage_windows") or [],
                                                               "events": params.get("outage_events") or []},
                                                              sort_keys=True),
                       "unit": None, "provenance": "documentary", "ref": params.get("outage_source") or ""})
    elif topology in ("on_grid", "hybrid"):
        warnings.append({"code": "no_outages_declared",
                         "message": "No se declararon apagones: se supone servicio de red continuo."})

    if errors:
        return calc_runs.finish(ctx, project_id, BALANCE_METHOD, inputs, [], sources=BALANCE_SOURCES,
                                assumptions=assumptions, warnings=warnings, errors=errors, constraints=BALANCE_CONSTRAINTS)

    pv = [float(v) for v in hourly["pv_ac_kwh"]]
    start = datetime.fromisoformat(hourly["interval_start_utc"]).astimezone(timezone.utc)
    tz = ZoneInfo(hourly["timezone"]) if hourly.get("timezone") else None
    local = [_local(start + timedelta(hours=i), tz, hourly["utc_offset_hours"]) for i in range(len(pv))]
    outage = _outage_mask(local, params)
    pv_out = {o["name"]: o["value"] for o in pv_run["outputs"]}
    pac0 = float(pv_out["ac_nominal_power"])
    can_island = topology in ("hybrid", "off_grid") and battery is not None
    if not can_island and topology != "off_grid" and any(outage):
        assumptions.append({"code": "no_island_operation",
                            "message": "Sin batería en un sistema conectado a red, el inversor se desconecta durante "
                                       "el apagón (anti-isla): la FV se pierde y la carga queda sin servir."})

    keys = ("load", "pv", "pv_to_load", "charge", "discharge", "grid_import", "grid_export", "curtailed", "unserved")
    tot = dict.fromkeys(keys, 0.0)
    series = {k: [] for k in ("grid_import_kwh", "grid_export_kwh", "unserved_kwh", "soc_percent")}
    monthly: dict[str, dict[str, float]] = {}
    base_import = 0.0
    soc = battery["soc0"] if battery else 0.0
    soc_seen = [soc, soc]
    stored0 = soc * battery["e_nom"] if battery else 0.0
    unserved_hours = 0
    for i, (p, t, off) in enumerate(zip(pv, local, outage)):
        load = day[t.hour]
        grid_up = topology != "off_grid" and not off
        f = dict.fromkeys(keys, 0.0)
        f["load"], f["pv"] = load, p
        if not grid_up and not can_island:
            f["curtailed"], f["unserved"] = p, load
        else:
            f["pv_to_load"] = min(p, load)
            surplus, deficit = p - f["pv_to_load"], load - f["pv_to_load"]
            if battery:
                room = (battery["soc_max"] - soc) * battery["e_nom"] / battery["eta"]
                f["charge"] = max(0.0, min(surplus, battery["p_charge"], room))
                soc += f["charge"] * battery["eta"] / battery["e_nom"]
                surplus -= f["charge"]
                avail = (soc - battery["soc_min"]) * battery["e_nom"] * battery["eta"]
                f["discharge"] = max(0.0, min(deficit, battery["p_discharge"], avail, max(0.0, pac0 - p)))
                soc -= f["discharge"] / battery["eta"] / battery["e_nom"]
                deficit -= f["discharge"]
            if grid_up and params["export_allowed"]:
                f["grid_export"] = surplus
            else:
                f["curtailed"] = surplus
            if grid_up:
                f["grid_import"] = deficit
            else:
                f["unserved"] = deficit
        # Invariants (RF-17 acceptance): energy conserved in every interval, SOC within limits.
        if (abs(f["pv"] - f["pv_to_load"] - f["charge"] - f["grid_export"] - f["curtailed"]) > ENERGY_TOLERANCE_KWH
                or abs(f["load"] - f["pv_to_load"] - f["discharge"] - f["grid_import"] - f["unserved"]) > ENERGY_TOLERANCE_KWH):
            raise RuntimeError(f"energy not conserved at interval {i}")
        if battery and not battery["soc_min"] - 1e-9 <= soc <= battery["soc_max"] + 1e-9:
            raise RuntimeError(f"SOC out of limits at interval {i}: {soc}")
        soc_seen = [min(soc_seen[0], soc), max(soc_seen[1], soc)]
        for k in keys:
            tot[k] += f[k]
        unserved_hours += f["unserved"] > ENERGY_TOLERANCE_KWH
        # Base case (no PV, no battery): the whole load comes from the grid whenever there is service.
        base = load if grid_up else 0.0
        base_import += base
        key = f"{t.month:02d}" if hourly.get("weather_kind") == "typical_year" else f"{t.year:04d}-{t.month:02d}"
        m = monthly.setdefault(key, dict.fromkeys(("load_kwh", "base_import_kwh", "grid_import_kwh", "grid_export_kwh",
                                                   "pv_self_consumed_kwh"), 0.0))
        m["load_kwh"] += load
        m["base_import_kwh"] += base
        m["grid_import_kwh"] += f["grid_import"]
        m["grid_export_kwh"] += f["grid_export"]
        m["pv_self_consumed_kwh"] += f["pv_to_load"] + f["charge"]
        series["grid_import_kwh"].append(round(f["grid_import"], 6))
        series["grid_export_kwh"].append(round(f["grid_export"], 6))
        series["unserved_kwh"].append(round(f["unserved"], 6))
        series["soc_percent"].append(round(soc * 100, 4) if battery else None)

    out = []
    def add(name: str, value: float, unit: str | None, digits: int = 3) -> None:
        out.append({"name": name, "value": round(value, digits), "unit": unit, "provenance": "computed"})
    add("load_energy", tot["load"], "kWh")
    add("pv_energy", tot["pv"], "kWh")
    add("pv_self_consumed", tot["pv"] - tot["grid_export"] - tot["curtailed"], "kWh")
    add("base_grid_import", base_import, "kWh")
    add("grid_import", tot["grid_import"], "kWh")
    add("grid_export", tot["grid_export"], "kWh")
    add("pv_curtailed", tot["curtailed"], "kWh")
    add("unserved_energy", tot["unserved"], "kWh")
    out.append({"name": "unserved_hours", "value": int(unserved_hours), "unit": "h", "provenance": "computed"})
    out.append({"name": "outage_hours", "value": int(sum(outage)), "unit": "h", "provenance": "computed"})
    if tot["load"] > 0:
        add("self_sufficiency", 100 * (1 - (tot["grid_import"] + tot["unserved"]) / tot["load"]), "%", 2)
    if tot["pv"] > 0:
        add("self_consumption", 100 * (tot["pv"] - tot["grid_export"] - tot["curtailed"]) / tot["pv"], "%", 2)
    if battery:
        losses = tot["charge"] - tot["discharge"] - (soc * battery["e_nom"] - stored0)
        add("battery_charge", tot["charge"], "kWh")
        add("battery_discharge", tot["discharge"], "kWh")
        add("battery_losses", losses, "kWh")
        add("soc_min_reached", soc_seen[0] * 100, "%", 2)
        add("soc_max_reached", soc_seen[1] * 100, "%", 2)
        add("battery_equivalent_cycles", tot["discharge"] / (battery["e_nom"] * (battery["soc_max"] - battery["soc_min"])),
            None, 2)
    if tot["unserved"] > ENERGY_TOLERANCE_KWH:
        warnings.append({"code": "unserved_energy",
                         "message": f"Quedan {tot['unserved']:.1f} kWh sin servir en {unserved_hours} h."})
    details = {"weather_kind": hourly.get("weather_kind"),
               "monthly": [{"period": k, **{n: round(v, 6) for n, v in m.items()}} for k, m in sorted(monthly.items())],
               "hourly": {"interval_start_utc": hourly["interval_start_utc"], "step_minutes": 60,
                          "utc_offset_hours": hourly["utc_offset_hours"], "timezone": hourly.get("timezone"), **series}}
    return calc_runs.finish(ctx, project_id, BALANCE_METHOD, inputs, out, sources=BALANCE_SOURCES,
                            assumptions=assumptions, warnings=warnings, errors=[], constraints=BALANCE_CONSTRAINTS,
                            details=details)
