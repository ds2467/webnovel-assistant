"""Run the central account service (phase 1) on a shared machine."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import uvicorn

from app.bootstrap import create_app, default_project_registry_path
from app.central_proxy import is_loopback_ip, parse_trusted_proxies, proxy_headers_enabled


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="拾墨中心账号服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--data-dir",
        default=str(default_project_registry_path().parent / "central"),
        help="中心服务 SQLite 数据目录",
    )
    parser.add_argument(
        "--proxy-headers",
        action="store_true",
        default=proxy_headers_enabled(),
        help="信任来自 --trusted-proxies 的 X-Forwarded-For / X-Forwarded-Proto（反向代理场景必须开启）",
    )
    parser.add_argument(
        "--trusted-proxies",
        default=None,
        help="可信反向代理 IP/CIDR 列表，逗号分隔；未指定时读取 SHIMO_TRUSTED_PROXIES，仍为空则仅 127.0.0.1/32,::1/128",
    )
    parser.add_argument(
        "--standalone",
        action="store_true",
        help="独立桌面版本地中心：禁止公开初始化管理员，新库默认开放普通用户注册",
    )
    args = parser.parse_args(argv)
    trusted = parse_trusted_proxies(args.trusted_proxies)
    # Packaged executables always run as the standalone distribution edition so
    # that launching --run-central manually cannot re-enable admin setup.
    standalone = bool(args.standalone or getattr(sys, "frozen", False))
    app = create_app(
        app_mode="central",
        server_data_dir=Path(args.data_dir),
        proxy_headers=args.proxy_headers,
        trusted_proxies=trusted,
        central_standalone=standalone,
    )
    if not standalone and not is_loopback_ip(args.host) and not app.state.setup_token:
        logging.getLogger("writing_workbench").warning(
            "中心服务监听非回环地址 %s 且未设置 SHIMO_SETUP_TOKEN；"
            "初始管理员仅允许从本机回环地址创建，公网部署请使用 --proxy-headers 与一次性 SHIMO_SETUP_TOKEN。",
            args.host,
        )
    # 关闭 uvicorn 自带的代理头处理（其默认会信任 127.0.0.1/::1 的
    # X-Forwarded-*）；转发头是否可信统一由应用层按 --proxy-headers 与
    # --trusted-proxies 判断，避免两套信任逻辑不一致。
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="info",
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
