"""P2-7/P2-9/P2-11 API: style imitation, recycle bin, builtin prompts restored."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_rail_actions_api import write_body


def configure_llm(client: TestClient, tmp_path: Path, text: str, captured: list | None = None):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 40},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.style_profile_service._gateway = gateway
    client.app.state.rewrite_service._gateway = gateway
    return gateway


def test_style_imitation_extract_save_delete_and_rewrite_style(
    client: TestClient, auth_headers, tmp_path: Path
):
    model_text = json.dumps({
        "summary": "短句冷峻，留白多",
        "narrative": "第三人称限知",
        "sentences": "短句为主，长短交错",
        "diction": "冷硬克制",
        "dialogue": "对白简短含蓄",
        "atmosphere": "雨夜潮湿",
        "techniques": ["环境映衬"],
        "avoid": ["煽情"],
    }, ensure_ascii=False)
    captured: list = []
    configure_llm(client, tmp_path, model_text, captured)
    project, headers = open_project(client, auth_headers, tmp_path / "作品文风")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-style")
    write_body(client, headers, pid, chapter, "雨夜，怀表滴答。他没有回头。", "style")

    view = client.get(f"/api/v1/projects/{pid}/style-profile", headers=headers).json()["data"]
    assert [item["label"] for item in view["presets"]] == ["古风", "都市", "悬疑"]

    refused = client.post(
        f"/api/v1/projects/{pid}/style-profile/imitations/extract",
        headers={**headers, "Idempotency-Key": "si-no-consent"},
        json={"label": "冷峻短句", "text": "参考原文不应落盘-UNIQUE", "consentSendContext": False},
    )
    assert refused.status_code == 422, refused.text

    extracted = client.post(
        f"/api/v1/projects/{pid}/style-profile/imitations/extract",
        headers={**headers, "Idempotency-Key": "si-extract-1"},
        json={"label": "冷峻短句", "text": "参考原文不应落盘-UNIQUE", "consentSendContext": True},
    )
    assert extracted.status_code == 200, extracted.text
    draft = extracted.json()["data"]["draft"]
    assert draft["label"] == "冷峻短句" and draft["summary"] == "短句冷峻，留白多"
    assert len(draft["sourceHash"]) == 64
    style_file = tmp_path / "作品文风" / "12-索引" / "风格档案.json"
    assert not style_file.exists()  # extraction alone never writes the profile

    saved = client.post(
        f"/api/v1/projects/{pid}/style-profile/imitations",
        headers={**headers, "Idempotency-Key": "si-save-1"},
        json=draft,
    )
    assert saved.status_code == 201, saved.text
    imitations = saved.json()["data"]["document"]["imitations"]
    assert len(imitations) == 1
    imitation_id = next(iter(imitations))
    assert imitation_id.startswith("si-") and imitations[imitation_id]["label"] == "冷峻短句"
    stored_text = style_file.read_text("utf-8")
    assert "参考原文不应落盘-UNIQUE" not in stored_text

    # P2-7: rewrite with a builtin preset and with the saved reference style.
    preset = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "rw-style-preset"},
        json={"chapterId": chapter["id"], "action": "style", "selection": "怀表滴答。",
              "instruction": "", "consentSendContext": True, "styleTarget": "preset:ancient"},
    )
    assert preset.status_code == 200, preset.text
    assert preset.json()["data"]["action"] == "style"
    assert "古风" in preset.json()["data"]["note"]
    assert "古典" in captured[-1]["messages"][0]["content"] or "半文半白" in captured[-1]["messages"][1]["content"]

    imitation = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "rw-style-imitation"},
        json={"chapterId": chapter["id"], "action": "style", "selection": "怀表滴答。",
              "instruction": "", "consentSendContext": True,
              "styleTarget": f"imitation:{imitation_id}"},
    )
    assert imitation.status_code == 200, imitation.text
    assert "冷峻短句" in imitation.json()["data"]["note"]
    assert "短句冷峻" in captured[-1]["messages"][-1]["content"]

    missing_target = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "rw-style-missing"},
        json={"chapterId": chapter["id"], "action": "style", "selection": "怀表滴答。",
              "instruction": "", "consentSendContext": True},
    )
    assert missing_target.status_code in (400, 422), missing_target.text

    bad_confirm = client.request(
        "DELETE", f"/api/v1/projects/{pid}/style-profile/imitations/{imitation_id}",
        headers={**headers, "Idempotency-Key": "si-del-bad"}, json={"confirmation": "删"},
    )
    assert bad_confirm.status_code == 422, bad_confirm.text
    deleted = client.request(
        "DELETE", f"/api/v1/projects/{pid}/style-profile/imitations/{imitation_id}",
        headers={**headers, "Idempotency-Key": "si-del-ok"}, json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["document"]["imitations"] == {}


def test_trash_chapter_restore_and_permanent_delete(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品回收")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-trash")
    body = "这一章之后要从回收站恢复。"
    write_body(client, headers, pid, chapter, body, "trash")
    current = client.get(f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers).json()["data"]

    deleted = client.request(
        "DELETE", f"/api/v1/projects/{pid}/chapters/{chapter['id']}",
        headers={**headers, "Idempotency-Key": "tr-del-1", "If-Match": current["fileHash"]},
        json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 200, deleted.text
    entry = deleted.json()["data"]
    assert entry["kind"] == "chapter" and entry["chapterId"] == chapter["id"]
    assert entry["title"] == chapter["title"] and entry["projectName"] == project["name"]

    listed = client.get("/api/v1/trash", headers=headers).json()["data"]
    assert [item["trashId"] for item in listed] == [entry["trashId"]]
    assert client.get(
        f"/api/v1/projects/{pid}/chapters", headers=headers
    ).json()["data"] == []

    restored = client.post(f"/api/v1/trash/{entry['trashId']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    result = restored.json()["data"]
    assert result["kind"] == "chapter" and result["chapterId"] == chapter["id"]
    revived = client.get(f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers)
    assert revived.status_code == 200, revived.text
    assert revived.json()["data"]["body"] == body
    assert client.get("/api/v1/trash", headers=headers).json()["data"] == []

    again = client.request(
        "DELETE", f"/api/v1/projects/{pid}/chapters/{chapter['id']}",
        headers={**headers, "Idempotency-Key": "tr-del-2", "If-Match": revived.json()["data"]["fileHash"]},
        json={"confirmation": "确认删除"},
    )
    second = again.json()["data"]
    wrong = client.request(
        "DELETE", f"/api/v1/trash/{second['trashId']}",
        headers=headers, json={"confirmation": "不对"},
    )
    assert wrong.status_code == 422, wrong.text
    purged = client.request(
        "DELETE", f"/api/v1/trash/{second['trashId']}",
        headers=headers, json={"confirmation": "确认彻底删除"},
    )
    assert purged.status_code == 204, purged.text
    assert client.get("/api/v1/trash", headers=headers).json()["data"] == []


def test_trash_restore_rejects_escaping_chapter_path(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "回收路径校验")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-trash-path")
    write_body(client, headers, pid, chapter, "正文。", "trash-path")
    current = client.get(f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers).json()["data"]
    entry = client.request(
        "DELETE", f"/api/v1/projects/{pid}/chapters/{chapter['id']}",
        headers={**headers, "Idempotency-Key": "tr-path-del", "If-Match": current["fileHash"]},
        json={"confirmation": "确认删除"},
    ).json()["data"]

    store = client.app.state.trash_store
    payload_path = store.payload_dir(entry["trashId"]) / "chapter.json"
    payload = json.loads(payload_path.read_text("utf-8"))
    original = payload["relativePath"]
    payload["relativePath"] = "../逃逸章节.md"
    payload_path.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")

    blocked = client.post(f"/api/v1/trash/{entry['trashId']}/restore", headers=headers)
    assert blocked.status_code == 409, blocked.text
    assert not (tmp_path / "逃逸章节.md").exists()
    assert len(client.get("/api/v1/trash", headers=headers).json()["data"]) == 1

    payload["relativePath"] = original
    payload_path.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
    restored = client.post(f"/api/v1/trash/{entry['trashId']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text


def test_move_directory_cross_volume_fallback_preserves_files(
    client: TestClient, tmp_path: Path, monkeypatch
):
    import os
    import shutil
    from app.storage.trash import TrashStore

    source = tmp_path / "跨卷源"
    source.mkdir()
    (source / "project.json").write_text('{"name":"跨卷"}\n', "utf-8")
    (source / "正文.md").write_text("完整正文", "utf-8")
    target = tmp_path / "目标" / "project"
    store = TrashStore(tmp_path / "app")
    real_rename = os.rename
    calls = {"count": 0}

    def fail_first_rename(src, dst):
        calls["count"] += 1
        if calls["count"] == 1:
            raise OSError("simulated cross-volume rename")
        return real_rename(src, dst)

    monkeypatch.setattr(os, "rename", fail_first_rename)
    store.move_directory(source, target)
    assert not source.exists()
    assert (target / "project.json").is_file()
    assert (target / "正文.md").read_text("utf-8") == "完整正文"


def test_trash_project_restore_and_permanent_delete(
    client: TestClient, auth_headers, tmp_path: Path
):
    root = tmp_path / "旧梦回收"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]

    deleted = client.request(
        "DELETE", f"/api/v1/projects/{pid}", headers=headers,
        json={"confirmation": "确认删除", "deleteFiles": True, "confirmName": project["name"]},
    )
    assert deleted.status_code == 204, deleted.text
    assert not root.exists()
    entries = client.get("/api/v1/trash", headers=headers).json()["data"]
    assert len(entries) == 1 and entries[0]["kind"] == "project"
    trash_id = entries[0]["trashId"]

    restored = client.post(f"/api/v1/trash/{trash_id}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["data"]["kind"] == "project"
    assert (root / "project.json").is_file()
    projects = client.get("/api/v1/projects", headers=headers).json()["data"]
    assert [item["projectId"] for item in projects] == [pid]

    deleted_again = client.request(
        "DELETE", f"/api/v1/projects/{pid}", headers=headers,
        json={"confirmation": "确认删除", "deleteFiles": True, "confirmName": project["name"]},
    )
    assert deleted_again.status_code == 204, deleted_again.text
    second = client.get("/api/v1/trash", headers=headers).json()["data"][0]
    purged = client.request(
        "DELETE", f"/api/v1/trash/{second['trashId']}",
        headers=headers, json={"confirmation": "确认彻底删除"},
    )
    assert purged.status_code == 204, purged.text
    assert client.get("/api/v1/trash", headers=headers).json()["data"] == []
    assert not root.exists()


def test_builtin_prompts_seed_and_restore_without_overwriting_edits(
    client: TestClient, auth_headers
):
    initial = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    expected_count = len(initial)
    builtin_items = [item for item in initial if item["builtin"]]
    pack_items = [item for item in initial if not item["builtin"]]
    assert len(builtin_items) == 19 and len(pack_items) > 0 and expected_count == len(builtin_items) + len(pack_items)
    first, second = builtin_items[0], builtin_items[1]

    edited = client.put(
        f"/api/v1/library/prompts/{first['id']}", headers=auth_headers,
        json={"title": "我改过的标题", "category": first["category"], "content": first["content"]},
    )
    assert edited.status_code == 200, edited.text
    deleted = client.request(
        "DELETE", f"/api/v1/library/prompts/{second['id']}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 204, deleted.text
    assert len(client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]) == expected_count - 1

    restored = client.post("/api/v1/library/prompts/builtin", headers=auth_headers)
    assert restored.status_code == 200, restored.text
    items = restored.json()["data"]
    by_id = {item["id"]: item for item in items}
    assert len(items) == expected_count and second["id"] in by_id
    assert by_id[first["id"]]["title"] == "我改过的标题"  # user edits are preserved

    # Once prompts.json exists, even an empty user list is not reseeded automatically.
    for item in list(items):
        client.request(
            "DELETE", f"/api/v1/library/prompts/{item['id']}",
            headers=auth_headers, json={"confirmation": "确认删除"},
        )
    assert client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"] == []