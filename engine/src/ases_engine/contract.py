"""Versioned JSON contract between UI and engine (RI-04)."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

from jsonschema import Draft202012Validator

from . import __version__
from .errors import EngineError

CONTRACT_VERSION = "1.0"
_SCHEMA_ROOT = resources.files("ases_engine") / "contracts" / "v1"


@cache
def load_schema(name: str) -> dict:
    return json.loads((_SCHEMA_ROOT / f"{name}.schema.json").read_text(encoding="utf-8"))


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = load_schema(name)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def command_names() -> list[str]:
    return sorted(k for k in load_schema("commands")["$defs"] if "." in k)


@cache
def _params_validator(command: str) -> Draft202012Validator:
    doc = dict(load_schema("commands"))
    doc["$ref"] = f"#/$defs/{command}"
    Draft202012Validator.check_schema(doc)
    return Draft202012Validator(doc)


def _violations(validator: Draft202012Validator, instance: object) -> list[dict]:
    return [
        {
            "path": "/" + "/".join(str(p) for p in err.absolute_path),
            "keyword": str(err.validator),
            "detail": err.message,
        }
        for err in sorted(validator.iter_errors(instance), key=lambda e: list(map(str, e.absolute_path)))
    ]


def validate_request(request: object) -> None:
    if not isinstance(request, dict):
        raise EngineError("invalid_request", "La petición debe ser un objeto JSON.")
    version = request.get("contract_version")
    if version != CONTRACT_VERSION:
        raise EngineError(
            "unsupported_contract_version",
            f"Versión de contrato no soportada: {version!r}. El motor acepta {CONTRACT_VERSION}.",
            {"received": version, "supported": [CONTRACT_VERSION]},
        )
    violations = _violations(_validator("request"), request)
    if violations:
        raise EngineError("invalid_request", "La petición no cumple el contrato v1.", {"violations": violations})
    command = request["command"]
    if command not in command_names():
        raise EngineError("unknown_command", f"Orden desconocida: «{command}».", {"command": command})
    violations = _violations(_params_validator(command), request["params"])
    if violations:
        raise EngineError(
            "invalid_params", f"Parámetros inválidos para «{command}».", {"violations": violations}
        )


def param_violations(command: str, params: object) -> list[dict]:
    """Validate params of a known command without an envelope (used by importers)."""
    return _violations(_params_validator(command), params)


def validate_calc_result(result: dict) -> None:
    violations = _violations(_validator("calc_result"), result)
    if violations:
        raise RuntimeError(f"Calculation result violates contract: {violations}")


def validate_response(response: dict) -> list[dict]:
    return _violations(_validator("response"), response)


def ok(request_id: str | None, data: object, warnings: list[dict] | None = None) -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "request_id": request_id,
        "engine_version": __version__,
        "status": "ok",
        "data": data,
        "warnings": warnings or [],
    }


def error(request_id: str | None, err: EngineError, warnings: list[dict] | None = None) -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "request_id": request_id,
        "engine_version": __version__,
        "status": "error",
        "error": {"code": err.code, "message": err.message, "details": err.details},
        "warnings": warnings or [],
    }
