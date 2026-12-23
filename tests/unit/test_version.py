"""Release metadata must agree across manifests and the built workbench page."""

import json
import re
import tomllib
from pathlib import Path

from app import __version__

ROOT = Path(__file__).resolve().parents[2]


def _pyproject_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def test_version_manifests_match():
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    assert __version__ == _pyproject_version()
    assert package["version"] == __version__
    assert lock["version"] == __version__
    assert lock["packages"][""]["version"] == __version__


def test_built_assets_and_workbench_page_agree():
    """A stale hash left in app/static would make the packaged UI 404."""

    referenced: set[str] = set()
    for page_name in ("workbench.html", "admin.html"):
        html = (ROOT / "app" / "static" / page_name).read_text(encoding="utf-8")
        page_assets = set(re.findall(r"assets/([A-Za-z0-9_.-]+)", html))
        assert page_assets, f"{page_name} references no built assets"
        referenced |= page_assets
    on_disk = {path.name for path in (ROOT / "app" / "static" / "assets").iterdir() if path.is_file()}
    assert referenced == on_disk
