"""Regression tests for the incremental search-cache synchronization contract."""

from pathlib import Path

from app.domain.search import SearchDocument
from app.storage.search_index import SearchIndex


def document(key: str, body: str, title: str = "第一章") -> SearchDocument:
    return SearchDocument(
        key=key,
        kind="chapter",
        resource_id=key.split(":", 1)[1],
        title=title,
        volume="卷一",
        content_hash=f"hash-{body}",
        body=body,
    )


def keys(index: SearchIndex, query: str) -> list[str]:
    return [hit.document.key for hit in index.search(query, None, None, 20)]


def test_repeated_synchronize_is_idempotent(tmp_path: Path):
    index = SearchIndex(tmp_path)
    documents = [document("chapter:c-1", "林澈在雾都醒来"), document("chapter:c-2", "苏清竹走进教室")]

    index.synchronize(documents)
    index.synchronize(documents)

    assert keys(index, "林澈") == ["chapter:c-1"]
    assert keys(index, "苏清竹") == ["chapter:c-2"]
    assert index.rebuild(documents) == 2


def test_synchronize_updates_only_changed_documents(tmp_path: Path):
    index = SearchIndex(tmp_path)
    index.synchronize([document("chapter:c-1", "林澈在雾都醒来"), document("chapter:c-2", "苏清竹走进教室")])

    index.synchronize([document("chapter:c-1", "林澈回到青冥山"), document("chapter:c-2", "苏清竹走进教室")])

    assert keys(index, "雾都") == []
    assert keys(index, "青冥山") == ["chapter:c-1"]
    assert keys(index, "苏清竹") == ["chapter:c-2"]


def test_synchronize_removes_stale_documents(tmp_path: Path):
    index = SearchIndex(tmp_path)
    index.synchronize([document("chapter:c-1", "林澈在雾都醒来"), document("chapter:c-2", "苏清竹走进教室")])

    index.synchronize([document("chapter:c-2", "苏清竹走进教室")])

    assert keys(index, "林澈") == []
    assert keys(index, "苏清竹") == ["chapter:c-2"]


def test_rebuild_matches_incremental_results(tmp_path: Path):
    index = SearchIndex(tmp_path)
    documents = [document("chapter:c-1", "林澈在雾都醒来"), document("chapter:c-2", "苏清竹走进教室")]
    index.synchronize(documents)
    before = [(hit.document.key, round(hit.score, 9)) for hit in index.search("林澈 苏清竹", None, None, 20)]

    assert index.rebuild(documents) == 2

    after = [(hit.document.key, round(hit.score, 9)) for hit in index.search("林澈 苏清竹", None, None, 20)]
    assert before == after


def test_sources_manifest_round_trip_and_incremental_removal(tmp_path: Path):
    from app.storage.search_index import SourceFingerprint

    index = SearchIndex(tmp_path)
    document_one = document("chapter:c-1", "林澈在雾都醒来")
    source = SourceFingerprint("05-正文/卷一/第01章.md", 100, 20, "chapter", ("chapter:c-1",))
    index.apply_changes([document_one], [], [source], [])

    stored = index.sources()
    assert stored["05-正文/卷一/第01章.md"] == source
    assert keys(index, "林澈") == ["chapter:c-1"]

    index.apply_changes([], ["chapter:c-1"], [], ["05-正文/卷一/第01章.md"])
    assert index.sources() == {}
    assert keys(index, "林澈") == []


def test_upsert_refreshes_indexed_title_when_only_metadata_changed(tmp_path: Path):
    index = SearchIndex(tmp_path)
    body = "林澈在雾都醒来"
    index.synchronize([document("chapter:c-1", body, title="第一章")])
    assert keys(index, "霜落") == []

    index.synchronize([document("chapter:c-1", body, title="霜落剑歌")])

    assert keys(index, "霜落") == ["chapter:c-1"]
    assert [hit.document.title for hit in index.search("林澈", None, None, 20)] == ["霜落剑歌"]


def test_replace_sources_discards_previous_manifest(tmp_path: Path):
    from app.storage.search_index import SourceFingerprint

    index = SearchIndex(tmp_path)
    index.apply_changes(
        [document("chapter:c-1", "林澈在雾都醒来")], [],
        [SourceFingerprint("旧路径.md", 1, 1, "chapter", ("chapter:c-1",))], [],
    )
    index.replace_sources(
        [SourceFingerprint("05-正文/卷一/第01章.md", 2, 2, "chapter", ("chapter:c-1",))]
    )
    assert list(index.sources()) == ["05-正文/卷一/第01章.md"]


def test_sources_manifest_round_trip_and_incremental_removal(tmp_path: Path):
    from app.storage.search_index import SourceFingerprint

    index = SearchIndex(tmp_path)
    document_one = document("chapter:c-1", "林澈在雾都醒来")
    source = SourceFingerprint("05-正文/卷一/第01章.md", 100, 20, "chapter", ("chapter:c-1",))
    index.apply_changes([document_one], [], [source], [])

    stored = index.sources()
    assert stored["05-正文/卷一/第01章.md"] == source
    assert keys(index, "林澈") == ["chapter:c-1"]

    index.apply_changes([], ["chapter:c-1"], [], ["05-正文/卷一/第01章.md"])
    assert index.sources() == {}
    assert keys(index, "林澈") == []


def test_upsert_refreshes_indexed_title_when_only_metadata_changed(tmp_path: Path):
    index = SearchIndex(tmp_path)
    body = "林澈在雾都醒来"
    index.synchronize([document("chapter:c-1", body, title="第一章")])
    assert keys(index, "霜落") == []

    index.synchronize([document("chapter:c-1", body, title="霜落剑歌")])

    assert keys(index, "霜落") == ["chapter:c-1"]
    assert [hit.document.title for hit in index.search("林澈", None, None, 20)] == ["霜落剑歌"]


def test_replace_sources_discards_previous_manifest(tmp_path: Path):
    from app.storage.search_index import SourceFingerprint

    index = SearchIndex(tmp_path)
    index.apply_changes(
        [document("chapter:c-1", "林澈在雾都醒来")], [],
        [SourceFingerprint("旧路径.md", 1, 1, "chapter", ("chapter:c-1",))], [],
    )
    index.replace_sources(
        [SourceFingerprint("05-正文/卷一/第01章.md", 2, 2, "chapter", ("chapter:c-1",))]
    )
    assert list(index.sources()) == ["05-正文/卷一/第01章.md"]
