import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import open_project


STYLE_FILE = "12-索引/风格档案.json"


def view(client: TestClient, headers: dict[str, str], pid: str):
    response = client.get(f"/api/v1/projects/{pid}/style-profile", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def create_sample(client, headers, pid, text="他握紧剑。「你走。」她喊道！", key="sample-1", label="样本一"):
    return client.post(
        f"/api/v1/projects/{pid}/style-profile/samples",
        headers={**headers, "Idempotency-Key": key},
        json={"label": label, "text": text},
    )


def create_banned(client, headers, pid, term="前缀", key="banned-1"):
    return client.post(
        f"/api/v1/projects/{pid}/style-profile/banned",
        headers={**headers, "Idempotency-Key": key},
        json={"term": term, "note": "禁用"},
    )


def delete_item(client, headers, pid, kind, item_id, key, confirmation="确认删除"):
    return client.request(
        "DELETE", f"/api/v1/projects/{pid}/style-profile/{kind}/{item_id}",
        headers={**headers, "Idempotency-Key": key},
        json={"confirmation": confirmation},
    )


def test_style_profile_store_is_isolated_and_read_only_at_birth(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    initial = view(client, headers, pid)
    assert initial["readiness"]["level"] == "insufficient"
    assert initial["parameters"]["sampleCount"] == 0
    assert initial["document"]["samples"] == {}
    assert initial["document"]["banned"] == {}
    # Merely reading never creates a file under the library.
    assert not (tmp_path / "作品" / STYLE_FILE).exists()

    preview = client.post(
        f"/api/v1/projects/{pid}/style-profile/filter-preview",
        headers=headers, json={"text": "普通正文，没有禁用词"},
    )
    assert preview.status_code == 200
    assert preview.json()["data"]["hitCount"] == 0
    assert not (tmp_path / "作品" / STYLE_FILE).exists()


def test_style_profile_full_lifecycle_writes_single_authorized_document(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]

    banned = create_banned(client, headers, pid)
    assert banned.status_code == 201, banned.text
    sample = create_sample(client, headers, pid)
    assert sample.status_code == 201, sample.text
    document = view(client, headers, pid)["document"]
    assert len(document["banned"]) == 1
    assert len(document["samples"]) == 1
    sample_item = next(iter(document["samples"].values()))
    assert sample_item["textHash"] == "a" * 64 or len(sample_item["textHash"]) == 64
    assert sample_item["wordCount"] > 0

    # A single authorized document, not chapter frontmatter.
    stored = json.loads((tmp_path / "作品" / STYLE_FILE).read_text("utf-8"))
    assert set(stored.keys()) >= {"samples", "banned", "targets", "updatedAt"}
    chapter_files = list((tmp_path / "作品" / "05-正文").rglob("*.md"))
    assert all("风格" not in p.read_text("utf-8") for p in chapter_files)

    preview = client.post(
        f"/api/v1/projects/{pid}/style-profile/filter-preview",
        headers=headers, json={"text": "前缀出现在句首"},
    )
    assert preview.json()["data"]["hitCount"] == 1
    assert preview.json()["data"]["hits"][0]["term"] == "前缀"

    sample_id = next(iter(document["samples"].keys()))
    term_id = next(iter(document["banned"].keys()))
    assert delete_item(client, headers, pid, "samples", sample_id, "del-sample").status_code == 200
    assert delete_item(client, headers, pid, "banned", term_id, "del-term").status_code == 200
    final = view(client, headers, pid)
    assert final["document"]["samples"] == {}
    assert final["document"]["banned"] == {}


def test_style_profile_guards_confirmation_duplicates_and_idempotency(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]

    wrong_confirmation = delete_item(
        client, headers, pid, "samples", "st-missing", "del-bad", confirmation="随便"
    )
    assert wrong_confirmation.status_code == 422
    assert create_banned(client, headers, pid, "前缀", "banned-1").status_code == 201
    duplicate = create_banned(client, headers, pid, "  前缀  ", "banned-2")
    assert duplicate.status_code == 422
    missing = delete_item(client, headers, pid, "banned", "bt-missing", "del-missing")
    assert missing.status_code == 404

    first = create_sample(client, headers, pid, key="sample-1")
    assert first.status_code == 201
    retry = create_sample(client, headers, pid, key="sample-1")
    assert retry.status_code == 201
    assert retry.json()["data"] == first.json()["data"]
    assert len(view(client, headers, pid)["document"]["samples"]) == 1


def test_style_targets_partial_patch_and_clear(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    create_sample(client, headers, pid)

    empty = client.patch(
        f"/api/v1/projects/{pid}/style-profile/targets",
        headers={**headers, "Idempotency-Key": "target-empty"}, json={},
    )
    assert empty.status_code == 400  # model-validator rejects an empty patch at parse time

    set_one = client.patch(
        f"/api/v1/projects/{pid}/style-profile/targets",
        headers={**headers, "Idempotency-Key": "target-1"},
        json={"dialogueRatio": 0.35},
    )
    assert set_one.status_code == 200
    targets = view(client, headers, pid)["document"]["targets"]
    assert targets["dialogueRatio"] == 0.35
    assert targets["avgSentenceChars"] is None

    cleared = client.patch(
        f"/api/v1/projects/{pid}/style-profile/targets",
        headers={**headers, "Idempotency-Key": "target-2"},
        json={"dialogueRatio": None, "avgSentenceChars": 20},
    )
    assert cleared.status_code == 200
    targets = view(client, headers, pid)["document"]["targets"]
    assert targets["dialogueRatio"] is None
    assert targets["avgSentenceChars"] == 20


def test_style_profile_readiness_accounts_for_corpus_words(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    for index in range(10):
        assert create_sample(client, headers, pid, text="甲" * 40, key=f"sample-{index}",
                             label=f"样本{index}").status_code == 201
    gate = view(client, headers, pid)["readiness"]
    # Ten samples cross the sample threshold, but the corpus has no words yet.
    assert gate["sampleCount"] == 10
    assert gate["missing"] == ["真实正文"]
    assert gate["ready"] is False
