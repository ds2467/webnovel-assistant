"""Run the real search chain against a writer's own manuscript.

Covers the three T1-3 indicators that unit tests cannot settle:

1. latency: first query (cold index build) and steady-state P50/P95 on a
   ~400k-character library built from the same manuscript text;
2. If-Match: stale material hash must be rejected on update and delete;
3. rebuild parity: an explicit index rebuild and a deleted-.index.db recovery
   must return byte-identical results to the pre-rebuild run.

Usage:
    .venv/Scripts/python.exe scripts/bench_search_real_book.py \
        --manuscript "C:/path/to/book.txt"
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import statistics
import time

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.domain.text import body_hash, normalize_text, serialize_markdown, split_frontmatter
from app.storage.repositories import ChapterRepository

STARTUP_TOKEN = "bench-startup-token"
CSRF_TOKEN = "bench-csrf-token"
CONFIRMATION = "确认删除"
SCALE_TARGET_CHARS = 400_000
CHAPTER_TARGET_CHARS = 10_000


@dataclass
class Library:
    root: Path
    project_id: str
    headers: dict[str, str]
    chapter_count: int
    material_count: int
    characters: int


def build_client(registry: Path) -> TestClient:
    app = create_app(
        startup_token=STARTUP_TOKEN,
        csrf_token=CSRF_TOKEN,
        project_registry_path=registry,
    )
    return TestClient(app, base_url="http://127.0.0.1")


def open_project(client: TestClient, root: Path, name: str) -> tuple[str, dict[str, str]]:
    headers = {"Authorization": f"Bearer {STARTUP_TOKEN}", "X-CSRF-Token": CSRF_TOKEN}
    response = client.post(
        "/api/v1/projects", headers=headers, json={"root": str(root), "name": name, "platform": "番茄"}
    )
    response.raise_for_status()
    project_id = response.json()["data"]["projectId"]
    session = client.post(f"/api/v1/projects/{project_id}/sessions", headers=headers).json()["data"]
    return project_id, {**headers, "X-Page-Token": session["pageToken"]}


def authorize(client: TestClient, library: Library) -> None:
    """Re-issue a page token; the single-window app revokes tokens on project switch."""

    session = client.post(
        f"/api/v1/projects/{library.project_id}/sessions",
        headers={"Authorization": f"Bearer {STARTUP_TOKEN}", "X-CSRF-Token": CSRF_TOKEN},
    )
    session.raise_for_status()
    library.headers["X-Page-Token"] = session.json()["data"]["pageToken"]


def create_material(client: TestClient, project_id: str, headers: dict[str, str], title: str, body: str, tag: str) -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/materials",
        headers={**headers, "Idempotency-Key": f"bench-material-{tag}"},
        json={"title": title, "tags": [tag], "body": body},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def create_chapter(client: TestClient, project_id: str, headers: dict[str, str], title: str, volume: str, index: int) -> None:
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters",
        headers={**headers, "Idempotency-Key": f"bench-chapter-{index}"},
        json={"title": title, "volume": volume},
    )
    assert response.status_code == 201, response.text


def write_chapter_body(root: Path, relative_path: str, body: str) -> None:
    """Fill an API-created chapter file, keeping front matter authoritative."""

    path = root / relative_path
    document = split_frontmatter(path.read_text("utf-8"))
    metadata = dict(document.metadata)
    metadata["contentHash"] = body_hash(body)
    metadata["wordCount"] = len(normalize_text(body))
    metadata["updatedAt"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    path.write_text(serialize_markdown(metadata, body), encoding="utf-8")


def split_paragraphs(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def chunk_text(paragraphs: list[str], target: int) -> list[str]:
    """Greedily pack paragraphs into chunks of roughly `target` characters."""

    chunks: list[str] = []
    buffer: list[str] = []
    size = 0
    for paragraph in paragraphs:
        buffer.append(paragraph)
        size += len(paragraph)
        if size >= target:
            chunks.append("\n\n".join(buffer))
            buffer, size = [], 0
    if buffer:
        chunks.append("\n\n".join(buffer))
    return chunks


def build_library(client: TestClient, root: Path, name: str, materials: dict[str, str], chapters: list[str]) -> Library:
    root = root.resolve()
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    project_id, headers = open_project(client, root, name)
    for tag, (title, body) in materials.items():
        create_material(client, project_id, headers, title, body, tag)
    for index, body in enumerate(chapters, start=1):
        create_chapter(client, project_id, headers, f"第{index}章", "卷一", index)
    records = ChapterRepository().list(root)
    records.sort(key=lambda item: item.metadata.order)
    for record, body in zip(records, chapters):
        write_chapter_body(root, record.relative_path, body)
    characters = sum(len(normalize_text(body)) for body in chapters)
    return Library(root, project_id, headers, len(chapters), len(materials), characters)


def query(client: TestClient, library: Library, term: str, limit: int = 20) -> tuple[float, list[dict]]:
    started = time.perf_counter()
    response = client.get(
        f"/api/v1/projects/{library.project_id}/search",
        headers=library.headers,
        params={"query": term, "limit": limit},
    )
    elapsed = (time.perf_counter() - started) * 1000
    assert response.status_code == 200, response.text
    return elapsed, response.json()["data"]


def signature(results: list[dict]) -> list[tuple]:
    return [(item["resourceId"], item["kind"], round(float(item["score"]), 6), item["snippet"]) for item in results]


def measure(client: TestClient, library: Library, terms: list[str], rounds: int) -> dict:
    authorize(client, library)
    cold_ms, cold_hits = query(client, library, terms[0])
    samples: dict[str, list[float]] = {}
    hits: dict[str, int] = {}
    top_hits: dict[str, dict] = {}
    for term in terms:
        query(client, library, term)  # warmup, excluded from statistics
        durations = []
        for _ in range(rounds):
            elapsed, results = query(client, library, term)
            durations.append(elapsed)
            hits[term] = len(results)
            if results:
                first = results[0]
                top_hits[term] = {
                    "kind": first["kind"],
                    "title": first["title"],
                    "snippet": first["snippet"][:60],
                }
        samples[term] = durations
    all_samples = [value for values in samples.values() for value in values]
    all_samples.sort()
    p95_index = max(0, int(round(0.95 * (len(all_samples) - 1))))
    return {
        "coldFirstQueryMs": round(cold_ms, 1),
        "coldFirstQueryHits": len(cold_hits),
        "runs": len(all_samples),
        "p50Ms": round(statistics.median(all_samples), 1),
        "p95Ms": round(all_samples[p95_index], 1),
        "maxMs": round(max(all_samples), 1),
        "minMs": round(min(all_samples), 1),
        "hitCounts": hits,
        "perTermP50Ms": {
            term: round(statistics.median(values), 1) for term, values in samples.items()
        },
        "topHits": top_hits,
    }


def profile_phases(client: TestClient, library: Library, term: str, rounds: int = 5) -> dict:
    """Split one steady-state query into fingerprint sync and FTS match."""

    authorize(client, library)
    from uuid import UUID

    from app.storage.search_index import SearchIndex

    service = client.app.state.search_service
    context = client.app.state.project_service.context_for(
        UUID(library.project_id), library.headers["X-Page-Token"]
    )
    index = SearchIndex(context.root)
    sync_ms, fts_ms = [], []
    for _ in range(rounds):
        started = time.perf_counter()
        service._synchronize_with_recovery(context)
        after_sync = time.perf_counter()
        index.search(term, None, None, 20)
        after_fts = time.perf_counter()
        sync_ms.append((after_sync - started) * 1000)
        fts_ms.append((after_fts - after_sync) * 1000)
    return {
        "fingerprintSyncMs": round(statistics.median(sync_ms), 1),
        "ftsMatchMs": round(statistics.median(fts_ms), 1),
    }


def measure_after_edit(client: TestClient, library: Library, term: str) -> dict:
    """Time the first query after one external chapter edit, then a steady repeat."""

    authorize(client, library)
    query(client, library, term)
    records = sorted(
        ChapterRepository().list(library.root), key=lambda item: item.metadata.order
    )
    target = records[0]
    original = target.body
    probe = "青冥山新增段落"
    try:
        write_chapter_body(
            library.root, target.relative_path, f"{original}\n\n{probe}：{term}在雨夜出现。"
        )
        first_ms, _ = query(client, library, term)
        second_ms, _ = query(client, library, term)
        _, probe_hits = query(client, library, probe)
    finally:
        write_chapter_body(library.root, target.relative_path, original)
        query(client, library, term)
    return {
        "editedChapter": target.metadata.title,
        "firstQueryAfterEditMs": round(first_ms, 1),
        "secondQueryAfterEditMs": round(second_ms, 1),
        "editedChapterIndexed": any(
            item["resourceId"] == target.metadata.id for item in probe_hits
        ),
    }


def check_if_match(client: TestClient, library: Library) -> dict:
    authorize(client, library)
    created = create_material(
        client, library.project_id, library.headers, "If-Match 探针", "第一版正文，含关键词：陈先生。", "ifmatch"
    )
    material_id = created["material"]["id"]
    fresh_hash = created["material"]["fileHash"]
    base = f"/api/v1/projects/{library.project_id}/materials/{material_id}"

    ok_update = client.patch(
        base,
        headers={**library.headers, "If-Match": fresh_hash, "Idempotency-Key": "bench-update-ok"},
        json={"body": "第二版正文，追加：苏清竹。"},
    )
    new_hash = ok_update.json()["data"]["material"]["fileHash"] if ok_update.status_code == 200 else None
    stale_update = client.patch(
        base,
        headers={**library.headers, "If-Match": fresh_hash, "Idempotency-Key": "bench-update-stale"},
        json={"body": "陈旧编辑器覆盖尝试。"},
    )
    stale_delete = client.request(
        "DELETE",
        base,
        headers={**library.headers, "If-Match": fresh_hash, "Idempotency-Key": "bench-delete-stale"},
        json={"confirmation": CONFIRMATION},
    )
    ok_delete = client.request(
        "DELETE",
        base,
        headers={**library.headers, "If-Match": new_hash or "", "Idempotency-Key": "bench-delete-ok"},
        json={"confirmation": CONFIRMATION},
    )
    return {
        "updateWithFreshHash": ok_update.status_code,
        "updateBodyApplied": "苏清竹" in (ok_update.json()["data"]["material"]["body"] if ok_update.status_code == 200 else ""),
        "hashChangedAfterUpdate": bool(new_hash and new_hash != fresh_hash),
        "updateWithStaleHash": stale_update.status_code,
        "updateStaleErrorCode": stale_update.json().get("code"),
        "deleteWithStaleHash": stale_delete.status_code,
        "deleteStaleErrorCode": stale_delete.json().get("code"),
        "deleteWithFreshHash": ok_delete.status_code,
        "deleteWithoutConfirmation": client.request(
            "DELETE",
            base,
            headers={**library.headers, "If-Match": new_hash or "", "Idempotency-Key": "bench-delete-no-confirm"},
            json={"confirmation": "随便写"},
        ).status_code if ok_delete.status_code in (200, 409) else None,
    }


def check_rebuild_parity(client: TestClient, library: Library, terms: list[str]) -> dict:
    authorize(client, library)
    before = {term: signature(query(client, library, term)[1]) for term in terms}
    rebuild = client.post(
        f"/api/v1/projects/{library.project_id}/search/index-rebuilds",
        headers={**library.headers, "Idempotency-Key": "bench-rebuild"},
    )
    after_explicit = {term: signature(query(client, library, term)[1]) for term in terms}
    index_path = library.root / ".index.db"
    for suffix in ("", "-wal", "-shm"):
        Path(f"{index_path}{suffix}").unlink(missing_ok=True)
    after_recovery = {term: signature(query(client, library, term)[1]) for term in terms}
    return {
        "rebuildStatus": rebuild.status_code,
        "documentCount": rebuild.json()["data"]["documentCount"] if rebuild.status_code == 200 else None,
        "explicitRebuildMatches": before == after_explicit,
        "deletedIndexRecoveryMatches": before == after_recovery,
        "termsCompared": len(terms),
        "hitTotals": {term: len(before[term]) for term in terms},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manuscript", required=True, help="Path to the writer's own .txt manuscript")
    parser.add_argument("--workspace", default=".tmp-bench", help="Where scratch libraries are built")
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()

    manuscript = Path(args.manuscript)
    text = manuscript.read_text("utf-8")
    paragraphs = split_paragraphs(text)
    all_chunks = chunk_text(paragraphs, CHAPTER_TARGET_CHARS)

    real_chapters = all_chunks[:5]
    real_materials = {
        "book-profile": ("书稿原貌", text[:12_000]),
        "book-cast": ("人物与关系", text[12_000:24_000]),
        "book-plot": ("剧情与卷纲", text[24_000:]),
    }
    terms = ["林澈", "苏清竹", "陈先生", "腾讯", "茅台", "网管家", "投资", "校花"]

    workspace = Path(args.workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    client = build_client(workspace / "projects.json")

    real_library = build_library(client, workspace / "library-real", "真书基准", real_materials, real_chapters)
    real_metrics = measure(client, real_library, terms, args.rounds)

    scaled_chapters: list[str] = []
    total = 0
    cursor = 0
    while total < SCALE_TARGET_CHARS:
        chunk = all_chunks[cursor % len(all_chunks)]
        scaled_chapters.append(chunk)
        total += len(normalize_text(chunk))
        cursor += 1
    scaled_library = build_library(client, workspace / "library-scaled", "规模基准", {}, scaled_chapters)
    scaled_metrics = measure(client, scaled_library, terms, args.rounds)

    result = {
        "manuscript": str(manuscript),
        "manuscriptCharacters": len(normalize_text(text)),
        "terms": terms,
        "realLibrary": {
            "characters": real_library.characters,
            "chapters": real_library.chapter_count,
            "materials": real_library.material_count,
            "metrics": real_metrics,
        },
        "scaledLibrary": {
            "characters": scaled_library.characters,
            "chapters": scaled_library.chapter_count,
            "metrics": scaled_metrics,
        },
        "phaseBreakdown": {
            "real": profile_phases(client, real_library, terms[0]),
            "scaled": profile_phases(client, scaled_library, terms[0]),
        },
        "ifMatch": check_if_match(client, real_library),
        "rebuildParity": check_rebuild_parity(client, scaled_library, terms),
        "afterEdit": measure_after_edit(client, scaled_library, terms[0]),
    }
    output = workspace / "search-benchmark.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    warm = scaled_metrics
    print("=== 真书库 ===")
    print(f"字数 {real_library.characters} / 章 {real_library.chapter_count} / 素材 {real_library.material_count}")
    print(f"首次查询(含建索引) {real_metrics['coldFirstQueryMs']}ms；稳态 P50 {real_metrics['p50Ms']}ms P95 {real_metrics['p95Ms']}ms")
    print("=== 40 万字库 ===")
    print(f"字数 {scaled_library.characters} / 章 {scaled_library.chapter_count}")
    print(f"首次查询(含建索引) {warm['coldFirstQueryMs']}ms；稳态 P50 {warm['p50Ms']}ms P95 {warm['p95Ms']}ms max {warm['maxMs']}ms")
    print(f"命中数 {warm['hitCounts']}")
    print("=== If-Match ===")
    print(json.dumps(result["ifMatch"], ensure_ascii=False))
    print("=== 重建一致性 ===")
    print(json.dumps(result["rebuildParity"], ensure_ascii=False))
    print("=== 改一章后首查（增量同步） ===")
    print(json.dumps(result["afterEdit"], ensure_ascii=False))
    print(f"结果写入 {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
