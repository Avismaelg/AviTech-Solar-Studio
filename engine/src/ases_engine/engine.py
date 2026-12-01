"""Request dispatch: contract validation, one atomic transaction per command, response validation."""

from __future__ import annotations

import importlib
import json
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from . import (alternatives, calc_runs, catalog, checks, contract, diagnosis, economics, electrical, evidence, geometry, invoices,
               layout, loads, measurements, profiles, projects, sizing, survey, trace)
from .context import Context
from .db import connect, migrate, transaction
from .errors import EngineError

log = logging.getLogger("ases_engine")

Handler = Callable[[Context, dict], object]

def _lazy(module: str, function: str) -> Handler:
    """Import heavy modules (pandas, pvlib) on first use so that the engine starts fast."""
    def handler(ctx: Context, params: dict) -> object:
        return getattr(importlib.import_module(f"{__package__}.{module}"), function)(ctx, params)
    return handler


HANDLERS: dict[str, Handler] = {
    "project.create": projects.create,
    "project.get": projects.get,
    "project.list": projects.list_,
    "project.update": projects.update,
    "project.duplicate": projects.duplicate,
    "project.archive": projects.archive,
    "evidence.add": evidence.add,
    "evidence.list": evidence.list_,
    "measurement.record": measurements.record,
    "measurement.correct": measurements.correct,
    "measurement.list": measurements.list_,
    "measurement.history": measurements.history,
    "survey.catalog": survey.get_catalog,
    "survey.requirements": survey.requirements,
    "load.add": loads.add,
    "load.list": loads.list_,
    "load.set_schedule": profiles.set_schedule,
    "profile.import_csv": profiles.import_csv,
    "profile.list": profiles.list_,
    "calc.estimated_profile": profiles.calc_estimated_profile,
    "invoice.add": invoices.add,
    "invoice.list": invoices.list_,
    "invoice.import_csv": invoices.import_csv,
    "calc.load_energy": loads.calc_daily_energy,
    "calc.billing_summary": invoices.calc_summary,
    "calc.diagnosis": diagnosis.calc_diagnosis,
    "surface.add": geometry.add_surface,
    "surface.add_exclusion": geometry.add_exclusion,
    "surface.list": geometry.list_surfaces,
    "calc.surface_area": geometry.calc_surface_area,
    "calc.pv_sizing": sizing.calc_pv_sizing,
    "calc.battery_sizing": sizing.calc_battery_sizing,
    "catalog.rules": catalog.get_rules,
    "catalog.add": catalog.add,
    "catalog.revise": catalog.revise,
    "catalog.list": catalog.list_,
    "catalog.get": catalog.get,
    "calc.module_layout": layout.calc_module_layout,
    "calc.voltage_drop": electrical.calc_voltage_drop,
    "calc.string_check": electrical.calc_string_check,
    "calc.inverter_check": checks.calc_inverter_check,
    "calc.protection_check": checks.calc_protection_check,
    "weather.import": _lazy("weather", "import_weather"),
    "weather.list": _lazy("weather", "list_"),
    "calc.pv_simulation": _lazy("simulation", "calc_pv_simulation"),
    "calc.energy_balance": _lazy("balance", "calc_energy_balance"),
    "calc.list_runs": calc_runs.list_runs,
    "calc.economics": economics.calc_economics,
    "alternative.add": alternatives.add,
    "alternative.update": alternatives.update,
    "alternative.list": alternatives.list_,
    "alternative.set_recommended": alternatives.set_recommended,
    "calc.alternatives": alternatives.calc_compare,
    "trace.check_runs": trace.check_runs,
    "project.approve": trace.approve,
    "project.approvals": trace.list_approvals,
    "project.new_revision": trace.new_revision,
}

DB_FILENAME = "ases.sqlite"


def _reject_constant(token: str) -> None:
    raise ValueError(f"non-finite number {token} is not valid JSON")


class Engine:
    def __init__(self, workspace: Path) -> None:
        self.workspace = Path(workspace)
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.db_path = self.workspace / DB_FILENAME
        self.conn = connect(self.db_path)
        migrate(self.conn, self.db_path)

    def close(self) -> None:
        self.conn.close()

    def handle(self, request: object) -> dict:
        request_id = request.get("request_id") if isinstance(request, dict) else None
        if not isinstance(request_id, str):
            request_id = None
        ctx = Context(self.conn, self.workspace)
        try:
            contract.validate_request(request)
            handler = HANDLERS[request["command"]]
            ctx.command, ctx.params = request["command"], request["params"]
            with transaction(self.conn):
                data = handler(ctx, request["params"])
            response = contract.ok(request_id, data, ctx.warnings)
        except EngineError as err:
            response = contract.error(request_id, err, ctx.warnings)
        except sqlite3.IntegrityError as exc:
            log.warning("integrity error: %s", exc)
            response = contract.error(
                request_id, EngineError("integrity_violation", "Los datos violan una restricción de integridad."), ctx.warnings
            )
        except Exception:
            log.exception("unexpected engine failure")
            response = contract.error(
                request_id, EngineError("internal_error", "Error interno del motor; no se guardó ningún cambio."), []
            )
        violations = contract.validate_response(response)
        if violations:
            log.error("response violates contract: %s", violations)
            response = contract.error(
                request_id, EngineError("internal_error", "Error interno del motor: respuesta fuera de contrato."), []
            )
        return response

    def handle_line(self, line: str) -> str:
        try:
            request = json.loads(line, parse_constant=_reject_constant)
        except ValueError as exc:
            response = contract.error(None, EngineError("invalid_json", "La petición no es JSON válido.", {"detail": str(exc)}))
        else:
            response = self.handle(request)
        return json.dumps(response, ensure_ascii=False, allow_nan=False)
