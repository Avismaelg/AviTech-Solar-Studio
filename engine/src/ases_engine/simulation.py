"""RF-16 — Hourly PV simulation with pvlib models: POA (Perez), cell temperature (SAPM), DC (PVWatts),
declared system losses and inverter efficiency with AC clipping (PVWatts)."""

from __future__ import annotations

import pandas as pd
import pvlib

from . import calc_runs, catalog, projects, weather
from .context import Context

SIM_METHOD = {
    "id": "pv_hourly_simulation",
    "version": "1.1.0",
    "description": (
        "Por hora: posición solar (SPA) en el punto medio del intervalo; irradiancia en el plano (Perez 1990, "
        "albedo declarado); temperatura de célula SAPM según montaje; P_dc = P_dc0 · (G_poa/1000) · "
        "(1 + γ · (T_c − 25)) · (1 − pérdidas); P_ac = η(ζ) · P_dc limitada a la potencia nominal AC "
        "(eficiencia PVWatts escalada a la eficiencia de ficha). E = Σ P · 1 h."
    ),
}
SIM_SOURCES = [
    "ERS ASES Rev. 0.1, RF-16: modelar POA, temperatura, pérdidas, potencia DC, eficiencia y recorte AC; 8.760 h de año "
    "típico no bisiesto o calendario real de serie histórica.",
    "I. Reda y A. Andreas, «Solar Position Algorithm for Solar Radiation Applications», NREL/TP-560-34302, 2004.",
    "R. Perez et al., «Modeling daylight availability and irradiance components from direct and global irradiance», "
    "Solar Energy 44(5), 1990 (coeficientes allsitescomposite1990).",
    "D. L. King, W. E. Boyson y J. A. Kratochvil, «Photovoltaic Array Performance Model», SAND2004-3535, Sandia, 2004 "
    "(modelo de temperatura de módulo y parámetros por montaje).",
    "A. P. Dobos, «PVWatts Version 5 Manual», NREL/TP-6A20-62641, 2014 (modelo DC y curva de eficiencia del inversor).",
    "IEC 61724-1: rendimiento final Y_f = E_ac / P_0, de referencia Y_r = H_poa / G_STC y PR = Y_f / Y_r.",
    f"Implementación: pvlib {pvlib.__version__} (Holmgren, Hansen y Mikofski, JOSS 3(29), 2018).",
]
SIM_CONSTRAINTS = [
    "No modela sombreado cercano ni lejano [PENDIENTE]; un sombreado real reduce la producción.",
    "Un solo plano de módulos (una inclinación y un azimut) por simulación.",
    "Sin degradación anual (se aplica en la evaluación económica, RF-18) ni indisponibilidad.",
    "Resultado de modelo con datos de año típico o serie histórica: no es una garantía de producción.",
]
MOUNTINGS = tuple(pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"])
MOUNTING_LABELS = {
    "open_rack_glass_glass": "estructura abierta, vidrio-vidrio",
    "close_mount_glass_glass": "montaje cercano al techo, vidrio-vidrio",
    "open_rack_glass_polymer": "estructura abierta, vidrio-polímero",
    "insulated_back_glass_polymer": "dorso aislado, vidrio-polímero",
}
STC_IRRADIANCE_W_M2 = 1000.0  # IEC 60904-3 reference irradiance


def _equipment_errors(rows_params: list[tuple]) -> list[dict]:
    errors = []
    for row, params, category, what in rows_params:
        if row["category"] != category:
            errors.append({"code": "wrong_category", "message": f"El equipo elegido como {what} no es de esa categoría.",
                           "details": {"equipment_id": row["id"]}})
            continue
        missing = catalog.missing_required(category, params)
        if missing:
            errors.append({"code": "incomplete_equipment",
                           "message": f"Ficha del {what} incompleta: falta {', '.join(missing)}.",
                           "details": {"equipment_id": row["id"], "missing": missing}})
    return errors


def calc_pv_simulation(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    ds = weather.fetch(ctx.conn, params["weather_id"])
    mod_row, mod, mod_rev = catalog.current_params(ctx.conn, params["module_id"])
    inv_row, inv, inv_rev = catalog.current_params(ctx.conn, params["inverter_id"])
    n_mod, n_inv = params["modules_count"], params.get("inverter_count", 1)
    tilt, azimuth, albedo = params["tilt_deg"], params["azimuth_deg"], params["albedo"]
    loss_pct, mounting = params["system_losses_percent"], params["mounting"]
    orientation_prov = params["orientation_provenance"]

    inputs = [
        {"name": "weather_dataset", "value": f"{ds['name']} ({ds['kind']}, {ds['interval_count']} h)", "unit": None,
         "provenance": ds["provenance"], "ref": f"sha256:{ds['source_sha256']}"},
        {"name": "module", "value": f"{mod_row['manufacturer']} {mod_row['model']} rev. {mod_rev}", "unit": None,
         "provenance": "documentary", "ref": mod_row["id"]},
        {"name": "inverter", "value": f"{inv_row['manufacturer']} {inv_row['model']} rev. {inv_rev}", "unit": None,
         "provenance": "documentary", "ref": inv_row["id"]},
        {"name": "modules_count", "value": n_mod, "unit": None, "provenance": "estimated"},
        {"name": "inverter_count", "value": n_inv, "unit": None, "provenance": "estimated"},
        {"name": "tilt", "value": tilt, "unit": "°", "provenance": orientation_prov},
        {"name": "azimuth", "value": azimuth, "unit": "° (180 = sur)", "provenance": orientation_prov},
        {"name": "albedo", "value": albedo, "unit": None, "provenance": "estimated", "ref": params["albedo_source"]},
        {"name": "mounting", "value": mounting, "unit": None, "provenance": "estimated"},
        {"name": "system_losses", "value": loss_pct, "unit": "%", "provenance": "estimated",
         "ref": params["losses_source"]},
    ]
    errors = []
    if ds["project_id"] != project_id:
        errors.append({"code": "weather_from_other_project",
                       "message": "El conjunto meteorológico pertenece a otro proyecto."})
    errors += _equipment_errors([(mod_row, mod, "pv_module", "módulo"), (inv_row, inv, "inverter", "inversor")])
    for key, label in (("albedo_source", "del albedo"), ("losses_source", "de las pérdidas")):
        if not params[key].strip():
            errors.append({"code": "missing_source", "message": f"Indique la fuente {label}."})
    assumptions = [
        {"code": "interval_midpoint_sun",
         "message": "Los valores horarios son medias del intervalo; la posición solar se calcula en su punto medio."},
        {"code": "no_separate_iam_spectral",
         "message": "No se modelan aparte las pérdidas por ángulo de incidencia ni espectrales: deben estar dentro de "
                    "las pérdidas declaradas o se omiten."},
        {"code": "sapm_mounting_class",
         "message": f"Temperatura de célula con los parámetros SAPM del montaje «{MOUNTING_LABELS[mounting]}»."},
    ]
    if ds["kind"] == "typical_year":
        assumptions.append({"code": "nominal_year",
                            "message": f"El año típico se sitúa en el año nominal {ds['nominal_year']} para la posición solar."})
    eta_nom = None
    if not errors:
        if "weighted_efficiency" in inv:
            eta_nom = inv["weighted_efficiency"]["value"] / 100
            basis = inv.get("weighted_efficiency_basis", {}).get("value")
            if basis is None:
                assumptions.append({"code": "efficiency_basis_unknown",
                                    "message": "La ficha no indica si la eficiencia ponderada es CEC o europea."})
        elif "max_efficiency" in inv:
            eta_nom = inv["max_efficiency"]["value"] / 100
            assumptions.append({"code": "max_efficiency_used",
                                "message": "La ficha no da eficiencia ponderada: se usa la eficiencia máxima, que "
                                           "sobreestima la producción AC."})
        else:
            errors.append({"code": "missing_inverter_efficiency",
                           "message": "La ficha del inversor no tiene eficiencia (ponderada o máxima): no se simula."})
        if eta_nom is not None and not 0 < eta_nom <= 1:
            errors.append({"code": "invalid_inverter_efficiency",
                           "message": "La eficiencia del inversor debe estar entre 0 y 100 %."})
    if errors:
        return calc_runs.finish(ctx, project_id, SIM_METHOD, inputs, [], sources=SIM_SOURCES, assumptions=assumptions,
                                warnings=[], errors=errors, constraints=SIM_CONSTRAINTS)

    pmax_w = catalog.quantity(mod, "pmax", "W")
    gamma = mod["temp_coeff_pmax"]["value"] / 100
    pac0_w = catalog.quantity(inv, "ac_nominal_power", "W") * n_inv
    pdc0_w = pmax_w * n_mod
    inputs += [
        {"name": "module_pmax", "value": pmax_w, "unit": "W", "provenance": "documentary", "ref": mod_row["id"]},
        {"name": "module_temp_coeff_pmax", "value": mod["temp_coeff_pmax"]["value"], "unit": "%/°C",
         "provenance": "documentary", "ref": mod_row["id"]},
        {"name": "inverter_ac_nominal_power", "value": pac0_w / n_inv, "unit": "W", "provenance": "documentary",
         "ref": inv_row["id"]},
        {"name": "inverter_efficiency", "value": round(eta_nom * 100, 6), "unit": "%", "provenance": "documentary",
         "ref": inv_row["id"]},
    ]

    hourly = simulate(weather.load_frame(ctx.conn, ds["id"]), latitude=ds["latitude_deg"],
                      longitude=ds["longitude_deg"], elevation=ds["elevation_m"], tilt=tilt, azimuth=azimuth,
                      albedo=albedo, mounting=mounting, pdc0_w=pdc0_w, gamma_pdc=gamma, losses_pct=loss_pct,
                      pac0_w=pac0_w, eta_inv_nom=eta_nom)
    night = hourly["ghi"] == 0
    if (hourly.loc[night, "ac_w"] != 0).any():  # invariant: no PV power without sunlight
        raise RuntimeError("PV AC power at night")

    ac_kwh = hourly["ac_w"] / 1000  # 1 h intervals: mean kW × 1 h
    energy_ac, energy_dc = float(ac_kwh.sum()), float(hourly["dc_w"].sum() / 1000)
    h_poa = float(hourly["poa_w_m2"].sum() / 1000)
    yf = energy_ac / (pdc0_w / 1000)
    yr = h_poa / (STC_IRRADIANCE_W_M2 / 1000)
    peak_kw = float(hourly["ac_w"].max()) / 1000
    clipped_h = int((hourly["ac_w"] >= pac0_w * (1 - 1e-9)).sum())
    prefix = "annual" if ds["kind"] == "typical_year" else "period"
    outputs = [
        {"name": "dc_nameplate_power", "value": round(pdc0_w / 1000, 6), "unit": "kWp", "provenance": "computed"},
        {"name": "ac_nominal_power", "value": round(pac0_w / 1000, 6), "unit": "kW", "provenance": "computed"},
        {"name": "dc_ac_ratio", "value": round(pdc0_w / pac0_w, 4), "unit": None, "provenance": "computed"},
        {"name": f"{prefix}_poa_insolation", "value": round(h_poa, 3), "unit": "kWh/m²", "provenance": "computed"},
        {"name": f"{prefix}_dc_energy", "value": round(energy_dc, 3), "unit": "kWh", "provenance": "computed"},
        {"name": f"{prefix}_ac_energy", "value": round(energy_ac, 3), "unit": "kWh", "provenance": "computed"},
        {"name": "specific_yield", "value": round(yf, 3), "unit": "kWh/kWp", "provenance": "computed"},
        {"name": "peak_ac_power", "value": round(peak_kw, 6), "unit": "kW", "provenance": "computed"},
        {"name": "hours_at_ac_limit", "value": clipped_h, "unit": "h", "provenance": "computed"},
        {"name": "simulated_hours", "value": len(hourly), "unit": "h", "provenance": "computed"},
    ]
    warnings = []
    if yr > 0:
        outputs.append({"name": "performance_ratio", "value": round(yf / yr, 4), "unit": None, "provenance": "computed"})
    else:
        warnings.append({"code": "no_irradiance", "message": "El período no tiene irradiancia en el plano: no hay PR."})
    if ds["kind"] == "typical_year":
        local = ac_kwh.index + pd.Timedelta(hours=ds["utc_offset_hours"])
        monthly = ac_kwh.groupby(local.month).sum()
        outputs += [{"name": f"ac_energy_month_{m:02d}", "value": round(float(monthly.get(m, 0.0)), 3), "unit": "kWh",
                     "provenance": "computed"} for m in range(1, 13)]
    if peak_kw > 0 and clipped_h > 0:
        warnings.append({"code": "ac_clipping",
                         "message": f"El inversor limita la potencia AC durante {clipped_h} h "
                                    f"(relación DC/AC {pdc0_w / pac0_w:.2f})."})
    details = {"hourly": {"interval_start_utc": hourly.index[0].isoformat(), "step_minutes": 60,
                          "utc_offset_hours": ds["utc_offset_hours"], "timezone": ds["timezone"],
                          "weather_kind": ds["kind"], "pv_ac_kwh": [round(float(v), 6) for v in ac_kwh]}}
    return calc_runs.finish(ctx, project_id, SIM_METHOD, inputs, outputs, sources=SIM_SOURCES, assumptions=assumptions,
                            warnings=warnings, errors=[], constraints=SIM_CONSTRAINTS, details=details)


def simulate(frame: pd.DataFrame, *, latitude: float, longitude: float, elevation: float, tilt: float, azimuth: float,
             albedo: float, mounting: str, pdc0_w: float, gamma_pdc: float, losses_pct: float, pac0_w: float,
             eta_inv_nom: float) -> pd.DataFrame:
    """Hourly model on a frame indexed by interval start (UTC). Returns W and W/m² per interval."""
    mid = frame.index + pd.Timedelta(minutes=30)
    w = frame.set_axis(mid)
    pressure = pvlib.atmosphere.alt2pres(elevation)
    sun = pvlib.solarposition.get_solarposition(mid, latitude, longitude, altitude=elevation, pressure=pressure,
                                                temperature=w["temp_air"])
    dni_extra = pvlib.irradiance.get_extra_radiation(mid)
    airmass = pvlib.atmosphere.get_relative_airmass(sun["apparent_zenith"])
    poa = pvlib.irradiance.get_total_irradiance(
        tilt, azimuth, sun["apparent_zenith"], sun["azimuth"], w["dni"], w["ghi"], w["dhi"], dni_extra=dni_extra,
        airmass=airmass, albedo=albedo, model="perez", model_perez="allsitescomposite1990",
    )["poa_global"].fillna(0.0).clip(lower=0.0)
    t_cell = pvlib.temperature.sapm_cell(poa, w["temp_air"], w["wind_speed"],
                                         **pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"][mounting])
    dc = pvlib.pvsystem.pvwatts_dc(poa, t_cell, pdc0_w, gamma_pdc) * (1 - losses_pct / 100)
    dc = dc.clip(lower=0.0)
    ac = pvlib.inverter.pvwatts(dc, pac0_w / eta_inv_nom, eta_inv_nom)
    out = pd.DataFrame({"ghi": w["ghi"], "poa_w_m2": poa, "t_cell_c": t_cell, "dc_w": dc, "ac_w": ac})
    return out.set_axis(frame.index)
