"""HTTP coverage for volumes, ordering, writing stats, rich export, auto backup."""

from datetime import date as real_date
import json
from pathlib import Path
from uuid import UUID
import zipfile

from fastapi.testclient import TestClient

from app.domain.text import count_words
from app.models import GrantKind
from tests.integration.test_chapters_api import open_project
from tests.integration.test_transfers_api import (
    create_volume_chapter,
    export_payload,
    issue_export_grant,
    issue_target_grant,
    post_export,
    save_body,
)


def list_chapters(client: TestClient, project_id: str, headers: dict[str, str]) -> list[dict]:
    response = client.get(
        f"/api/v1/projects/{project_id}/chapters", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def list_volumes(client: TestClient, project_id: str, headers: dict[str, str]) -> list[dict]:
    response = client.get(f"/api/v1/projects/{project_id}/volumes", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_volume_management_and_chapter_move_reorder(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    a = create_volume_chapter(client, headers, pid, "A", "卷一", "v-a")
    b = create_volume_chapter(client, headers, pid, "B", "卷一", "v-b")
    c = create_volume_chapter(client, headers, pid, "C", "卷二", "v-c")

    assert [v["name"] for v in list_volumes(client, pid, headers)] == ["卷一", "卷二"]

    added = client.post(
        f"/api/v1/projects/{pid}/volumes", headers=headers, json={"name": "卷三"}
    )
    assert added.status_code == 201, added.text
    assert [v["name"] for v in added.json()["data"]] == ["卷一", "卷二", "卷三"]

    renamed = client.patch(
        f"/api/v1/projects/{pid}/volumes/卷二",
        headers=headers,
        json={"name": "第二卷"},
    )
    assert renamed.status_code == 200, renamed.text
    assert [v["name"] for v in renamed.json()["data"]] == ["卷一", "第二卷", "卷三"]
    moved_c = client.post(
        f"/api/v1/projects/{pid}/chapters/{c['id']}/moves",
        headers=headers,
        json={"volume": "卷三", "position": 0},
    )
    assert moved_c.status_code == 200, moved_c.text
    assert moved_c.json()["data"]["volume"] == "卷三"
    assert moved_c.json()["data"]["metadata"]["order"] == 1

    # Reorder volumes and verify the canonical chapter list follows it.
    reordered = client.put(
        f"/api/v1/projects/{pid}/volumes/order",
        headers=headers,
        json={"names": ["卷三", "卷一", "第二卷"]},
    )
    assert reordered.status_code == 200, reordered.text
    assert [v["name"] for v in reordered.json()["data"]] == ["卷三", "卷一", "第二卷"]
    assert [item["title"] for item in list_chapters(client, pid, headers)] == ["C", "A", "B"]

    # Move within a volume: B ahead of A.
    reordered_chapter = client.post(
        f"/api/v1/projects/{pid}/chapters/{b['id']}/moves",
        headers=headers,
        json={"volume": "卷一", "position": 0},
    )
    assert reordered_chapter.status_code == 200, reordered_chapter.text
    toc = list_chapters(client, pid, headers)
    assert [(item["title"], item["order"]) for item in toc if item["volume"] == "卷一"] == [
        ("B", 1),
        ("A", 2),
    ]

    # Cross-volume move inserts at the requested position and renumbers.
    moved_a = client.post(
        f"/api/v1/projects/{pid}/chapters/{a['id']}/moves",
        headers=headers,
        json={"volume": "卷三", "position": 0},
    )
    assert moved_a.status_code == 200, moved_a.text
    toc = list_chapters(client, pid, headers)
    assert [(item["title"], item["order"]) for item in toc if item["volume"] == "卷三"] == [
        ("A", 1),
        ("C", 2),
    ]

    blocked = client.delete(f"/api/v1/projects/{pid}/volumes/卷三", headers=headers)
    assert blocked.status_code == 422
    empty_deleted = client.delete(f"/api/v1/projects/{pid}/volumes/第二卷", headers=headers)
    assert empty_deleted.status_code == 200, empty_deleted.text
    assert [v["name"] for v in empty_deleted.json()["data"]] == ["卷三", "卷一"]

    # Renames/orders persisted to project.json and chapter frontmatter.
    config = json.loads((tmp_path / "作品" / "project.json").read_text("utf-8"))
    assert config["volumeOrder"] == ["卷三", "卷一"]
    stored = client.get(
        f"/api/v1/projects/{pid}/chapters/{b['id']}", headers=headers
    ).json()["data"]
    assert stored["metadata"]["order"] == 1
    assert stored["metadata"]["volume"] == "卷一"


def test_writing_stats_tracks_save_deltas_and_goal(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_volume_chapter(client, headers, pid, "开篇", "卷一", "stats-c1")
    save_body(client, headers, pid, chapter, "你好世界", "stats-save-1")
    fresh = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    edit = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/edits",
        headers={
            **headers,
            "Idempotency-Key": "stats-save-2-edit",
            "If-Match": fresh["fileHash"],
        },
        json={
            "baseFileHash": fresh["fileHash"],
            "editorRevision": fresh["metadata"]["lastAppliedSeq"],
            "textOps": [{"start": 0, "end": len("你好世界"), "text": "你好世界，新的一天"}],
            "provenanceOps": [{"origin": "human", "start": 0, "end": 4, "newEnd": 9}],
        },
    )
    assert edit.status_code == 201, edit.text
    saved = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "stats-save-2", "If-Match": fresh["fileHash"]},
        json={},
    )
    assert saved.status_code == 200, saved.text
    current = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    finalized = client.patch(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}",
        headers={
            **headers,
            "Idempotency-Key": "stats-finalize",
            "If-Match": current["fileHash"],
        },
        json={"status": "定稿"},
    )
    assert finalized.status_code == 200, finalized.text
    assert finalized.json()["data"]["metadata"]["status"] == "定稿"
    assert finalized.json()["data"]["title"] == "开篇"

    patched = client.patch(
        f"/api/v1/projects/{pid}",
        headers=headers,
        json={"targetWords": 100, "dailyGoalWords": 2000},
    )
    assert patched.status_code == 200, patched.text
    stats = client.get(f"/api/v1/projects/{pid}/stats", headers=headers)
    assert stats.status_code == 200, stats.text
    data = stats.json()["data"]
    total = count_words("你好世界，新的一天")
    assert data["totalWords"] == total
    assert data["chapterCount"] == 1
    assert data["finishedCount"] == 1
    assert data["draftCount"] == 0
    assert data["todayWords"] == total
    assert data["dailyGoalWords"] == 2000
    assert data["targetWords"] == 100
    assert data["progressPercent"] == round(total, 1)
    assert data["streakDays"] == 1
    assert len(data["days"]) == 14
    assert data["days"][-1]["words"] == total
    assert data["days"][-1]["writes"] == 2


def test_chapter_status_flow_and_published_counts_as_finished(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品状态流")
    pid = project["projectId"]
    chapter = create_volume_chapter(client, headers, pid, "开篇", "卷一", "status-c1")
    save_body(client, headers, pid, chapter, "正文已落盘。", "status-save")
    current = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    assert current["metadata"]["status"] == "草稿"

    for index, status in enumerate(["修改中", "定稿", "已发布"]):
        updated = client.patch(
            f"/api/v1/projects/{pid}/chapters/{chapter['id']}",
            headers={
                **headers,
                "Idempotency-Key": f"status-{index}",
                "If-Match": current["fileHash"],
            },
            json={"status": status},
        )
        assert updated.status_code == 200, updated.text
        current = updated.json()["data"]
        assert current["metadata"]["status"] == status
        assert current["body"] == "正文已落盘。"

    invalid = client.patch(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}",
        headers={
            **headers,
            "Idempotency-Key": "status-invalid",
            "If-Match": current["fileHash"],
        },
        json={"status": "完结"},
    )
    assert invalid.status_code == 400, invalid.text

    stats = client.get(f"/api/v1/projects/{pid}/stats", headers=headers)
    assert stats.status_code == 200, stats.text
    data = stats.json()["data"]
    assert data["finishedCount"] == 1
    assert data["draftCount"] == 0


def test_export_docx_and_epub_with_appendices(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    first = create_volume_chapter(client, headers, pid, "开篇", "卷一", "rich-c1")
    second = create_volume_chapter(client, headers, pid, "续章", "卷二", "rich-c2")
    save_body(client, headers, pid, first, "第一段。\n\n第二段。", "rich-save-1")
    save_body(client, headers, pid, second, "尾声内容。", "rich-save-2")
    (root / "08-大纲").mkdir(parents=True, exist_ok=True)
    (root / "08-大纲" / "outline.md").write_text("# 大纲\n\n## 卷一\n\n开篇冲突", encoding="utf-8")
    (root / "bible.md").write_text("# 设定\n\n主角：沈砚", encoding="utf-8")

    docx_target = tmp_path / "导出" / "整书.docx"
    grant = issue_export_grant(client, headers, pid, docx_target)
    payload = export_payload(
        [first["id"], second["id"]], docx_target, grant, export_format="docx"
    )
    payload["includeOutline"] = True
    payload["includeSettings"] = True
    docx_response = post_export(client, headers, pid, payload, "export-docx")
    assert docx_response.status_code == 201, docx_response.text
    assert docx_target.is_file()
    with zipfile.ZipFile(docx_target) as archive:
        names = set(archive.namelist())
        assert {"[Content_Types].xml", "word/document.xml", "word/styles.xml"} <= names
        document = archive.read("word/document.xml").decode("utf-8")
    assert "测试作品" in document
    assert "开篇" in document and "尾声内容。" in document
    assert "附录：作品大纲" in document and "开篇冲突" in document
    assert "附录：作品设定" in document and "主角：沈砚" in document

    epub_target = tmp_path / "导出" / "整书.epub"
    grant = issue_export_grant(client, headers, pid, epub_target)
    payload = export_payload(
        [first["id"], second["id"]], epub_target, grant, export_format="epub"
    )
    payload["includeOutline"] = True
    epub_response = post_export(client, headers, pid, payload, "export-epub")
    assert epub_response.status_code == 201, epub_response.text
    with zipfile.ZipFile(epub_target) as archive:
        infos = archive.infolist()
        assert infos[0].filename == "mimetype"
        assert infos[0].compress_type == zipfile.ZIP_STORED
        assert archive.read("mimetype") == b"application/epub+zip"
        names = set(archive.namelist())
        assert {"META-INF/container.xml", "OEBPS/content.opf", "OEBPS/nav.xhtml"} <= names
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
        assert "测试作品" in opf
        nav = archive.read("OEBPS/nav.xhtml").decode("utf-8")
        assert "卷一 · 第1章 开篇" in nav
        chapter_page = archive.read("OEBPS/chap-0001.xhtml").decode("utf-8")
        assert "第一段。" in chapter_page and "第二段。" in chapter_page
        assert "OEBPS/appendix-outline.xhtml" in names


def test_auto_backup_runs_once_per_day_and_prunes_old_copies(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch,
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_volume_chapter(client, headers, pid, "开篇", "卷一", "auto-c1")
    save_body(client, headers, pid, chapter, "备份正文", "auto-save-1")
    target = tmp_path / "备份目录"
    target.mkdir()

    grant = issue_target_grant(client, headers, pid, GrantKind.BACKUP, target)
    settings = client.put(
        f"/api/v1/projects/{pid}/backup-settings",
        headers=headers,
        json={"autoEnabled": True, "autoDir": str(target), "autoKeep": 2, "oneTimeGrant": grant},
    )
    assert settings.status_code == 200, settings.text
    assert settings.json()["data"]["autoEnabled"] is True
    assert settings.json()["data"]["autoKeep"] == 2

    first = client.post(f"/api/v1/projects/{pid}/auto-backups", headers=headers)
    assert first.status_code == 200, first.text
    first_data = first.json()["data"]
    assert first_data["ran"] is True
    assert first_data["backup"]["kind"] == "full"
    same_day = client.post(f"/api/v1/projects/{pid}/auto-backups", headers=headers)
    assert same_day.status_code == 200, same_day.text
    assert same_day.json()["data"]["ran"] is False

    auto_dir = target / "拾墨自动备份"
    backups = sorted(path for path in auto_dir.glob("backup-*") if path.is_dir())
    assert len(backups) == 1

    # Simulate later days with keep=2: only the newest two auto copies remain.
    current_day = real_date.today()
    for offset in (1, 2):
        class FakeDate(real_date):
            @classmethod
            def today(cls):
                return current_day + __import__("datetime").timedelta(days=offset)

        monkeypatch.setattr("app.use_cases.transfers.date", FakeDate)
        response = client.post(f"/api/v1/projects/{pid}/auto-backups", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["data"]["ran"] is True
    backups = sorted(path for path in auto_dir.glob("backup-*") if path.is_dir())
    assert len(backups) == 2
    status = client.get(f"/api/v1/projects/{pid}/backup-status", headers=headers)
    assert status.json()["data"]["lastAutoDate"] == (current_day + __import__("datetime").timedelta(days=2)).isoformat()
    assert status.json()["data"]["lastAutoError"] == ""

    # An unavailable auto-backup path fails clearly and records the reason.
    blocker = tmp_path / "不是目录.txt"
    blocker.write_text("占位", encoding="utf-8")
    service = client.app.state.project_service
    cached = service._configs[UUID(pid)]
    service._configs[UUID(pid)] = cached.model_copy(update={
        "backup": cached.backup.model_copy(update={
            "auto_dir": str(blocker), "last_auto_date": None,
        })
    })
    failed = client.post(f"/api/v1/projects/{pid}/auto-backups", headers=headers)
    assert failed.status_code == 409, failed.text
    status = client.get(f"/api/v1/projects/{pid}/backup-status", headers=headers)
    assert status.json()["data"]["lastAutoError"] != ""