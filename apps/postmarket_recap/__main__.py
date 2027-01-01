"""Module entrypoint: ``python3 -m apps.postmarket_recap``."""

from __future__ import annotations

import sys

from apps.postmarket_recap.cli import main

if __name__ == "__main__":
    sys.exit(main())
