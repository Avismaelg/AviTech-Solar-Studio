"""Entry point of the packaged engine (PyInstaller). Same CLI as `python -m ases_engine`."""

import sys

from ases_engine.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
