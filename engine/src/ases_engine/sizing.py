"""RF-10 (initial PV power) and RF-15 (battery energy). Both are preliminary estimates, not simulations."""

from __future__ import annotations

import math

from . import calc_runs, projects
from .context import Context
from .units import ureg

# Integer rounding guard: 5000/580 must give 9 and 5000/500 exactly 10, despite floating-point noise.
_EPS = 1e-9

PV_SIZING_METHOD = {
    "id": "pv_initial_sizing",
    "version": "1.0.0",
    "description": (
        "P_dc = E_objetivo / (HSP × PR); N = ⌈P_dc / P_módulo⌉; P_instalada = N × P_módulo. "
        "HSP en kWh/(m²·d) equivale a horas a 1 kW/m²."
    ),
}
PV_SIZING_SOURCES = [
    "ERS ASES Rev. 0.1, RF-10: «Pdc = Eobjetivo/(HSP × PR)»; caso: 20 kWh/día, 5 HSP, PR 0,8 → 5 kWp; 580 W → 9 módulos, 5,22 kWp.",
]

BATTERY_METHOD = {
    "id": "battery_energy_sizing",
    "version": "1.0.0",
    "description": (
        "E_útil = P_crítica × autonomía; E_nominal = E_útil / (DoD × η); "
        "E_con_reserva = E_nominal × (1 + reserva), con la reserva como fracción indicada por el usuario."
    ),
}
BATTERY_SOURCES = [
    "ERS ASES Rev. 0.1, RF-15: caso «1 kW por 4 h, DoD 0,8 y eficiencia 0,9 → 5,56 kWh nominales antes de reserva».",
]


def _q(name: str, value: object, unit: str | None, provenance: str = "estimated", ref: str | None = None) -> dict:
    item = {"name": name, "value": value, "unit": unit, "provenance": provenance}
    if ref:
        item["ref"] = ref
    return item


def _out(name: str, value: float, unit: str | None, decimals: int = 6) -> dict:
    return {"name": name, "value": round(value, decimals), "unit": unit, "provenance": "computed"}


def calc_pv_sizing(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    energy, hsp, pr, module_w = (params[k] for k in ("target_daily_energy_kwh", "hsp", "performance_ratio", "module_power_w"))
    prov = params.get("provenance", "estimated")
    inputs = [
        _q("target_daily_energy", energy, "kWh/d", prov),
        _q("hsp", hsp, "kWh/(m²·d)", prov),
        _q("performance_ratio", pr, None, prov),
        _q("module_power_stc", module_w, "W", prov),
    ]
    errors = []
    if hsp <= 0:
        errors.append({"code": "invalid_hsp", "message": "HSP debe ser mayor que cero."})
    if pr <= 0 or pr > 1:
        errors.append({"code": "invalid_pr", "message": "El PR debe estar entre 0 (excluido) y 1."})
    if energy <= 0:
        errors.append({"code": "invalid_energy", "message": "La energía objetivo debe ser mayor que cero."})
    outputs = []
    if not errors:
        pdc = ureg.Quantity(energy / (hsp * pr), "kW")
        count = math.ceil(pdc.to("W").magnitude / module_w - _EPS)
        installed = ureg.Quantity(count * module_w, "W").to("kW")
        outputs = [
            _out("required_dc_power", pdc.magnitude, "kWp"),
            _out("module_count", count, None, 0),
            _out("installed_dc_power", installed.magnitude, "kWp"),
        ]
    return calc_runs.finish(
        ctx, project_id, PV_SIZING_METHOD, inputs, outputs,
        sources=PV_SIZING_SOURCES,
        assumptions=[{"code": "estimate_not_simulation",
                      "message": "Estimación inicial: no es una simulación horaria ni garantiza cobertura del consumo."}],
        warnings=[], errors=errors,
        constraints=[
            "No comprueba que los módulos quepan en la superficie (RF-09) ni la configuración de strings (RF-11).",
            "HSP y PR son supuestos editables; su fuente debe documentarse.",
        ],
    )


def calc_battery_sizing(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    autonomy, dod, eff = params["autonomy_h"], params["depth_of_discharge"], params["efficiency"]
    reserve = params.get("reserve_fraction") or 0.0
    assumptions: list[dict] = []
    errors: list[dict] = []
    inputs: list[dict] = []

    if params.get("critical_power_w") is not None:
        power_w = params["critical_power_w"]
        inputs.append(_q("critical_power", power_w, "W", params.get("provenance", "estimated")))
    else:
        rows = ctx.conn.execute(
            "SELECT * FROM loads WHERE project_id = ? AND criticality = 'critical' ORDER BY rowid", (project_id,)
        ).fetchall()
        if not rows:
            errors.append({"code": "no_critical_loads",
                           "message": "No hay cargas marcadas como críticas ni potencia crítica indicada."})
        power_w = 0.0
        for r in rows:
            fu = r["utilization_factor"]
            if fu is None:
                fu = 1.0
                assumptions.append({"code": "utilization_factor_assumed",
                                    "message": f"Carga crítica «{r['name']}» sin factor de utilización: se asume 1.",
                                    "details": {"load_id": r["id"]}})
            power_w += r["power_w"] * r["quantity"] * fu
            inputs.append(_q("critical_load_power", r["power_w"] * r["quantity"] * fu, "W", r["provenance"], r["id"]))

    inputs += [_q("autonomy", autonomy, "h"), _q("depth_of_discharge", dod, None),
               _q("round_trip_efficiency", eff, None), _q("reserve_fraction", reserve, None)]
    if autonomy <= 0:
        errors.append({"code": "invalid_autonomy", "message": "La autonomía debe ser mayor que cero."})
    if not 0 < dod <= 1:
        errors.append({"code": "invalid_dod", "message": "La profundidad de descarga debe estar entre 0 (excluido) y 1."})
    if not 0 < eff <= 1:
        errors.append({"code": "invalid_efficiency", "message": "La eficiencia debe estar entre 0 (excluido) y 1."})
    if reserve < 0:
        errors.append({"code": "invalid_reserve", "message": "La reserva no puede ser negativa."})

    outputs = []
    if not errors:
        useful = ureg.Quantity(power_w * autonomy, "W*h").to("kWh").magnitude
        nominal = useful / (dod * eff)
        outputs = [
            _out("critical_power", power_w / 1000, "kW"),
            _out("useful_energy", useful, "kWh"),
            _out("nominal_energy_before_reserve", nominal, "kWh"),
            _out("nominal_energy_with_reserve", nominal * (1 + reserve), "kWh"),
        ]
    return calc_runs.finish(
        ctx, project_id, BATTERY_METHOD, inputs, outputs,
        sources=BATTERY_SOURCES,
        assumptions=assumptions + [{"code": "constant_critical_power",
                                    "message": "Potencia crítica constante durante toda la autonomía."}],
        warnings=[], errors=errors,
        constraints=[
            "No valida potencia continua/pico, corrientes, tensión, BMS ni compatibilidad con el inversor (requiere catálogo).",
            "No simula el SOC (RF-16/17).",
        ],
    )
