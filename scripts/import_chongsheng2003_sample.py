"""把旧版「个人小说创作系统」里的《重生2003》（暂定书名《不负此生》）整书导入拾墨。

用途：生成一个演示 / 验收样本作品（默认落在 ``E:/拾墨示例/重生2003``），
所有写入都走拾墨自己的仓库 + JournalStore 事务，保证格式与界面读写完全一致。

导入内容：
- 作品元数据（名称 / 简介 / 标签 / 目标字数 / 日更目标 / 八卷卷序）
- 作品圣经 圣经.md（32 位人物 + 世界观 / 故事线 / 铁律 / 时间线 / 结局 / 关系 + 自动派生的只读文件）
- 大纲 outline.md（八卷全景 + 卷一首三章）
- 正文 3 个空章（旧系统状态「未开书」，正文待作者撰写）
- 3 张黄金三章章卡（来自旧系统移交出去的「章节卡_黄金三章」）
- 伏笔总表 5 条（FB-001 ~ FB-005）写进圣经条目 s-st-foreshadows；不写 09-伏笔/台账.md
  （台账要求埋点摘录能在正文段落里原句反查到，旧系统没有正文，写了会把作品锁成只读）
- 风格档案（旧禁用词表 + 目标句长 / 对话占比）
- 素材 5 份（定位卡、核心循环与故事引擎、两个模板、黄金三章说明）
- 备忘录 2 条（导入说明 + 写作前必答五问）
- 登记到本机拾墨书库 projects.json（绑定到现有书库同一 ownerId）

用法（在仓库根目录）::

    .venv\\Scripts\\python.exe scripts\\import_chongsheng2003_sample.py ^
        --legacy-dir "E:/workbuddy/个人小说创作系统" ^
        --cards-dir "E:/个人知识库/小说创作/小说1/章节卡_黄金三章" ^
        --root "E:/拾墨示例/重生2003"

不传 ``--legacy-dir`` / ``--cards-dir`` 时读取环境变量
``LEGACY_WRITING_SYSTEM`` / ``LEGACY_CARDS_DIR``。脚本可重复运行：目标目录已存在
时默认中止，加 ``--reset`` 会删除旧目录后重建（只删本脚本自己的目标目录）。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.bootstrap import default_project_registry_path
from app.domain.text import body_hash, normalize_text, split_frontmatter
from app.models import (
    BannedTerm,
    BibleDocument,
    ChapterCard,
    ChapterCardStatus,
    ChapterMetadata,
    ChapterProvenance,
    ChapterRecord,
    ConflictError,
    MaterialRecord,
    OutlineChapter,
    OutlineDocument,
    OutlineVolume,
    Platform,
    SettingEntry,
    SettingEntryType,
    StyleDocument,
    StyleTargets,
)
from app.storage.bible_repository import BibleRepository
from app.storage.journal import JournalStore
from app.storage.materials import MaterialRepository
from app.storage.memo_repository import MemoRepository
from app.storage.outline_repository import ChapterCardRepository, OutlineRepository
from app.storage.repositories import (
    ChapterRepository,
    ProjectRegistry,
    ProjectRepository,
    ProvenanceRepository,
    chapter_relative_path,
)
from app.storage.style_profile import StyleProfileRepository

NOW = datetime.now(UTC)
SAMPLE_PROJECT_NAME = "重生2003（演示样本）"
VOLUMES = [
    "卷一·重逢",
    "卷二·站住",
    "卷三·谣言",
    "卷四·挣到钱",
    "卷五·察觉",
    "卷六·门第",
    "卷七·联姻",
    "卷八·不负",
]

# 旧人物卡文件名 -> 拾墨设置条目 id（ASCII，满足 ^s-[0-9a-zA-Z_-]+$）
CHARACTER_IDS = {
    "沈月琴": "s-char-shen-yueqin",
    "陈建国": "s-char-chen-jianguo",
    "陈建业": "s-char-chen-jianye",
    "陈叙": "s-char-chen-xu",
    "程慧芳": "s-char-cheng-huifang",
    "方芷柔": "s-char-fang-zhirou",
    "何映雪": "s-char-he-yingxue",
    "贺景行": "s-char-he-jingxing",
    "季明哲": "s-char-ji-mingzhe",
    "林阿婆": "s-char-lin-apu",
    "林幼禾": "s-char-lin-youhe",
    "林幼芽": "s-char-lin-youya",
    "陆之衡": "s-char-lu-zhiheng",
    "马东来": "s-char-ma-donglai",
    "钱浩宇": "s-char-qian-haoyu",
    "秦沐阳": "s-char-qin-muyang",
    "宋教授": "s-char-song-jiaoshou",
    "宋小满": "s-char-song-xiaoman",
    "孙福全": "s-char-sun-fuquan",
    "孙瑞泽": "s-char-sun-ruize",
    "唐小棠": "s-char-tang-xiaotang",
    "陶乐知": "s-char-tao-lezhi",
    "王秀兰": "s-char-wang-xiulan",
    "温伯衡": "s-char-wen-boheng",
    "温伯淑": "s-char-wen-boshu",
    "温以宁": "s-char-wen-yining",
    "温以泽": "s-char-wen-yize",
    "许家豪": "s-char-xu-jiahao",
    "姚德宽": "s-char-yao-dekuan",
    "赵启明": "s-char-zhao-qiming",
    "周谨言": "s-char-zhou-jinyan",
    "周岚": "s-char-zhou-lan",
}

# 作品圣经里更详细的档案行区间（1 起始、含首行不含尾行），追加到对应人物卡正文后面
CHARACTER_BIBLE_RANGES = {
    "陈叙": (290, 425),      # 二·五、主角设定
    "林幼禾": (763, 859),    # 女二完整人设 + 两条裁决
    "温以宁": (859, 1025),   # 女一完整人设
    "宋小满": (1025, 1131),  # 女三完整人设
}


def sha12(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def read_lines(path: Path) -> list[str]:
    return path.read_text("utf-8").splitlines()


def section(lines: list[str], start: int, end: int) -> str:
    """按 1 起始行号截取 [start, end) 的正文。"""

    return "\n".join(lines[start - 1 : end - 1]).strip()


def sanitize_bible_body(text: str) -> str:
    """圣经正文里不能出现以 '## ' 开头的行（解析器把它当条目分隔）。"""

    return _sanitize_headings(text, max_untouched_first=True)


def sanitize_outline_summary(text: str) -> str:
    """大纲卷摘要里不能出现 '### ' / '## ' / '# ' 开头的行（解析器会当成新卷/新章）。"""

    out: list[str] = []
    for line in text.splitlines():
        if line.startswith("### "):
            out.append("#### " + line[4:])
        elif line.startswith(("## ", "# ")):
            out.append("**" + line.lstrip("#").strip() + "**")
        else:
            out.append(line)
    return "\n".join(out).strip()


def _sanitize_headings(text: str, max_untouched_first: bool = True) -> str:
    out: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^(#{1,6}) ", line)
        if match:
            level = len(match.group(1))
            if level == 1:
                line = "### " + line[2:]
            elif level <= 5:
                line = "#" + line
        out.append(line)
    return "\n".join(out).strip("\n")


# ---------------------------------------------------------------------------
# 人物卡
# ---------------------------------------------------------------------------


def load_characters(legacy_book: Path, bible_lines: list[str]) -> list[SettingEntry]:
    char_dir = legacy_book / "00_定位" / "人物"
    entries: list[SettingEntry] = []
    unknown_refs: list[str] = []
    for path in sorted(char_dir.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        document = split_frontmatter(normalize_text(path.read_text("utf-8")))
        meta = document.metadata
        name = str(meta.get("name") or path.stem)
        entry_id = CHARACTER_IDS.get(name)
        if not entry_id:
            raise SystemExit(f"人物卡「{name}」缺少 CHARACTER_IDS 映射")
        fields: dict[str, str] = {}
        for key in ("role", "状态", "首登场"):
            value = str(meta.get(key) or "").strip()
            if value:
                fields["角色" if key == "role" else key] = value
        tags = [str(tag) for tag in (meta.get("tags") or []) if str(tag).strip() and str(tag).strip() != "待补"]
        if tags:
            fields["标签"] = "、".join(tags)
        core = _parse_core_table(document.body)
        for key, value in core.items():
            if value and value != "待补":
                fields[key] = value
        refs: list[str] = []
        for related in meta.get("关联") or []:
            target = CHARACTER_IDS.get(str(related).strip())
            if target and target != entry_id and target not in refs:
                refs.append(target)
            elif not target:
                unknown_refs.append(f"{name}->{related}")
        body = _clean_character_body(document.body)
        if name in CHARACTER_BIBLE_RANGES:
            start, end = CHARACTER_BIBLE_RANGES[name]
            extra = sanitize_bible_body(section(bible_lines, start, end))
            body = f"{body}\n\n---\n\n## 作品圣经 · 完整档案\n\n{extra}".strip()
        entries.append(
            SettingEntry(
                id=entry_id,
                type=SettingEntryType.CHARACTER,
                name=name,
                fields=fields,
                refs=refs,
                body=sanitize_bible_body(body),
            )
        )
    if unknown_refs:
        print(f"  [提示] 忽略未知关联：{'、'.join(unknown_refs)}")
    return entries


def _parse_core_table(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    in_core = False
    for line in body.splitlines():
        if line.startswith("## "):
            in_core = line.strip() == "## 核心"
            continue
        if not in_core or not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or cells[0] in ("项", "---") or set(cells[0]) <= {"-"}:
            continue
        fields[cells[0]] = cells[1].strip("*").strip()
    return fields


def _clean_character_body(body: str) -> str:
    lines: list[str] = []
    skipping_warning = False
    for line in body.splitlines():
        if line.startswith("> ⚠️ **本条目是圣经的投影"):
            skipping_warning = True
            continue
        if skipping_warning:
            if line.startswith(">"):
                continue
            skipping_warning = False
        stripped = line.strip()
        if stripped.startswith(("**来源**", "**迁移日期**")):
            continue
        lines.append(line)
    text = "\n".join(lines).strip()
    return re.sub(r"\n*---\n*$", "", text).strip()


# ---------------------------------------------------------------------------
# 其余圣经条目
# ---------------------------------------------------------------------------


def build_bible(legacy_book: Path) -> BibleDocument:
    bible_path = legacy_book / "00_定位" / "作品圣经.md"
    bible_lines = read_lines(bible_path)
    outline_lines = read_lines(legacy_book / "04_情节库" / "全书时间线大纲.md")
    setting_dir = legacy_book / "02_设定库" / "条目"
    characters = load_characters(legacy_book, bible_lines)

    def entry(entry_id, entry_type, name, body, *, refs=None, fields=None):
        return SettingEntry(
            id=entry_id,
            type=entry_type,
            name=name,
            refs=refs or [],
            fields=fields or {},
            body=sanitize_bible_body(body),
        )

    def file_body(path: Path) -> str:
        return normalize_text(path.read_text("utf-8")).strip()

    entries: list[SettingEntry] = [
        *characters,
        entry(
            "s-wv-world", SettingEntryType.WORLDVIEW, "世界观概要（2003 年代背景）",
            section(bible_lines, 425, 469),
        ),
        entry(
            "s-wv-kaoju", SettingEntryType.WORLDVIEW, "2003 年硬考据档案",
            file_body(legacy_book / "02_设定库" / "2003年硬考据.md"),
        ),
        entry(
            "s-wv-fuli", SettingEntryType.WORLDVIEW, "时代红利·2003 年的三个可用窗口",
            file_body(setting_dir / "时代红利.md"),
        ),
        entry(
            "s-st-overview", SettingEntryType.STORYLINE, "作品总览",
            section(bible_lines, 133, 161),
        ),
        entry(
            "s-st-desire", SettingEntryType.STORYLINE, "核心欲望与主线",
            section(bible_lines, 161, 290),
        ),
        entry(
            "s-st-business", SettingEntryType.STORYLINE, "商业线四层动机",
            section(bible_lines, 625, 708),
        ),
        entry(
            "s-st-first10", SettingEntryType.STORYLINE, "前十章规划",
            section(bible_lines, 1458, 1492),
        ),
        entry(
            "s-st-q-nodes", SettingEntryType.STORYLINE, "女一·温以宁介入节点序列",
            section(bible_lines, 1985, 2026),
        ),
        entry(
            "s-st-p-nodes", SettingEntryType.STORYLINE, "女二·林幼禾介入节点与结构裁决",
            section(bible_lines, 1697, 1755) + "\n\n" + section(bible_lines, 2026, 2074),
        ),
        entry(
            "s-st-past-wait", SettingEntryType.STORYLINE, "三位女主的「前世等他事件」",
            section(bible_lines, 1949, 1985),
        ),
        entry(
            "s-st-foreshadows", SettingEntryType.STORYLINE, "伏笔总表（FB-001 ~ FB-005）",
            section(bible_lines, 2090, 2110),
        ),
        entry(
            "s-rule-constraints", SettingEntryType.RULE, "定型结论与推导约束（C1 代价前置 / C2 并行不互斥）",
            section(bible_lines, 9, 118),
        ),
        entry(
            "s-rule-iron", SettingEntryType.RULE, "使用铁律",
            section(bible_lines, 118, 133),
        ),
        entry(
            "s-rule-redline", SettingEntryType.RULE, "写作红线",
            section(bible_lines, 2118, 2145),
        ),
        entry(
            "s-rule-rebirth", SettingEntryType.RULE, "重生规则·金手指的边界",
            file_body(setting_dir / "重生规则.md"),
        ),
        entry(
            "s-tl-rebirth", SettingEntryType.TIMELINE, "重生时间点（2003 年 6 月上旬）",
            section(bible_lines, 469, 625),
        ),
        entry(
            "s-tl-2003", SettingEntryType.TIMELINE, "时间链 2003·全书的起点",
            file_body(setting_dir / "时间链2003.md"),
        ),
        entry(
            "s-end-unfu", SettingEntryType.ENDING, "结局走向·卷八「不负」",
            section(outline_lines, 637, 717),
        ),
        entry(
            "s-rel-harem", SettingEntryType.RELATIONSHIP, "多女主关系结构（明面后宫·并行不互斥）",
            section(bible_lines, 1492, 1510) + "\n\n" + section(bible_lines, 2074, 2090),
            refs=[
                CHARACTER_IDS["陈叙"],
                CHARACTER_IDS["温以宁"],
                CHARACTER_IDS["林幼禾"],
                CHARACTER_IDS["宋小满"],
            ],
        ),
    ]
    # 让引用三位女主的条目都带上指向人物条的 refs
    for item in entries:
        if item.type == SettingEntryType.STORYLINE:
            refs = list(item.refs)
            for trigger, names in (
                ("温以宁", ("陈叙", "温以宁")),
                ("林幼禾", ("陈叙", "林幼禾")),
                ("三位女主", ("陈叙", "温以宁", "林幼禾", "宋小满")),
            ):
                if trigger in item.name or trigger in item.body[:400]:
                    for name in names:
                        if CHARACTER_IDS[name] not in refs:
                            refs.append(CHARACTER_IDS[name])
            item.refs = refs
    return BibleDocument(entries=entries)


# ---------------------------------------------------------------------------
# 大纲
# ---------------------------------------------------------------------------


def build_outline(legacy_book: Path) -> OutlineDocument:
    lines = read_lines(legacy_book / "04_情节库" / "全书时间线大纲.md")
    heading_index = [
        (idx, line) for idx, line in enumerate(lines, start=1)
        if re.match(r"^## .*(卷[一二三四五六七八]) · ", line)
    ]
    extra_start = next(
        (idx for idx, line in enumerate(lines, start=1) if line.startswith("## 十一、")),
        len(lines) + 1,
    )
    volumes: list[OutlineVolume] = []
    for position, (start_line, heading) in enumerate(heading_index):
        end_line = heading_index[position + 1][0] if position + 1 < len(heading_index) else extra_start
        key = re.search(r"(卷[一二三四五六七八]) · (\S+?)（", heading)
        if not key:
            raise SystemExit(f"无法解析卷标题：{heading}")
        title = f"{key.group(1)}·{key.group(2)}"
        summary = sanitize_outline_summary(section(lines, start_line + 1, end_line))
        volumes.append(OutlineVolume(title=title, summary=summary, chapters=[]))
    if [volume.title for volume in volumes] != VOLUMES:
        raise SystemExit(f"卷标题与预期不符：{[volume.title for volume in volumes]}")
    return OutlineDocument(volumes=volumes)


# ---------------------------------------------------------------------------
# 黄金三章章节卡
# ---------------------------------------------------------------------------

CARD_FILES = [
    ("c-1", "第001章_章节卡.md", "吊扇转得慢", "2003 年 6 月 10 日（高考结束第三天）"),
    ("c-2", "第002章_章节卡.md", "你怎么来了", "2003 年 6 月中旬"),
    ("c-3", "第003章_章节卡.md", "我记得的事", "2003 年 6 月中下旬"),
]

def load_card(cards_dir: Path, filename: str) -> str:
    text = normalize_text((cards_dir / filename).read_text("utf-8"))
    index = text.find("## 门禁前置")
    return text[index:].strip() if index >= 0 else text.strip()


def _match_line(text: str, label: str) -> str:
    match = re.search(rf"{re.escape(label)}[^：\n]*：\s*(.+)", text)
    return match.group(1).strip() if match else ""


def _match_blockquote(text: str, label: str) -> str:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if label in line:
            rest = line.split("：", 1)[1].strip() if "：" in line else ""
            collected = [rest] if rest else []
            for follow in lines[index + 1 :]:
                if follow.startswith(">"):
                    collected.append(follow.lstrip(">").strip())
                else:
                    break
            return "\n".join(item for item in collected if item).strip()
    return ""


def _characters_in(text: str, *markers: str) -> list[str]:
    start = -1
    matched: str | None = None
    for candidate in markers:
        start = text.find(candidate)
        if start >= 0:
            matched = candidate
            break
    if start < 0 or matched is None:
        return []
    tail = text[start + len(matched) :]
    stop = len(tail)
    for marker in ("\n· **", "\n---"):
        pos = tail.find(marker)
        if pos >= 0:
            stop = min(stop, pos)
    segment = tail[:stop]
    found = [(segment.find(name), entry_id) for name, entry_id in CHARACTER_IDS.items() if name in segment]
    ordered: list[str] = []
    for _, entry_id in sorted(found):
        if entry_id not in ordered:
            ordered.append(entry_id)
    return ordered


def build_cards(cards_dir: Path) -> tuple[list[ChapterCard], dict[str, dict]]:
    cards: list[ChapterCard] = []
    outline_summaries: dict[str, dict] = {}
    for chapter_id, filename, title, date_in_story in CARD_FILES:
        summary = load_card(cards_dir, filename)
        goal = _match_line(summary, "本章主事件")
        emotion = _match_line(summary, "情绪折线")
        conflict = _match_blockquote(summary, "关键冲突")
        hook = _match_blockquote(summary, "章末钩子")
        characters = _characters_in(summary, "出现的人物", "出现人物")
        cards.append(
            ChapterCard(
                chapter_id=chapter_id,
                goal=goal,
                pov="陈叙（限知视角）",
                characters=characters,
                location=[],
                date_in_story=date_in_story,
                # 拾墨的伏笔台账要求「埋点摘录能在正文段落里原句反查到」，
                # 旧系统正文未写，所以这里不挂 foreshadow_ids（否则是悬空引用），
                # 伏笔动作仍保留在章卡 summary 原文里。
                foreshadow_ids=[],
                emotion=emotion,
                conflict=conflict,
                status=ChapterCardStatus.PLANNING,
                updated_at=NOW,
                summary=summary,
            )
        )
        outline_summaries[chapter_id] = {
            "title": f"第{int(chapter_id.split('-')[1])}章 {title}",
            "summary": f"{goal}\n\n章末钩子：{hook}" if hook else goal,
        }
    return cards, outline_summaries


# ---------------------------------------------------------------------------
# 风格档案
# ---------------------------------------------------------------------------


def parse_banned_terms(style_dir: Path) -> list[tuple[str, str]]:
    text = (style_dir / "禁用词表.md").read_text("utf-8")
    start = text.find("## 一、禁用词")
    end = text.find("## 一·五")
    block = text[start:end]
    terms: list[tuple[str, str]] = []
    seen: set[str] = set()
    category = ""
    inside_fence = False
    buffer: list[str] = []

    def flush_category():
        nonlocal buffer
        if not buffer:
            return
        joined = "".join(line.strip() for line in buffer)
        for raw in re.split(r"[、/]", joined):
            item = raw.strip()
            if not item:
                continue
            note = category
            match = re.search(r"（(.+?)）", item)
            if match:
                note = f"{category}；{match.group(1)}"
                item = item[: match.start()].strip()
            if not item or item in seen or len(item) > 100:
                continue
            seen.add(item)
            terms.append((item, note[:200]))
        buffer = []

    for line in block.splitlines():
        if line.startswith("### "):
            flush_category()
            category = line[4:].strip()
            continue
        if line.strip().startswith("```"):
            if inside_fence:
                flush_category()
                inside_fence = False
            else:
                inside_fence = True
            continue
        if inside_fence:
            buffer.append(line)
    flush_category()
    return terms


def build_style(style_dir: Path) -> StyleDocument:
    banned: dict[str, BannedTerm] = {}
    for term, note in parse_banned_terms(style_dir):
        term_id = f"bt-{sha12('banned:' + term)}"
        banned[term_id] = BannedTerm(term_id=term_id, term=term, note=note, created_at=NOW)
    for term in ("赋能", "抓手", "闭环", "对齐", "拉通", "复盘"):
        term_id = f"bt-{sha12('banned:' + term)}"
        banned.setdefault(
            term_id,
            BannedTerm(
                term_id=term_id, term=term, note="《重生2003》年代词汇闸（旧系统 S23）", created_at=NOW
            ),
        )
    return StyleDocument(
        banned=banned,
        targets=StyleTargets(avg_sentence_chars=19.5, dialogue_ratio=0.375),
        updated_at=NOW,
    )


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def write_project(root: Path, legacy_book: Path, legacy_system: Path, cards_dir: Path, register: bool) -> None:
    owner_id = _existing_owner_id()
    journal = JournalStore(root, "import-seed")

    # 1) 作品配置
    repo = ProjectRepository()
    config = repo.create_or_load(root, SAMPLE_PROJECT_NAME, Platform.TOMATO)
    repo.ensure_layout(root)
    config = repo.save_fields(
        root,
        {
            "description": (
                "旧版个人小说创作系统整书导入的演示/验收样本：《重生2003》（暂定书名《不负此生》）。"
                "2003 年代重生·多女主·都市；含 32 位人物、八卷大纲、黄金三章章卡、伏笔总表、"
                "禁用词风格档案与 5 份参考素材。旧系统状态为「未开书」——正文尚未撰写。"
                "导入日期 2026-12-27。"
            ),
            "tags": ["演示样本", "都市", "年代重生", "多女主"],
            "target_words": 1_350_000,
            "daily_goal_words": 4600,
            "volume_order": list(VOLUMES),
        },
    )
    print(f"作品 {config.name} -> {root}")

    # 2) 圣经 + 派生文件
    bible = build_bible(legacy_book)
    journal.execute(BibleRepository().operations_for(root, bible))
    print(f"圣经：{len(bible.entries)} 条设定")

    # 3) 章节（正文为空，旧系统本体就没有正文）
    cards, outline_summaries = build_cards(cards_dir)
    chapters = ChapterRepository()
    provenance = ProvenanceRepository()
    chapter_ids = ["c-1", "c-2", "c-3"]
    for index, chapter_id in enumerate(chapter_ids, start=1):
        title = CARD_FILES[index - 1][2]
        metadata = ChapterMetadata(
            id=chapter_id,
            title=title,
            volume=VOLUMES[0],
            order=index,
            word_count=0,
            status="草稿",
            content_hash=body_hash(""),
            last_applied_seq=0,
            updated_at=NOW,
        )
        relative_path = chapter_relative_path(VOLUMES[0], index)
        record = ChapterRecord(
            metadata=metadata,
            body="",
            relative_path=relative_path,
            file_hash=body_hash(""),
        )
        operations = [chapters.operation_for(root, record, expected_before_hash=None)]
        operations.append(
            provenance.operation_for(
                root, ChapterProvenance(chapter_id=chapter_id, updated_at=NOW)
            )
        )
        journal.execute(operations)
    print("章节：3 个空章（c-1 ~ c-3，卷一·重逢）")

    # 4) 章卡
    card_repo = ChapterCardRepository()
    journal.execute([card_repo.operation_for(root, card) for card in cards])
    print(f"章卡：{len(cards)} 张（黄金三章）")

    # 5) 大纲（八卷 + 卷一首三章）
    outline = build_outline(legacy_book)
    outline.volumes[0].chapters = [
        OutlineChapter(title=outline_summaries[chapter_id]["title"], summary=outline_summaries[chapter_id]["summary"])
        for chapter_id in chapter_ids
    ]
    journal.execute([OutlineRepository().operation_for(root, outline)])
    print(f"大纲：{len(outline.volumes)} 卷，卷一首 3 章")

    # 6) 伏笔台账：故意不写。拾墨的伏笔条目要求「埋点摘录能在正文段落里原句反查到」，
    #    否则 ForeshadowService.health_issues 会报错并把作品锁成只读；旧系统正文未写，
    #    5 条伏笔（FB-001~FB-005）已随「伏笔总表」进作品圣经（s-st-foreshadows）。
    print("伏笔台账：跳过（正文未写，5 条伏笔已进圣经条目 s-st-foreshadows）")

    # 7) 风格档案
    style = build_style(legacy_system / "01_风格库")
    journal.execute([StyleProfileRepository().operation_for(root, style)])
    print(f"风格档案：{len(style.banned)} 个禁用词，目标句长 {style.targets.avg_sentence_chars}、对话占比 {style.targets.dialogue_ratio}")

    # 8) 素材
    material_repo = MaterialRepository()
    records = material_repo.list(root)
    material_specs = [
        ("创作定位卡", legacy_book / "00_定位" / "定位卡.md", ["定位", "平台策略", "方法"]),
        ("核心循环与故事引擎", legacy_book / "04_情节库" / "核心循环与故事引擎.md", ["核心循环", "故事引擎", "方法"]),
        ("世界观/设定库模板", legacy_book / "02_设定库" / "世界观模板.md", ["模板", "世界观"]),
        ("分卷大纲模板", legacy_book / "04_情节库" / "分卷大纲模板.md", ["模板", "大纲"]),
        ("黄金三章章节卡·使用说明", cards_dir / "README.md", ["章节卡", "黄金三章", "说明"]),
    ]
    for title, path, tags in material_specs:
        body = normalize_text(path.read_text("utf-8"))
        record = MaterialRecord(
            id=f"m-{sha12('material:' + title)}",
            title=title,
            path=f"08-素材/files/m-{sha12('material:' + title)}.md",
            tags=tags,
            content_hash=body_hash(body),
            updated_at=NOW,
        )
        operations = material_repo.write_operations(root, records, record, body)
        journal.execute(operations)
        records = [record, *[item for item in records if item.id != record.id]]
    print(f"素材：{len(material_specs)} 份")

    # 9) 备忘录
    memo_repo = MemoRepository()
    memo_repo.create(
        root,
        "演示样本说明（旧系统导入）",
        (
            "本作品是旧版「个人小说创作系统」里《重生2003》（暂定书名《不负此生》）整书导入拾墨的演示/验收样本，"
            "导入日期 2026-12-27。\n\n"
            "- 作品设定：32 位人物（主角与三位女主附作品圣经完整档案）、世界观概要、2003 年硬考据、"
            "时代红利、重生规则、C1/C2 推导约束、写作红线、重生时间点、结局走向、多女主关系结构。\n"
            "- 大纲：八卷全景（旧系统「全书时间线大纲」），卷一首 3 章已立章卡。\n"
            "- 章卡：黄金三章（第 1–3 章）导自旧系统移交出去的「章节卡_黄金三章」，含门禁前置、执行细则、"
            "作者审核清单。\n"
            "- 正文：旧系统状态为「未开书」，没有正文；第 1–3 章是空章，由作者本人动笔（番茄禁止纯 AI 生成正文）。\n"
            "- 伏笔：旧系统 5 条主线伏笔（FB-001~FB-005）已收进作品设定「伏笔总表」条目。没有写进「伏笔」台账——"
            "拾墨的伏笔台账要求埋点摘录能在正文段落里原句反查到，而正文还没写；等第 1–3 章写完正文后，"
            "请在「伏笔」面板按伏笔总表逐条登记（FB-001 志愿未填 / FB-002 她察觉他变了 / FB-003 六年从未说出口 / "
            "FB-004 她出门要借口 / FB-005 她开始躲他）。\n"
            "- 风格：「风格」里已导入旧禁用词表（含《重生2003》年代词汇闸），目标句长 19.5 字、对话占比 37.5%。\n"
            "- 素材：创作定位卡、核心循环与故事引擎、世界观/设定库模板、分卷大纲模板、黄金三章说明。"
        ),
    )
    bible_lines = read_lines(legacy_book / "00_定位" / "作品圣经.md")
    memo_repo.create(
        root,
        "写作前必答五问（旧系统）",
        section(bible_lines, 2174, len(bible_lines) + 1),
    )
    print("备忘录：2 条")

    # 10) 登记到书库
    if register:
        registry_path = default_project_registry_path()
        ProjectRegistry(registry_path).remember(root, owner_id)
        print(f"已登记到 {registry_path}（ownerId={owner_id}）")


def _existing_owner_id() -> str | None:
    """沿用本机已登记书库的 ownerId，保证导入样本出现在同一账号的书架上。"""

    registry = ProjectRegistry(default_project_registry_path())
    for _, owner in registry.load_entries():
        if owner:
            return owner
    return os.environ.get("SHIMO_OWNER_ID") or None


def reset_target_root(root: Path) -> None:
    """Delete only a verified sample project, never an arbitrary directory."""

    canonical = root.expanduser().resolve(strict=False)
    home = Path.home().resolve(strict=False)
    anchor = Path(canonical.anchor) if canonical.anchor else home
    protected = {anchor, home, REPO_ROOT}
    if canonical in protected or canonical in home.parents or canonical in anchor.parents:
        raise SystemExit(f"拒绝重置危险目录：{canonical}")
    try:
        config = ProjectRepository().load(canonical)
    except ConflictError as exc:
        raise SystemExit(f"目标目录不是本脚本生成的样本作品，拒绝删除：{canonical}") from exc
    if config.name != SAMPLE_PROJECT_NAME:
        raise SystemExit(f"目标目录不是本脚本生成的样本作品，拒绝删除：{canonical}")
    try:
        shutil.rmtree(canonical)
    except OSError as exc:
        raise SystemExit(f"删除样本目录失败，请关闭占用该目录的程序后重试：{canonical}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="导入《重生2003》演示样本到拾墨")
    parser.add_argument("--legacy-dir", default=os.environ.get("LEGACY_WRITING_SYSTEM", ""))
    parser.add_argument("--cards-dir", default=os.environ.get("LEGACY_CARDS_DIR", ""))
    parser.add_argument("--root", default="E:/拾墨示例/重生2003")
    parser.add_argument("--reset", action="store_true", help="目标目录已存在时先删除再重建")
    parser.add_argument("--no-register", action="store_true", help="只生成目录，不登记到本机书库")
    args = parser.parse_args()

    if not args.legacy_dir or not args.cards_dir:
        raise SystemExit("需要 --legacy-dir（旧系统目录）与 --cards-dir（黄金三章章节卡目录）")
    legacy_system = Path(args.legacy_dir).expanduser().resolve()
    legacy_book = legacy_system / "作品" / "重生2003"
    cards_dir = Path(args.cards_dir).expanduser().resolve()
    root = Path(args.root).expanduser().resolve()
    for required in (legacy_book / "00_定位" / "作品圣经.md", cards_dir / "第001章_章节卡.md"):
        if not required.is_file():
            raise SystemExit(f"找不到源文件：{required}")

    if root.exists() and any(root.iterdir()):
        if not args.reset:
            raise SystemExit(f"目标目录已存在：{root}；如需重建请加 --reset")
        reset_target_root(root)
    write_project(root, legacy_book, legacy_system, cards_dir, register=not args.no_register)
    print("导入完成。")


if __name__ == "__main__":
    main()