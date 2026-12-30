"""Three-way merge for per-chapter sync (B3).

The merge is deliberately conservative: changes that touch disjoint base line
ranges merge automatically; any overlap (including inserting at the boundary of
a range the other side rewrote) is reported as a conflict so both versions can
be preserved as conflict copies instead of risking silent data loss.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import difflib

from app.contracts.chapter import ChapterMetadata
from app.domain.text import (
    body_hash,
    count_words,
    serialize_markdown,
    split_frontmatter,
)


#: Frontmatter fields recomputed from the merged body instead of merged by hand.
DERIVED_FIELDS = {"word_count", "content_hash", "updated_at", "last_applied_seq"}

FIELD_LABELS = {
    "id": "章节ID",
    "title": "标题",
    "volume": "卷",
    "order": "章序",
    "status": "状态",
    "characters": "人物",
    "pov": "视角",
    "location": "地点",
    "date_in_story": "故事时间",
    "foreshadow_ids": "伏笔",
    "ai_assisted_count": "辅助计数",
}

Change = tuple[int, int, list[str]]


@dataclass(frozen=True)
class MergeOutcome:
    """Merged Markdown when clean, otherwise ``markdown=None`` and a reason."""

    markdown: str | None
    conflicts: int
    detail: str


def three_way_merge_text(base: str, local: str, remote: str) -> tuple[str | None, int]:
    """Merge two line-level changes against a common base.

    Returns ``(merged_text, 0)`` when the changes do not overlap, else
    ``(None, conflict_count)``.
    """

    if local == remote:
        return local, 0
    if local == base:
        return remote, 0
    if remote == base:
        return local, 0
    base_lines = base.splitlines(keepends=True)
    local_lines = local.splitlines(keepends=True)
    remote_lines = remote.splitlines(keepends=True)
    local_changes = _changes(base_lines, local_lines)
    remote_changes = _changes(base_lines, remote_lines)
    skipped_remote: set[int] = set()
    conflicts = 0
    for left in local_changes:
        for index, right in enumerate(remote_changes):
            if _identical_insertions(left, right):
                skipped_remote.add(index)
                continue
            if _overlaps(left, right):
                conflicts += 1
    if conflicts:
        return None, conflicts
    merged = _apply_changes(
        base_lines,
        local_changes,
        [change for index, change in enumerate(remote_changes) if index not in skipped_remote],
    )
    if merged is None:
        return None, 1
    return merged, 0


def merge_chapters(
    base_markdown: str,
    local_markdown: str,
    remote_markdown: str,
    *,
    chapter_id: str = "",
) -> MergeOutcome:
    """Three-way merge of full chapter Markdown (frontmatter + body)."""

    try:
        base_doc = split_frontmatter(base_markdown)
        local_doc = split_frontmatter(local_markdown)
        remote_doc = split_frontmatter(remote_markdown)
        base_meta = ChapterMetadata.model_validate(base_doc.metadata)
        local_meta = ChapterMetadata.model_validate(local_doc.metadata)
        remote_meta = ChapterMetadata.model_validate(remote_doc.metadata)
    except ValueError:
        return MergeOutcome(None, 1, "章节结构无效，无法自动合并")
    if chapter_id and any(
        meta.id != chapter_id for meta in (base_meta, local_meta, remote_meta)
    ):
        return MergeOutcome(None, 1, "章节 ID 不一致，无法自动合并")

    metadata_conflicts: list[str] = []
    merged_fields: dict[str, object] = {}
    for name in ChapterMetadata.model_fields:
        if name in DERIVED_FIELDS:
            continue
        base_value = getattr(base_meta, name)
        local_value = getattr(local_meta, name)
        remote_value = getattr(remote_meta, name)
        if local_value == remote_value:
            merged_fields[name] = local_value
        elif local_value == base_value:
            merged_fields[name] = remote_value
        elif remote_value == base_value:
            merged_fields[name] = local_value
        else:
            metadata_conflicts.append(name)

    merged_body, body_conflicts = three_way_merge_text(
        base_doc.body, local_doc.body, remote_doc.body
    )
    reasons: list[str] = []
    if metadata_conflicts:
        labels = "、".join(
            FIELD_LABELS.get(name, name) for name in metadata_conflicts
        )
        reasons.append(f"章节属性冲突：{labels}")
    if body_conflicts or merged_body is None:
        reasons.append("正文在相同段落被两侧修改")
    if reasons:
        return MergeOutcome(
            None, max(1, body_conflicts + len(metadata_conflicts)), "；".join(reasons)
        )

    shared = local_meta.model_copy(
        update={
            **merged_fields,
            "word_count": count_words(merged_body or ""),
            "content_hash": body_hash(merged_body or ""),
            "updated_at": datetime.now(timezone.utc),
            "last_applied_seq": local_meta.last_applied_seq,
        }
    )
    markdown = serialize_markdown(
        shared.model_dump(mode="json", by_alias=True), merged_body or ""
    )
    adopted_from_remote = [
        FIELD_LABELS.get(name, name)
        for name, value in merged_fields.items()
        if getattr(local_meta, name) != value
    ]
    detail = "双方修改已自动合并"
    if adopted_from_remote:
        detail += f"（采用云端属性：{'、'.join(adopted_from_remote)}）"
    return MergeOutcome(markdown, 0, detail)


def _changes(base_lines: list[str], variant_lines: list[str]) -> list[Change]:
    matcher = difflib.SequenceMatcher(None, base_lines, variant_lines, autojunk=False)
    changes: list[Change] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        changes.append((i1, i2, variant_lines[j1:j2]))
    return changes


def _identical_insertions(left: Change, right: Change) -> bool:
    left_start, left_end, left_text = left
    right_start, right_end, right_text = right
    return (
        left_start == left_end == right_start == right_end and left_text == right_text
    )


def _overlaps(left: Change, right: Change) -> bool:
    left_start, left_end, _ = left
    right_start, right_end, _ = right
    if left_start == left_end and right_start == right_end:
        return left_start == right_start
    if left_start == left_end:
        # An insertion touching either edge of the other side's rewrite is
        # treated as conflicting so ordering never silently drops text.
        return right_start <= left_start <= right_end
    if right_start == right_end:
        return left_start <= right_start <= left_end
    return left_start < right_end and right_start < left_end


def _apply_changes(
    base_lines: list[str], left: list[Change], right: list[Change]
) -> str | None:
    changes = sorted([*left, *right], key=lambda change: (change[0], change[1]))
    output: list[str] = []
    cursor = 0
    for start, end, replacement in changes:
        if start < cursor:
            return None
        output.extend(base_lines[cursor:start])
        output.extend(replacement)
        cursor = end
    output.extend(base_lines[cursor:])
    return "".join(output)
