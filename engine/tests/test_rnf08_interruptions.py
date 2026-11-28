"""RNF-08 — Recovery: 20 abrupt interruptions without corruption or loss of confirmed writes.

Each round starts the real sidecar process, streams a burst of writes and kills the process tree after
a random delay, usually in the middle of a transaction. A write is *confirmed* when its response line
was received. After the 20 rounds:
  * every confirmed write is present;
  * every duplicated project is complete (same loads and measurements as its frozen source) or absent;
  * no measurement exists without its version row;
  * SQLite's integrity check passes.
"""

from __future__ import annotations

import json
import os
import random
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from ases_engine.engine import Engine

ROUNDS = 20
ENGINE_SRC = Path(__file__).resolve().parents[1] / "src"


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ENGINE_SRC)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _kill_tree(proc: subprocess.Popen) -> None:
    """Abrupt kill. On Windows the venv python.exe is a launcher, so the whole tree must go."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.kill(proc.pid, signal.SIGKILL)
    proc.wait(timeout=30)


def _request(rid: str, command: str, params: dict) -> str:
    return json.dumps({"contract_version": "1.0", "request_id": rid, "command": command, "params": params},
                      ensure_ascii=False)


def _seed(workspace: Path) -> tuple[str, str, int, int]:
    """A frozen source project (never modified after this) and a target project for single writes."""
    engine = Engine(workspace)
    try:
        def ok(command, **params):
            r = engine.handle({"contract_version": "1.0", "request_id": "s", "command": command, "params": params})
            assert r["status"] == "ok", r
            return r["data"]

        source = ok("project.create", name="Fuente congelada", client={"name": "C"}, topology="hybrid")
        for i in range(25):
            ok("load.add", project_id=source["project_id"], name=f"Carga {i}", power_w=100 + i, quantity=1,
               hours_per_day=2, provenance="estimated")
            ok("measurement.record", project_id=source["project_id"], parameter=f"site.note_{i}",
               value_text=f"nota {i}", provenance="estimated")
        target = ok("project.create", name="Destino", client={"name": "C"})
        return source["project_id"], target["project_id"], 25, 25
    finally:
        engine.close()


def test_rnf08_twenty_abrupt_interruptions(tmp_path):
    workspace = tmp_path / "ws"
    source_id, target_id, source_loads, source_measurements = _seed(workspace)
    rng = random.Random(20261128)  # reproducible schedule
    confirmed: list[dict] = []
    killed_with_pending = 0

    for round_no in range(ROUNDS):
        proc = subprocess.Popen(
            [sys.executable, "-m", "ases_engine", "--workspace", str(workspace)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=_env(),
        )
        sent: dict[str, str] = {}
        lines = []
        for k in range(1500):
            rid = f"r{round_no}-{k}"
            kind = rng.choices(["duplicate", "load", "measurement", "create"], weights=[1, 3, 3, 3])[0]
            sent[rid] = kind
            if kind == "duplicate":
                lines.append(_request(rid, "project.duplicate", {"project_id": source_id}))
            elif kind == "load":
                lines.append(_request(rid, "load.add", {"project_id": target_id, "name": rid, "power_w": 10,
                                                        "quantity": 1, "hours_per_day": 1, "provenance": "estimated"}))
            elif kind == "measurement":
                lines.append(_request(rid, "measurement.record", {"project_id": target_id, "parameter": "site.access",
                                                                  "value_text": rid, "provenance": "estimated"}))
            else:
                lines.append(_request(rid, "project.create", {"name": rid, "client": {"name": "C"}}))

        responses: list[dict] = []
        first = threading.Event()

        def reader() -> None:
            for raw in proc.stdout:  # type: ignore[union-attr]
                try:
                    responses.append(json.loads(raw.decode("utf-8")))
                    first.set()
                except ValueError:
                    return  # a torn last line is not a confirmation

        def writer() -> None:
            # In its own thread: a large write blocks until the engine has read most of it, which would
            # otherwise delay the kill until the burst is already over.
            try:
                proc.stdin.write(("\n".join(lines) + "\n").encode("utf-8"))  # type: ignore[union-attr]
                proc.stdin.flush()  # type: ignore[union-attr]
            except OSError:
                pass  # the process was killed while we were still writing

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        threading.Thread(target=writer, daemon=True).start()
        assert first.wait(timeout=60), "engine did not answer"
        time.sleep(rng.uniform(0.0, 0.5))  # cut the burst while transactions are running
        _kill_tree(proc)
        t.join(timeout=10)

        for r in responses:
            assert r["status"] == "ok", r
            confirmed.append({"kind": sent[r["request_id"]], "data": r["data"], "rid": r["request_id"]})
        if len(responses) < len(lines):
            killed_with_pending += 1

    print(f"\nRNF-08: {ROUNDS} rondas, {killed_with_pending} cortadas con escrituras pendientes, "
          f"{len(confirmed)} escrituras confirmadas")
    # The schedule must actually interrupt work in progress; otherwise the trial proves nothing.
    assert killed_with_pending >= ROUNDS // 2, f"only {killed_with_pending} rounds were cut mid-burst"
    assert len(confirmed) > 0

    engine = Engine(workspace)
    try:
        conn = engine.conn
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

        for c in confirmed:
            if c["kind"] in ("duplicate", "create"):
                assert conn.execute("SELECT 1 FROM projects WHERE id = ?", (c["data"]["project_id"],)).fetchone(), c
            elif c["kind"] == "load":
                assert conn.execute("SELECT 1 FROM loads WHERE id = ?", (c["data"]["load_id"],)).fetchone(), c
            else:
                assert conn.execute("SELECT 1 FROM measurements WHERE id = ?", (c["data"]["measurement_id"],)).fetchone(), c

        duplicates = [r[0] for r in conn.execute("SELECT id FROM projects WHERE duplicated_from = ?", (source_id,))]
        assert len(duplicates) >= sum(1 for c in confirmed if c["kind"] == "duplicate")
        for dup in duplicates:  # all-or-nothing: no half-copied project survives
            loads = conn.execute("SELECT COUNT(*) FROM loads WHERE project_id = ?", (dup,)).fetchone()[0]
            meas = conn.execute("SELECT COUNT(*) FROM measurements WHERE project_id = ?", (dup,)).fetchone()[0]
            audit = conn.execute("SELECT COUNT(*) FROM audit_log WHERE entity_id = ? AND operation = 'duplicate'",
                                 (dup,)).fetchone()[0]
            assert (loads, meas, audit) == (source_loads, source_measurements, 1), dup

        orphans = conn.execute(
            "SELECT COUNT(*) FROM measurements m WHERE NOT EXISTS"
            " (SELECT 1 FROM measurement_versions v WHERE v.measurement_id = m.id)"
        ).fetchone()[0]
        assert orphans == 0

        # The workspace is still fully usable after the trial.
        r = engine.handle({"contract_version": "1.0", "request_id": "final", "command": "project.list", "params": {}})
        assert r["status"] == "ok"
    finally:
        engine.close()
