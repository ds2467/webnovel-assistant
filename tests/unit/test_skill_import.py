"""Unit tests for the Agent Skill -> 拾墨 plugin pack converter (scripts/import_skill_pack.py)."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.domain.skill_import import (
    CARD_CONTENT_LIMIT,
    build_pack_from_skill_dir,
    chunk_text,
    discover_skill_dirs,
    pack_id_from_name,
    parse_skill_document,
    split_frontmatter,
    split_sections,
)
from app.models import PluginPackage

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "import_skill_pack.py"
PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_skill(root: Path, name: str = "scene-pacing", body: str | None = None) -> Path:
    skill_dir = root / name
    body = body or "## 何时使用\n\n写场景推进太拖时使用。\n\n## 怎么做\n\n1. 找出最慢的一段。\n2. 删掉重复信息。\n"
    write(
        skill_dir / "SKILL.md",
        "---\n"
        "name: Scene Pacing Helper\n"
        "description: 帮作者检查场景节奏\n"
        "tags: [节奏, 场景]\n"
        "---\n\n"
        + body,
    )
    return skill_dir


def test_split_frontmatter_handles_bom_and_crlf():
    meta, body = split_frontmatter("\ufeff---\r\nname: 测试技能\r\ndescription: 说明\r\n---\r\n\r\n## 正文\r\n内容")
    assert meta["name"] == "测试技能"
    assert meta["description"] == "说明"
    assert body == "## 正文\n内容"


def test_parse_document_without_frontmatter_uses_fallback_name():
    parsed = parse_skill_document("# 只有正文\n\n内容", fallback_name="fallback-dir")
    assert parsed["name"] == "fallback-dir"
    assert parsed["description"] == ""
    assert parsed["tags"] == []
    assert parsed["version"] == "1.0.0"
    assert "# 只有正文" in parsed["body"]


def test_parse_document_takes_nested_metadata_version(tmp_path: Path):
    parsed = parse_skill_document(
        "---\nname: humanizer\nlicense: MIT\nmetadata:\n  version: \"5.0.2\"\n---\n正文",
        fallback_name="x",
    )
    assert parsed["version"] == "5.0.2"
    assert parsed["license"] == "MIT"


def test_build_pack_falls_back_to_license_copyright_author(tmp_path: Path):
    skill_dir = make_skill(tmp_path)
    write(tmp_path / "LICENSE", "MIT License\n\nCopyright (c) 2025 Siqi Chen\n\nPermission is hereby granted, free of charge, ...\n")
    pack = build_pack_from_skill_dir(skill_dir, repo_root=tmp_path)
    assert pack.author == "Siqi Chen"
    assert "许可证：MIT" in pack.description


def test_discover_skill_dirs_dedupes_identical_skill_files(tmp_path: Path):
    root_skill = make_skill(tmp_path, name="humanizer-like")
    nested = root_skill / "skills" / "humanizer"
    nested.mkdir(parents=True)
    (nested / "SKILL.md").write_bytes((root_skill / "SKILL.md").read_bytes())
    # a genuinely different nested skill is still discovered
    other = make_skill(root_skill / "skills", name="other-skill", body="## 另一份技能\n\n不同的正文。\n")
    found = discover_skill_dirs(root_skill)
    assert found == sorted([root_skill, other], key=lambda item: item.as_posix().lower())


def test_parse_document_accepts_comma_separated_tags_and_long_version():
    text = "---\nname: A\ntags: 节奏，场景、对话\nversion: " + "1" * 40 + "\n---\n正文"
    parsed = parse_skill_document(text, fallback_name="x")
    assert parsed["tags"] == ["节奏", "场景", "对话"]
    assert parsed["version"] == "1.0.0"


def test_pack_id_from_name_is_ascii_slug_or_hashed():
    assert pack_id_from_name("Scene Pacing Helper") == "scene-pacing-helper"
    chinese = pack_id_from_name("场景节奏检查")
    assert chinese.startswith("skill-")
    assert PACK_ID_RE.match(chinese)


def test_split_sections_ignores_headings_inside_code_fence():
    body = "## 第一节\n\n文字\n\n```md\n## 不是标题\n```\n\n## 第二节\n\n更多\n"
    sections = split_sections(body)
    assert [heading for heading, _ in sections] == ["第一节", "第二节"]
    assert "## 不是标题" in sections[0][1]


def test_chunk_text_respects_limit_and_prefers_paragraph_break():
    paragraph = "段落内容。" * 200
    chunks = chunk_text("\n\n".join([paragraph] * 6), limit=2000)
    assert len(chunks) > 1
    assert all(len(chunk) <= 2000 for chunk in chunks)
    assert "".join(chunks).replace("\n", "") == "".join([paragraph] * 6)


def test_build_pack_from_skill_dir_maps_text_and_skips_scripts(tmp_path: Path):
    skill_dir = make_skill(tmp_path)
    write(skill_dir / "references" / "checklist.md", "# 检查清单\n\n- 第一条\n- 第二条\n")
    write(skill_dir / "scripts" / "count_words.py", "print('not executed')\n")
    write(tmp_path / "LICENSE", "MIT License\n\nPermission is hereby granted, free of charge, ...\n")

    pack = build_pack_from_skill_dir(
        skill_dir,
        source_url="https://github.com/owner/repo",
        repo_root=tmp_path,
    )

    assert PACK_ID_RE.match(pack.id)
    assert pack.name == "Scene Pacing Helper"
    assert pack.kind == "pack"
    assert pack.prompts == []
    assert pack.tags == ["节奏", "场景"]
    assert "https://github.com/owner/repo" in pack.description
    assert "MIT" in pack.description
    assert "scripts/count_words.py" in pack.description
    assert "未导入也不执行" in pack.description
    assert len(pack.description) <= 1000

    body_cards = [card for card in pack.knowledge_cards if card.tag == "技能"]
    ref_cards = [card for card in pack.knowledge_cards if card.tag == "技能参考"]
    assert len(body_cards) == 1 and "写场景推进太拖时使用" in body_cards[0].content
    assert len(ref_cards) == 1
    assert "检查清单" in ref_cards[0].title
    assert "来源文件：references/checklist.md" in ref_cards[0].content


def test_reference_symlink_cannot_read_file_outside_skill(tmp_path: Path):
    skill_dir = make_skill(tmp_path)
    secret = write(tmp_path / "secret.md", "# 机密\n\n不得导入")
    link = skill_dir / "references" / "escape.md"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(secret)
    except OSError as exc:
        pytest.skip(f"Symlink is unavailable: {exc}")
    write(skill_dir / "references" / "safe.md", "# 公开参考\n\n可以导入")

    pack = build_pack_from_skill_dir(skill_dir)

    references = [card for card in pack.knowledge_cards if card.tag == "技能参考"]
    assert len(references) == 1
    assert "公开参考" in references[0].content
    assert all("不得导入" not in card.content for card in pack.knowledge_cards)


def test_build_pack_splits_long_body_and_chunks_references(tmp_path: Path):
    paragraphs = "\n\n".join("这是一段足够长的写作规则说明。" * 60 for _ in range(6))
    body = "## 第一节\n\n" + paragraphs + "\n\n## 第二节\n\n" + paragraphs
    skill_dir = make_skill(tmp_path, name="long-skill", body=body)
    write(skill_dir / "references" / "big.md", "# 大文档\n\n" + ("参考资料内容。" * 8000))

    pack = build_pack_from_skill_dir(skill_dir)

    assert len(pack.knowledge_cards) > 2
    assert all(len(card.content) <= CARD_CONTENT_LIMIT for card in pack.knowledge_cards)
    assert any("第一节" in card.title for card in pack.knowledge_cards)
    assert any("第二节" in card.title for card in pack.knowledge_cards)
    assert any("（1）" in card.title and "大文档" in card.title for card in pack.knowledge_cards)
    # still a valid declarative pack
    dumped = json.loads(pack.model_dump_json(by_alias=True))
    assert PluginPackage.model_validate(dumped).id == pack.id


def test_build_pack_dedupes_ids_across_multiple_skills(tmp_path: Path):
    first = make_skill(tmp_path / "a", name="one")
    second = make_skill(tmp_path / "b", name="one")
    used: set[str] = set()
    pack_a = build_pack_from_skill_dir(first, used_ids=used)
    pack_b = build_pack_from_skill_dir(second, used_ids=used)
    assert pack_a.id != pack_b.id
    assert {pack_a.id, pack_b.id} <= used


def test_discover_skill_dirs_skips_clone_metadata(tmp_path: Path):
    wanted = make_skill(tmp_path)
    write(tmp_path / ".git" / "SKILL.md", "ignored")
    write(tmp_path / "node_modules" / "pkg" / "SKILL.md", "ignored")
    write(tmp_path / "README.md", "no skill")
    assert discover_skill_dirs(tmp_path) == [wanted]


def test_cli_writes_importable_pack_json(tmp_path: Path):
    repo = tmp_path / "repo"
    make_skill(repo, name="demo-skill")
    write(repo / "LICENSE", "MIT License\n")
    out_dir = tmp_path / "out"

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--repo", str(repo), "--out", str(out_dir), "--author", "测试作者"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(REPO_ROOT),
        timeout=120,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    files = sorted(out_dir.glob("*.json"))
    assert len(files) == 1
    payload = json.loads(files[0].read_text(encoding="utf-8"))
    assert payload["author"] == "测试作者"
    assert payload.get("knowledgeCards")
    pack = PluginPackage.model_validate(payload)
    assert pack.id == files[0].stem
    assert pack.knowledge_cards