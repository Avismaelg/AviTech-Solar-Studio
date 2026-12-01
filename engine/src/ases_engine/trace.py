"""RF-21 — Traceability, invalidation and approval.

A stored result is *current* when running the same command with the same parameters on today's data gives the same
result (same input hash, status, outputs, errors and details). The re-run happens inside a savepoint that is always
rolled back, so checking never writes anything. A result that depends on another run (balance → simulation,
economics → balance) is current only if that run is current too. No dependency graph has to be kept by hand: any
change that reaches a result's inputs (a datasheet revision, a measurement, a weather file…) shows up here."""

from __future__ import annotations

import json
import sqlite3
import uuid

from . import projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError

# Inputs whose value (or ref) is the id of another calculation run.
RUN_REFERENCE_INPUTS = {"pv_simulation_run": "value", "energy_balance_run": "value"}


def _comparable(result: dict) -> str:
    keep = {k: result.get(k) for k in ("input_hash", "status", "outputs", "errors", "details")}
    keep["findings"] = [{k: v for k, v in f.items() if k != "finding_id"} for f in result.get("findings") or []]
    return json.dumps(keep, sort_keys=True, ensure_ascii=False)


def _dependencies(result: dict) -> list[str]:
    deps = []
    for item in result["inputs"]:
        field = RUN_REFERENCE_INPUTS.get(item["name"])
        if field:
            deps.append(item[field])
        elif item["name"] == "load_profile" and item["value"] == "estimated_run":
            deps.append(item["ref"])
    return deps


def check_run(ctx: Context, run_id: str, _cache: dict | None = None) -> dict:
    cache = {} if _cache is None else _cache
    if run_id in cache:
        return cache[run_id]
    row = ctx.conn.execute("SELECT * FROM calc_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise EngineError("not_found", "El cálculo no existe.", {"run_id": run_id})
    stored = json.loads(row["result_json"])
    info = {"run_id": run_id, "method_id": row["method_id"], "status": row["status"], "created_at": row["created_at"],
            "project_revision": row["project_revision"], "state": "current", "reasons": []}
    cache[run_id] = info
    if row["request_json"] is None:
        info.update(state="unverifiable",
                    reasons=["Cálculo anterior a la trazabilidad: no guarda sus parámetros; repítalo."])
        return info
    from .engine import HANDLERS  # local import: engine imports this module
    sub = Context(ctx.conn, ctx.workspace, command=row["command"], params=json.loads(row["request_json"]))
    ctx.conn.execute("SAVEPOINT recheck")
    try:
        fresh = HANDLERS[row["command"]](sub, sub.params)
    except EngineError as err:
        info["state"] = "stale"
        info["reasons"].append(f"Con los datos actuales ya no se puede repetir: {err.message}")
        fresh = None
    finally:
        ctx.conn.execute("ROLLBACK TO recheck")
        ctx.conn.execute("RELEASE recheck")
    if fresh is not None and _comparable(fresh) != _comparable(stored):
        info["state"] = "stale"
        changed = [k for k in ("input_hash", "status", "outputs", "errors", "details") if fresh.get(k) != stored.get(k)]
        info["reasons"].append("Los datos de entrada cambiaron desde el cálculo." if "input_hash" in changed
                               else f"El resultado ya no coincide ({', '.join(changed)}).")
    for dep in _dependencies(stored):
        dep_info = check_run(ctx, dep, cache)
        if dep_info["state"] != "current":
            info["state"] = "stale"
            info["reasons"].append(f"Depende de un cálculo no vigente ({dep_info['method_id']} {dep}).")
    return info


def check_runs(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.fetch(ctx.conn, project_id)
    run_ids = params.get("run_ids")
    if not run_ids:  # latest run of each method
        run_ids = [r[0] for r in ctx.conn.execute(
            "SELECT id FROM calc_runs WHERE project_id = ? AND rowid IN"
            " (SELECT MAX(rowid) FROM calc_runs WHERE project_id = ? GROUP BY method_id) ORDER BY rowid",
            (project_id, project_id))]
    cache: dict = {}
    runs = []
    for run_id in run_ids:
        info = check_run(ctx, run_id, cache)
        owner = ctx.conn.execute("SELECT project_id FROM calc_runs WHERE id = ?", (run_id,)).fetchone()[0]
        if owner != project_id:
            raise EngineError("not_found", "El cálculo no pertenece a este proyecto.", {"run_id": run_id})
        runs.append(info)
    return {"runs": runs}


# --- approval ------------------------------------------------------------------------------------------

def approval_blockers(ctx: Context, project_id: str, run_ids: list[str]) -> tuple[list[dict], list[dict]]:
    """Reasons that forbid recording an approval, and the checked runs."""
    blockers = []
    checked = check_runs(ctx, {"project_id": project_id, "run_ids": run_ids})["runs"]
    for r in checked:
        if r["state"] != "current":
            blockers.append({"code": f"run_{r['state']}", "message": f"{r['method_id']}: no vigente. " + " ".join(r["reasons"]),
                             "run_id": r["run_id"]})
        elif r["status"] == "not_computable":
            blockers.append({"code": "run_not_computable", "message": f"{r['method_id']}: no calculable.",
                             "run_id": r["run_id"]})
    for f in ctx.conn.execute("SELECT code, message FROM findings WHERE project_id = ? AND status = 'open'"
                              " AND severity = 'blocking' ORDER BY rowid", (project_id,)):
        blockers.append({"code": "blocking_finding", "message": f"Bloqueo abierto: {f['message']}"})
    return blockers, checked


def approve(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    row = projects.require_editable(ctx.conn, project_id)
    blockers, checked = approval_blockers(ctx, project_id, params["run_ids"])
    if blockers:
        raise EngineError("approval_blocked", "No se puede registrar la aprobación: hay bloqueos o cálculos no vigentes.",
                          {"blockers": blockers})
    runs = [{"run_id": r["run_id"], "method_id": r["method_id"], "status": r["status"],
             "input_hash": ctx.conn.execute("SELECT input_hash FROM calc_runs WHERE id = ?", (r["run_id"],)).fetchone()[0]}
            for r in checked]
    approval_id, now = str(uuid.uuid4()), utcnow()
    ctx.conn.execute(
        "INSERT INTO approvals (id, project_id, project_revision, reviewer_name, reviewer_role, scope, statement,"
        " runs_json, approved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (approval_id, project_id, row["revision"], params["reviewer_name"], params["reviewer_role"], params["scope"],
         params.get("statement"), json.dumps(runs, sort_keys=True), now))
    ctx.conn.execute("UPDATE projects SET state = 'approved', updated_at = ? WHERE id = ?", (now, project_id))
    audit(ctx.conn, "project", project_id, "approve", old={"state": row["state"]},
          new={"state": "approved", "approval_id": approval_id, "reviewer": params["reviewer_name"], "scope": params["scope"]})
    preliminary = [r for r in runs if r["status"] == "preliminary"]
    if preliminary:
        ctx.warn("approved_with_preliminary_results",
                 f"{len(preliminary)} resultado(s) aprobados siguen siendo preliminares: sus supuestos y advertencias "
                 "se mantienen visibles en los entregables.")
    return approval_summary(ctx.conn, approval_id)


def approval_summary(conn: sqlite3.Connection, approval_id: str) -> dict:
    a = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    return {"approval_id": a["id"], "project_id": a["project_id"], "project_revision": a["project_revision"],
            "reviewer_name": a["reviewer_name"], "reviewer_role": a["reviewer_role"], "scope": a["scope"],
            "statement": a["statement"], "runs": json.loads(a["runs_json"]), "approved_at": a["approved_at"],
            "legal_note": "Registro de revisión técnica; no sustituye la firma ni el sello legal del responsable."}


def list_approvals(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    ids = [r[0] for r in ctx.conn.execute("SELECT id FROM approvals WHERE project_id = ? ORDER BY rowid",
                                           (params["project_id"],))]
    return {"approvals": [approval_summary(ctx.conn, i) for i in ids]}


def new_revision(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    row = projects.fetch(ctx.conn, project_id)
    if row["archived_at"] is not None:
        raise EngineError("project_archived", "El proyecto está archivado y no admite cambios.")
    if row["state"] != "approved":
        raise EngineError("invalid_state", "Solo se abre una nueva revisión desde una revisión aprobada.")
    ctx.conn.execute("UPDATE projects SET revision = revision + 1, state = 'draft', updated_at = ? WHERE id = ?",
                     (utcnow(), project_id))
    audit(ctx.conn, "project", project_id, "new_revision", old={"revision": row["revision"], "state": "approved"},
          new={"revision": row["revision"] + 1, "state": "draft"}, reason=params["reason"])
    return projects.to_api(projects.fetch(ctx.conn, project_id))
