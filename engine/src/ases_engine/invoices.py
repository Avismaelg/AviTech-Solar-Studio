"""RF-04 — Utility invoices: registration, CSV import, duplicates, overlaps, gaps and normalized averages.

Period convention: an invoice covers the interval between two meter readings,
[previous_reading_date, current_reading_date); real days = current - previous.
"""

from __future__ import annotations

import csv
import io
import math
import sqlite3
import uuid
from datetime import date
from pathlib import Path

from . import calc_runs, contract, evidence, projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError

_COLUMNS = ["previous_reading_date", "current_reading_date", "energy_kwh", "demand_kw", "reading_type",
            "tariff_code", "charges_total", "currency", "evidence_id", "notes"]
_NUMERIC = {"energy_kwh", "demand_kw", "charges_total"}
CSV_COLUMNS = ["previous_reading_date", "current_reading_date", "energy_kwh", "demand_kw", "reading_type",
               "tariff_code", "charges_total", "currency", "notes"]
CSV_REQUIRED = {"previous_reading_date", "current_reading_date", "energy_kwh"}
# Design parameters, not from the ERS: [PENDIENTE] confirm with the product owner.
MAX_CSV_BYTES = 1024 * 1024
MAX_CSV_ROWS = 1000

# Mean Gregorian year = 365.2425 d (400-year cycle of 146 097 days) -> mean month = 30.436875 d.
MEAN_MONTH_DAYS = 365.2425 / 12

BILLING_METHOD = {
    "id": "billing_summary",
    "version": "1.0.0",
    "description": (
        "Energía total = Σ kWh facturados; días cubiertos = Σ (lectura actual − lectura anterior); "
        "promedio diario = energía total / días cubiertos; promedio mensual normalizado = promedio diario × 30,436875 d."
    ),
}
BILLING_SOURCES = [
    "ERS ASES Rev. 0.1, RF-04: detectar duplicados, períodos solapados y lecturas faltantes; días reales; "
    "promedios normalizados; no completar meses ausentes con datos ficticios.",
    "Calendario gregoriano: ciclo de 400 años = 146 097 días → año medio 365,2425 d, mes medio 30,436875 d.",
]


def _bad(message: str, **details: object) -> EngineError:
    return EngineError("invalid_invoice", message, dict(details))


def _parse_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _bad(f"Fecha no válida en «{field}» (use AAAA-MM-DD).", field=field, value=value) from exc


def _to_api(row: sqlite3.Row) -> dict:
    days = (date.fromisoformat(row["current_reading_date"]) - date.fromisoformat(row["previous_reading_date"])).days
    return {"invoice_id": row["id"], "project_id": row["project_id"], **{c: row[c] for c in _COLUMNS},
            "days": days, "created_at": row["created_at"]}


def _rows(conn: sqlite3.Connection, project_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM invoices WHERE project_id = ? ORDER BY previous_reading_date, current_reading_date, rowid",
        (project_id,),
    ).fetchall()


def _insert(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    start = _parse_date(params["previous_reading_date"], "previous_reading_date")
    end = _parse_date(params["current_reading_date"], "current_reading_date")
    if end <= start:
        raise _bad("La lectura actual debe ser posterior a la lectura anterior.")
    for key in _NUMERIC:
        value = params.get(key)
        if value is not None and not math.isfinite(value):
            raise _bad(f"«{key}» debe ser un número finito.", field=key)
    if params.get("charges_total") is not None and not params.get("currency"):
        raise _bad("Un importe exige la moneda (código ISO 4217, p. ej. DOP).")
    if params.get("evidence_id"):
        evidence.require_available(ctx, project_id, params["evidence_id"])
    else:
        ctx.warn("missing_evidence", "Factura sin evidencia asociada (PDF o foto de la factura).")

    duplicate = ctx.conn.execute(
        "SELECT id FROM invoices WHERE project_id = ? AND previous_reading_date = ? AND current_reading_date = ?",
        (project_id, start.isoformat(), end.isoformat()),
    ).fetchone()
    if duplicate:
        raise EngineError(
            "duplicate_invoice",
            "Ya existe una factura para ese mismo período; no se suma dos veces.",
            {"existing_invoice_id": duplicate["id"], "period": [start.isoformat(), end.isoformat()]},
        )
    overlapping = ctx.conn.execute(
        "SELECT id, previous_reading_date, current_reading_date FROM invoices"
        " WHERE project_id = ? AND previous_reading_date < ? AND current_reading_date > ?",
        (project_id, end.isoformat(), start.isoformat()),
    ).fetchall()
    for other in overlapping:
        ctx.warn(
            "overlapping_period",
            f"El período se solapa con la factura {other['previous_reading_date']} → {other['current_reading_date']}; "
            "el resumen no se calculará hasta resolverlo.",
            invoice_id=other["id"],
        )

    invoice_id = str(uuid.uuid4())
    values = {c: params.get(c) for c in _COLUMNS}
    values["previous_reading_date"], values["current_reading_date"] = start.isoformat(), end.isoformat()
    ctx.conn.execute(
        f"INSERT INTO invoices (id, project_id, {', '.join(_COLUMNS)}, created_at)"
        f" VALUES (?, ?, {', '.join('?' for _ in _COLUMNS)}, ?)",
        (invoice_id, project_id, *values.values(), utcnow()),
    )
    item = _to_api(ctx.conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone())
    audit(ctx.conn, "invoice", invoice_id, "create", new=item)
    return item


def add(ctx: Context, params: dict) -> dict:
    projects.require_editable(ctx.conn, params["project_id"])
    return _insert(ctx, params)


def list_(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    return {"invoices": [_to_api(r) for r in _rows(ctx.conn, params["project_id"])]}


def _csv_number(text: str, column: str) -> float:
    if "," in text:
        raise _bad(f"«{column}»: use punto como separador decimal y sin separador de miles.", value=text)
    try:
        return float(text)
    except ValueError as exc:
        raise _bad(f"«{column}» no es un número.", value=text) from exc


def import_csv(ctx: Context, params: dict) -> dict:
    """All-or-nothing import (RI-05): any invalid row rejects the whole file and nothing is saved."""
    project_id = params["project_id"]
    projects.require_editable(ctx.conn, project_id)
    src = Path(params["source_path"])
    if not src.is_absolute() or src.is_symlink() or not src.is_file():
        raise EngineError("invalid_file", "La ruta debe ser un archivo regular con ruta absoluta.")
    if src.suffix.lower() != ".csv":
        raise EngineError("invalid_file", "Solo se importan archivos .csv.")
    raw = src.read_bytes()[: MAX_CSV_BYTES + 1]
    if len(raw) > MAX_CSV_BYTES:
        raise EngineError("invalid_file", "El CSV supera el tamaño máximo permitido.", {"max_bytes": MAX_CSV_BYTES})
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise EngineError("invalid_file", "El CSV debe estar codificado en UTF-8.") from exc

    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = reader.fieldnames or []
    unknown = sorted(set(header) - set(CSV_COLUMNS))
    missing = sorted(CSV_REQUIRED - set(header))
    if unknown or missing or len(set(header)) != len(header):
        raise EngineError(
            "invalid_file", "Encabezado del CSV no válido.",
            {"unknown_columns": unknown, "missing_columns": missing, "expected": CSV_COLUMNS},
        )

    row_errors: list[dict] = []
    imported: list[dict] = []
    for line_no, record in enumerate(reader, start=2):
        if line_no - 1 > MAX_CSV_ROWS:
            raise EngineError("invalid_file", "El CSV tiene demasiadas filas.", {"max_rows": MAX_CSV_ROWS})
        if None in record:
            row_errors.append({"line": line_no, "code": "invalid_row", "message": "La fila tiene más columnas que el encabezado."})
            continue
        try:
            row: dict = {"project_id": project_id}
            for column, cell in record.items():
                cell = (cell or "").strip()
                if cell == "":
                    continue
                row[column] = _csv_number(cell, column) if column in _NUMERIC else cell
            violations = contract.param_violations("invoice.add", row)
            if violations:
                raise EngineError("invalid_params", "Valores fuera del contrato.", {"violations": violations})
            imported.append(_insert(ctx, row))
        except EngineError as err:
            row_errors.append({"line": line_no, "code": err.code, "message": err.message, "details": err.details})
    if row_errors:
        raise EngineError("invalid_file", f"El CSV tiene {len(row_errors)} fila(s) con errores; no se importó nada.",
                          {"rows": row_errors})
    if not imported:
        raise EngineError("invalid_file", "El CSV no contiene facturas.")
    return {"imported": len(imported), "invoices": imported}


def calc_summary(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    rows = [_to_api(r) for r in _rows(ctx.conn, project_id)]
    inputs: list[dict] = []
    warnings: list[dict] = []
    errors: list[dict] = []
    if not rows:
        errors.append({"code": "no_invoices", "message": "El proyecto no tiene facturas registradas."})

    latest_end: date | None = None
    latest_id: str | None = None
    for inv in rows:
        start, end = date.fromisoformat(inv["previous_reading_date"]), date.fromisoformat(inv["current_reading_date"])
        ref = inv["invoice_id"]
        inputs += [
            {"name": "energy", "value": inv["energy_kwh"], "unit": "kWh", "provenance": "documentary", "ref": ref},
            {"name": "days", "value": inv["days"], "unit": "d", "provenance": "documentary", "ref": ref},
        ]
        if latest_end is not None and start < latest_end:
            errors.append({
                "code": "overlapping_periods",
                "message": f"Las facturas se solapan entre {start.isoformat()} y {latest_end.isoformat()}; "
                           "sumarlas contaría dos veces la misma energía.",
                "details": {"invoice_ids": [latest_id, ref]},
            })
        elif latest_end is not None and start > latest_end:
            warnings.append({
                "code": "missing_period",
                "message": f"Sin factura entre {latest_end.isoformat()} y {start.isoformat()} "
                           f"({(start - latest_end).days} días); no se completa con datos estimados.",
                "details": {"from": latest_end.isoformat(), "to": start.isoformat(), "days": (start - latest_end).days},
            })
        if inv["reading_type"] == "estimated_by_utility":
            warnings.append({
                "code": "utility_estimated_reading",
                "message": f"La factura {start.isoformat()} → {end.isoformat()} indica lectura estimada por la distribuidora.",
                "details": {"invoice_id": ref},
            })
        if latest_end is None or end > latest_end:
            latest_end, latest_id = end, ref

    outputs: list[dict] = []
    if rows and not errors:
        total = sum(inv["energy_kwh"] for inv in rows)
        days = sum(inv["days"] for inv in rows)
        span = (latest_end - date.fromisoformat(rows[0]["previous_reading_date"])).days
        daily = total / days
        if span < 365:
            warnings.append({
                "code": "short_history",
                "message": f"El historial cubre {span} días, menos de 12 meses; el promedio no refleja la estacionalidad anual.",
                "details": {"span_days": span},
            })
        outputs = [
            {"name": "invoice_count", "value": len(rows), "unit": None, "provenance": "computed"},
            {"name": "covered_days", "value": days, "unit": "d", "provenance": "computed"},
            {"name": "span_days", "value": span, "unit": "d", "provenance": "computed"},
            {"name": "total_energy", "value": round(total, 9), "unit": "kWh", "provenance": "computed"},
            {"name": "average_daily_energy", "value": round(daily, 9), "unit": "kWh/d", "provenance": "computed"},
            {"name": "normalized_monthly_energy", "value": round(daily * MEAN_MONTH_DAYS, 9), "unit": "kWh/month",
             "provenance": "computed"},
        ]
        demands = [inv["demand_kw"] for inv in rows if inv["demand_kw"] is not None]
        if demands:
            outputs.append({"name": "max_billed_demand", "value": max(demands), "unit": "kW", "provenance": "computed"})

    return calc_runs.finish(
        ctx, project_id, BILLING_METHOD, inputs, outputs,
        sources=BILLING_SOURCES, assumptions=[], warnings=warnings, errors=errors,
        constraints=[
            "Los períodos sin factura no se rellenan: el promedio se calcula solo sobre los días cubiertos.",
            "No evalúa tarifas ni ahorro (RF-18).",
        ],
    )
