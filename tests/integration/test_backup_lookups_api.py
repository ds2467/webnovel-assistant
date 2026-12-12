"""HTTP coverage for listing validated backups under an authorized target root."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.models import GrantKind
from tests.integration.test_transfers_api import build_backup_chain, issue_target_grant


def post_lookup(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    target: Path,
    grant: str,
):
    return client.post(
        f"/api/v1/projects/{project_id}/backup-lookups",
        headers=headers,
        json={"target": str(target), "oneTimeGrant": grant},
    )


def test_backup_lookup_lists_valid_backups_newest_first(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    grant = issue_target_grant(
        client, state["headers"], state["project"]["projectId"],
        GrantKind.RESTORE, state["target"],
    )

    response = post_lookup(
        client, state["headers"], state["project"]["projectId"], state["target"], grant
    )

    assert response.status_code == 200, response.text
    ids = [item["backupId"] for item in response.json()["data"]]
    assert ids == [state["incremental"]["backupId"], state["full"]["backupId"]]
    repeated = post_lookup(
        client, state["headers"], state["project"]["projectId"], state["target"], grant
    )
    assert repeated.status_code == 200
    assert repeated.json()["data"] == response.json()["data"]


def test_backup_lookup_skips_tampered_manifest(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    manifest_path = state["target"] / state["full"]["backupId"] / "backup-manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    manifest["fileCount"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    grant = issue_target_grant(
        client, state["headers"], state["project"]["projectId"],
        GrantKind.RESTORE, state["target"],
    )

    response = post_lookup(
        client, state["headers"], state["project"]["projectId"], state["target"], grant
    )

    assert response.status_code == 200, response.text
    ids = [item["backupId"] for item in response.json()["data"]]
    assert state["full"]["backupId"] not in ids
    assert state["incremental"]["backupId"] in ids


def test_backup_lookup_with_wrong_root_grant_is_rejected(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    other_root = tmp_path / "其他目录"
    other_root.mkdir()
    grant = issue_target_grant(
        client, state["headers"], state["project"]["projectId"],
        GrantKind.RESTORE, other_root,
    )

    response = post_lookup(
        client, state["headers"], state["project"]["projectId"], state["target"], grant
    )

    assert response.status_code == 403
