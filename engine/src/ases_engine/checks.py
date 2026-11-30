"""RF-12 (inverter vs supply and topology) and RF-14 (protection device vs circuit).

Only comparisons that follow directly from the datasheets and the survey are made. A clear mismatch
excludes the device; anything that depends on rules not yet reviewed is reported as "review required",
never as approved. Each check carries the data it used.
"""

from __future__ import annotations

from . import calc_runs, catalog, projects, survey
from .context import Context
from .units import ureg

PASS, FAIL, REVIEW = "pass", "fail", "review"


def _c(test: str, label: str, result: str, detail: str) -> dict:
    return {"test": test, "label": label, "result": result, "detail": detail}


def _verdict(checks: list[dict]) -> str:
    if any(c["result"] == FAIL for c in checks):
        return "incompatible"
    if any(c["result"] == REVIEW for c in checks):
        return "review_required"
    return "compatible"


def _equipment_errors(row, params: dict, category: str, what: str) -> list[dict]:
    if row["category"] != category:
        return [{"code": "wrong_category", "message": f"El equipo indicado no es un {what}."}]
    missing = catalog.missing_required(category, params)
    if missing:
        return [{"code": "incomplete_equipment", "message": f"Ficha del {what} incompleta: falta {', '.join(missing)}.",
                 "details": {"missing": missing}}]
    return []


# --- RF-12 ------------------------------------------------------------------------------------------

INVERTER_METHOD = {
    "id": "inverter_supply_compatibility",
    "version": "1.0.0",
    "description": (
        "Compara la ficha del inversor con el levantamiento: frecuencia, estructura de fases, tensión AC, tipo de "
        "inversor frente a la topología del proyecto, exportación, protección anti-isla y potencia DC frente a la "
        "máxima de la ficha."
    ),
}
INVERTER_SOURCES = [
    "ERS ASES Rev. 0.1, RF-12: «Un inversor no compatible con el suministro se excluye; si no existe solución válida, "
    "se explica la restricción sin seleccionar un sustituto ficticio»; «evitar alimentar red en modo isla salvo arquitectura aprobada».",
    "Ficha del inversor en el catálogo (RF-08) y datos de la acometida del levantamiento (RF-02).",
]

# Inverter output phases that can physically connect to each service type without a transformer.
_PHASE_FIT = {
    ("three_phase", "single_phase"): FAIL, ("three_phase", "split_phase"): FAIL,
    ("split_phase", "single_phase"): FAIL,
    ("single_phase", "split_phase"): REVIEW,   # e.g. 240 V between legs or 120 V leg-neutral: needs review
    ("single_phase", "three_phase"): REVIEW, ("split_phase", "three_phase"): REVIEW,
}


def _survey_value(ctx: Context, project_id: str, key: str):
    readings = survey._measurement_states(ctx.conn, project_id).get(key, [])
    known = [r for r in readings if r["provenance"] != "unknown"]
    if not known:
        return None
    last = known[-1]
    return (last["value_num"], last["unit"]) if last["value_num"] is not None else last["value_text"]


def calc_inverter_check(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    project = projects.fetch(ctx.conn, project_id)
    row, inv, rev = catalog.current_params(ctx.conn, params["inverter_id"])
    errors = _equipment_errors(row, inv, "inverter", "inversor")
    service_type = _survey_value(ctx, project_id, "service.type")
    freq = _survey_value(ctx, project_id, "service.frequency")
    nominal = _survey_value(ctx, project_id, "service.voltage.nominal")
    for value, label in ((service_type, "tipo de acometida"), (freq, "frecuencia"), (nominal, "tensión nominal"),
                         (project["topology"], "topología del proyecto")):
        if value is None:
            errors.append({"code": "missing_survey_data", "message": f"Falta {label} en el levantamiento: no se puede validar."})
    inputs = [{"name": "inverter", "value": f"{row['manufacturer']} {row['model']} rev. {rev}", "unit": None,
               "provenance": "documentary", "ref": row["id"]}]
    if errors:
        return calc_runs.finish(ctx, project_id, INVERTER_METHOD, inputs, [], sources=INVERTER_SOURCES, assumptions=[],
                                warnings=[], errors=errors, constraints=[])

    q = catalog.quantity
    freq_hz = float(ureg.Quantity(*freq).to("Hz").magnitude)
    nominal_v = float(ureg.Quantity(*nominal).to("V").magnitude)
    inputs += [
        {"name": "service_type", "value": service_type, "unit": None, "provenance": "measured"},
        {"name": "service_frequency", "value": freq_hz, "unit": "Hz", "provenance": "measured"},
        {"name": "service_nominal_voltage", "value": nominal_v, "unit": "V", "provenance": "measured"},
        {"name": "project_topology", "value": project["topology"], "unit": None, "provenance": "documentary"},
    ]
    inv_type, inv_phases = inv["type"]["value"], inv["phases"]["value"]
    inv_freq, inv_v = q(inv, "frequency", "Hz"), q(inv, "ac_voltage", "V")
    topology = project["topology"]
    checks = [
        _c("frequency", "Frecuencia del inversor = frecuencia de la red", PASS if abs(inv_freq - freq_hz) < 1e-6 else FAIL,
           f"Inversor {inv_freq:g} Hz; red {freq_hz:g} Hz"),
        _c("phases", "Fases del inversor compatibles con la acometida",
           PASS if inv_phases == service_type else _PHASE_FIT.get((inv_phases, service_type), REVIEW),
           f"Inversor {inv_phases}; acometida {service_type}"),
        _c("ac_voltage", "Tensión AC del inversor = tensión nominal de la acometida",
           PASS if abs(inv_v - nominal_v) < 1e-6 else REVIEW,
           f"Inversor {inv_v:g} V; acometida {nominal_v:g} V (una diferencia requiere revisar el punto de conexión)"),
    ]
    if topology in ("hybrid", "off_grid"):
        checks.append(_c("type_vs_topology", "Inversor capaz de operar con baterías",
                         FAIL if inv_type == "grid_tie" else PASS,
                         f"Topología {topology}; inversor {inv_type}"))
    else:
        checks.append(_c("type_vs_topology", "Inversor capaz de conectarse a la red",
                         FAIL if inv_type == "off_grid" else PASS, f"Topología {topology}; inversor {inv_type}"))
    if topology in ("on_grid", "hybrid"):
        anti = inv.get("anti_islanding", {}).get("value")
        checks.append(_c("anti_islanding", "Protección anti-isla declarada en la ficha",
                         PASS if anti is True else REVIEW,
                         "Declarada" if anti is True else "No declarada: no se valida la conexión a red sin arquitectura aprobada"))
        if params.get("export_required"):
            export = inv.get("export_capable", {}).get("value")
            checks.append(_c("export", "El inversor puede exportar a la red",
                             PASS if export is True else (FAIL if export is False else REVIEW),
                             f"Ficha: {'sí' if export else 'no' if export is False else 'sin dato'}"))
    if params.get("dc_power_kwp") is not None:
        inputs.append({"name": "dc_power", "value": params["dc_power_kwp"], "unit": "kWp", "provenance": "estimated"})
        max_dc = q(inv, "max_dc_power", "kW")
        ratio = params["dc_power_kwp"] / q(inv, "ac_nominal_power", "kW")
        if max_dc is None:
            checks.append(_c("dc_power", "Potencia DC ≤ máxima admitida por la ficha", REVIEW,
                             f"Relación DC/AC {ratio:.2f}; la ficha no indica potencia DC máxima"))
        else:
            checks.append(_c("dc_power", "Potencia DC ≤ máxima admitida por la ficha",
                             PASS if params["dc_power_kwp"] <= max_dc + 1e-9 else FAIL,
                             f"{params['dc_power_kwp']:g} kWp frente a {max_dc:g} kW; relación DC/AC {ratio:.2f}"))
    verdict = _verdict(checks)
    warnings = []
    if verdict == "incompatible":
        failed = [c["label"] for c in checks if c["result"] == FAIL]
        warnings.append({"code": "inverter_excluded", "message": "Inversor excluido: " + "; ".join(failed) + ". No se propone sustituto."})
    elif verdict == "review_required":
        warnings.append({"code": "review_required", "message": "Hay comprobaciones que requieren revisión técnica antes de validar."})
    return calc_runs.finish(
        ctx, project_id, INVERTER_METHOD, inputs,
        [{"name": "compatibility", "value": verdict, "unit": None, "provenance": "computed"}],
        sources=INVERTER_SOURCES,
        assumptions=[{"code": "no_automatic_approval", "message": "Comprobación de ficha y levantamiento: no es una aprobación de interconexión."}],
        warnings=warnings, errors=[],
        constraints=["No aplica requisitos de la distribuidora ni normas de interconexión de RD: reglas sin revisar [PENDIENTE]."],
        details={"checks": checks},
    )


# --- RF-14 ------------------------------------------------------------------------------------------

PROTECTION_METHOD = {
    "id": "protection_device_check",
    "version": "1.0.0",
    "description": (
        "Tipo de corriente del dispositivo = del circuito; tensión nominal ≥ tensión máxima del circuito; "
        "capacidad de interrupción ≥ corriente de falla disponible; corriente nominal ≥ corriente de operación."
    ),
}
PROTECTION_SOURCES = [
    "ERS ASES Rev. 0.1, RF-14: «Fusible con tensión DC insuficiente o interruptor con capacidad de interrupción inferior "
    "a falla disponible se rechaza; sin datos críticos se bloquea validación».",
    "Ficha del dispositivo en el catálogo (RF-08).",
]


def calc_protection_check(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    row, dev, rev = catalog.current_params(ctx.conn, params["protection_id"])
    errors = _equipment_errors(row, dev, "protection", "dispositivo de protección")
    fault = params.get("available_fault_current_ka")
    if fault is None or not params.get("fault_current_source"):
        errors.append({"code": "missing_fault_current",
                       "message": "Falta la corriente de falla disponible y su fuente: no se valida la protección."})
    inputs = [
        {"name": "device", "value": f"{row['manufacturer']} {row['model']} rev. {rev}", "unit": None, "provenance": "documentary", "ref": row["id"]},
        {"name": "circuit_current_type", "value": params["current_type"], "unit": None, "provenance": "estimated"},
        {"name": "circuit_max_voltage", "value": params["max_voltage_v"], "unit": "V", "provenance": "estimated"},
        {"name": "operating_current", "value": params["operating_current_a"], "unit": "A", "provenance": "estimated"},
    ]
    if fault is not None:
        inputs.append({"name": "available_fault_current", "value": fault, "unit": "kA", "provenance": "documentary",
                       "ref": params.get("fault_current_source") or ""})
    if errors:
        return calc_runs.finish(ctx, project_id, PROTECTION_METHOD, inputs, [], sources=PROTECTION_SOURCES,
                                assumptions=[], warnings=[], errors=errors, constraints=[])
    q = catalog.quantity
    v_rated, i_rated, icu = q(dev, "rated_voltage", "V"), q(dev, "rated_current", "A"), q(dev, "breaking_capacity", "kA")
    dev_type = dev["current_type"]["value"]
    checks = [
        _c("current_type", "Tipo de corriente del dispositivo = del circuito",
           PASS if dev_type == params["current_type"] else FAIL, f"Dispositivo {dev_type.upper()}; circuito {params['current_type'].upper()}"),
        _c("rated_voltage", "Tensión nominal ≥ tensión máxima del circuito",
           PASS if v_rated >= params["max_voltage_v"] - 1e-9 else FAIL, f"{v_rated:g} V frente a {params['max_voltage_v']:g} V"),
        _c("breaking_capacity", "Capacidad de interrupción ≥ corriente de falla disponible",
           PASS if icu >= fault - 1e-9 else FAIL, f"{icu:g} kA frente a {fault:g} kA"),
        _c("rated_current", "Corriente nominal ≥ corriente de operación",
           PASS if i_rated >= params["operating_current_a"] - 1e-9 else FAIL, f"{i_rated:g} A frente a {params['operating_current_a']:g} A"),
    ]
    verdict = _verdict(checks)
    warnings = []
    if verdict == "incompatible":
        warnings.append({"code": "protection_rejected",
                         "message": "Protección rechazada: " + "; ".join(c["label"] for c in checks if c["result"] == FAIL) + "."})
    return calc_runs.finish(
        ctx, project_id, PROTECTION_METHOD, inputs,
        [{"name": "compatibility", "value": verdict, "unit": None, "provenance": "computed"}],
        sources=PROTECTION_SOURCES,
        assumptions=[{"code": "no_automatic_approval", "message": "Comprobación de ficha: no sustituye la revisión de interconexión ni la aprobación de un profesional."}],
        warnings=warnings, errors=[],
        constraints=[
            "No aplica factores normativos de dimensionamiento (p. ej. multiplicadores de corriente) ni coordinación con la ampacidad del conductor [PENDIENTE].",
            "No evalúa SPD, corriente inversa de strings, polaridad ni puesta a tierra: requieren reglas revisadas [PENDIENTE].",
        ],
        details={"checks": checks},
    )
