"""RF-06 — Installation diagnosis: findings classified as info / warning / blocking.

No normative thresholds are applied: none is approved yet (ERS Appendix C, «Reglas eléctricas y RD»).
Every rule here either checks for missing or unverified data, or checks internal coherence
(e.g. a measured current above the breaker's own rating). A difference between phases always
produces a review request, never a conclusive diagnosis.
"""

from __future__ import annotations

import pint

from . import calc_runs, evidence, projects
from .context import Context
from .units import ureg

PHASE_VOLTAGE = {"L1": "service.voltage.l1_n", "L2": "service.voltage.l2_n", "L3": "service.voltage.l3_n"}
PHASE_CURRENT = {"L1": "service.current.l1", "L2": "service.current.l2", "L3": "service.current.l3"}
BREAKER_RATING = "main_breaker.rating"
GROUNDING = ("grounding.resistance", "grounding.inspection")
DIAGNOSTIC_PARAMETERS = {*PHASE_VOLTAGE.values(), *PHASE_CURRENT.values(), BREAKER_RATING, *GROUNDING}

DIAGNOSIS_METHOD = {
    "id": "installation_diagnosis",
    "version": "0.1.0",
    "description": (
        "Reglas de datos faltantes, verificación de puesta a tierra y coherencia interna de tensiones de fase "
        "y corriente frente al interruptor principal. Sin umbrales normativos."
    ),
}
DIAGNOSIS_SOURCES = [
    "ERS ASES Rev. 0.1, RF-06: «Puesta a tierra sin verificación genera bloqueo de aprobación eléctrica; "
    "una diferencia entre fases produce solicitud de revisión, no diagnóstico concluyente».",
    "ERS ASES Rev. 0.1, RF-06: «No inferir diagnóstico definitivo de una lectura aislada».",
]


def _finding(code: str, severity: str, message: str, cause: str, evidence_request: bool, **details: object) -> dict:
    return {"code": code, "severity": severity, "message": message, "cause": cause,
            "evidence_request": evidence_request, "details": dict(details)}


def _current_readings(ctx: Context, project_id: str) -> list[dict]:
    rows = ctx.conn.execute(
        "SELECT m.id AS measurement_id, m.parameter, v.* FROM measurements m"
        " JOIN measurement_versions v ON v.measurement_id = m.id"
        " WHERE m.project_id = ? AND v.version = (SELECT MAX(version) FROM measurement_versions"
        " WHERE measurement_id = m.id) ORDER BY m.created_at, m.id",
        (project_id,),
    ).fetchall()
    readings = []
    for r in rows:
        availability = None
        if r["evidence_id"]:
            availability = evidence.availability(ctx.workspace, evidence.fetch(ctx.conn, project_id, r["evidence_id"]))
        readings.append({
            "measurement_id": r["measurement_id"], "parameter": r["parameter"], "value": r["value_num"],
            "value_text": r["value_text"], "unit": r["unit"], "provenance": r["provenance"],
            "unknown_reason": r["unknown_reason"], "evidence_availability": availability,
        })
    return readings


def _in_unit(reading: dict, target: str) -> float | None:
    if reading["value"] is None or not reading["unit"]:
        return None
    try:
        return float(ureg.Quantity(reading["value"], reading["unit"]).to(target).magnitude)
    except pint.errors.DimensionalityError:
        return None


def _grounding(readings: list[dict]) -> list[dict]:
    g = [r for r in readings if r["parameter"] in GROUNDING]
    known = [r for r in g if r["provenance"] != "unknown"]
    verified = [r for r in known if r["provenance"] == "measured"
                or (r["provenance"] == "documentary" and r["evidence_availability"] == "available")]
    if verified:
        return [_finding(
            "grounding_value_not_assessed", "info",
            "Puesta a tierra verificada por medición o documento. La aceptabilidad del valor requiere una regla revisada.",
            "No hay regla aprobada con límites de puesta a tierra [PENDIENTE].", False,
            measurement_ids=[r["measurement_id"] for r in verified],
        )]
    cause = ("No hay ningún registro de puesta a tierra." if not g else
             "Solo hay datos estimados, desconocidos o documentales sin evidencia disponible.")
    return [_finding(
        "grounding_unverified", "blocking",
        "Puesta a tierra sin verificar: se bloquea la aprobación eléctrica. Registre una medición "
        "(p. ej. telurómetro) o un documento con evidencia.",
        cause, True, measurement_ids=[r["measurement_id"] for r in g],
    )]


def _phase_voltages(readings: list[dict]) -> list[dict]:
    findings: list[dict] = []
    per_phase: dict[str, list[float]] = {}
    for phase, parameter in PHASE_VOLTAGE.items():
        for r in readings:
            if r["parameter"] != parameter or r["provenance"] == "unknown":
                continue
            volts = _in_unit(r, "V")
            if volts is None:
                findings.append(_finding(
                    "unit_mismatch", "warning", f"La lectura de {parameter} no está en una unidad de tensión.",
                    "Unidad incompatible o valor no numérico.", True, measurement_id=r["measurement_id"], unit=r["unit"],
                ))
                continue
            per_phase.setdefault(phase, []).append(volts)
    if not per_phase:
        return findings + [_finding(
            "missing_service_voltage", "warning", "No hay lecturas de tensión de fase a neutro en la acometida.",
            "Faltan datos para evaluar la coherencia de tensiones.", True,
            expected_parameters=sorted(PHASE_VOLTAGE.values()),
        )]
    for phase, values in sorted(per_phase.items()):
        if len(values) == 1:
            findings.append(_finding(
                "single_reading", "info",
                f"Fase {phase}: una sola lectura de tensión; no permite conclusiones. Se solicitan lecturas adicionales.",
                "Lectura aislada (RF-06).", True, phase=phase, parameter=PHASE_VOLTAGE[phase],
            ))
    if len(per_phase) >= 2:
        all_values = [v for vs in per_phase.values() for v in vs]
        spread = max(all_values) - min(all_values)
        if spread > 0:
            findings.append(_finding(
                "phase_voltage_difference", "warning",
                f"Las lecturas de tensión entre fases difieren hasta {spread:.3g} V. Se solicita revisión técnica; "
                "no es un diagnóstico concluyente.",
                "Diferencia entre fases; no hay umbral de desequilibrio aprobado [PENDIENTE].", True,
                spread_v=round(spread, 6),
                readings_v={p: [round(v, 6) for v in vs] for p, vs in sorted(per_phase.items())},
            ))
    return findings


def _current_vs_breaker(readings: list[dict]) -> list[dict]:
    findings: list[dict] = []
    currents = [(r, _in_unit(r, "A")) for r in readings
                if r["parameter"] in PHASE_CURRENT.values() and r["provenance"] != "unknown"]
    currents = [(r, a) for r, a in currents if a is not None]
    ratings = [_in_unit(r, "A") for r in readings if r["parameter"] == BREAKER_RATING and r["provenance"] != "unknown"]
    ratings = [a for a in ratings if a is not None]
    if not ratings:
        if currents:
            findings.append(_finding(
                "missing_breaker_rating", "info", "Hay corrientes medidas pero falta la corriente nominal del interruptor principal.",
                "Dato faltante para comprobar coherencia.", True, parameter=BREAKER_RATING,
            ))
        return findings
    if len(set(ratings)) > 1:
        findings.append(_finding(
            "inconsistent_breaker_rating", "warning", "Hay registros distintos de la corriente nominal del interruptor principal.",
            "Datos contradictorios.", True, ratings_a=sorted(set(ratings)),
        ))
    rating = min(ratings)
    for r, amps in currents:
        if amps > rating:
            findings.append(_finding(
                "current_exceeds_breaker_rating", "warning",
                f"Corriente registrada ({amps:.3g} A) mayor que la nominal del interruptor principal ({rating:.3g} A). "
                "Revise la medición y el interruptor; no es un diagnóstico concluyente.",
                "Incoherencia entre datos registrados.", True, measurement_id=r["measurement_id"],
                current_a=amps, rating_a=rating,
            ))
    return findings


def _data_quality(readings: list[dict]) -> list[dict]:
    findings = []
    for r in readings:
        if r["parameter"] not in DIAGNOSTIC_PARAMETERS:
            continue
        if r["provenance"] == "unknown":
            findings.append(_finding(
                "unknown_value", "info", f"Dato desconocido: {r['parameter']}.",
                r["unknown_reason"] or "Sin motivo registrado.", True, measurement_id=r["measurement_id"],
            ))
        if r["evidence_availability"] not in (None, "available"):
            findings.append(_finding(
                "evidence_unavailable", "warning", f"La evidencia de {r['parameter']} no está disponible.",
                f"Archivo de evidencia {r['evidence_availability']}.", True, measurement_id=r["measurement_id"],
            ))
    return findings


def calc_diagnosis(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    readings = _current_readings(ctx, project_id)
    findings = _grounding(readings) + _phase_voltages(readings) + _current_vs_breaker(readings) + _data_quality(readings)

    inputs = [
        {"name": r["parameter"],
         "value": r["value"] if r["value"] is not None else (r["value_text"] if r["value_text"] is not None else "unknown"),
         "unit": r["unit"], "provenance": r["provenance"], "ref": r["measurement_id"]}
        for r in readings if r["parameter"] in DIAGNOSTIC_PARAMETERS
    ]
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in ("info", "warning", "blocking")}
    outputs = [
        {"name": "findings_info", "value": counts["info"], "unit": None, "provenance": "computed"},
        {"name": "findings_warning", "value": counts["warning"], "unit": None, "provenance": "computed"},
        {"name": "findings_blocking", "value": counts["blocking"], "unit": None, "provenance": "computed"},
        {"name": "electrical_approval_blocked", "value": counts["blocking"] > 0, "unit": None, "provenance": "computed"},
    ]
    return calc_runs.finish(
        ctx, project_id, DIAGNOSIS_METHOD, inputs, outputs,
        sources=DIAGNOSIS_SOURCES,
        assumptions=[{
            "code": "rules_not_reviewed",
            "message": "Las reglas de diagnóstico no han sido revisadas por un profesional competente; resultado preliminar.",
        }],
        warnings=[], errors=[],
        constraints=[
            "No aplica umbrales normativos de tensión, desequilibrio ni resistencia de puesta a tierra.",
            "No evalúa capacidad de tablero ni conductores (requiere tablas aprobadas).",
            "Solo considera los parámetros: " + ", ".join(sorted(DIAGNOSTIC_PARAMETERS)) + ".",
        ],
        findings=findings,
    )
