"""Entry point for `python -m metaclean` and PyInstaller executable."""

from __future__ import annotations

import sys

from metaclean.app import run_app


def main() -> int:
    return run_app(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
