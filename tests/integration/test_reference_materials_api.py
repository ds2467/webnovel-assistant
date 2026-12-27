"""Memo storage and reference-material injection into AI context."""

from pathlib import Path

import json
import pytest
from fastapi.testclient import TestClient

from app.storage.atomic import AtomicFileWriter
from app.storage.memo_repository import MEMO_PATH, MEMO_STORE_PATH

from tests.integration.test_chapters_api import create_chapter, open_project


def test_memo_put_get_and_optimistic_conflict(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "备忘录测试")
    pid = project["projectId"]

    initial = client.get(f"/api/v1/projects/{pid}/memo", headers=headers)
    assert initial.status_code == 200, initial.text
    assert initial.json()["data"]["content"] == ""
    stale_hash = initial.json()["data"]["sourceHash"]

    saved = client.put(
        f"/api/v1/projects/{pid}/memo",
        headers=headers,
        json={"content": "本章别让女二暴露身份", "sourceHash": stale_hash},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["content"] == "本章别让女二暴露身份"
    fresh_hash = saved.json()["data"]["sourceHash"]
    assert fresh_hash != stale_hash

    again = client.get(f"/api/v1/projects/{pid}/memo", headers=headers)
    assert again.json()["data"] == {"content": "本章别让女二暴露身份", "sourceHash": fresh_hash}

    # A second window still holding the old hash must not overwrite silently.
    conflict = client.put(
        f"/api/v1/projects/{pid}/memo",
        headers=headers,
        json={"content": "旧窗口内容", "sourceHash": stale_hash},
    )
    assert conflict.status_code == 409, conflict.text
    assert client.get(f"/api/v1/projects/{pid}/memo", headers=headers).json()["data"]["content"] == (
        "本章别让女二暴露身份"
    )


def test_memo_legacy_write_failure_rolls_back_json_store(
    client: TestClient, auth_headers, tmp_path: Path, monkeypatch
):
    root = tmp_path / "备忘录事务"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    saved = client.put(
        f"/api/v1/projects/{pid}/memo",
        headers=headers,
        json={"content": "旧内容"},
    )
    assert saved.status_code == 200, saved.text
    original_write = AtomicFileWriter.write_text
    legacy_path = root / MEMO_PATH

    def fail_legacy_update(self, path, content, *args):
        if Path(path) == legacy_path and content == "新内容":
            raise OSError("simulated legacy memo failure")
        return original_write(self, path, content, *args)

    monkeypatch.setattr(AtomicFileWriter, "write_text", fail_legacy_update)
    with pytest.raises(OSError, match="legacy memo failure"):
        client.put(
            f"/api/v1/projects/{pid}/memo",
            headers=headers,
            json={"content": "新内容"},
        )

    stored = json.loads((root / MEMO_STORE_PATH).read_text("utf-8"))
    assert stored["items"][0]["content"] == "旧内容"
    assert legacy_path.read_text("utf-8") == "旧内容"


def test_ai_context_carries_memo_character_library_and_glossary(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "上下文测试")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)

    char = client.post(
        f"/api/v1/projects/{pid}/bible/entries",
        headers={**headers, "Idempotency-Key": "ref-char-1"},
        json={"type": "character", "name": "沈砚", "body": "冷静的捕快，左手有旧伤"},
    )
    assert char.status_code == 201, char.text
    glossary = client.post(
        f"/api/v1/projects/{pid}/bible/entries",
        headers={**headers, "Idempotency-Key": "ref-glossary-1"},
        json={"type": "worldview", "name": "雾都", "body": "终年多雾，入夜后锁城"},
    )
    assert glossary.status_code == 201, glossary.text
    memo = client.put(
        f"/api/v1/projects/{pid}/memo",
        headers=headers,
        json={"content": "本章必须让主角发现玉佩缺口"},
    )
    assert memo.status_code == 200, memo.text

    preview = client.get(
        f"/api/v1/projects/{pid}/draft/context-preview",
        headers=headers,
        params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    blocks = {item["key"]: item["text"] for item in preview.json()["data"]["blocks"]}
    assert "本章必须让主角发现玉佩缺口" in blocks["memo"]
    assert "冷静的捕快，左手有旧伤" in blocks["character_library"]
    assert "终年多雾，入夜后锁城" in blocks["glossary"]
    assert "沈砚" in blocks["character_library"]
    assert "雾都" in blocks["glossary"]


def test_memos_multi_crud_and_all_injected_into_ai_context(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "多备忘录测试")
    pid = project["projectId"]

    listing = client.get(f"/api/v1/projects/{pid}/memos", headers=headers)
    assert listing.status_code == 200, listing.text
    data = listing.json()["data"]
    assert len(data["items"]) == 1
    first_id = data["items"][0]["id"]
    stale_hash = data["sourceHash"]

    saved = client.put(
        f"/api/v1/projects/{pid}/memos/{first_id}",
        headers=headers,
        json={"title": "主线提醒", "content": "玉佩有缺口", "sourceHash": stale_hash},
    )
    assert saved.status_code == 200, saved.text
    first = saved.json()["data"]
    assert first["items"][0]["title"] == "主线提醒"
    hash_after_first = first["sourceHash"]

    created = client.post(
        f"/api/v1/projects/{pid}/memos",
        headers=headers,
        json={"title": "人物禁忌", "content": "女二不能提前暴露", "sourceHash": hash_after_first},
    )
    assert created.status_code == 200, created.text
    second_doc = created.json()["data"]
    assert [item["title"] for item in second_doc["items"]] == ["主线提醒", "人物禁忌"]
    second_id = second_doc["items"][1]["id"]

    conflict = client.put(
        f"/api/v1/projects/{pid}/memos/{second_id}",
        headers=headers,
        json={"title": "过期写入", "content": "旧内容", "sourceHash": hash_after_first},
    )
    assert conflict.status_code == 409, conflict.text

    aggregate = client.get(f"/api/v1/projects/{pid}/memo", headers=headers).json()["data"]
    assert "【主线提醒】" in aggregate["content"]
    assert "玉佩有缺口" in aggregate["content"]
    assert "【人物禁忌】" in aggregate["content"]
    assert "女二不能提前暴露" in aggregate["content"]

    chapter = create_chapter(client, headers, pid)
    preview = client.get(
        f"/api/v1/projects/{pid}/draft/context-preview",
        headers=headers,
        params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    memo_block = next(
        block["text"] for block in preview.json()["data"]["blocks"] if block["key"] == "memo"
    )
    assert "玉佩有缺口" in memo_block
    assert "女二不能提前暴露" in memo_block

    wrong_delete = client.request(
        "DELETE",
        f"/api/v1/projects/{pid}/memos/{second_id}",
        headers=headers,
        json={"confirmation": "删除", "sourceHash": second_doc["sourceHash"]},
    )
    assert wrong_delete.status_code == 422, wrong_delete.text

    deleted = client.request(
        "DELETE",
        f"/api/v1/projects/{pid}/memos/{second_id}",
        headers=headers,
        json={"confirmation": "确认删除", "sourceHash": second_doc["sourceHash"]},
    )
    assert deleted.status_code == 200, deleted.text
    after_delete = deleted.json()["data"]
    assert [item["id"] for item in after_delete["items"]] == [first_id]

    last_delete = client.request(
        "DELETE",
        f"/api/v1/projects/{pid}/memos/{first_id}",
        headers=headers,
        json={"confirmation": "确认删除", "sourceHash": after_delete["sourceHash"]},
    )
    assert last_delete.status_code == 422, last_delete.text

    memo_dir = next(path for path in tmp_path.rglob("01-设定") if path.is_dir())
    assert (memo_dir / "备忘录.md").read_text("utf-8") == "玉佩有缺口"


def test_legacy_single_memo_markdown_is_migrated_into_list(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "旧备忘录迁移")
    pid = project["projectId"]
    memo_dir = next(path for path in tmp_path.rglob("01-设定") if path.is_dir())
    (memo_dir / "备忘录.md").write_text("旧版备忘录内容", encoding="utf-8")

    listing = client.get(f"/api/v1/projects/{pid}/memos", headers=headers)
    assert listing.status_code == 200, listing.text
    data = listing.json()["data"]
    assert len(data["items"]) == 1
    legacy = data["items"][0]
    assert legacy["title"] == "默认备忘录"
    assert legacy["content"] == "旧版备忘录内容"

    updated = client.put(
        f"/api/v1/projects/{pid}/memos/{legacy['id']}",
        headers=headers,
        json={"title": "迁移后备忘录", "content": "新内容", "sourceHash": data["sourceHash"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["items"][0]["content"] == "新内容"