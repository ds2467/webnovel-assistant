"""Run the central account service (phase 1) on a shared machine."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from app.bootstrap import create_app, default_project_registry_path


def main() -> None:
    parser = argparse.ArgumentParser(description="拾墨中心账号服务")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--data-dir",
        default=str(default_project_registry_path().parent / "central"),
        help="中心服务 SQLite 数据目录",
    )
    args = parser.parse_args()
    app = create_app(app_mode="central", server_data_dir=Path(args.data_dir))
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()