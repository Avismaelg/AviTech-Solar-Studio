"""RF-03 / RNF-05 — Evidence files: type checking by content, SHA-256, content-addressed storage."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
import uuid
from pathlib import Path

from . import projects
from .context import Context
from .db import audit, utcnow
from .errors import EngineError

# Design parameter, not taken from the ERS: [PENDIENTE] confirm with the product owner.
MAX_EVIDENCE_BYTES = 50 * 1024 * 1024
_CHUNK = 1024 * 1024

# media type -> (magic bytes, accepted extensions, canonical extension). RI-05: PDF/JPG/PNG.
_TYPES = {
    "application/pdf": (b"%PDF-", {".pdf"}, ".pdf"),
    "image/jpeg": (b"\xff\xd8\xff", {".jpg", ".jpeg"}, ".jpg"),
    "image/png": (b"\x89PNG\r\n\x1a\n", {".png"}, ".png"),
}


def _detect(header: bytes) -> str | None:
    for media_type, (magic, _, _) in _TYPES.items():
        if header.startswith(magic):
            return media_type
    return None


def _invalid(message: str, **details: object) -> EngineError:
    return EngineError("invalid_file", message, dict(details))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def store_dir(workspace: Path) -> Path:
    return workspace / "evidence"


def ingest_file(root: Path, source_path: str) -> dict:
    """Validate a PDF/JPG/PNG by content and copy it into `root`, content-addressed by SHA-256 (RNF-05).
    Returns {relpath, sha256, size, media_type, original_name}. Shared by evidence and catalog datasheets."""
    src = Path(source_path)
    if not src.is_absolute():
        raise _invalid("La ruta del archivo debe ser absoluta.")
    if src.is_symlink():
        raise _invalid("No se aceptan enlaces simbólicos como evidencia.")
    if not src.is_file():
        raise _invalid("El archivo no existe o no es un archivo regular.")
    ext = src.suffix.lower()
    if not any(ext in exts for _, exts, _ in _TYPES.values()):
        raise _invalid("Tipo de archivo no admitido. Se aceptan PDF, JPG y PNG.", extension=ext)

    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    header = b""
    fd, tmp_name = tempfile.mkstemp(dir=root, prefix=".incoming-")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, src.open("rb") as fh:
            while chunk := fh.read(_CHUNK):
                if not header:
                    header = chunk[:16]
                size += len(chunk)
                if size > MAX_EVIDENCE_BYTES:
                    raise _invalid("El archivo supera el tamaño máximo permitido.", max_bytes=MAX_EVIDENCE_BYTES)
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if size == 0:
            raise _invalid("El archivo está vacío.")
        media_type = _detect(header)
        if media_type is None:
            raise _invalid("El contenido no corresponde a un PDF, JPG o PNG válido.")
        _, accepted, canonical = _TYPES[media_type]
        if ext not in accepted:
            raise _invalid("La extensión no coincide con el contenido del archivo.", extension=ext, detected=media_type)
        sha = digest.hexdigest()
        relpath = Path(sha[:2]) / f"{sha}{canonical}"
        dest = root / relpath
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and _sha256_file(dest) == sha:
            tmp.unlink()
        else:
            os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return {"relpath": relpath.as_posix(), "sha256": sha, "size": size, "media_type": media_type,
            "original_name": src.name[:255]}


def add(ctx: Context, params: dict) -> dict:
    project_id = params["project_id"]
    projects.require_editable(ctx.conn, project_id)
    f = ingest_file(store_dir(ctx.workspace), params["source_path"])
    evidence_id = str(uuid.uuid4())
    ctx.conn.execute(
        "INSERT INTO evidence (id, project_id, kind, original_name, stored_relpath, sha256, size_bytes, media_type,"
        " description, added_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (evidence_id, project_id, params["kind"], f["original_name"], f["relpath"], f["sha256"], f["size"],
         f["media_type"], params.get("description"), utcnow()),
    )
    item = to_api(ctx, fetch(ctx.conn, project_id, evidence_id))
    audit(ctx.conn, "evidence", evidence_id, "create", new=item)
    return item


def fetch(conn: sqlite3.Connection, project_id: str, evidence_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM evidence WHERE id = ? AND project_id = ?", (evidence_id, project_id)
    ).fetchone()
    if row is None:
        raise EngineError("not_found", "La evidencia no existe en este proyecto.", {"evidence_id": evidence_id})
    return row


def availability(workspace: Path, row: sqlite3.Row) -> str:
    """'available', 'missing' or 'corrupted'. Only 'available' counts as evidence (RF-03)."""
    path = store_dir(workspace) / row["stored_relpath"]
    if not path.is_file():
        return "missing"
    try:
        return "available" if _sha256_file(path) == row["sha256"] else "corrupted"
    except OSError:
        return "missing"


def require_available(ctx: Context, project_id: str, evidence_id: str) -> None:
    row = fetch(ctx.conn, project_id, evidence_id)
    if availability(ctx.workspace, row) != "available":
        raise EngineError(
            "evidence_unavailable",
            "La evidencia indicada no está disponible; no puede respaldar el dato.",
            {"evidence_id": evidence_id},
        )


def to_api(ctx: Context, row: sqlite3.Row) -> dict:
    return {
        "evidence_id": row["id"],
        "project_id": row["project_id"],
        "kind": row["kind"],
        "original_name": row["original_name"],
        "media_type": row["media_type"],
        "size_bytes": row["size_bytes"],
        "sha256": row["sha256"],
        "description": row["description"],
        "added_at": row["added_at"],
        "availability": availability(ctx.workspace, row),
    }


def warn_if_unavailable(ctx: Context, item: dict) -> None:
    if item["availability"] != "available":
        ctx.warn(
            "evidence_unavailable",
            f"La evidencia «{item['original_name']}» no está disponible ({item['availability']}); "
            "no se considera respaldo del dato.",
            evidence_id=item["evidence_id"],
            availability=item["availability"],
        )


def list_(ctx: Context, params: dict) -> dict:
    projects.fetch(ctx.conn, params["project_id"])
    rows = ctx.conn.execute(
        "SELECT * FROM evidence WHERE project_id = ? ORDER BY rowid", (params["project_id"],)
    ).fetchall()
    items = [to_api(ctx, r) for r in rows]
    for item in items:
        warn_if_unavailable(ctx, item)
    return {"evidence": items}
