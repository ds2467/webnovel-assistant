"""Build the standalone Windows desktop executable (ShimoWorkbench.exe).

Steps:
1. Build the frontend bundle into ``app/static`` (skip with --skip-frontend).
2. Run PyInstaller with ``shimo_workbench.spec`` to produce ``dist/ShimoWorkbench.exe``.

Usage::

    .\\.venv\\Scripts\\python.exe scripts\\build_desktop.py
    .\\.venv\\Scripts\\python.exe scripts\\build_desktop.py --skip-frontend
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
STATIC_INDEX = ROOT / "app" / "static" / "workbench.html"
SPEC_FILE = ROOT / "shimo_workbench.spec"
DIST_EXE = ROOT / "dist" / "ShimoWorkbench.exe"


def build_frontend() -> None:
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if npm is None:
        raise SystemExit("未找到 npm，请先安装 Node.js 或使用 --skip-frontend 复用已有前端产物")
    print("[1/2] 构建前端产物 ...")
    completed = subprocess.run(
        [npm, "run", "build"], cwd=str(FRONTEND_DIR), check=False
    )
    if completed.returncode != 0:
        raise SystemExit("前端构建失败")


def build_executable() -> Path:
    if not STATIC_INDEX.is_file():
        raise SystemExit("缺少 app/static/workbench.html，请先构建前端（不要加 --skip-frontend）")
    print("[2/2] 使用 PyInstaller 打包 ...")
    completed = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(SPEC_FILE)],
        cwd=str(ROOT),
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit("PyInstaller 打包失败")
    if not DIST_EXE.is_file():
        raise SystemExit(f"未找到打包产物: {DIST_EXE}")
    return DIST_EXE


def main() -> None:
    parser = argparse.ArgumentParser(description="构建拾墨创作工作台独立可执行文件")
    parser.add_argument(
        "--skip-frontend", action="store_true", help="跳过 npm run build，复用已有 app/static"
    )
    args = parser.parse_args()
    if not args.skip_frontend:
        build_frontend()
    exe = build_executable()
    size_mb = exe.stat().st_size / (1024 * 1024)
    print(f"构建完成: {exe} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()