"""RF-05 — Load profiles: measured CSV import and an explicit estimated typical-day profile."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

import pint

from . import calc_runs, projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError
from .units import ureg, validate_unit

# Design parameters, not from the ERS: [PENDIENTE] confirm with the product owner.
MAX_PROFILE_CSV_BYTES = 10 * 1024 * 1024
MAX_PROFILE_ROWS = 366 * 24 * 12  # one leap year at 5-minute resolution

ESTIMATED_PROFILE_METHOD = {
    "id": "estimated_daily_load_profile",
    "version": "1.0.0",
    "description": (
        "Perfil de día tipo: para cada carga, potencia P·n·fu repartida uniformemente en sus ventanas de uso, "
        "escalada para que las horas de uso sumen h_i; E_hora = Σ_i P_i·n_i·fu_i·k_i·(minutos de ventana en la hora)/60, "
        "k_i = 60·h_i / minutos de ventana. Σ E_hora = energía diaria del inventario."
    ),
}
ESTIMATED_PROFILE_SOURCES = [
    "Definición del vatio, 1 W = 1 J/s (BIPM, Folleto del SI, 9.ª ed., 2019, tabla 4); a potencia constante, E = P · t.",
    "ERS ASES Rev. 0.1, RF-05: «generar perfil estimado explícito cuando no haya medición»; «perfil horario integra el total esperado».",
]


# --- operating windows (estimated profile input) -----------------------------------------------------

def _minutes(text: str) -> int:
    hh, mm = text.split(":")
    value = int(hh) * 60 + int(mm)
    if not (0 <= int(mm) < 60 and 0 <= value <= 1440):
        raise ValueError(text)
    return value


def _window_minutes(windows: list[dict]) -> list[tuple[int, int]]:
    """Expand windows into [start, end) minute ranges within one day; a window may cross midnight."""
    ranges: list[tuple[int, int]] = []
    for w in windows:
        try:
            start, end = _minutes(w["from"]), _minutes(w["to"])
        except ValueError as exc:
            raise EngineError("invalid_schedule", "Hora no válida (use HH:MM entre 00:00 y 24:00).", {"window": w}) from exc
        if start == end:
            raise EngineError("invalid_schedule", "Una ventana no puede empezar y terminar a la misma hora.", {"window": w})
        if start == 1440:
            start = 0
        ranges += [(start, end)] if start < end else [(start, 1440), (0, end)]
    ranges = [r for r in ranges if r[0] < r[1]]
    ranges.sort()
    for (_, a_end), (b_start, _) in zip(ranges, ranges[1:]):
        if b_start < a_end:
            raise EngineError("invalid_schedule", "Las ventanas de uso de una carga se solapan.")
    return ranges


def set_schedule(ctx: Context, params: dict) -> dict:
    row = ctx.conn.execute("SELECT * FROM loads WHERE id = ?", (params["load_id"],)).fetchone()
    if row is None:
        raise EngineError("not_found", "La carga no existe.", {"load_id": params["load_id"]})
    projects.require_editable(ctx.conn, row["project_id"])
    windows = params["windows"]
    total = sum(e - s for s, e in _window_minutes(windows))
    expected = row["hours_per_day"] * 60
    if abs(total - expected) > 0.5:
        raise EngineError(
            "invalid_schedule",
            f"Las ventanas suman {total} min, pero la carga declara {row['hours_per_day']} h/d ({expected:g} min).",
            {"window_minutes": total, "expected_minutes": expected},
        )
    old = row["operating_windows"]
    ctx.conn.execute("UPDATE loads SET operating_windows = ? WHERE id = ?",
                     (json.dumps(windows, sort_keys=True), row["id"]))
    audit(ctx.conn, "load", row["id"], "set_schedule", old={"operating_windows": old and json.loads(old)},
          new={"operating_windows": windows}, reason=params.get("reason"))
    return {"load_id": row["id"], "operating_windows": windows, "window_minutes": total}


def calc_estimated_profile(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    rows = ctx.conn.execute("SELECT * FROM loads WHERE project_id = ? ORDER BY rowid", (project_id,)).fetchall()
    inputs: list[dict] = []
    assumptions: list[dict] = [{
        "code": "typical_day",
        "message": "Perfil de día tipo: se supone que todos los días son iguales y que cada carga consume "
                   "potencia constante dentro de sus ventanas de uso.",
    }]
    errors: list[dict] = []
    if not rows:
        errors.append({"code": "no_loads", "message": "El proyecto no tiene cargas registradas."})
    hourly = [0.0] * 24
    expected_total = 0.0
    for row in rows:
        ref = row["id"]
        if not row["operating_windows"]:
            errors.append({"code": "missing_schedule",
                           "message": f"La carga «{row['name']}» no tiene ventanas de uso; no se inventa un horario.",
                           "details": {"load_id": ref}})
            continue
        windows = json.loads(row["operating_windows"])
        ranges = _window_minutes(windows)
        window_min = sum(e - s for s, e in ranges)
        fu = row["utilization_factor"]
        if fu is None:
            fu = 1.0
            assumptions.append({"code": "utilization_factor_assumed",
                                "message": f"Carga «{row['name']}» sin factor de utilización: se asume 1.",
                                "details": {"load_id": ref}})
        power_kw = float(ureg.Quantity(row["power_w"], "W").to("kW").magnitude) * row["quantity"] * fu
        if row["hours_per_day"] == 0:
            scale = 0.0
        else:
            scale = row["hours_per_day"] * 60 / window_min
        for start, end in ranges:
            for hour in range(start // 60, math.ceil(end / 60)):
                overlap = min(end, (hour + 1) * 60) - max(start, hour * 60)
                if overlap > 0:
                    hourly[hour] += power_kw * scale * overlap / 60
        expected_total += power_kw * row["hours_per_day"]
        inputs += [
            {"name": "power", "value": row["power_w"], "unit": "W", "provenance": row["provenance"], "ref": ref},
            {"name": "quantity", "value": row["quantity"], "unit": None, "provenance": row["provenance"], "ref": ref},
            {"name": "hours_per_day", "value": row["hours_per_day"], "unit": "h/d", "provenance": row["provenance"], "ref": ref},
            {"name": "utilization_factor", "value": fu, "unit": None,
             "provenance": row["provenance"] if row["utilization_factor"] is not None else "estimated", "ref": ref},
            {"name": "operating_windows", "value": json.dumps(windows, sort_keys=True), "unit": None,
             "provenance": "estimated", "ref": ref},
        ]
    outputs: list[dict] = []
    if not errors:
        total = sum(hourly)
        if not math.isclose(total, expected_total, rel_tol=1e-9, abs_tol=1e-9):
            raise RuntimeError(f"profile integral {total} != inventory energy {expected_total}")
        outputs = [{"name": f"hourly_energy_h{h:02d}", "value": round(v, 9), "unit": "kWh", "provenance": "computed"}
                   for h, v in enumerate(hourly)]
        outputs += [
            {"name": "daily_energy", "value": round(total, 9), "unit": "kWh/d", "provenance": "computed"},
            {"name": "peak_hourly_average_power", "value": round(max(hourly), 9), "unit": "kW", "provenance": "computed"},
        ]
    return calc_runs.finish(
        ctx, project_id, ESTIMATED_PROFILE_METHOD, inputs, outputs,
        sources=ESTIMATED_PROFILE_SOURCES, assumptions=assumptions, warnings=[], errors=errors,
        constraints=[
            "Perfil ESTIMADO, no medido: no sustituye una medición con registrador.",
            "La potencia media horaria no es la demanda instantánea ni incluye arranques.",
        ],
    )


# --- measured profile import ------------------------------------------------------------------------

def _bad(message: str, **details: object) -> EngineError:
    return EngineError("invalid_file", message, dict(details))


def _to_utc(text: str, tz: ZoneInfo, line: int) -> datetime:
    try:
        local = datetime.fromisoformat(text)
    except ValueError as exc:
        raise _bad(f"Línea {line}: marca de tiempo no válida (ISO 8601).", line=line, value=text) from exc
    if local.tzinfo is not None:
        return local.astimezone(timezone.utc)
    first, second = local.replace(tzinfo=tz, fold=0), local.replace(tzinfo=tz, fold=1)
    if first.utcoffset() != second.utcoffset():
        raise _bad(f"Línea {line}: hora local ambigua por cambio de horario; indique el desfase UTC.", line=line, value=text)
    utc = first.astimezone(timezone.utc)
    if utc.astimezone(tz).replace(tzinfo=None) != local:
        raise _bad(f"Línea {line}: la hora local no existe en {tz.key} (cambio de horario).", line=line, value=text)
    return utc


def import_csv(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.require_editable(ctx.conn, project_id)
    try:
        if params["timezone"] not in available_timezones():
            raise ZoneInfoNotFoundError(params["timezone"])
        tz = ZoneInfo(params["timezone"])
    except ZoneInfoNotFoundError as exc:
        raise EngineError("invalid_params", "Zona horaria IANA desconocida (p. ej. America/Santo_Domingo).",
                          {"timezone": params["timezone"]}) from exc
    res = params["resolution_minutes"]
    quantity, unit = params["quantity"], validate_unit(params["unit"])
    target = "kW" if quantity == "power" else "kWh"
    try:
        factor = float(ureg.Quantity(1, unit).to(target).magnitude)
    except pint.errors.DimensionalityError as exc:
        raise EngineError("invalid_unit", f"La unidad «{unit}» no es de {'potencia' if quantity == 'power' else 'energía'}.",
                          {"unit": unit}) from exc

    src = Path(params["source_path"])
    if not src.is_absolute() or src.is_symlink() or not src.is_file():
        raise _bad("La ruta debe ser un archivo regular con ruta absoluta.")
    if src.suffix.lower() != ".csv":
        raise _bad("Solo se importan archivos .csv.")
    raw = src.read_bytes()[: MAX_PROFILE_CSV_BYTES + 1]
    if len(raw) > MAX_PROFILE_CSV_BYTES:
        raise _bad("El CSV supera el tamaño máximo permitido.", max_bytes=MAX_PROFILE_CSV_BYTES)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _bad("El CSV debe estar codificado en UTF-8.") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header != ["timestamp", "value"]:
        raise _bad("El encabezado debe ser exactamente: timestamp,value", header=header)

    step = timedelta(minutes=res)
    shift = step if params["timestamp_convention"] == "interval_end" else timedelta(0)
    points: list[tuple[datetime, float]] = []
    for line, record in enumerate(reader, start=2):
        if not record:
            continue
        if len(points) >= MAX_PROFILE_ROWS:
            raise _bad("El CSV tiene demasiadas filas.", max_rows=MAX_PROFILE_ROWS)
        if len(record) != 2:
            raise _bad(f"Línea {line}: se esperaban 2 columnas.", line=line)
        ts_text, value_text = (c.strip() for c in record)
        if "," in value_text:
            raise _bad(f"Línea {line}: use punto decimal.", line=line, value=value_text)
        try:
            value = float(value_text)
        except ValueError as exc:
            raise _bad(f"Línea {line}: valor no numérico.", line=line, value=value_text) from exc
        if not math.isfinite(value) or value < 0:
            raise _bad(f"Línea {line}: el valor debe ser finito y no negativo.", line=line, value=value_text)
        start = _to_utc(ts_text, tz, line) - shift
        wall = datetime.fromisoformat(ts_text) - shift  # alignment is checked on the local clock
        if wall.second or wall.microsecond or ((wall.hour * 60 + wall.minute) % res):
            raise _bad(f"Línea {line}: la marca no está alineada con la resolución de {res} min.", line=line, value=ts_text)
        energy = value * factor * (res / 60 if quantity == "power" else 1.0)
        points.append((start, energy))
    if not points:
        raise _bad("El CSV no contiene datos.")

    points.sort(key=lambda p: p[0])
    gaps = []
    for (a, _), (b, _) in zip(points, points[1:]):
        if b == a:
            raise _bad(f"Intervalo duplicado: {a.isoformat()}.", interval_start_utc=a.isoformat())
        if b - a > step:
            gaps.append({"from": (a + step).isoformat(), "to": b.isoformat(), "missing_intervals": (b - a) // step - 1})

    profile_id = str(uuid.uuid4())
    ctx.conn.execute(
        "INSERT INTO load_profiles (id, project_id, name, timezone, resolution_minutes, source_quantity, source_unit,"
        " timestamp_convention, source_filename, source_sha256, provenance, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (profile_id, project_id, params.get("name") or src.stem[:200], tz.key, res, quantity, unit,
         params["timestamp_convention"], src.name[:255], hashlib.sha256(raw).hexdigest(), params["provenance"], utcnow()),
    )
    ctx.conn.executemany(
        "INSERT INTO load_profile_points (profile_id, interval_start_utc, energy_kwh) VALUES (?, ?, ?)",
        [(profile_id, ts.isoformat(), e) for ts, e in points],
    )
    for gap in gaps:
        ctx.warn("profile_gap", f"Faltan {gap['missing_intervals']} intervalo(s) entre {gap['from']} y {gap['to']}; "
                                "no se rellenan.", **gap)
    summary = profile_summary(ctx.conn, profile_id)
    audit(ctx.conn, "load_profile", profile_id, "import", new={k: v for k, v in summary.items() if k != "gaps"})
    return summary


def profile_summary(conn: sqlite3.Connection, profile_id: str) -> dict:
    p = conn.execute("SELECT * FROM load_profiles WHERE id = ?", (profile_id,)).fetchone()
    if p is None:
        raise EngineError("not_found", "El perfil no existe.", {"profile_id": profile_id})
    pts = conn.execute(
        "SELECT interval_start_utc, energy_kwh FROM load_profile_points WHERE profile_id = ? ORDER BY interval_start_utc",
        (profile_id,),
    ).fetchall()
    res = p["resolution_minutes"]
    step = timedelta(minutes=res)
    starts = [datetime.fromisoformat(r["interval_start_utc"]) for r in pts]
    gaps = [{"from": (a + step).isoformat(), "to": b.isoformat(), "missing_intervals": (b - a) // step - 1}
            for a, b in zip(starts, starts[1:]) if b - a > step]
    total = sum(r["energy_kwh"] for r in pts)
    covered_days = len(pts) * res / 1440
    return {
        "profile_id": p["id"], "project_id": p["project_id"], "name": p["name"], "timezone": p["timezone"],
        "resolution_minutes": res, "source_quantity": p["source_quantity"], "source_unit": p["source_unit"],
        "timestamp_convention": p["timestamp_convention"], "source_filename": p["source_filename"],
        "source_sha256": p["source_sha256"], "provenance": p["provenance"],
        "interval_count": len(pts),
        "first_interval_start_utc": pts[0]["interval_start_utc"],
        "last_interval_end_utc": (starts[-1] + step).isoformat(),
        "covered_days": round(covered_days, 9),
        "total_energy_kwh": round(total, 9),
        "average_daily_energy_kwh": round(total / covered_days, 9),
        "peak_interval_average_power_kw": round(max(r["energy_kwh"] for r in pts) / (res / 60), 9),
        "gaps": gaps,
        "created_at": p["created_at"],
    }


def list_(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    ids = [r["id"] for r in ctx.conn.execute(
        "SELECT id FROM load_profiles WHERE project_id = ? ORDER BY rowid", (params["project_id"],))]
    return {"profiles": [profile_summary(ctx.conn, i) for i in ids]}

