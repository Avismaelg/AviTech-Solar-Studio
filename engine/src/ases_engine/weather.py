"""RF-16 — Weather data import (EPW or documented CSV). Incomplete data is rejected, never filled."""

from __future__ import annotations

import csv
import hashlib
import io
import math
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

import pandas as pd
import pvlib

from . import profiles, projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError

# Design parameters, not from the ERS: [PENDIENTE] confirm with the product owner.
MAX_WEATHER_FILE_BYTES = 20 * 1024 * 1024
MAX_WEATHER_ROWS = 20 * 8784  # twenty years of hourly data
MIN_HISTORICAL_ROWS = 24
HOURS_PER_TYPICAL_YEAR = 8760  # ERS RF-16: «8.760 horas de año típico no bisiesto»
# A typical year mixes months of different years; it is laid on one nominal non-leap year so that the sun
# position can be computed. The choice of year changes the sun position only marginally (assumption, recorded).
NOMINAL_YEAR = 2023

# EPW missing-value markers and valid ranges: EnergyPlus Auxiliary Programs, «Weather Converter Program →
# EnergyPlus Weather File (EPW) Data Dictionary» (dry bulb: missing 99.9, > -70 and < 70 °C; wind speed:
# missing 999, 0–40 m/s; global, direct normal and diffuse horizontal radiation: missing 9999, ≥ 0 Wh/m²).
EPW_LIMITS = {
    "ghi": (0.0, 9999.0), "dni": (0.0, 9999.0), "dhi": (0.0, 9999.0),
    "temp_air": (-70.0, 70.0), "wind_speed": (0.0, 40.0),
}
FIELDS = ("ghi", "dni", "dhi", "temp_air", "wind_speed")
CSV_HEADER = ["timestamp", *FIELDS]
FIELD_LABELS = {"ghi": "GHI", "dni": "DNI", "dhi": "DHI", "temp_air": "temperatura del aire",
                "wind_speed": "velocidad del viento"}


def _bad(message: str, **details: object) -> EngineError:
    return EngineError("invalid_file", message, dict(details))


def _read_source(path_text: str, suffixes: tuple[str, ...]) -> tuple[Path, bytes]:
    src = Path(path_text)
    if not src.is_absolute() or src.is_symlink() or not src.is_file():
        raise _bad("La ruta debe ser un archivo regular con ruta absoluta.")
    if src.suffix.lower() not in suffixes:
        raise _bad(f"Extensión no admitida para este formato (se espera {' o '.join(suffixes)}).")
    raw = src.read_bytes()[: MAX_WEATHER_FILE_BYTES + 1]
    if len(raw) > MAX_WEATHER_FILE_BYTES:
        raise _bad("El archivo supera el tamaño máximo permitido.", max_bytes=MAX_WEATHER_FILE_BYTES)
    return src, raw


def _parse_epw(raw: bytes, kind: str) -> tuple[pd.DataFrame, dict]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")  # EPW files are often written in a legacy 8-bit encoding
    if not text.startswith("LOCATION,"):
        raise _bad("No es un archivo EPW: la primera línea debe empezar por LOCATION.")
    try:
        data, meta = pvlib.iotools.read_epw(io.StringIO(text),
                                            coerce_year=NOMINAL_YEAR if kind == "typical_year" else None)
    except Exception as exc:  # noqa: BLE001 — any parser failure means the file is not a valid EPW
        raise _bad("El archivo EPW no se pudo leer (estructura no válida).", reason=str(exc)[:300]) from exc
    for field, (low, high) in EPW_LIMITS.items():
        values = pd.to_numeric(data[field], errors="coerce")
        out = values.isna() | (values < low) | (values >= high)
        if out.any():
            first = data.index[out.to_numpy().argmax()]
            raise _bad(f"El EPW tiene {int(out.sum())} valor(es) de {FIELD_LABELS[field]} faltante(s) o fuera de rango "
                       f"(primero: {first.isoformat()}); no se rellenan.", field=field, count=int(out.sum()))
    try:
        lat, lon, tz_hours, elev = (float(meta[k]) for k in ("latitude", "longitude", "TZ", "altitude"))
    except (KeyError, TypeError, ValueError) as exc:
        raise _bad("La cabecera LOCATION del EPW no tiene coordenadas, zona horaria y elevación válidas.") from exc
    frame = pd.DataFrame({f: data[f].astype(float).to_numpy() for f in FIELDS},
                         index=data.index.tz_convert("UTC"))  # pvlib indexes EPW hours at interval start
    site = {"latitude_deg": lat, "longitude_deg": lon, "elevation_m": elev, "utc_offset_hours": tz_hours,
            "timezone": None, "timestamp_convention": "interval_end"}  # EPW hour N covers (N-1):00–N:00
    return frame, site


def _parse_csv(raw: bytes, params: dict) -> tuple[pd.DataFrame, dict]:
    missing = [k for k in ("latitude_deg", "longitude_deg", "elevation_m", "timezone", "timestamp_convention")
               if params.get(k) is None]
    if missing:
        raise EngineError("invalid_params", "El CSV meteorológico requiere coordenadas, elevación, zona horaria y "
                                            "convención de marcas de tiempo.", {"missing": missing})
    try:
        if params["timezone"] not in available_timezones():
            raise ZoneInfoNotFoundError(params["timezone"])
        tz = ZoneInfo(params["timezone"])
    except ZoneInfoNotFoundError as exc:
        raise EngineError("invalid_params", "Zona horaria IANA desconocida (p. ej. America/Santo_Domingo o UTC).",
                          {"timezone": params["timezone"]}) from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _bad("El CSV debe estar codificado en UTF-8.") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header != CSV_HEADER:
        raise _bad("El encabezado debe ser exactamente: " + ",".join(CSV_HEADER), header=header)
    shift = timedelta(hours=1) if params["timestamp_convention"] == "interval_end" else timedelta(0)
    starts: list[datetime] = []
    rows: list[list[float]] = []
    for line, record in enumerate(reader, start=2):
        if not record:
            continue
        if len(rows) >= MAX_WEATHER_ROWS:
            raise _bad("El CSV tiene demasiadas filas.", max_rows=MAX_WEATHER_ROWS)
        if len(record) != len(CSV_HEADER):
            raise _bad(f"Línea {line}: se esperaban {len(CSV_HEADER)} columnas.", line=line)
        values = []
        for field, cell in zip(FIELDS, record[1:]):
            cell = cell.strip()
            if "," in cell:
                raise _bad(f"Línea {line}: use punto decimal.", line=line, value=cell)
            try:
                v = float(cell)
            except ValueError as exc:
                raise _bad(f"Línea {line}: {FIELD_LABELS[field]} falta o no es numérica; no se rellena.",
                           line=line, field=field) from exc
            if not math.isfinite(v) or (field != "temp_air" and v < 0):
                raise _bad(f"Línea {line}: {FIELD_LABELS[field]} fuera de rango.", line=line, field=field, value=cell)
            values.append(v)
        ts_text = record[0].strip()
        wall = _wall(ts_text, line) - shift
        if wall.minute or wall.second or wall.microsecond:
            raise _bad(f"Línea {line}: la marca no está en hora en punto (datos horarios).", line=line, value=ts_text)
        starts.append(profiles._to_utc(ts_text, tz, line) - shift)
        rows.append(values)
    if not rows:
        raise _bad("El CSV no contiene datos.")
    frame = pd.DataFrame(rows, columns=list(FIELDS), index=pd.DatetimeIndex(starts, tz="UTC")).sort_index()
    offset = frame.index[0].tz_convert(tz.key).utcoffset()
    site = {"latitude_deg": params["latitude_deg"], "longitude_deg": params["longitude_deg"],
            "elevation_m": params["elevation_m"], "utc_offset_hours": offset.total_seconds() / 3600,
            "timezone": tz.key, "timestamp_convention": params["timestamp_convention"]}
    return frame, site


def _wall(text: str, line: int) -> datetime:
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise _bad(f"Línea {line}: marca de tiempo no válida (ISO 8601).", line=line, value=text) from exc


def _check_coverage(frame: pd.DataFrame, kind: str, site: dict) -> int | None:
    """Reject duplicates, gaps and incomplete typical years. Returns the nominal year of a typical year."""
    index = frame.index
    if index.has_duplicates:
        dup = index[index.duplicated()][0]
        raise _bad(f"Intervalo duplicado: {dup.isoformat()}.", interval_start_utc=dup.isoformat())
    steps = index[1:] - index[:-1]
    gap = next((i for i, s in enumerate(steps) if s != pd.Timedelta(hours=1)), None)
    if gap is not None:
        raise _bad(f"La serie no es horaria y contigua: después de {index[gap].isoformat()} sigue "
                   f"{index[gap + 1].isoformat()}. No se rellenan huecos.",
                   after=index[gap].isoformat(), next=index[gap + 1].isoformat())
    if kind == "historical":
        if len(index) < MIN_HISTORICAL_ROWS:
            raise _bad(f"Una serie histórica necesita al menos {MIN_HISTORICAL_ROWS} horas.")
        return None
    if len(index) != HOURS_PER_TYPICAL_YEAR:
        raise _bad(f"Año típico incompleto o no apto: tiene {len(index)} horas y se requieren "
                   f"{HOURS_PER_TYPICAL_YEAR} (año no bisiesto completo).", hours=len(index))
    local_first = index[0] + pd.Timedelta(hours=site["utc_offset_hours"])
    year = local_first.year
    if (local_first.month, local_first.day, local_first.hour) != (1, 1, 0) or (year % 4 == 0 and (year % 100 or year % 400 == 0)):
        raise _bad("El año típico debe empezar el 1 de enero a las 00:00 locales de un año no bisiesto.",
                   first_local=local_first.isoformat())
    return year


def import_weather(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.require_editable(ctx.conn, project_id)
    fmt, kind = params["file_format"], params["kind"]
    if fmt == "epw":
        given = [k for k in ("latitude_deg", "longitude_deg", "elevation_m", "timezone", "timestamp_convention")
                 if params.get(k) is not None]
        if given:
            raise EngineError("invalid_params", "Un EPW trae su ubicación y zona horaria en la cabecera; "
                                                "no se aceptan valores manuales que la contradigan.", {"given": given})
        src, raw = _read_source(params["source_path"], (".epw",))
        frame, site = _parse_epw(raw, kind)
    else:
        src, raw = _read_source(params["source_path"], (".csv",))
        frame, site = _parse_csv(raw, params)
    nominal_year = _check_coverage(frame, kind, site)

    dataset_id = str(uuid.uuid4())
    ctx.conn.execute(
        "INSERT INTO weather_datasets (id, project_id, name, file_format, kind, source_description, latitude_deg,"
        " longitude_deg, elevation_m, utc_offset_hours, timezone, timestamp_convention, nominal_year, interval_count,"
        " source_filename, source_sha256, provenance, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (dataset_id, project_id, params.get("name") or src.stem[:200], fmt, kind, params["source_description"],
         site["latitude_deg"], site["longitude_deg"], site["elevation_m"], site["utc_offset_hours"], site["timezone"],
         site["timestamp_convention"], nominal_year, len(frame), src.name[:255], hashlib.sha256(raw).hexdigest(),
         params["provenance"], utcnow()),
    )
    ctx.conn.executemany(
        "INSERT INTO weather_points (dataset_id, interval_start_utc, ghi_w_m2, dni_w_m2, dhi_w_m2, temp_air_c,"
        " wind_speed_m_s) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(dataset_id, ts.isoformat(), *map(float, row)) for ts, row in zip(frame.index, frame.itertuples(index=False))],
    )
    summary = dataset_summary(ctx.conn, dataset_id)
    audit(ctx.conn, "weather_dataset", dataset_id, "import", new=summary)
    return summary


def load_frame(conn: sqlite3.Connection, dataset_id: str) -> pd.DataFrame:
    rows = conn.execute(
        "SELECT interval_start_utc, ghi_w_m2, dni_w_m2, dhi_w_m2, temp_air_c, wind_speed_m_s FROM weather_points"
        " WHERE dataset_id = ? ORDER BY interval_start_utc", (dataset_id,)).fetchall()
    index = pd.DatetimeIndex([datetime.fromisoformat(r[0]) for r in rows]).tz_convert("UTC")
    return pd.DataFrame([tuple(r)[1:] for r in rows], columns=list(FIELDS), index=index)


def fetch(conn: sqlite3.Connection, dataset_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM weather_datasets WHERE id = ?", (dataset_id,)).fetchone()
    if row is None:
        raise EngineError("not_found", "El conjunto meteorológico no existe.", {"weather_id": dataset_id})
    return row


def dataset_summary(conn: sqlite3.Connection, dataset_id: str) -> dict:
    d = fetch(conn, dataset_id)
    agg = conn.execute(
        "SELECT MIN(interval_start_utc), MAX(interval_start_utc), SUM(ghi_w_m2), AVG(temp_air_c), MAX(temp_air_c),"
        " MIN(temp_air_c) FROM weather_points WHERE dataset_id = ?", (dataset_id,)).fetchone()
    last_end = datetime.fromisoformat(agg[1]).astimezone(timezone.utc) + timedelta(hours=1)
    return {
        "weather_id": d["id"], "project_id": d["project_id"], "name": d["name"], "file_format": d["file_format"],
        "kind": d["kind"], "source_description": d["source_description"], "latitude_deg": d["latitude_deg"],
        "longitude_deg": d["longitude_deg"], "elevation_m": d["elevation_m"], "utc_offset_hours": d["utc_offset_hours"],
        "timezone": d["timezone"], "timestamp_convention": d["timestamp_convention"], "nominal_year": d["nominal_year"],
        "interval_count": d["interval_count"], "first_interval_start_utc": agg[0], "last_interval_end_utc": last_end.isoformat(),
        "ghi_insolation_kwh_m2": round(agg[2] / 1000, 3),  # hourly mean W/m² × 1 h
        "temp_air_mean_c": round(agg[3], 2), "temp_air_max_c": agg[4], "temp_air_min_c": agg[5],
        "source_filename": d["source_filename"], "source_sha256": d["source_sha256"], "provenance": d["provenance"],
        "created_at": d["created_at"],
    }


def list_(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    ids = [r["id"] for r in ctx.conn.execute(
        "SELECT id FROM weather_datasets WHERE project_id = ? ORDER BY rowid", (params["project_id"],))]
    return {"datasets": [dataset_summary(ctx.conn, i) for i in ids]}
