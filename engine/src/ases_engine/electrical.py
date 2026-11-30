"""RF-11 (string configuration) and RF-13 (voltage drop). No normative margins or factors are applied:
none is approved yet (ERS Appendix C). Every check shows its equation and data (RF-11)."""

from __future__ import annotations

from . import calc_runs, catalog, projects
from .context import Context

STC_CELL_TEMPERATURE_C = 25.0  # STC: 1000 W/m², AM1.5, cell at 25 °C (IEC 60904-3); datasheet coefficients refer to it
MAX_SERIES = 60
MAX_PARALLEL = 10

# --- RF-13 ------------------------------------------------------------------------------------------

VOLTAGE_DROP_METHOD = {
    "id": "conductor_voltage_drop",
    "version": "1.0.0",
    "description": (
        "Circuito de ida y vuelta (DC o AC monofásico, resistivo): R = ρ · 2L / S; ΔV = I · R = 2 · L · I · ρ / S; "
        "ΔV% = 100 · ΔV / V_nominal."
    ),
}
VOLTAGE_DROP_SOURCES = [
    "ERS ASES Rev. 0.1, RF-13: «circuito DC de ida y vuelta, 20 m, 10 A, cobre ρ = 0,0175 Ω·mm²/m y 4 mm² → 1,75 V»; "
    "«sin método de instalación no validar ampacidad».",
    "Resistencia de un conductor R = ρ·L/S y ley de Ohm ΔV = I·R.",
]


def calc_voltage_drop(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    length, current, rho, section = (params[k] for k in ("length_one_way_m", "current_a", "resistivity_ohm_mm2_per_m",
                                                         "cross_section_mm2"))
    prov = params.get("provenance", "estimated")
    inputs = [
        {"name": "topology", "value": params["topology"], "unit": None, "provenance": prov},
        {"name": "length_one_way", "value": length, "unit": "m", "provenance": prov},
        {"name": "current", "value": current, "unit": "A", "provenance": prov},
        {"name": "material", "value": params["material"], "unit": None, "provenance": prov},
        {"name": "cross_section", "value": section, "unit": "mm²", "provenance": prov},
        {"name": "resistivity", "value": rho, "unit": "Ω·mm²/m", "provenance": "documentary",
         "ref": params["resistivity_source"]},
    ]
    errors, warnings = [], []
    for value, name in ((length, "longitud"), (current, "corriente"), (rho, "resistividad"), (section, "sección")):
        if value <= 0:
            errors.append({"code": "invalid_input", "message": f"La {name} debe ser mayor que cero."})
    if params["topology"] == "ac_three_phase":
        errors.append({"code": "method_not_available",
                       "message": "Caída de tensión trifásica: método pendiente de definir y revisar [PENDIENTE]."})
    outputs = []
    if not errors:
        resistance = rho * 2 * length / section
        drop = current * resistance
        outputs = [
            {"name": "loop_resistance", "value": round(resistance, 6), "unit": "Ω", "provenance": "computed"},
            {"name": "voltage_drop", "value": round(drop, 6), "unit": "V", "provenance": "computed"},
        ]
        if params.get("nominal_voltage_v"):
            outputs.append({"name": "voltage_drop_percent", "value": round(100 * drop / params["nominal_voltage_v"], 4),
                            "unit": "%", "provenance": "computed"})
            inputs.append({"name": "nominal_voltage", "value": params["nominal_voltage_v"], "unit": "V", "provenance": prov})
        outputs.append({"name": "ampacity_validated", "value": False, "unit": None, "provenance": "computed"})
        if params.get("installation_method"):
            inputs.append({"name": "installation_method", "value": params["installation_method"], "unit": None,
                           "provenance": prov})
            warnings.append({"code": "ampacity_table_pending",
                             "message": "Ampacidad no validada: no hay tabla de ampacidad aprobada para el método indicado [PENDIENTE]."})
        else:
            warnings.append({"code": "installation_method_missing",
                             "message": "Ampacidad no validada: falta el método de instalación."})
    return calc_runs.finish(
        ctx, project_id, VOLTAGE_DROP_METHOD, inputs, outputs,
        sources=VOLTAGE_DROP_SOURCES,
        assumptions=[{"code": "reference_conditions",
                      "message": "Resistividad a la temperatura de referencia indicada en su fuente; sin corrección por temperatura de operación."}],
        warnings=warnings, errors=errors,
        constraints=[
            "AC: solo componente resistiva (reactancia despreciada, cos φ = 1).",
            "No selecciona sección normalizada ni evalúa límites de caída admisibles: requieren reglas aprobadas [PENDIENTE].",
        ],
    )


# --- RF-11 ------------------------------------------------------------------------------------------

STRING_METHOD = {
    "id": "string_configuration_check",
    "version": "1.0.0",
    "description": (
        "X(T) = X_STC · (1 + γ_X/100 · (T − 25 °C)) para X = Voc, Vmp, Isc con el coeficiente de la ficha. "
        "Serie N: N·Voc(T_mín) ≤ V_DC máx. del inversor y ≤ V máx. del sistema del módulo; N·Vmp(T_máx) ≥ MPPT mín.; "
        "N·Vmp(T_mín) ≤ MPPT máx.; N·Voc(T_máx) ≥ tensión de arranque. Paralelo P por MPPT: P·Imp ≤ I entrada máx.; "
        "P·Isc(T_máx) ≤ Isc máx. por MPPT."
    ),
}
STRING_SOURCES = [
    "ERS ASES Rev. 0.1, RF-11: «Un string cuya Voc corregida supere el límite absoluto se rechaza; falta de temperatura "
    "o límite crítico impide validación. Mostrar ecuación y datos de cada prueba».",
    "Coeficientes de temperatura de la ficha del módulo, definidos como variación porcentual por °C respecto a STC "
    "(célula a 25 °C, IEC 60904-3); límites del inversor y del módulo según sus fichas en el catálogo (RF-08).",
]


def _corr(stc: float, coeff_pct: float, t: float) -> float:
    return stc * (1 + coeff_pct / 100 * (t - STC_CELL_TEMPERATURE_C))


def _check(test: str, label: str, equation: str, value: float, op: str, limit: float, unit: str) -> dict:
    ok = value <= limit + 1e-9 if op == "<=" else value >= limit - 1e-9
    return {"test": test, "label": label, "equation": equation, "value": round(value, 3), "operator": op,
            "limit": round(limit, 3), "unit": unit, "pass": ok}


def calc_string_check(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    mod_row, mod, mod_rev = catalog.current_params(ctx.conn, params["module_id"])
    inv_row, inv, inv_rev = catalog.current_params(ctx.conn, params["inverter_id"])
    t_min, t_max = params.get("t_min_c"), params.get("t_max_cell_c")

    errors: list[dict] = []
    if mod_row["category"] != "pv_module" or inv_row["category"] != "inverter":
        errors.append({"code": "wrong_category", "message": "Se requiere un módulo FV y un inversor del catálogo."})
    else:
        for row, p, what in ((mod_row, mod, "módulo"), (inv_row, inv, "inversor")):
            missing = catalog.missing_required(row["category"], p)
            if missing:
                errors.append({"code": "incomplete_equipment",
                               "message": f"Ficha del {what} incompleta: falta {', '.join(missing)}.",
                               "details": {"equipment_id": row["id"], "missing": missing}})
    if t_min is None or t_max is None:
        errors.append({"code": "missing_design_temperature",
                       "message": "Faltan las temperaturas de diseño (mínima ambiente y máxima de célula): no se puede validar."})
    elif t_min >= t_max:
        errors.append({"code": "invalid_design_temperature", "message": "La temperatura mínima debe ser menor que la máxima."})
    if t_min is not None and not params.get("temperature_source"):
        errors.append({"code": "missing_temperature_source", "message": "Indique la fuente de las temperaturas de diseño."})

    inputs = [
        {"name": "module", "value": f"{mod_row['manufacturer']} {mod_row['model']} rev. {mod_rev}", "unit": None,
         "provenance": "documentary", "ref": mod_row["id"]},
        {"name": "inverter", "value": f"{inv_row['manufacturer']} {inv_row['model']} rev. {inv_rev}", "unit": None,
         "provenance": "documentary", "ref": inv_row["id"]},
    ]
    if t_min is not None:
        inputs.append({"name": "t_min_ambient", "value": t_min, "unit": "°C", "provenance": "documentary",
                       "ref": params.get("temperature_source") or ""})
    if t_max is not None:
        inputs.append({"name": "t_max_cell", "value": t_max, "unit": "°C", "provenance": "documentary",
                       "ref": params.get("temperature_source") or ""})

    if errors:
        return calc_runs.finish(ctx, project_id, STRING_METHOD, inputs, [], sources=STRING_SOURCES, assumptions=[],
                                warnings=[], errors=errors, constraints=[])

    q = catalog.quantity
    voc, vmp, isc, imp = q(mod, "voc", "V"), q(mod, "vmp", "V"), q(mod, "isc", "A"), q(mod, "imp", "A")
    g_voc = mod["temp_coeff_voc"]["value"]
    assumptions: list[dict] = []
    if "temp_coeff_vmp" in mod:
        g_vmp = mod["temp_coeff_vmp"]["value"]
    else:
        g_vmp = mod["temp_coeff_pmax"]["value"]
        assumptions.append({"code": "vmp_coefficient_approximated",
                            "message": "La ficha no da el coeficiente de Vmp: se aproxima con el de Pmax (Imp varía poco con la temperatura)."})
    g_isc = mod["temp_coeff_isc"]["value"] if "temp_coeff_isc" in mod else 0.0
    if "temp_coeff_isc" not in mod:
        assumptions.append({"code": "isc_not_temperature_corrected",
                            "message": "La ficha no da el coeficiente de Isc: se usa Isc en STC sin corrección por temperatura."})

    voc_cold, voc_hot = _corr(voc, g_voc, t_min), _corr(voc, g_voc, t_max)
    vmp_cold, vmp_hot = _corr(vmp, g_vmp, t_min), _corr(vmp, g_vmp, t_max)
    isc_hot = _corr(isc, g_isc, t_max)
    inv_vmax, mppt_min, mppt_max = q(inv, "max_dc_voltage", "V"), q(inv, "mppt_min_voltage", "V"), q(inv, "mppt_max_voltage", "V")
    v_start, mod_vmax = q(inv, "start_voltage", "V"), q(mod, "max_system_voltage", "V")
    i_in, i_sc = q(inv, "max_input_current_per_mppt", "A"), q(inv, "max_short_circuit_current_per_mppt", "A")

    def series_checks(n: int) -> list[dict]:
        return [
            _check("voc_cold_vs_inverter", "Voc máxima del string ≤ tensión DC máxima del inversor",
                   f"{n} × {voc} V × (1 + {g_voc}/100 × ({t_min} − 25)) = {n * voc_cold:.1f} V",
                   n * voc_cold, "<=", inv_vmax, "V"),
            _check("voc_cold_vs_module", "Voc máxima del string ≤ tensión máxima del sistema del módulo",
                   f"{n} × {voc_cold:.2f} V = {n * voc_cold:.1f} V", n * voc_cold, "<=", mod_vmax, "V"),
            _check("vmp_hot_vs_mppt_min", "Vmp mínima del string ≥ mínimo de la ventana MPPT",
                   f"{n} × {vmp} V × (1 + {g_vmp}/100 × ({t_max} − 25)) = {n * vmp_hot:.1f} V",
                   n * vmp_hot, ">=", mppt_min, "V"),
            _check("vmp_cold_vs_mppt_max", "Vmp máxima del string ≤ máximo de la ventana MPPT",
                   f"{n} × {vmp} V × (1 + {g_vmp}/100 × ({t_min} − 25)) = {n * vmp_cold:.1f} V",
                   n * vmp_cold, "<=", mppt_max, "V"),
            _check("voc_hot_vs_start", "Voc mínima del string ≥ tensión de arranque",
                   f"{n} × {voc} V × (1 + {g_voc}/100 × ({t_max} − 25)) = {n * voc_hot:.1f} V",
                   n * voc_hot, ">=", v_start, "V"),
        ]

    def parallel_checks(p: int) -> list[dict]:
        return [
            _check("imp_vs_input_current", "Corriente de operación por MPPT ≤ corriente máxima de entrada",
                   f"{p} × {imp} A = {p * imp:.2f} A", p * imp, "<=", i_in, "A"),
            _check("isc_vs_mppt_isc", "Corriente de cortocircuito por MPPT ≤ máxima admitida",
                   f"{p} × {isc} A × (1 + {g_isc}/100 × ({t_max} − 25)) = {p * isc_hot:.2f} A",
                   p * isc_hot, "<=", i_sc, "A"),
        ]

    valid_n = [n for n in range(1, MAX_SERIES + 1) if all(c["pass"] for c in series_checks(n))]
    valid_p = [p for p in range(1, MAX_PARALLEL + 1) if all(c["pass"] for c in parallel_checks(p))]
    details: dict = {
        "corrected_values": {"voc_t_min": round(voc_cold, 3), "voc_t_max": round(voc_hot, 3),
                             "vmp_t_min": round(vmp_cold, 3), "vmp_t_max": round(vmp_hot, 3), "isc_t_max": round(isc_hot, 3)},
        "valid_series": valid_n, "valid_parallel_per_mppt": valid_p,
    }
    outputs = [
        {"name": "voc_module_t_min", "value": round(voc_cold, 3), "unit": "V", "provenance": "computed"},
        {"name": "series_min", "value": valid_n[0] if valid_n else 0, "unit": None, "provenance": "computed"},
        {"name": "series_max", "value": valid_n[-1] if valid_n else 0, "unit": None, "provenance": "computed"},
        {"name": "parallel_max_per_mppt", "value": valid_p[-1] if valid_p else 0, "unit": None, "provenance": "computed"},
    ]
    warnings: list[dict] = []
    if not valid_n:
        outputs = [o for o in outputs if o["name"] == "voc_module_t_min"]
        warnings.append({"code": "no_valid_series", "message": "Ninguna longitud de string cumple todas las pruebas con este par módulo-inversor."})
    if not valid_p:
        outputs = [o for o in outputs if o["name"] != "parallel_max_per_mppt"]
        warnings.append({"code": "no_valid_parallel", "message": "Ni un solo string por MPPT cumple los límites de corriente."})

    n, p = params.get("modules_in_series"), params.get("strings_per_mppt")
    if n is not None and p is not None:
        checks = series_checks(n) + parallel_checks(p)
        details["checks"] = checks
        inputs += [{"name": "modules_in_series", "value": n, "unit": None, "provenance": "estimated"},
                   {"name": "strings_per_mppt", "value": p, "unit": None, "provenance": "estimated"}]
        ok = all(c["pass"] for c in checks)
        outputs.append({"name": "configuration_valid", "value": ok, "unit": None, "provenance": "computed"})
        if not ok:
            failed = [c["label"] for c in checks if not c["pass"]]
            warnings.append({"code": "configuration_rejected",
                             "message": f"Configuración {n} en serie × {p} por MPPT rechazada: {'; '.join(failed)}.",
                             "details": {"failed": [c["test"] for c in checks if not c["pass"]]}})
    return calc_runs.finish(
        ctx, project_id, STRING_METHOD, inputs, outputs,
        sources=STRING_SOURCES, assumptions=assumptions, warnings=warnings, errors=[],
        constraints=[
            "No aplica márgenes de seguridad ni factores normativos de tensión o corriente (p. ej. multiplicadores de Isc): "
            "requieren reglas revisadas [PENDIENTE].",
            "No verifica relación DC/AC, fases ni compatibilidad con la red (RF-12).",
        ],
        details=details,
    )
