"""Package entry point for `python -m niko`."""

from __future__ import annotations

import sys

from niko.interface.cli import main

if __name__ == "__main__":
    sys.exit(main())
