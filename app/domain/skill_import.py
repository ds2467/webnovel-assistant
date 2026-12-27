"""Import Agent Skill folders (GitHub 上的 SKILL.md 技能) as 拾墨 plugin packs.

把 Agent Skill（``SKILL.md`` + ``references/`` 参考文档）转换成拾墨模板市场可以
直接导入的声明式插件包：

- ``SKILL.md`` 正文 -> 知识卡（超过单卡 6000 字时按 Markdown 标题拆分）；
- ``references`` / ``reference`` 目录下的 md / txt -> 知识卡（标签「技能参考」）；
- ``scripts/`` 目录下的脚本一律不导入、不执行，只在包描述里列出文件名；
- 许可证与来源链接写进包描述，方便作者核对和署名。

输出是纯文本的 :class:`PluginPackage`，不包含任何可执行内容——与
``app/contracts/marketplace.py`` 的声明式契约保持一致。
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

from app.models import PluginKnowledgeItem, PluginPackage

CARD_CONTENT_LIMIT = 6000
MAX_CARDS = 30
MAX_TAGS = 12
TITLE_LIMIT = 120
TAG_LIMIT = 30
DESCRIPTION_LIMIT = 1000
REFERENCE_TAG = "技能参考"
BODY_TAG = "技能"
MAX_REFERENCE_CHARS = 12000
MAX_LICENSE_CHARS = 3000

_REFERENCE_DIR_NAMES = {"references", "reference"}
_REFERENCE_EXTS = {".md", ".markdown", ".txt"}
_SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
}

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", re.DOTALL)


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:max(0, limit - 1)].rstrip() + "…"


def _normalize_text(text: str) -> str:
    return text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def _is_contained_file(path: Path, root: Path) -> bool:
    try:
        if path.is_symlink() or not path.is_file():
            return False
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (OSError, ValueError):
        return False
    return True


def split_frontmatter(text: str) -> tuple[dict, str]:
    """返回 (frontmatter dict, 正文)；没有 frontmatter 时返回 ({}, 原文)。"""

    normalized = _normalize_text(text)
    match = _FRONTMATTER_RE.match(normalized)
    if not match:
        return {}, normalized.strip()
    raw_yaml = match.group(1)
    body = normalized[match.end():].strip()
    try:
        loaded = yaml.safe_load(raw_yaml)
    except yaml.YAMLError:
        loaded = _naive_frontmatter(raw_yaml)
    if not isinstance(loaded, dict):
        loaded = {}
    return loaded, body


def _naive_frontmatter(raw: str) -> dict:
    """YAML 解析失败时兜底读取单行 ``key: value``。"""

    result: dict[str, str] = {}
    for line in raw.splitlines():
        if not line or line.startswith((" ", "\t", "#")) or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        if key:
            result[key] = value.strip().strip("\"'")
    return result


def _normalize_tags(value: object) -> list[str]:
    items: list[str] = []
    if isinstance(value, (list, tuple)):
        items = [str(item) for item in value]
    elif isinstance(value, str):
        items = re.split(r"[,，、;；/]", value)
    cleaned: list[str] = []
    for item in items:
        tag = _clip(str(item), TAG_LIMIT)
        if tag and tag not in cleaned:
            cleaned.append(tag)
    return cleaned[:MAX_TAGS]


def parse_skill_document(text: str, fallback_name: str) -> dict:
    """从 SKILL.md 文本中提取 name / description / tags / license / version / body。"""

    meta, body = split_frontmatter(text)
    raw_name = str(meta.get("name") or "").strip()
    name = _clip(raw_name or fallback_name, TITLE_LIMIT)
    description = _clip(str(meta.get("description") or ""), DESCRIPTION_LIMIT)
    tags = _normalize_tags(meta.get("tags"))
    license_name = str(meta.get("license") or "").strip()
    version = str(meta.get("version") or "").strip()
    if not version and isinstance(meta.get("metadata"), dict):
        # 不少技能把版本写在嵌套的 metadata.version 里（如 blader/humanizer）
        version = str(meta["metadata"].get("version") or "").strip()
    if not (1 <= len(version) <= 30):
        version = "1.0.0"
    return {
        "name": name,
        "description": description,
        "tags": tags,
        "license": license_name,
        "version": version,
        "author": str(meta.get("author") or "").strip()[:80],
        "body": body,
    }


def pack_id_from_name(name: str) -> str:
    """把技能名转成符合 ``^[a-z0-9][a-z0-9-]{1,47}$`` 的包 ID。"""

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    slug = slug[:40].rstrip("-")
    if len(slug) >= 2:
        return slug
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return f"skill-{digest}"


def unique_pack_id(base: str, used: set[str]) -> str:
    candidate = base if re.fullmatch(r"[a-z0-9][a-z0-9-]{1,47}", base) else pack_id_from_name(base)
    counter = 2
    while candidate in used:
        suffix = f"-{counter}"
        candidate = candidate[: 48 - len(suffix)].rstrip("-") + suffix
        counter += 1
    return candidate


def _heading_level(line: str) -> str | None:
    match = re.match(r"^(#{1,2})\s+(.+?)\s*#*\s*$", line)
    return match.group(2).strip() if match else None


def split_sections(body: str) -> list[tuple[str, str]]:
    """按一、二级 Markdown 标题拆段；代码块里的 ``#`` 不算标题。"""

    sections: list[tuple[str, str]] = []
    heading = ""
    buffer: list[str] = []
    in_fence = False
    fence_marker = ""

    for line in body.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence, fence_marker = True, marker
            elif marker == fence_marker:
                in_fence = False
            buffer.append(line)
            continue
        found = None if in_fence else _heading_level(line)
        if found is not None:
            if "".join(buffer).strip():
                sections.append((heading, "\n".join(buffer).strip()))
            heading, buffer = found, []
            continue
        buffer.append(line)
    if "".join(buffer).strip():
        sections.append((heading, "\n".join(buffer).strip()))
    return sections


def chunk_text(text: str, limit: int = CARD_CONTENT_LIMIT) -> list[str]:
    """把超长文本切成不超过 ``limit`` 的若干段，优先在空行 / 换行处断开。"""

    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind("\n\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return [chunk for chunk in chunks if chunk]


def _card(title: str, tag: str, content: str) -> PluginKnowledgeItem:
    return PluginKnowledgeItem(
        title=_clip(title, TITLE_LIMIT),
        tag=_clip(tag, TAG_LIMIT),
        content=content[:CARD_CONTENT_LIMIT],
    )


def _cards_from_body(name: str, tag: str, body: str) -> list[PluginKnowledgeItem]:
    if len(body) <= CARD_CONTENT_LIMIT:
        return [_card(name, tag, body)]
    cards: list[PluginKnowledgeItem] = []
    for heading, text in split_sections(body):
        title = f"{name} · {heading}" if heading else name
        parts = chunk_text(text)
        for index, part in enumerate(parts):
            suffix = f"（{index + 1}）" if len(parts) > 1 else ""
            cards.append(_card(f"{title}{suffix}", tag, part))
    return cards


def _first_heading(text: str) -> str:
    for line in text.splitlines():
        match = re.match(r"^#{1,2}\s+(.+?)\s*$", line)
        if match:
            return match.group(1).strip()
    return ""


def _reference_cards(skill_dir: Path) -> list[PluginKnowledgeItem]:
    files: list[Path] = []
    for dir_name in sorted(_REFERENCE_DIR_NAMES):
        ref_dir = skill_dir / dir_name
        if not ref_dir.is_dir():
            continue
        files.extend(
            path
            for path in sorted(ref_dir.rglob("*"))
            if _is_contained_file(path, skill_dir) and path.suffix.lower() in _REFERENCE_EXTS
        )
    cards: list[PluginKnowledgeItem] = []
    for path in files:
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                text = _normalize_text(handle.read(MAX_REFERENCE_CHARS + 1))
        except OSError:
            continue
        if len(text) > MAX_REFERENCE_CHARS:
            text = text[:MAX_REFERENCE_CHARS].rstrip() + "\n…（内容过长，已截断）"
        text = text.strip()
        if not text:
            continue
        title = _first_heading(text) or path.stem
        relative = path.relative_to(skill_dir).as_posix()
        parts = chunk_text(text, CARD_CONTENT_LIMIT - 120)
        for index, part in enumerate(parts):
            suffix = f"（{index + 1}）" if len(parts) > 1 else ""
            cards.append(
                _card(
                    f"参考：{title}{suffix}",
                    REFERENCE_TAG,
                    f"来源文件：{relative}\n\n{part}",
                )
            )
    return cards


def _script_files(skill_dir: Path) -> list[str]:
    scripts_dir = skill_dir / "scripts"
    if not scripts_dir.is_dir():
        return []
    return sorted(
        path.relative_to(skill_dir).as_posix()
        for path in scripts_dir.rglob("*")
        if _is_contained_file(path, skill_dir) and "__pycache__" not in path.parts
    )


def detect_license(skill_dir: Path, repo_root: Path | None = None, override: str = "") -> str:
    """从给定值 / 原仓库 LICENSE 文件里识别许可证名称（只用于标注来源，不改变法律含义）。"""

    if override.strip():
        return _clip(override, 60)
    for path in _license_files(skill_dir, repo_root):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:MAX_LICENSE_CHARS]
        except OSError:
            continue
        name = _license_name_from_text(text)
        if name:
            return name
    return "未声明（请核对原仓库 LICENSE）"


def _license_name_from_text(text: str) -> str:
    lowered = text.lower()
    if "apache license" in lowered:
        return "Apache-2.0"
    if "mit license" in lowered or "permission is hereby granted, free of charge" in lowered:
        return "MIT"
    if "gnu affero general public license" in lowered:
        return "AGPL-3.0"
    if "gnu lesser general public license" in lowered:
        return "LGPL"
    if "gnu general public license" in lowered:
        return "GPL"
    if "creative commons" in lowered:
        return "CC（见原仓库）"
    return ""


def _license_files(skill_dir: Path, repo_root: Path | None = None) -> list[Path]:
    candidates: list[Path] = []
    for base in (skill_dir, repo_root):
        if base is None:
            continue
        for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENSE.rst", "COPYING"):
            path = base / name
            if _is_contained_file(path, base) and path not in candidates:
                candidates.append(path)
    return candidates


_COPYRIGHT_RE = re.compile(
    r"^\s*copyright\s*(?:\(c\)|©)?\s*(?:\d{4}(?:\s*[-–]\s*\d{4})?(?:\s*,\s*\d{4})*)?\s*(.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def detect_author(skill_dir: Path, repo_root: Path | None = None) -> str:
    """从 LICENSE 的 Copyright 行里取一个署名（没有就返回空串）。"""

    for path in _license_files(skill_dir, repo_root):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:MAX_LICENSE_CHARS]
        except OSError:
            continue
        match = _COPYRIGHT_RE.search(text)
        if match:
            holder = match.group(1).strip(" .,;:()")
            if holder:
                return holder[:80]
    return ""


def discover_skill_dirs(root: Path) -> list[Path]:
    """在仓库 / 目录里找出所有含 ``SKILL.md`` 的技能目录（大小写不敏感）。

    同一份 SKILL.md 在仓库里出现多次（比如根目录和 ``skills/<name>/`` 各一份）时
    只保留第一个，避免生成重复的插件包。
    """

    found: list[Path] = []
    seen: set[Path] = set()
    seen_hashes: set[str] = set()
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().lower()):
        if not _is_contained_file(path, root):
            continue
        if any(part in _SKIP_DIR_NAMES for part in path.relative_to(root).parts):
            continue
        if path.name.lower() != "skill.md" or path.parent in seen:
            continue
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        seen.add(path.parent)
        found.append(path.parent)
    if root not in seen and _is_contained_file(root / "SKILL.md", root):
        found.append(root)
    return sorted(found, key=lambda item: item.as_posix().lower())


def build_pack_from_skill_dir(
    skill_dir: Path,
    *,
    pack_id: str | None = None,
    name_override: str = "",
    author: str = "",
    source_url: str = "",
    license_name: str = "",
    repo_root: Path | None = None,
    used_ids: set[str] | None = None,
) -> PluginPackage:
    """把一个技能目录转换为可导入拾墨的 :class:`PluginPackage`。"""

    skill_dir = Path(skill_dir)
    skill_file = skill_dir / "SKILL.md"
    if not _is_contained_file(skill_file, skill_dir):
        for candidate in skill_dir.iterdir():
            if _is_contained_file(candidate, skill_dir) and candidate.name.lower() == "skill.md":
                skill_file = candidate
                break
        else:
            raise ValueError(f"目录下没有 SKILL.md：{skill_dir}")

    document = parse_skill_document(
        skill_file.read_text(encoding="utf-8", errors="replace"),
        fallback_name=skill_dir.name,
    )
    name = _clip(name_override.strip() or document["name"] or skill_dir.name, TITLE_LIMIT)
    body = document["body"] or document["description"]
    if not body.strip():
        raise ValueError(f"SKILL.md 没有可用正文：{skill_file}")

    tags = document["tags"] or [BODY_TAG]
    cards = _cards_from_body(name, BODY_TAG, body)
    cards.extend(_reference_cards(skill_dir))

    notes: list[str] = []
    if document["description"]:
        notes.append(document["description"])
    resolved_license = license_name.strip() or detect_license(skill_dir, repo_root)
    if source_url:
        notes.append(f"来源：{source_url}")
    notes.append(f"许可证：{resolved_license}")
    scripts = _script_files(skill_dir)
    if scripts:
        listed = "、".join(scripts[:5]) + ("…" if len(scripts) > 5 else "")
        notes.append(
            f"原技能含 {len(scripts)} 个脚本文件（{listed}），未导入也不执行，仅保留文字规则。"
        )
    if len(cards) > MAX_CARDS:
        dropped = len(cards) - MAX_CARDS
        cards = cards[:MAX_CARDS]
        notes.append(f"知识卡超过 {MAX_CARDS} 张上限，已省略 {dropped} 张。")
    description = _clip("\n".join(notes), DESCRIPTION_LIMIT)

    base_id = pack_id.strip() if pack_id and pack_id.strip() else pack_id_from_name(name)
    if used_ids is not None:
        base_id = unique_pack_id(base_id, used_ids)
        used_ids.add(base_id)
    elif not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,47}", base_id):
        base_id = pack_id_from_name(base_id)

    resolved_author = (author.strip() or document["author"] or detect_author(skill_dir, repo_root))[:80]

    return PluginPackage(
        id=base_id,
        name=name,
        version=document["version"],
        author=resolved_author,
        description=description,
        kind="pack",
        tags=tags,
        prompts=[],
        knowledge_cards=cards,
    )


__all__ = [
    "build_pack_from_skill_dir",
    "chunk_text",
    "detect_author",
    "detect_license",
    "discover_skill_dirs",
    "pack_id_from_name",
    "parse_skill_document",
    "split_frontmatter",
    "split_sections",
    "unique_pack_id",
]