"""RF-18 — Economic evaluation: annual cash flow, savings, simple and discounted payback, NPV and IRR.

No tariff, charge, compensation rule or price is built in: every monetary input is declared with its source.
Without a tariff, monetary savings from the energy balance are not computed (ERS RF-18 acceptance)."""

from __future__ import annotations

import json
from datetime import date

from . import calc_runs, projects
from .context import Context
from .errors import EngineError

ECON_METHOD = {
    "id": "economic_evaluation",
    "version": "1.0.0",
    "description": (
        "Año 0: −inversión. Año y: ahorro_y − O&M·(1+e_om)^(y−1) − reposiciones_y. Con tarifa: ahorro_y = "
        "Σ_meses [factura(base) − factura(sistema_y)]·(1+e_t)^(y−1) + valor de exportación; la FV se degrada "
        "(1−d)^(y−1). VAN = Σ FC_y/(1+r)^y; TIR: r con VAN = 0 si los flujos cambian de signo una sola vez; "
        "retorno simple: primer año con flujo acumulado ≥ 0, interpolado dentro del año."
    ),
}
ECON_SOURCES = [
    "ERS ASES Rev. 0.1, RF-18: flujo anual, ahorro, retorno simple, VAN y TIR cuando sea definida; comparación "
    "base/sistema y sensibilidad; no valorar exportación sin regla; «tarifa desconocida bloquea ahorro monetario "
    "validado»; aceptación: inversión 100.000 y ahorro neto 20.000/año → retorno simple de 5 años.",
    "Valor actual neto y tasa interna de retorno: definiciones estándar de evaluación financiera de proyectos "
    "(flujos de fin de año, tasa de descuento anual constante).",
]
ECON_CONSTRAINTS = [
    "Las tarifas, cargos y reglas de compensación son datos del usuario con su fuente; el software no los verifica.",
    "Medición neta y otras reglas de compensación de la distribuidora: [PENDIENTE] de reglas revisadas (RO-01).",
    "Sin cargos por demanda, impuestos separados, financiamiento ni incentivos fiscales salvo que estén en los datos.",
    "No es una oferta comercial ni una garantía de ahorro.",
]
SENSITIVITY_STEPS_PERCENT = (-20, -10, 10, 20)   # analysis design, not a normative value
DISCOUNT_STEP_POINTS = 2.0
IRR_LOW, IRR_HIGH = -0.99, 10.0


# --- tariff ------------------------------------------------------------------------------------------

def _check_tariff(tariff: dict, today: date) -> tuple[list[dict], list[dict]]:
    errors, warnings = [], []
    blocks = tariff["energy_blocks"]
    limits = [b.get("up_to_kwh") for b in blocks]
    if any(x is None for x in limits[:-1]) or limits[-1] is not None:
        errors.append({"code": "invalid_tariff",
                       "message": "Los bloques de energía deben tener límite superior salvo el último, que cubre el resto."})
    elif any(b <= a for a, b in zip(limits[:-2], limits[1:-1])):
        errors.append({"code": "invalid_tariff", "message": "Los límites de los bloques deben ser crecientes."})
    if not tariff["source"].strip():
        errors.append({"code": "missing_source", "message": "Indique la fuente oficial de la tarifa."})
    try:
        valid_from = date.fromisoformat(tariff["valid_from"])
        valid_to = date.fromisoformat(tariff["valid_to"]) if tariff.get("valid_to") else None
    except ValueError:
        errors.append({"code": "invalid_tariff", "message": "Fechas de vigencia no válidas (AAAA-MM-DD)."})
        return errors, warnings
    if valid_from > today or (valid_to is not None and valid_to < today):
        warnings.append({"code": "tariff_not_in_force",
                         "message": f"La tarifa declarada no está vigente hoy ({today.isoformat()}): el ahorro no puede "
                                    "considerarse validado."})
    if not tariff.get("validity_confirmed"):
        warnings.append({"code": "tariff_validity_unconfirmed",
                         "message": "La vigencia de la tarifa no se ha confirmado con la fuente oficial (RO-01)."})
    return errors, warnings


def monthly_bill(energy_kwh: float, tariff: dict, price_factor: float = 1.0) -> float:
    """Bill for one month: fixed charge + energy charge by blocks (incremental or whole consumption)."""
    blocks = tariff["energy_blocks"]
    energy = 0.0
    if tariff["block_mode"] == "incremental":
        lower = 0.0
        for b in blocks:
            upper = b["up_to_kwh"] if b["up_to_kwh"] is not None else float("inf")
            energy += max(0.0, min(energy_kwh, upper) - lower) * b["price_per_kwh"]
            lower = upper
            if energy_kwh <= upper:
                break
    else:  # the price of the block reached applies to the whole month
        price = next(b["price_per_kwh"] for b in blocks if b["up_to_kwh"] is None or energy_kwh <= b["up_to_kwh"])
        energy = energy_kwh * price
    return tariff.get("fixed_charge_per_month", 0.0) + energy * price_factor


# --- cash-flow metrics -------------------------------------------------------------------------------

def npv(rate: float, flows: list[float]) -> float:
    return sum(cf / (1 + rate) ** y for y, cf in enumerate(flows))


def irr(flows: list[float]) -> float | None:
    """IRR by bisection; defined only for one sign change (conventional project) and a root in range."""
    signs = [cf > 0 for cf in flows if cf != 0]
    if sum(a != b for a, b in zip(signs, signs[1:])) != 1:
        return None
    lo, hi = IRR_LOW, IRR_HIGH
    f_lo, f_hi = npv(lo, flows), npv(hi, flows)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid, flows)
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def payback(flows: list[float], rate: float = 0.0) -> float | None:
    cumulative = flows[0]
    for y, cf in enumerate(flows[1:], start=1):
        value = cf / (1 + rate) ** y
        if cumulative + value >= 0 and value > 0:
            return y - 1 + (-cumulative) / value if cumulative < 0 else float(y - 1)
        cumulative += value
    return None


# --- main ----------------------------------------------------------------------------------------------

def _balance_months(ctx: Context, project_id: str, run_id: str) -> tuple[list[dict], dict]:
    row = ctx.conn.execute("SELECT * FROM calc_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None or row["project_id"] != project_id:
        raise EngineError("not_found", "No existe ese balance energético en este proyecto.", {"run_id": run_id})
    run = json.loads(row["result_json"])
    if row["method_id"] != "hourly_energy_balance":
        raise EngineError("invalid_params", "El cálculo indicado no es un balance energético.", {"run_id": run_id})
    months = (run.get("details") or {}).get("monthly")
    if run["status"] == "not_computable" or not months:
        raise EngineError("invalid_params", "El balance indicado no tiene datos mensuales; vuelva a calcularlo.",
                          {"run_id": run_id})
    return months, run


def _cash_flows(p: dict, year_savings: list[float], capex_factor: float = 1.0) -> list[float]:
    flows = [-p["capex"] * capex_factor]
    for y in range(1, p["horizon"] + 1):
        om = p["om"] * (1 + p["om_esc"]) ** (y - 1)
        flows.append(year_savings[y - 1] - om - p["replacements"].get(y, 0.0))
    return flows


def calc_economics(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    project = projects.fetch(ctx.conn, project_id)
    currency, horizon = params["currency"], params["horizon_years"]
    rate = params["discount_rate_percent"] / 100
    basis = params["savings_basis"]
    errors: list[dict] = []
    warnings: list[dict] = []
    assumptions: list[dict] = [{"code": "end_of_year_flows",
                                "message": "Los flujos se suponen al final de cada año; la inversión, en el año 0."}]

    capex_items = params["capex_items"]
    replacements: dict[int, float] = {}
    for r in params.get("replacements") or []:
        if r["year"] > horizon:
            errors.append({"code": "replacement_outside_horizon",
                           "message": f"La reposición «{r['description']}» del año {r['year']} cae fuera del horizonte."})
        replacements[r["year"]] = replacements.get(r["year"], 0.0) + r["amount"]
    inputs = [
        {"name": "currency", "value": currency, "unit": None, "provenance": "documentary"},
        {"name": "horizon", "value": horizon, "unit": "años", "provenance": "estimated"},
        {"name": "discount_rate", "value": params["discount_rate_percent"], "unit": "%", "provenance": "estimated",
         "ref": params.get("discount_rate_source") or ""},
        *[{"name": "capex_item", "value": f"{c['description']}: {c['amount']}", "unit": currency,
           "provenance": "documentary" if c.get("source") else "estimated", "ref": c.get("source") or ""}
          for c in capex_items],
        {"name": "om_annual", "value": params.get("om_annual", 0.0), "unit": f"{currency}/año", "provenance": "estimated"},
        {"name": "om_escalation", "value": params.get("om_escalation_percent", 0.0), "unit": "%/año", "provenance": "estimated"},
        *[{"name": "replacement", "value": f"año {r['year']}: {r['description']}: {r['amount']}", "unit": currency,
           "provenance": "estimated"} for r in params.get("replacements") or []],
    ]
    if not any(c.get("source") for c in capex_items):
        warnings.append({"code": "capex_without_quotes",
                         "message": "Ninguna partida de inversión tiene cotización o fuente: costos estimados."})

    p = {"capex": sum(c["amount"] for c in capex_items), "horizon": horizon, "om": params.get("om_annual", 0.0),
         "om_esc": params.get("om_escalation_percent", 0.0) / 100, "replacements": replacements}
    escalation = params.get("tariff_escalation_percent", 0.0) / 100
    if escalation and not (params.get("escalation_source") or "").strip():
        errors.append({"code": "missing_source", "message": "Indique la fuente del incremento anual de tarifa."})
    inputs.append({"name": "tariff_escalation", "value": params.get("tariff_escalation_percent", 0.0), "unit": "%/año",
                   "provenance": "estimated", "ref": params.get("escalation_source") or ""})

    year1: dict[str, float] = {}
    monthly_rows: list[dict] = []
    if basis == "declared":
        if params.get("declared_annual_savings") is None or not (params.get("declared_savings_source") or "").strip():
            errors.append({"code": "missing_savings",
                           "message": "Con ahorro declarado se necesitan el monto anual y su fuente."})
        else:
            s0 = params["declared_annual_savings"]
            inputs.append({"name": "declared_annual_savings", "value": s0, "unit": f"{currency}/año",
                           "provenance": "estimated", "ref": params["declared_savings_source"]})
            assumptions.append({"code": "declared_savings",
                                "message": "El ahorro anual es un dato declarado, no calculado desde la tarifa."})

            def savings_for(price_factor: float = 1.0) -> list[float]:
                return [s0 * price_factor * (1 + escalation) ** (y - 1) for y in range(1, horizon + 1)]
            year1 = {"savings": s0}
    else:
        tariff = params.get("tariff")
        if not params.get("balance_run_id"):
            raise EngineError("invalid_params", "Con ahorro por tarifa se necesita un balance energético.")
        months, bal_run = _balance_months(ctx, project_id, params["balance_run_id"])
        inputs.append({"name": "energy_balance_run", "value": params["balance_run_id"], "unit": None,
                       "provenance": "computed", "ref": bal_run["input_hash"]})
        if tariff is None:
            errors.append({"code": "tariff_unknown",
                           "message": "Tarifa desconocida: no se calcula el ahorro monetario (RF-18). Declare la tarifa "
                                      "con su fuente oficial y vigencia."})
        else:
            if tariff["currency"] != currency:
                errors.append({"code": "currency_mismatch",
                               "message": f"La tarifa está en {tariff['currency']} y la evaluación en {currency}; "
                                          "no se convierten monedas."})
            e, w = _check_tariff(tariff, date.today())
            errors += e
            warnings += w
            inputs.append({"name": "tariff", "value": json.dumps(tariff, sort_keys=True, ensure_ascii=False),
                           "unit": None, "provenance": "documentary", "ref": tariff["source"]})
        if (bal_run.get("details") or {}).get("weather_kind") != "typical_year" or len(months) != 12:
            errors.append({"code": "typical_year_required",
                           "message": "La evaluación anual necesita un balance sobre un año típico de 12 meses."})
        if project["topology"] == "off_grid":
            errors.append({"code": "off_grid_base_case",
                           "message": "Sistema aislado: el costo del caso base (sin red) no está definido [PENDIENTE]; "
                                      "use ahorro declarado con su fuente."})
        export = params.get("export_compensation") or {"mode": "none"}
        export_price = 0.0
        if export["mode"] == "price_per_kwh":
            if export.get("price_per_kwh") is None or not (export.get("source") or "").strip():
                errors.append({"code": "missing_export_rule",
                               "message": "Para valorar la exportación indique el precio por kWh y su regla o fuente."})
            else:
                export_price = export["price_per_kwh"]
                inputs.append({"name": "export_price", "value": export_price, "unit": f"{currency}/kWh",
                               "provenance": "documentary", "ref": export["source"]})
        elif sum(m["grid_export_kwh"] for m in months) > 0:
            warnings.append({"code": "export_not_valued",
                             "message": "La energía exportada no se valora: no se declaró una regla de compensación."})
        degradation = params.get("degradation_percent_per_year", 0.0) / 100
        if degradation and not (params.get("degradation_source") or "").strip():
            errors.append({"code": "missing_source", "message": "Indique la fuente de la degradación anual (p. ej. "
                                                                "garantía de la ficha del módulo)."})
        inputs.append({"name": "degradation", "value": params.get("degradation_percent_per_year", 0.0),
                       "unit": "%/año", "provenance": "documentary" if degradation else "estimated",
                       "ref": params.get("degradation_source") or ""})
        if degradation:
            assumptions.append({"code": "degradation_linear_on_balance",
                                "message": "La degradación reduce por igual la FV aprovechada y la exportada de cada "
                                           "mes; la energía perdida se importa de la red."})

        if not errors:
            def savings_for(price_factor: float = 1.0) -> list[float]:
                result = []
                for y in range(1, horizon + 1):
                    f = (1 - degradation) ** (y - 1)
                    esc = (1 + escalation) ** (y - 1)
                    total = 0.0
                    for m in months:
                        imp = m["grid_import_kwh"] + m["pv_self_consumed_kwh"] * (1 - f)
                        total += (monthly_bill(m["base_import_kwh"], tariff, price_factor)
                                  - monthly_bill(imp, tariff, price_factor)) * esc
                        total += m["grid_export_kwh"] * f * export_price * price_factor * esc
                    result.append(total)
                return result
            for m in months:
                base_bill, sys_bill = monthly_bill(m["base_import_kwh"], tariff), monthly_bill(m["grid_import_kwh"], tariff)
                monthly_rows.append({"period": m["period"], "base_import_kwh": round(m["base_import_kwh"], 3),
                                     "system_import_kwh": round(m["grid_import_kwh"], 3),
                                     "export_kwh": round(m["grid_export_kwh"], 3), "base_bill": round(base_bill, 2),
                                     "system_bill": round(sys_bill, 2),
                                     "export_value": round(m["grid_export_kwh"] * export_price, 2)})
            year1 = {"base_cost": sum(r["base_bill"] for r in monthly_rows),
                     "system_cost": sum(r["system_bill"] for r in monthly_rows),
                     "export_value": sum(r["export_value"] for r in monthly_rows)}
            year1["savings"] = year1["base_cost"] - year1["system_cost"] + year1["export_value"]

    if errors:
        return calc_runs.finish(ctx, project_id, ECON_METHOD, inputs, [], sources=ECON_SOURCES, assumptions=assumptions,
                                warnings=warnings, errors=errors, constraints=ECON_CONSTRAINTS)

    savings = savings_for()
    flows = _cash_flows(p, savings)
    value, rate_irr = npv(rate, flows), irr(flows)
    simple, discounted = payback(flows), payback(flows, rate)
    outputs = [{"name": "capex_total", "value": round(p["capex"], 2), "unit": currency, "provenance": "computed"}]
    if "base_cost" in year1:
        outputs += [
            {"name": "year1_base_cost", "value": round(year1["base_cost"], 2), "unit": currency, "provenance": "computed"},
            {"name": "year1_system_cost", "value": round(year1["system_cost"], 2), "unit": currency, "provenance": "computed"},
            {"name": "year1_export_value", "value": round(year1["export_value"], 2), "unit": currency, "provenance": "computed"},
        ]
    outputs += [
        {"name": "year1_savings", "value": round(year1["savings"], 2), "unit": currency, "provenance": "computed"},
        {"name": "lifetime_net_cash_flow", "value": round(sum(flows), 2), "unit": currency, "provenance": "computed"},
        {"name": "npv", "value": round(value, 2), "unit": currency, "provenance": "computed"},
    ]
    if rate_irr is not None:
        outputs.append({"name": "irr", "value": round(rate_irr * 100, 3), "unit": "%", "provenance": "computed"})
    else:
        warnings.append({"code": "irr_undefined",
                         "message": "La TIR no está definida para estos flujos (no hay un único cambio de signo o no "
                                    "existe raíz)."})
    if simple is not None:
        outputs.append({"name": "simple_payback", "value": round(simple, 3), "unit": "años", "provenance": "computed"})
    else:
        warnings.append({"code": "no_payback", "message": "La inversión no se recupera dentro del horizonte."})
    if discounted is not None:
        outputs.append({"name": "discounted_payback", "value": round(discounted, 3), "unit": "años", "provenance": "computed"})

    sensitivity = []
    for step in SENSITIVITY_STEPS_PERCENT:
        for variable, fl in (("tariff_or_savings", _cash_flows(p, savings_for(1 + step / 100))),
                             ("capex", _cash_flows(p, savings, 1 + step / 100))):
            pb = payback(fl)
            sensitivity.append({"variable": variable, "change_percent": step, "npv": round(npv(rate, fl), 2),
                                "simple_payback": round(pb, 3) if pb is not None else None})
    for delta in (-DISCOUNT_STEP_POINTS, DISCOUNT_STEP_POINTS):
        sensitivity.append({"variable": "discount_rate", "change_points": delta,
                            "npv": round(npv(rate + delta / 100, flows), 2), "simple_payback": None})
    cumulative, table = 0.0, []
    for y, cf in enumerate(flows):
        cumulative += cf
        table.append({"year": y, "savings": round(savings[y - 1], 2) if y else 0.0, "cash_flow": round(cf, 2),
                      "cumulative": round(cumulative, 2), "discounted": round(cf / (1 + rate) ** y, 2)})
    details = {"currency": currency, "cash_flows": table, "sensitivity": sensitivity, "monthly_year1": monthly_rows}
    return calc_runs.finish(ctx, project_id, ECON_METHOD, inputs, outputs, sources=ECON_SOURCES, assumptions=assumptions,
                            warnings=warnings, errors=[], constraints=ECON_CONSTRAINTS, details=details)
