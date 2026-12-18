"""Secondary compatibility entry point for `python -m scripts.niko_cli`."""

from __future__ import annotations

import sys

from niko.interface.cli import main

if __name__ == "__main__":
    sys.exit(main())
