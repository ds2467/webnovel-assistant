"""Run the real application for browser tests with process-scoped random credentials."""

import argparse
import os
from pathlib import Path

import uvicorn

from app.bootstrap import create_app


def main() -> None:
    """Start a loopback-only test server without printing either credential."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    app = create_app(
        startup_token=os.environ["WORKBENCH_TEST_STARTUP_TOKEN"],
        csrf_token=os.environ["WORKBENCH_TEST_CSRF_TOKEN"],
        app_data_dir=Path(os.environ["WORKBENCH_TEST_APP_DATA"]),
        project_registry_path=Path(os.environ["WORKBENCH_TEST_REGISTRY"]),
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
