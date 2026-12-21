"""P2-20 structured book templates + P2-19 multi-book series APIs."""

from fastapi.testclient import TestClient

from tests.integration.test_book_analysis_convert_api import (
    create_analyzed_reference,
    open_project,
)


def _create_template(client: TestClient, auth_headers: dict, analysis_id: str, name="雾都模板"):
    created = client.post(
        f"/api/v1/book-analyses/{analysis_id}/templates",
        headers={**auth_headers, "Idempotency-Key": "tpl-create-1"},
        json={"name": name},
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def test_book_template_lifecycle_and_idempotent_apply(client: TestClient, auth_headers, tmp_path):
    analysis_id = create_analyzed_reference(client, auth_headers, tmp_path)
    template = _create_template(client, auth_headers, analysis_id)
    assert template["id"].startswith("bt-")
    assert template["name"] == "雾都模板"
    assert template["sourceAnalysisId"] == analysis_id
    assert template["sourceTitle"] == "雾都参考"
    assert template["characters"][0]["name"] == "黄金陆沉"
    assert "开场即冲突" in template["techniques"]

    repeat_create = client.post(
        f"/api/v1/book-analyses/{analysis_id}/templates",
        headers={**auth_headers, "Idempotency-Key": "tpl-create-1"},
        json={"name": "雾都模板"},
    )
    assert repeat_create.status_code == 201
    assert repeat_create.json()["data"]["id"] == template["id"]

    listed = client.get("/api/v1/book-templates", headers=auth_headers).json()["data"]
    assert [item["id"] for item in listed] == [template["id"]]

    changed = client.patch(
        f"/api/v1/book-templates/{template['id']}",
        headers=auth_headers,
        json={"name": "雾都结构模板", "advice": ["先立冲突"], "hooks": ["雨夜遇险"]},
    )
    assert changed.status_code == 200, changed.text
    updated = changed.json()["data"]
    assert updated["name"] == "雾都结构模板"
    assert updated["advice"] == ["先立冲突"]
    assert updated["hooks"] == ["雨夜遇险"]

    project, headers = open_project(client, auth_headers, tmp_path / "模板作品")
    pid = project["projectId"]
    applied = client.post(
        f"/api/v1/projects/{pid}/book-templates/{template['id']}/apply",
        headers={**headers, "Idempotency-Key": "tpl-apply-1"},
        json={"targets": ["settings", "characters", "outline"]},
    )
    assert applied.status_code == 200, applied.text
    result = applied.json()["data"]
    assert result["settingsCreated"] == ["拆书模板·雾都结构模板"]
    assert result["charactersCreated"] == ["模板角色·黄金陆沉", "模板角色·账房老周"]
    assert result["outlineCreated"] is True
    assert result["outlineVolumeTitle"] == "模板参考·雾都结构模板"
    assert result["outlineChaptersCreated"] == 4

    repeat_apply = client.post(
        f"/api/v1/projects/{pid}/book-templates/{template['id']}/apply",
        headers={**headers, "Idempotency-Key": "tpl-apply-2"},
        json={"targets": ["settings", "characters", "outline"]},
    )
    assert repeat_apply.status_code == 200
    repeated = repeat_apply.json()["data"]
    assert repeated["settingsCreated"] == []
    assert repeated["charactersCreated"] == []
    assert repeated["outlineCreated"] is False
    assert "已存在" in " ".join(repeated["skipped"])

    outline = client.get(f"/api/v1/projects/{pid}/outline", headers=headers).json()["data"]
    assert [volume["title"] for volume in outline["volumes"]] == ["模板参考·雾都结构模板"]

    rejected = client.request(
        "DELETE", f"/api/v1/book-templates/{template['id']}",
        headers=auth_headers, json={"confirmation": "不删"},
    )
    assert rejected.status_code != 204
    deleted = client.request(
        "DELETE", f"/api/v1/book-templates/{template['id']}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 204
    assert client.get("/api/v1/book-templates", headers=auth_headers).json()["data"] == []
    missing_apply = client.post(
        f"/api/v1/projects/{pid}/book-templates/{template['id']}/apply",
        headers={**headers, "Idempotency-Key": "tpl-apply-3"},
        json={"targets": ["settings"]},
    )
    assert missing_apply.status_code == 404


def test_series_shared_worldview_sync_and_delete_detaches_members(
    client: TestClient, auth_headers, tmp_path
):
    created = client.post(
        "/api/v1/series",
        headers=auth_headers,
        json={"name": "雾港三部曲", "description": "共享旧城与舰队设定"},
    )
    assert created.status_code == 201, created.text
    series = created.json()["data"]
    series_id = series["id"]
    assert series_id.startswith("series-")

    project, headers = open_project(client, auth_headers, tmp_path / "系列作品")
    pid = project["projectId"]
    joined = client.patch(
        f"/api/v1/projects/{pid}",
        headers=headers,
        json={"seriesId": series_id},
    )
    assert joined.status_code == 200, joined.text
    assert joined.json()["data"]["seriesId"] == series_id

    entry = client.post(
        f"/api/v1/series/{series_id}/shared-entries",
        headers=auth_headers,
        json={
            "type": "worldview", "name": "雾港潮汐历",
            "aliases": ["潮历"], "fields": {"周期": "十三日"},
            "body": "潮汐决定城门开合。",
        },
    )
    assert entry.status_code == 201, entry.text
    view = entry.json()["data"]
    assert len(view["members"]) == 1
    assert view["members"][0]["projectId"] == pid
    entry_id = view["sharedEntries"][0]["id"]

    synced = client.post(
        f"/api/v1/projects/{pid}/series/sync",
        headers={**headers, "Idempotency-Key": "series-sync-1"},
    )
    assert synced.status_code == 200, synced.text
    result = synced.json()["data"]
    assert result["entriesCreated"] == ["系列设定·雾港潮汐历"]
    assert result["skipped"] == []

    bible = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    written = {item["name"]: item for item in bible["entries"]}["系列设定·雾港潮汐历"]
    assert written["type"] == "worldview"
    assert written["aliases"] == ["潮历"]
    assert "潮汐决定城门开合" in written["body"]
    assert "雾港三部曲" in written["body"]

    resync = client.post(
        f"/api/v1/projects/{pid}/series/sync",
        headers={**headers, "Idempotency-Key": "series-sync-2"},
    )
    assert resync.status_code == 200
    assert resync.json()["data"]["entriesCreated"] == []
    assert "已存在" in " ".join(resync.json()["data"]["skipped"])
    bible_after = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    assert len(bible_after["entries"]) == len(bible["entries"])

    removed_entry = client.request(
        "DELETE", f"/api/v1/series/{series_id}/shared-entries/{entry_id}", headers=auth_headers,
    )
    assert removed_entry.status_code == 200
    assert removed_entry.json()["data"]["sharedEntries"] == []

    duplicate = client.post(
        "/api/v1/series", headers=auth_headers, json={"name": "雾港三部曲"},
    )
    assert duplicate.status_code != 201

    missing_series = client.patch(
        f"/api/v1/projects/{pid}",
        headers=headers,
        json={"seriesId": "series-000000000000"},
    )
    assert missing_series.status_code == 404

    deleted = client.request(
        "DELETE", f"/api/v1/series/{series_id}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 204
    overview = client.get(f"/api/v1/projects/{pid}/overview", headers=headers).json()["data"]
    assert overview["seriesId"] is None
    assert client.get("/api/v1/series", headers=auth_headers).json()["data"] == []
    no_series_sync = client.post(
        f"/api/v1/projects/{pid}/series/sync",
        headers={**headers, "Idempotency-Key": "series-sync-3"},
    )
    assert no_series_sync.status_code != 200