"""Window entry point: ``python -m gui`` from the project root.

A separate module because ``python -m gui`` looks for ``gui/__main__.py``.
"""

from __future__ import annotations

from .main import main

if __name__ == "__main__":
    raise SystemExit(main())
