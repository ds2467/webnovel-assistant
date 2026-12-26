"""把 GitHub / 本地的 Agent Skill（SKILL.md）转换成拾墨可导入的插件包 JSON。

最小版只做「纯文本转换」：
- SKILL.md 正文 -> 知识卡
- references / reference 目录里的 md、txt -> 知识卡
- scripts 目录不导入也不执行，只在包描述里列出文件名
- 许可证与来源写进包描述

用法（在仓库根目录）::

    # 转换本地已经克隆好的技能仓库 / 单个技能目录
    .venv\\Scripts\\python.exe scripts\\import_skill_pack.py ^
        --repo "D:/skills/some-writing-skills"

    # 直接给 GitHub 仓库地址（会用 git clone --depth 1 临时克隆）
    .venv\\Scripts\\python.exe scripts\\import_skill_pack.py ^
        --repo "https://github.com/owner/repo"

    # 只转换某一个技能目录，并覆盖作者署名
    .venv\\Scripts\\python.exe scripts\\import_skill_pack.py ^
        --skill-dir "D:/skills/foo-skill" --author "原作者名"

生成的 JSON 默认放在当前目录的 ``skill-packs/`` 下。随后在拾墨工作台里打开
「模板与插件市场」->「导入插件包（JSON）」选择文件，再点「安装」即可写入
提示词 / 知识卡素材库。
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.domain.skill_import import (
    build_pack_from_skill_dir,
    discover_skill_dirs,
)

_URL_RE = re.compile(r"^(https?://|git@|ssh://)", re.IGNORECASE)


def _ensure_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def _clone_repo(url: str, target_root: Path) -> Path:
    """浅克隆远端仓库到临时目录；失败时抛出 RuntimeError。"""

    target = target_root / "repo"
    result = subprocess.run(
        ["git", "clone", "--depth", "1", url, str(target)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(f"git clone 失败：{message[:400] or '未知错误'}")
    return target


def _resolve_sources(sources: list[str], temp_root: Path) -> list[tuple[Path, str, Path | None]]:
    """把 --repo / --skill-dir 参数解析为 (技能目录, 来源链接, 仓库根目录) 列表。"""

    resolved: list[tuple[Path, str, Path | None]] = []
    for index, raw in enumerate(sources):
        if _URL_RE.match(raw):
            clone_dir = _clone_repo(raw, temp_root / f"src-{index}")
            skill_dirs = discover_skill_dirs(clone_dir)
            if not skill_dirs:
                print(f"! 没有在 {raw} 里找到 SKILL.md")
                continue
            for skill_dir in skill_dirs:
                relative = skill_dir.relative_to(clone_dir).as_posix()
                source = raw if relative == "." else f"{raw.rstrip('/')} ({relative})"
                resolved.append((skill_dir, source, clone_dir))
            continue
        path = Path(raw).expanduser()
        if not path.exists():
            print(f"! 路径不存在，已跳过：{raw}")
            continue
        if path.is_file() and path.name.lower() == "skill.md":
            resolved.append((path.parent, "", None))
            continue
        skill_dirs = discover_skill_dirs(path)
        if not skill_dirs:
            print(f"! 没有在 {raw} 里找到 SKILL.md")
            continue
        for skill_dir in skill_dirs:
            relative = skill_dir.relative_to(path).as_posix()
            resolved.append((skill_dir, "" if relative == "." else relative, path))
    return resolved


def _write_pack(pack, out_dir: Path, to_stdout: bool) -> Path:
    if to_stdout:
        print(pack.model_dump_json(by_alias=True, indent=2))
        return out_dir / f"{pack.id}.json"
    out_dir.mkdir(parents=True, exist_ok=True)
    destination = out_dir / f"{pack.id}.json"
    destination.write_text(pack.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8")
    return destination


def main(argv: list[str] | None = None) -> int:
    _ensure_stdout()
    parser = argparse.ArgumentParser(
        description="把 Agent Skill（SKILL.md）转换成拾墨可导入的插件包 JSON。",
    )
    parser.add_argument(
        "--repo",
        action="append",
        default=[],
        metavar="PATH_OR_URL",
        help="技能仓库的本地路径或 git 地址，可重复传入",
    )
    parser.add_argument(
        "--skill-dir",
        action="append",
        default=[],
        metavar="DIR",
        help="单个技能目录（里面直接有 SKILL.md），可重复传入",
    )
    parser.add_argument("--out", default="skill-packs", metavar="DIR", help="输出目录，默认 ./skill-packs")
    parser.add_argument("--author", default="", help="覆盖作者署名（默认取 frontmatter 或留空）")
    parser.add_argument("--license", default="", help="覆盖许可证标注（默认自动识别 LICENSE 文件）")
    parser.add_argument("--source-url", default="", help="覆盖来源链接（默认取 --repo 的地址或相对路径）")
    parser.add_argument("--id", dest="pack_id", default="", help="覆盖包 ID（仅在只有一个技能时生效）")
    parser.add_argument("--name", default="", help="覆盖包名（仅在只有一个技能时生效）")
    parser.add_argument("--stdout", action="store_true", help="把 JSON 直接打印到终端，不写文件（仅单技能）")
    args = parser.parse_args(argv)

    if not args.repo and not args.skill_dir:
        parser.error("至少需要 --repo 或 --skill-dir 其中一个")

    temp_root = Path(tempfile.mkdtemp(prefix="shimo-skill-"))
    try:
        sources = list(args.skill_dir) + list(args.repo)
        entries = _resolve_sources(sources, temp_root)
        if not entries:
            print("没有找到可导入的技能（需要有 SKILL.md）。")
            return 2
        if len(entries) > 1 and (args.pack_id or args.name or args.stdout):
            print("! --id / --name / --stdout 仅在只有一个技能时生效，已忽略。")
            args.pack_id = args.name = ""
            args.stdout = False

        out_dir = Path(args.out).expanduser().resolve()
        used_ids: set[str] = set()
        results = []
        for skill_dir, source, repo_root in entries:
            try:
                pack = build_pack_from_skill_dir(
                    skill_dir,
                    pack_id=args.pack_id or None,
                    name_override=args.name,
                    author=args.author,
                    source_url=args.source_url or source,
                    license_name=args.license,
                    repo_root=repo_root,
                    used_ids=used_ids,
                )
            except ValueError as exc:
                print(f"! 跳过 {skill_dir}：{exc}")
                continue
            destination = _write_pack(pack, out_dir, args.stdout)
            results.append((pack, destination))

        if not results:
            print("没有生成任何插件包。")
            return 2

        print(f"完成：生成 {len(results)} 个插件包。")
        for pack, destination in results:
            print(
                f"- {pack.name}  [{pack.id}]  知识卡 {len(pack.knowledge_cards)} 张"
                + (f"  -> {destination}" if not args.stdout else "")
            )
        if not args.stdout:
            print(f"\n输出目录：{out_dir}")
            print("下一步：拾墨工作台 -> 模板与插件市场 -> 导入插件包（JSON）-> 选中上面的文件 -> 安装。")
        return 0
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())