"""Calculation runs following the ERS Appendix A result contract; persisted for reproducibility (RNF-07)."""

from __future__ import annotations

import hashlib
import json
import uuid

from . import __version__, projects
from .context import Context
from .contract import validate_calc_result
from .db import utcnow


def input_hash(method: dict, inputs: list[dict]) -> str:
    canonical = json.dumps(
        {"method": {"id": method["id"], "version": method["version"]}, "inputs": inputs},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def rules_versions() -> dict:
    """Versions of the rule files a result may depend on (RF-21)."""
    from . import catalog, survey  # local import: those modules import this one
    return {"equipment_params": catalog.param_rules()["version"], "survey_catalog": survey.catalog_version()}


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
    findings: list[dict] | None = None,
    details: dict | None = None,
) -> dict:
    """Build, validate and persist a run. Findings (RF-06) are stored with status 'open' and
    supersede the project's earlier open findings of the same method."""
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
    if details is not None:
        result["details"] = details
    if findings is not None:
        result["findings"] = [{"finding_id": str(uuid.uuid4()), **f} for f in findings]
    validate_calc_result(result)
    revision = ctx.conn.execute("SELECT revision FROM projects WHERE id = ?", (project_id,)).fetchone()[0]
    ctx.conn.execute(
        "INSERT INTO calc_runs (id, project_id, method_id, method_version, engine_version, input_hash, status,"
        " result_json, created_at, command, request_json, project_revision, rules_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (result["run_id"], project_id, method["id"], method["version"], __version__, result["input_hash"],
         status, json.dumps(result, ensure_ascii=False, sort_keys=True), result["created_at"], ctx.command,
         json.dumps(ctx.params, ensure_ascii=False, sort_keys=True) if ctx.params is not None else None,
         revision, json.dumps(rules_versions(), sort_keys=True)),
    )
    if findings is not None:
        ctx.conn.execute(
            "UPDATE findings SET status = 'superseded' WHERE project_id = ? AND status = 'open'"
            " AND run_id IN (SELECT id FROM calc_runs WHERE method_id = ? AND id <> ?)",
            (project_id, method["id"], result["run_id"]),
        )
        for f in result["findings"]:
            ctx.conn.execute(
                "INSERT INTO findings (id, run_id, project_id, code, severity, message, cause, evidence_request,"
                " details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f["finding_id"], result["run_id"], project_id, f["code"], f["severity"], f["message"], f["cause"],
                 int(f["evidence_request"]), json.dumps(f["details"], ensure_ascii=False, sort_keys=True),
                 result["created_at"]),
            )
    return result


def list_runs(ctx: Context, params: dict) -> dict:
    """Earlier runs of a project, newest first, without the bulky `details` (hourly series)."""
    projects.fetch(ctx.conn, params["project_id"])
    sql = "SELECT result_json FROM calc_runs WHERE project_id = ?"
    args: list = [params["project_id"]]
    if params.get("method_id"):
        sql += " AND method_id = ?"
        args.append(params["method_id"])
    sql += " ORDER BY rowid DESC LIMIT ?"
    args.append(params.get("limit", 20))
    runs = []
    for (raw,) in ctx.conn.execute(sql, args):
        r = json.loads(raw)
        r.pop("details", None)
        runs.append(r)
    return {"runs": runs}
