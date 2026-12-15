# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller: one windowed executable of the Qt 6 bridge.

Build (from the repository root, in the venv):

    .venv\\Scripts\\pyinstaller.exe --noconfirm --clean gui.spec

The result is var\\dist\\meshtastic-bitchat-bridge.exe; the version is embedded in PE metadata.
The per-user protected profile is not bundled. The console self-check is an
internal build artifact and is excluded from release assets.
"""

from __future__ import annotations

import os
import shutil
import ast
from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs
from tools.fetch_tor import ensure_bundle

# Read the release constant without initializing radio or Bluetooth modules.
VERSION = next(ast.literal_eval(node.value)
               for node in ast.parse(Path('bridge.py').read_text(encoding='utf-8')).body
               if isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == 'VERSION'
                       for target in node.targets))
NAME = 'meshtastic-bitchat-bridge'
from tools.windows_version import version_info
# PyInstaller writes to dist\ next to this file; the test and the release
# look for the result in var\dist, so move both executables there.
DEST = os.path.join("var", "dist")

a = Analysis(
    ["gui_boot.py"],
    pathex=["."],
    binaries=collect_dynamic_libs('nostr_sdk'),
    datas=[('data/icons/app.ico', 'data/icons'), ('data/online_relays_gps.csv', 'data'), ('README.md', '.'),
           ('data/tor_bundle.json', 'data'), ('data/tor_signing_key.asc', 'data')]
           + [(str(path), 'data/fonts') for path in Path('data/fonts').iterdir() if path.is_file()] + ensure_bundle(os.getcwd()),
    hiddenimports=[
        # The UI text is loaded by name at run time (``i18n`` imports
        # ``i18n_ru`` and the others), so PyInstaller cannot see them on its
        # own: without this list a frozen build shows English only.
        "i18n", "i18n_ru", "i18n_zh", "i18n_fa",
        # Meshtastic finds its transports by import name at runtime.
        "meshtastic.serial_interface",
        "meshtastic.tcp_interface",
        "meshtastic.ble_interface",
        "serial", "serial.tools.list_ports",
        "bleak",
        "pubsub", "pubsub.pub",
        # PyNaCl uses cffi at import time; PyInstaller finds the module but
        # not its compiled backend, so both are named explicitly.
        "cffi", "_cffi_backend",
        "nacl", "nacl.bindings",
        "lz4.frame",
        "psutil",
        "google.protobuf",
        "winrt.windows.devices.bluetooth",
        "winrt.windows.devices.bluetooth.genericattributeprofile",
        "winrt.windows.storage.streams",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pydoc_data", "test"],
    noarchive=False,
)

from tools.startup_dots import StartupDots

pyz = PYZ(a.pure)
dots = StartupDots('data/icons/startup.png', a.binaries, a.datas, center='active')

exe = EXE(
    pyz,
    a.scripts,
    dots,
    dots.binaries,
    a.binaries,
    a.datas,
    [],
    name=NAME,
    version=version_info(NAME, VERSION),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=True,
    icon='data/icons/app.ico',
)

# The windowed build.  Two executables follow: the window and the console
# twin used by the self-test (same code, so both need the same inputs).

check = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=NAME + "-selfcheck",
    version=version_info(NAME, VERSION, "-selfcheck"),
    debug=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=True,
    icon='data/icons/app.ico',
)

# The console binary is an internal check tool, outside release assets.
os.makedirs(DEST, exist_ok=True)
shutil.move(os.path.join('dist', NAME + '.exe'), os.path.join(DEST, NAME + '.exe'))
os.makedirs(os.path.join('var', 'selfcheck'), exist_ok=True)
shutil.move(os.path.join('dist', NAME + '-selfcheck.exe'),
            os.path.join('var', 'selfcheck', NAME + '-selfcheck.exe'))
