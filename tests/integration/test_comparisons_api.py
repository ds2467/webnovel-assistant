"""Integration tests for read-only snapshot/current version comparisons."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, edit_payload, open_project
from tests.integration.test_versions_api import edit_and_save


def snapshot(client, headers, project_id, chapter_id, key, reason):
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/snapshots",
        headers={**headers, "Idempotency-Key": key}, json={"reason": reason},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def prepare_two_versions(client, headers, project_id):
    chapter = create_chapter(client, headers, project_id)
    first_body = "林岚抵达雾都。\n\n她握紧旧钥匙😀。"
    first = edit_and_save(
        client, headers, project_id, chapter["id"], chapter["fileHash"],
        0, first_body, 0, 0, "first",
    )
    left = snapshot(client, headers, project_id, chapter["id"], "left", "初稿")
    second_body = "林岚离开雾都。\n\n她握紧旧钥匙😀。"
    second = edit_and_save(
        client, headers, project_id, chapter["id"], first["fileHash"],
        1, second_body, 0, len(first_body), "second",
    )
    right = snapshot(client, headers, project_id, chapter["id"], "right", "修订")
    return chapter, left, right, first_body, second_body, second


def test_snapshot_to_snapshot_comparison_has_paragraph_sentence_and_inline_diff(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter, left, right, _, _, second = prepare_two_versions(client, headers, project["projectId"])
    manifest_before = (root / "10-版本/快照清单.json").read_bytes()
    response = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/comparisons",
        headers=headers,
        params={"leftSnapshotId": left["snapshotId"], "rightSnapshotId": right["snapshotId"]},
    )
    assert response.status_code == 200, response.text
    comparison = response.json()["data"]
    assert comparison["left"]["source"] == comparison["right"]["source"] == "snapshot"
    assert comparison["right"]["contentHash"] == second["contentHash"]
    assert {item["op"] for item in comparison["operations"]} == {"replace", "equal"}
    replace = next(item for item in comparison["operations"] if item["op"] == "replace")
    assert replace["sentences"][0]["inline"]
    assert (root / "10-版本/快照清单.json").read_bytes() == manifest_before


def test_current_comparison_excludes_unsaved_buffer(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter, left, _, _, second_body, second = prepare_two_versions(client, headers, project["projectId"])
    unsaved = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "unsaved", "If-Match": second["fileHash"]},
        json=edit_payload(second["fileHash"], "未保存", 2, len(second_body), len(second_body)),
    )
    assert unsaved.status_code == 201, unsaved.text
    comparison = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/comparisons",
        headers=headers, params={"leftSnapshotId": left["snapshotId"]},
    ).json()["data"]
    assert comparison["right"]["source"] == "current"
    assert comparison["right"]["contentHash"] == second["contentHash"]
    assert "未保存" not in json.dumps(comparison, ensure_ascii=False)


def test_cross_chapter_snapshot_and_missing_right_snapshot_return_404(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter, left, _, _, _, _ = prepare_two_versions(client, headers, project["projectId"])
    other = create_chapter(client, headers, project["projectId"], "create-chapter-2")
    cross = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{other['id']}/comparisons",
        headers=headers, params={"leftSnapshotId": left["snapshotId"]},
    )
    assert cross.status_code == 404
    missing = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/comparisons",
        headers=headers,
        params={"leftSnapshotId": left["snapshotId"], "rightSnapshotId": "snapshot-missing"},
    )
    assert missing.status_code == 404


def test_comparison_requires_snapshot_query_parameter(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    response = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/comparisons",
        headers=headers,
    )
    assert response.status_code == 400
