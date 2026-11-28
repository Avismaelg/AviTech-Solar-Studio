"""Sidecar entry point: JSON Lines over stdin/stdout (ADR-0002).

    python -m ases_engine --workspace <folder>
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .engine import Engine
from .errors import EngineError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ases_engine")
    parser.add_argument("--workspace", required=True, type=Path, help="Carpeta de datos local")
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        engine = Engine(args.workspace)
    except EngineError as err:
        logging.error("cannot open workspace: %s (%s)", err.message, err.code)
        return 2
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            sys.stdout.write(engine.handle_line(line) + "\n")
            sys.stdout.flush()
    finally:
        engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
