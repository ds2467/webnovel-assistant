"""Memo storage and reference-material injection into AI context."""

from pathlib import Path

from fastapi.testclient import TestClient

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