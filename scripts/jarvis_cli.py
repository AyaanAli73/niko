"""Secondary compatibility entry point for `python -m scripts.jarvis_cli`."""

from __future__ import annotations

import sys

from jarvis_lite.interface.cli import main

if __name__ == "__main__":
    sys.exit(main())
