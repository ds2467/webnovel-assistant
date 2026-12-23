"""Create the first administrator when the setup page cannot be used."""

from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path

from app.contracts.auth import CentralSetupRequest
from app.storage.central_db import CentralDB
from app.use_cases.central_auth import CentralAuthService


def main() -> None:
    parser = argparse.ArgumentParser(description="创建拾墨中心服务初始管理员")
    parser.add_argument("--data-dir", required=True, help="中心服务 SQLite 数据目录")
    parser.add_argument("--username", required=True)
    parser.add_argument("--display-name", required=True)
    args = parser.parse_args()
    password = os.environ.get("SHIMO_ADMIN_PASSWORD") or getpass.getpass("管理员密码（至少 8 位）: ")
    if not os.environ.get("SHIMO_ADMIN_PASSWORD"):
        confirm = getpass.getpass("再次输入密码: ")
        if password != confirm:
            raise SystemExit("两次输入的密码不一致")
    service = CentralAuthService(CentralDB(Path(args.data_dir) / "central.db"))
    service.setup(CentralSetupRequest(
        username=args.username,
        display_name=args.display_name,
        password=password,
    ))
    print("初始管理员创建成功")


if __name__ == "__main__":
    main()