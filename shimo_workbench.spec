# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the standalone 拾墨·创作工作台 desktop executable.

Build it with ``python scripts/build_desktop.py`` (which also rebuilds the
frontend bundle into app/static first).
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve()

datas = [(str(ROOT / "app" / "static"), "app/static")]

hiddenimports = [
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
]
hiddenimports += collect_submodules("uvicorn")

a = Analysis(
    [str(ROOT / "scripts" / "desktop_launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "_pytest", "playwright"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ShimoWorkbench",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "app.ico"),
)