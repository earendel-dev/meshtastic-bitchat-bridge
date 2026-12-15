"""Build with a minimal DLL search path to avoid unrelated developer-tool DLLs."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


def main() -> int:
    """Run the build release entry point and return its exit status."""
    if sys.version_info[:3] < (3, 14, 10):
        raise RuntimeError('Windows release builds require Python 3.14.10 or later.')
    root = Path(__file__).resolve().parents[1]
    from fetch_tor import ensure_bundle
    ensure_bundle(root)
    from generate_diagnostic_catalog import generate
    generate(root)
    from source_manifest import source_digest
    from datetime import datetime, timezone
    (root / 'build_info.py').write_text(
        '"""Generated source fingerprint; no runtime profile data."""\n'
        + 'SOURCE_DIGEST = ' + repr(source_digest(root)) + '\n'
        + 'BUILT_UTC = ' + repr(datetime.now(timezone.utc).isoformat()) + '\n', encoding='utf-8')
    environment = os.environ.copy()
    environment["PYINSTALLER_CONFIG_DIR"] = str(root / "build" / "cache")
    windows = Path(environment.get("SystemRoot", r"C:\Windows"))
    environment["PATH"] = os.pathsep.join(map(str, (
        Path(sys.executable).parent,
        Path(sys.base_prefix),
        windows / "System32",
        windows,
    )))
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "gui.spec"]
    return subprocess.run(command, cwd=root, env=environment, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
