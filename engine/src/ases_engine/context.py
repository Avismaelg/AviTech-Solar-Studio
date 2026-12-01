from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Context:
    """Per-request state handed to command handlers."""

    conn: sqlite3.Connection
    workspace: Path
    warnings: list[dict] = field(default_factory=list)
    command: str | None = None          # the request that is running (RF-21 traceability)
    params: dict | None = None

    def warn(self, code: str, message: str, **details: object) -> None:
        item: dict = {"code": code, "message": message}
        if details:
            item["details"] = details
        self.warnings.append(item)
