"""Calculation runs following the ERS Appendix A result contract; persisted for reproducibility (RNF-07)."""

from __future__ import annotations

import hashlib
import json
import uuid

from . import __version__
from .context import Context
from .contract import validate_calc_result
from .db import utcnow


def input_hash(method: dict, inputs: list[dict]) -> str:
    canonical = json.dumps(
        {"method": {"id": method["id"], "version": method["version"]}, "inputs": inputs},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def finish(
    ctx: Context,
    project_id: str,
    method: dict,
    inputs: list[dict],
    outputs: list[dict],
    *,
    sources: list[str],
    assumptions: list[dict],
    warnings: list[dict],
    errors: list[dict],
    constraints: list[str],
) -> dict:
    if errors:
        status, outputs = "not_computable", []
    elif assumptions or warnings or any(i.get("provenance") in ("estimated", "unknown") for i in inputs):
        status = "preliminary"
    else:
        status = "valid"
    result = {
        "run_id": str(uuid.uuid4()),
        "project_id": project_id,
        "method": method,
        "engine_version": __version__,
        "input_hash": input_hash(method, inputs),
        "inputs": inputs,
        "outputs": outputs,
        "sources": sources,
        "assumptions": assumptions,
        "warnings": warnings,
        "errors": errors,
        "constraints": constraints,
        "status": status,
        "created_at": utcnow(),
    }
    validate_calc_result(result)
    ctx.conn.execute(
        "INSERT INTO calc_runs (id, project_id, method_id, method_version, engine_version, input_hash, status,"
        " result_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (result["run_id"], project_id, method["id"], method["version"], __version__, result["input_hash"],
         status, json.dumps(result, ensure_ascii=False, sort_keys=True), result["created_at"]),
    )
    return result
