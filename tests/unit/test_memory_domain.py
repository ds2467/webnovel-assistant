"""Unit tests for memory 2.0 extraction parsing, local vectors and hybrid recall."""

import json
import math
from pathlib import Path

import pytest

from app.domain.embeddings import EMBEDDING_DIMS, cosine, embed_text
from app.domain.memory import (
    build_extraction_messages,
    fit_planted_excerpt,
    item_signature,
    parse_extraction,
)
from app.domain.search import SearchDocument
from app.storage.search_index import SearchIndex


def test_extraction_prompt_is_bounded_and_lists_open_foreshadows():
    body = "雨下了一夜。" * 2000
    messages = build_extraction_messages(
        chapter_title="青铜钥匙",
        chapter_number=3,
        chapter_body=body,
        characters=["林岚", "苏晚"],
        open_foreshadows=[{"id": "f-aaaaaaaaaaaa", "type": "信物", "excerpt": "旧怀表"}],
    )
    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert "第 3 章《青铜钥匙》" in user
    assert "林岚、苏晚" in user
    assert "f-aaaaaaaaaaaa｜信物｜旧怀表" in user
    # Input is clipped so single-chapter extraction cost stays capped.
    assert len(user) < 7000
    assert "只输出 JSON" in messages[0]["content"]


def test_parse_extraction_tolerates_fences_and_skips_malformed_items():
    raw = "```json\n" + json.dumps({
        "characters": [
            {"name": "林岚", "state": "左臂受伤", "evidence": "左臂缠着绷带"},
            {"name": "", "state": "无名字"},
            "not-an-object",
            {"name": "苏晚", "state": ""},
        ],
        "relationships": [
            {"source": "林岚", "target": "苏晚", "change": "托付怀表"},
            {"source": "林岚", "target": "林岚", "change": "自己对自己"},
        ],
        "foreshadows": [
            {"action": "埋下", "type": "信物", "subject": "青铜钥匙", "change": "首次提及"},
            {"action": "resolve", "type": "身世", "change": "没有目标编号"},
            {"action": "advance", "type": "仇怨", "change": "推进已有伏笔",
             "targetId": "f-bbbbbbbbbbbb"},
            {"action": "plant", "change": ""},
        ],
    }, ensure_ascii=False) + "\n```"
    draft = parse_extraction(raw, open_foreshadow_ids={"f-bbbbbbbbbbbb"})
    assert [(c.name, c.state) for c in draft.characters] == [("林岚", "左臂受伤")]
    assert [(r.source, r.target) for r in draft.relationships] == [("林岚", "苏晚")]
    assert [f.action for f in draft.foreshadows] == ["plant", "plant", "advance"]
    # advance/resolve without a valid open id degrade to plant so confirm never
    # points at a non-existent ledger row.
    assert draft.foreshadows[1].target_id == ""
    assert draft.foreshadows[2].target_id == "f-bbbbbbbbbbbb"
    assert draft.foreshadows[0].type == "信物"


def test_parse_extraction_rejects_non_json_and_non_object_output():
    with pytest.raises(ValueError):
        parse_extraction("这不是 JSON")
    with pytest.raises(ValueError):
        parse_extraction("[1, 2, 3]")


def test_fit_planted_excerpt_returns_verbatim_paragraph_substring():
    body = "第一段没有线索。\n\n林岚把青铜钥匙藏进袖口，没有回头。\n\n第三段收尾。"
    assert fit_planted_excerpt(body, "青铜钥匙藏进袖口") == "青铜钥匙藏进袖口"
    # Evidence absent from the chapter falls back to the paragraph naming the subject.
    assert fit_planted_excerpt(body, "完全不在正文里的一句话", "青铜钥匙") == (
        "林岚把青铜钥匙藏进袖口，没有回头。"
    )
    assert fit_planted_excerpt(body, "", "不存在的人") == "第一段没有线索。"
    assert fit_planted_excerpt("", "任意", "任意") == ""


def test_item_signature_ignores_case_and_whitespace():
    first = item_signature("character_state", " 林岚 ", "", "change", "左臂受伤")
    second = item_signature("character_state", "林岚", "", "change", "  左臂受伤 ")
    assert first == second
    assert first != item_signature("relationship", "林岚", "", "change", "左臂受伤")


def test_local_embedding_is_deterministic_normalised_and_similarity_ranked():
    first = embed_text("雾都的蒸汽管道下藏着青铜钥匙")
    again = embed_text("雾都的蒸汽管道下藏着青铜钥匙")
    assert first == again
    assert len(first) == EMBEDDING_DIMS
    assert math.isclose(sum(v * v for v in first), 1.0, rel_tol=1e-6)

    related = embed_text("雾都蒸汽管道里的青铜钥匙")
    unrelated = embed_text("山门剑法口诀与内功心法")
    assert cosine(first, related) > cosine(first, unrelated)
    assert embed_text("") == [0.0] * EMBEDDING_DIMS


def test_hybrid_search_fuses_fts_and_vectors_and_survives_rebuild(tmp_path: Path):
    def doc(key: str, title: str, body: str) -> SearchDocument:
        return SearchDocument(
            key=key, kind="memory", resource_id=key.split(":", 1)[1],
            title=title, volume="", content_hash=f"hash-{key}", body=body,
        )

    documents = [
        doc("memory:mem-1", "人物状态·林岚", "左臂受伤，守住青铜钥匙"),
        doc("memory:mem-2", "关系·苏晚", "与林岚决裂，独自离开雾都"),
        doc("memory:mem-3", "伏笔变化·山门", "山门法诀失传多年"),
    ]
    index = SearchIndex(tmp_path)
    index.synchronize(documents)

    hits = index.hybrid_search("青铜钥匙", None, None, 5)
    assert hits and hits[0].document.key == "memory:mem-1"
    assert hits[0].lexical_score > 0
    assert hits[0].vector_score > 0
    assert hits[0].score == round(
        0.5 * hits[0].lexical_score + 0.5 * hits[0].vector_score, 6
    )
    assert all(hit.document.key != "memory:mem-3" for hit in hits)

    # Vector-only phrasing without an FTS token match still recalls the doc.
    vector_only = index.hybrid_search("钥匙青铜", ("memory",), None, 5)
    assert vector_only[0].document.key == "memory:mem-1"

    rebuilt = SearchIndex(tmp_path)
    assert rebuilt.rebuild(documents) == 3
    assert [hit.document.key for hit in rebuilt.hybrid_search("青铜钥匙", None, None, 5)] == [
        hit.document.key for hit in hits
    ]
    # Removed documents also disappear from the vector table.
    rebuilt.synchronize(documents[:1])
    assert all(
        hit.document.key == "memory:mem-1"
        for hit in rebuilt.hybrid_search("青铜钥匙", None, None, 5)
    )
