"""RF-05 — Load inventory and daily energy from the inventory."""

from __future__ import annotations

import json
import sqlite3
import uuid

from . import calc_runs, projects
from .context import Context
from .db import audit, utcnow
from .units import ureg

_COLUMNS = ["name", "power_w", "quantity", "hours_per_day", "utilization_factor", "simultaneity_factor",
            "phase", "criticality", "provenance", "notes"]

LOAD_ENERGY_METHOD = {
    "id": "load_inventory_daily_energy",
    "version": "1.0.0",
    "description": (
        "Energía diaria por carga E_i = P_i · n_i · h_i · fu_i; total E = Σ E_i. "
        "Potencia instalada P_inst = Σ P_i · n_i, informada aparte (no es energía ni demanda máxima)."
    ),
}
LOAD_ENERGY_SOURCES = [
    "Definición del vatio, 1 W = 1 J/s (BIPM, Folleto del SI, 9.ª ed., 2019, tabla 4); a potencia constante, E = P · t.",
    "ERS ASES Rev. 0.1, RF-05: «Con 2 cargas de 1 kW durante 3 h, consumo de 6 kWh; picos no se confunden con energía».",
]


def _to_api(row: sqlite3.Row) -> dict:
    windows = row["operating_windows"]
    return {"load_id": row["id"], "project_id": row["project_id"], **{c: row[c] for c in _COLUMNS},
            "operating_windows": json.loads(windows) if windows else None, "created_at": row["created_at"]}


def add(ctx: Context, params: dict) -> dict:
    projects.require_editable(ctx.conn, params["project_id"])
    load_id = str(uuid.uuid4())
    ctx.conn.execute(
        f"INSERT INTO loads (id, project_id, {', '.join(_COLUMNS)}, created_at)"
        f" VALUES (?, ?, {', '.join('?' for _ in _COLUMNS)}, ?)",
        (load_id, params["project_id"], *(params.get(c) for c in _COLUMNS), utcnow()),
    )
    item = _to_api(ctx.conn.execute("SELECT * FROM loads WHERE id = ?", (load_id,)).fetchone())
    audit(ctx.conn, "load", load_id, "create", new=item)
    return item


def _rows(conn: sqlite3.Connection, project_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM loads WHERE project_id = ? ORDER BY rowid", (project_id,)).fetchall()


def list_(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    return {"loads": [_to_api(r) for r in _rows(ctx.conn, params["project_id"])]}


def calc_daily_energy(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    rows = _rows(ctx.conn, project_id)

    inputs: list[dict] = []
    assumptions: list[dict] = []
    errors: list[dict] = []
    if not rows:
        errors.append({"code": "no_loads", "message": "El proyecto no tiene cargas registradas; no se puede calcular."})

    total_energy = ureg.Quantity(0.0, "kWh")
    installed = ureg.Quantity(0.0, "kW")
    for row in rows:
        ref, prov = row["id"], row["provenance"]
        fu = row["utilization_factor"]
        inputs += [
            {"name": "power", "value": row["power_w"], "unit": "W", "provenance": prov, "ref": ref},
            {"name": "quantity", "value": row["quantity"], "unit": None, "provenance": prov, "ref": ref},
            {"name": "hours_per_day", "value": row["hours_per_day"], "unit": "h/d", "provenance": prov, "ref": ref},
        ]
        if fu is None:
            fu = 1.0
            inputs.append({"name": "utilization_factor", "value": 1.0, "unit": None, "provenance": "estimated", "ref": ref})
            assumptions.append({
                "code": "utilization_factor_assumed",
                "message": f"Carga «{row['name']}» sin factor de utilización: se asume 1 (potencia nominal todo el tiempo indicado).",
                "details": {"load_id": ref},
            })
        else:
            inputs.append({"name": "utilization_factor", "value": fu, "unit": None, "provenance": prov, "ref": ref})
        power = ureg.Quantity(row["power_w"], "W") * row["quantity"]
        total_energy += (power * ureg.Quantity(row["hours_per_day"], "h") * fu).to("kWh")
        installed += power.to("kW")

    outputs = [
        {"name": "daily_energy", "value": round(total_energy.magnitude, 9), "unit": "kWh/d", "provenance": "computed"},
        {"name": "installed_power", "value": round(installed.magnitude, 9), "unit": "kW", "provenance": "computed"},
    ]
    return calc_runs.finish(
        ctx, project_id, LOAD_ENERGY_METHOD, inputs, outputs,
        sources=LOAD_ENERGY_SOURCES,
        assumptions=assumptions,
        warnings=[],
        errors=errors,
        constraints=[
            "La potencia instalada no es la demanda máxima: el factor de simultaneidad no se aplica en este método.",
            "No incluye corrientes de arranque ni pérdidas de conversión.",
        ],
    )
