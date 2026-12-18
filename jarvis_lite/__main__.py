"""Package entry point for `python -m jarvis_lite`."""

from __future__ import annotations

import sys

from jarvis_lite.interface.cli import main

if __name__ == "__main__":
    sys.exit(main())
