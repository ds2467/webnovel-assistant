"""World emergence API: library sync, staged preview, adopt, rollback and resume."""

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import create_chapter, open_project


def make_gateway(client: TestClient, tmp_path: Path, handler):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))
    gateway = ModelGateway(
        store, transport=handler, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.emergence_service._gateway = gateway
    return gateway


def default_transport(captured: list[dict], fail_once_collision: bool = False):
    state = {"collision_calls": 0}

    def transport(url, headers, body, timeout):
        payload = json.loads(body.decode("utf-8"))
        captured.append(payload)
        system = payload["messages"][0]["content"]
        user = payload["messages"][1]["content"]
        if "【角色：" in user:
            name = re.search(r"【角色：([^】]+)】", user).group(1)
            content = json.dumps({
                "action": f"{name}按自己的打算出手",
                "hidden_motive": f"{name}的隐藏动因",
            }, ensure_ascii=False)
        elif "裁决者" in system:
            state["collision_calls"] += 1
            if fail_once_collision and state["collision_calls"] == 1:
                return 400, json.dumps({"error": "bad request"})
            content = json.dumps({
                "events": ["青皮头上门涨价", "陆沉拖延到月底"],
                "winners": ["青皮头"], "losers": ["陆沉"],
                "ledger_delta": [{
                    "op": "add", "subject": "陆沉", "counterparty": "夜市管理处",
                    "kind": "debt", "description": "管理费欠款", "amount": "八百", "chapter": 13,
                }],
            }, ensure_ascii=False)
        else:
            content = json.dumps({
                "title": "第13章 青皮头上门",
                "prose": "青皮头站在摊前，把涨价的话撂下。\n\n陆沉没有吭声。",
            }, ensure_ascii=False)
        return 200, json.dumps({
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50},
        }, ensure_ascii=False)

    return transport


def seed_characters(client, headers, pid):
    for index, payload in enumerate([
        {"type": "character", "name": "陆沉", "fields": {"定位": "主角 / 夜市摊主"}, "body": "隐忍"},
        {"type": "character", "name": "青皮头", "fields": {"定位": "对手 / 市场管理"}, "body": "强势"},
    ]):
        response = client.post(
            f"/api/v1/projects/{pid}/bible/entries",
            headers={**headers, "Idempotency-Key": f"emg-char-{index}"},
            json=payload,
        )
        assert response.status_code == 201, response.text
    sync = client.post(
        f"/api/v1/projects/{pid}/emergence/sync-characters",
        headers=headers, json={"expectedRevision": 0},
    )
    assert sync.status_code == 200, sync.text
    return sync.json()["data"]


def prepare_state(client, headers, pid):
    view = seed_characters(client, headers, pid)
    assert [c["name"] for c in view["characters"]] == ["陆沉", "青皮头"]
    assert view["libraryCharacters"][0]["role"] == "主角 / 夜市摊主"
    characters = []
    for item in view["characters"]:
        if item["name"] == "陆沉":
            characters.append({**item, "want": "保住摊位", "plan": "先忍着",
                               "secret": "母亲住院费还差一大截"})
        else:
            characters.append({**item, "want": "收齐管理费", "plan": "宣布涨价到八百",
                               "secret": "上头压了死指标"})
    updated = client.put(
        f"/api/v1/projects/{pid}/emergence/state", headers=headers,
        json={
            "expectedRevision": view["revision"],
            "characters": characters,
            "ledger": [{
                "subject": "陆沉", "counterparty": "夜市管理处", "kind": "holding",
                "description": "租下摊位", "amount": "每月三百", "chapter": 1,
            }],
        },
    )
    assert updated.status_code == 200, updated.text
    return updated.json()["data"]


def test_emergence_preview_adopt_and_candidate_dismiss_rolls_back_ledger(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "世界涌现")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    view = prepare_state(client, headers, pid)
    assert view["revision"] == 2
    assert view["ledger"][0]["entryId"].startswith("led-")

    captured: list[dict] = []
    make_gateway(client, tmp_path, default_transport(captured))

    denied = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-preview-no-consent"},
        json={"chapterId": chapter["id"], "hint": "", "consentSendContext": False,
              "expectedRevision": view["revision"]},
    )
    assert denied.status_code == 422, denied.text

    generated = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-preview-1"},
        json={"chapterId": chapter["id"], "hint": "节奏快一点", "consentSendContext": True,
              "expectedRevision": view["revision"]},
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    preview = data["pendingPreview"]
    assert preview["title"] == "第13章 青皮头上门"
    assert len(preview["actions"]) == 2
    assert preview["collision"]["events"]
    assert preview["ledgerAfter"][-1]["description"] == "管理费欠款"
    assert len(captured) == 4  # 2 independent actions + collision + prose
    # Stage 2 prompts must not leak another character's secret; collision/write never see hidden motives.
    action_prompts = [json.loads(json.dumps(item)) for item in captured[:2]]
    assert "母亲住院费还差一大截" in action_prompts[0]["messages"][1]["content"]
    assert "上头压了死指标" not in action_prompts[0]["messages"][1]["content"]
    assert "上头压了死指标" in action_prompts[1]["messages"][1]["content"]
    assert "母亲住院费还差一大截" not in action_prompts[1]["messages"][1]["content"]
    for later in captured[2:]:
        assert "隐藏动因" not in later["messages"][1]["content"]

    # Exact retry returns the same preview without calling the model again.
    retried = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-preview-1"},
        json={"chapterId": chapter["id"], "hint": "节奏快一点", "consentSendContext": True,
              "expectedRevision": view["revision"]},
    )
    assert retried.status_code == 200
    assert retried.json()["data"]["pendingPreview"]["previewId"] == preview["previewId"]
    assert len(captured) == 4

    adopted = client.post(
        f"/api/v1/projects/{pid}/emergence/adopt",
        headers={**headers, "Idempotency-Key": "emg-adopt-1"},
        json={"previewId": preview["previewId"], "expectedRevision": data["revision"],
              "confirmation": "采纳本章"},
    )
    assert adopted.status_code == 200, adopted.text
    adopted_data = adopted.json()["data"]
    candidate_id = adopted_data["candidate"]["candidateId"]
    assert adopted_data["candidate"]["text"].startswith("青皮头站在摊前")
    assert len(adopted_data["ledger"]) == 2
    assert adopted_data["ledger"][-1]["description"] == "管理费欠款"
    assert adopted_data["revision"] == data["revision"] + 1

    listed = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    )
    assert any(item["candidate"]["candidateId"] == candidate_id
               for item in listed.json()["data"])

    # Dismissing the linked candidate restores the ledger snapshot and marks the adoption rolled back.
    dismissed = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate_id}/dismissals",
        headers={**headers, "Idempotency-Key": "emg-dismiss-1"},
    )
    assert dismissed.status_code == 200, dismissed.text
    after = client.get(f"/api/v1/projects/{pid}/emergence", headers=headers).json()["data"]
    assert len(after["ledger"]) == 1
    assert after["ledger"][0]["description"] == "租下摊位"
    assert after["adoptions"][-1]["rolledBackAt"] is not None


def test_emergence_resume_after_collision_failure_reuses_actions(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "断点续跑")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    view = prepare_state(client, headers, pid)
    captured: list[dict] = []
    make_gateway(client, tmp_path, default_transport(captured, fail_once_collision=True))

    body = {"chapterId": chapter["id"], "hint": "", "consentSendContext": True,
            "expectedRevision": view["revision"]}
    failed = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-resume-1"}, json=body,
    )
    assert failed.status_code == 502, failed.text
    assert len(captured) == 3  # 2 actions + failed collision

    resumed = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-resume-1"}, json=body,
    )
    assert resumed.status_code == 200, resumed.text
    # No extra action calls: only collision + prose.
    assert len(captured) == 5
    assert resumed.json()["data"]["pendingPreview"]["actions"]


def test_sync_characters_refreshes_role_from_library_but_keeps_secrets(
    client: TestClient, auth_headers, tmp_path: Path
):
    root = tmp_path / "角色同步"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    view = seed_characters(client, headers, pid)
    character = {**view["characters"][0], "secret": "不能丢的秘密"}
    saved = client.put(
        f"/api/v1/projects/{pid}/emergence/state", headers=headers,
        json={"expectedRevision": view["revision"], "characters": [character], "ledger": []},
    ).json()["data"]
    bible_path = next(root.rglob("圣经.md"))
    bible_text = bible_path.read_text("utf-8")
    assert "主角 / 夜市摊主" in bible_text
    bible_path.write_text(
        bible_text.replace("主角 / 夜市摊主", "反派 / 幕后掌柜"), "utf-8"
    )
    synced = client.post(
        f"/api/v1/projects/{pid}/emergence/sync-characters", headers=headers,
        json={"expectedRevision": saved["revision"]},
    )
    assert synced.status_code == 200, synced.text
    row = next(item for item in synced.json()["data"]["characters"] if item["name"] == "陆沉")
    assert row["role"] == "反派 / 幕后掌柜"
    assert row["secret"] == "不能丢的秘密"


def test_emergence_state_revision_conflict_and_discard_preview(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "版本冲突")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    view = prepare_state(client, headers, pid)
    make_gateway(client, tmp_path, default_transport([]))

    stale = client.put(
        f"/api/v1/projects/{pid}/emergence/state", headers=headers,
        json={"expectedRevision": view["revision"] - 1,
              "characters": view["characters"], "ledger": view["ledger"]},
    )
    assert stale.status_code == 409, stale.text

    generated = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-discard-gen"},
        json={"chapterId": chapter["id"], "hint": "", "consentSendContext": True,
              "expectedRevision": view["revision"]},
    ).json()["data"]
    preview_id = generated["pendingPreview"]["previewId"]
    discarded = client.post(
        f"/api/v1/projects/{pid}/emergence/preview/discard",
        headers=headers, json={"previewId": preview_id},
    )
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["data"]["pendingPreview"] is None
    assert discarded.json()["data"]["ledger"] == view["ledger"]

def test_emergence_candidate_adopt_then_rollback_restores_ledger(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "世界涌现回滚")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    view = prepare_state(client, headers, pid)
    make_gateway(client, tmp_path, default_transport([]))

    generated = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-rb-preview"},
        json={"chapterId": chapter["id"], "hint": "", "consentSendContext": True,
              "expectedRevision": view["revision"]},
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    adopted = client.post(
        f"/api/v1/projects/{pid}/emergence/adopt",
        headers={**headers, "Idempotency-Key": "emg-rb-adopt"},
        json={"previewId": data["pendingPreview"]["previewId"],
              "expectedRevision": data["revision"], "confirmation": "采纳本章"},
    )
    assert adopted.status_code == 200, adopted.text
    candidate = adopted.json()["data"]["candidate"]

    first = client.get(f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers).json()["data"]
    hash_before = first["fileHash"]
    candidate_adopted = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate['candidateId']}/adoptions",
        headers={**headers, "Idempotency-Key": "emg-rb-cand-adopt", "If-Match": hash_before},
        json={"mode": "replace", "confirmation": "确认采纳"},
    )
    assert candidate_adopted.status_code == 200, candidate_adopted.text
    new_hash = candidate_adopted.json()["data"]["fileHash"]

    rolled = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate['candidateId']}/rollbacks",
        headers={**headers, "Idempotency-Key": "emg-rb-cand-rollback", "If-Match": new_hash},
        json={"confirmation": "确认回滚"},
    )
    assert rolled.status_code == 200, rolled.text
    after = client.get(f"/api/v1/projects/{pid}/emergence", headers=headers).json()["data"]
    assert len(after["ledger"]) == 1
    assert after["ledger"][0]["description"] == "租下摊位"
    assert after["adoptions"][-1]["rolledBackAt"] is not None
    assert after["adoptions"][-1]["rollbackReason"]
    assert client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"] == ""
