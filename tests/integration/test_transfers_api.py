import json
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.domain.text import count_words, file_hash, split_frontmatter
from app.models import AuthorizationError, ConflictError, GrantKind
from app.storage.atomic import AtomicFileWriter
from tests.integration.test_chapters_api import open_project
from tests.integration.test_versions_api import edit_and_save


OVERWRITE_CONFIRMATION = "确认覆盖"


def create_volume_chapter(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    title: str,
    volume: str,
    key: str,
) -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters",
        headers={**headers, "Idempotency-Key": key},
        json={"title": title, "volume": volume},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def issue_target_grant(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    kind: GrantKind,
    root: Path,
) -> str:
    context = client.app.state.project_service.context_for(
        UUID(project_id), headers["X-Page-Token"]
    )
    return client.app.state.project_service.issue_one_time_grant(context, kind, root)


def issue_export_grant(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    destination: Path,
) -> str:
    return issue_target_grant(
        client, headers, project_id, GrantKind.EXPORT, destination.parent
    )


def export_payload(
    chapter_ids: list[str],
    destination: Path,
    grant: str,
    overwrite_confirmation: str | None = None,
    export_format: str | None = None,
) -> dict:
    payload = {
        "chapterIds": chapter_ids,
        "destination": str(destination),
        "oneTimeGrant": grant,
    }
    if overwrite_confirmation is not None:
        payload["overwriteConfirmation"] = overwrite_confirmation
    if export_format is not None:
        payload["format"] = export_format
    return payload


def post_export(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    payload: dict,
    key: str,
):
    return client.post(
        f"/api/v1/projects/{project_id}/exports",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )


def save_body(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    chapter: dict,
    body: str,
    key: str,
) -> dict:
    return edit_and_save(
        client,
        headers,
        project_id,
        chapter["id"],
        chapter["fileHash"],
        0,
        body,
        0,
        0,
        key,
    )


def test_export_txt_whole_book_has_toc_volume_chapters_in_list_order(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project_root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, project_root)
    first = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-txt-first"
    )
    second = create_volume_chapter(
        client, headers, project["projectId"], "第2章 发展", "卷一", "create-txt-second"
    )
    third = create_volume_chapter(
        client, headers, project["projectId"], "终章", "卷二", "create-txt-third"
    )
    empty = create_volume_chapter(
        client, headers, project["projectId"], "待续", "卷二", "create-txt-empty"
    )
    bodies = {
        first["id"]: "雨落在旧城的屋檐上。",
        second["id"]: "她推开了那扇门。",
        third["id"]: "尾声。",
        empty["id"]: "",
    }
    for chapter in (first, second, third, empty):
        save_body(
            client,
            headers,
            project["projectId"],
            chapter,
            bodies[chapter["id"]],
            f"save-txt-{chapter['id']}",
        )
    source_before = {
        chapter["id"]: (project_root / chapter["relativePath"]).read_bytes()
        for chapter in (first, second, third, empty)
    }
    destination = tmp_path / "导出" / "整书.txt"
    grant = issue_export_grant(client, headers, project["projectId"], destination)

    response = post_export(
        client,
        headers,
        project["projectId"],
        export_payload(
            [third["id"], empty["id"], second["id"], first["id"]],
            destination,
            grant,
            export_format="txt",
        ),
        "export-txt-whole-book",
    )

    assert response.status_code == 201, response.text
    result = response.json()["data"]
    exported = destination.read_text("utf-8")
    ordered_ids = [first["id"], second["id"], third["id"], empty["id"]]
    assert result["chapterIds"] == ordered_ids
    assert result["wordCount"] == sum(count_words(bodies[key]) for key in ordered_ids)
    assert result["fileHash"] == file_hash(destination)
    assert "\r" not in exported
    assert exported.startswith("《测试作品》\n\n目录\n")
    assert "  第1章 开篇\n  第2章 发展\n卷二\n  第1章 终章\n  第2章 待续\n" in exported
    assert exported.count("卷二") == 2
    assert "## " not in exported and "# " not in exported
    assert exported.count("第2章 发展") == 2
    assert exported.index("  第1章 开篇") < exported.index("  第2章 发展") < exported.index("  第1章 终章")
    body_positions = [
        exported.index(bodies[chapter["id"]])
        for chapter in (first, second, third)
    ]
    assert body_positions == sorted(body_positions)
    assert exported.index("第1章 开篇\n\n雨落在旧城的屋檐上。") > exported.index("----------------------------------------")
    assert exported.rstrip().endswith("第2章 待续")
    assert all(
        (project_root / chapter["relativePath"]).read_bytes() == source_before[chapter["id"]]
        for chapter in (first, second, third, empty)
    )


def test_export_format_must_match_destination_suffix(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-format-chapter"
    )
    save_body(client, headers, project["projectId"], chapter, "正文", "save-format-body")

    txt_with_md = tmp_path / "导出甲" / "作品.md"
    md_with_txt = tmp_path / "导出乙" / "作品.txt"
    unknown_format = tmp_path / "导出丙" / "作品.docx"
    txt_grant = issue_export_grant(client, headers, project["projectId"], txt_with_md)
    md_grant = issue_export_grant(client, headers, project["projectId"], md_with_txt)
    docx_grant = issue_export_grant(client, headers, project["projectId"], unknown_format)

    mismatch_txt = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], txt_with_md, txt_grant, export_format="txt"),
        "export-txt-md-suffix",
    )
    mismatch_md = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], md_with_txt, md_grant, export_format="markdown"),
        "export-md-txt-suffix",
    )
    rejected_format = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], unknown_format, docx_grant, export_format="docx"),
        "export-docx",
    )

    assert mismatch_txt.status_code == 422
    assert mismatch_md.status_code == 422
    assert rejected_format.status_code == 400
    assert not txt_with_md.exists()
    assert not md_with_txt.exists()
    assert not unknown_format.exists()


def test_export_markdown_unordered_ids_returns_volume_order_and_word_count(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project_root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, project_root)
    first = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-first"
    )
    second = create_volume_chapter(
        client, headers, project["projectId"], "发展", "卷一", "create-second"
    )
    third = create_volume_chapter(
        client, headers, project["projectId"], "终章", "卷二", "create-third"
    )
    bodies = {first["id"]: "你好 world", second["id"]: "第二", third["id"]: "尾声"}
    for chapter in (first, second, third):
        save_body(
            client,
            headers,
            project["projectId"],
            chapter,
            bodies[chapter["id"]],
            f"save-{chapter['id']}",
        )
    source_before = {
        chapter["id"]: (project_root / chapter["relativePath"]).read_bytes()
        for chapter in (first, second, third)
    }
    destination = tmp_path / "独立导出" / "作品.md"
    grant = issue_export_grant(client, headers, project["projectId"], destination)

    response = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([third["id"], second["id"], first["id"]], destination, grant),
        "export-ordered",
    )

    assert response.status_code == 201, response.text
    result = response.json()["data"]
    exported = destination.read_text("utf-8")
    positions = [exported.index(bodies[chapter["id"]]) for chapter in (first, second, third)]
    assert positions == sorted(positions)
    assert result["chapterIds"] == [first["id"], second["id"], third["id"]]
    assert result["wordCount"] == sum(count_words(body) for body in bodies.values())
    assert result["fileHash"] == file_hash(destination)
    assert "contentHash:" not in exported
    assert "\r" not in exported
    assert all(
        (project_root / chapter["relativePath"]).read_bytes() == source_before[chapter["id"]]
        for chapter in (first, second, third)
    )


def test_export_one_time_grant_reuse_or_other_target_returns_403(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-chapter"
    )
    save_body(client, headers, project["projectId"], chapter, "正文", "save-body")
    destination = tmp_path / "导出甲" / "作品.md"
    other_destination = tmp_path / "导出乙" / "作品.md"
    grant = issue_export_grant(client, headers, project["projectId"], destination)

    wrong_target = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], other_destination, grant),
        "export-wrong-target",
    )
    escaped_target = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], destination.parent / ".." / "逃逸.md", grant),
        "export-escaped-target",
    )
    created = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], destination, grant),
        "export-authorized",
    )
    reused = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], destination, grant),
        "export-reused-grant",
    )

    assert wrong_target.status_code == 403
    assert escaped_target.status_code == 403
    assert created.status_code == 201, created.text
    assert reused.status_code == 403
    assert not other_destination.exists()
    assert not (destination.parent / ".." / "逃逸.md").exists()


def test_export_existing_target_without_confirmation_returns_409_and_preserves_file(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-chapter"
    )
    first_save = save_body(client, headers, project["projectId"], chapter, "旧稿", "save-old")
    destination = tmp_path / "导出" / "作品.md"
    first_grant = issue_export_grant(client, headers, project["projectId"], destination)
    first_export = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], destination, first_grant),
        "export-old",
    )
    assert first_export.status_code == 201, first_export.text
    edit_and_save(
        client,
        headers,
        project["projectId"],
        chapter["id"],
        first_save["fileHash"],
        1,
        "新稿",
        0,
        2,
        "save-new",
    )
    overwrite_grant = issue_export_grant(client, headers, project["projectId"], destination)

    rejected = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], destination, overwrite_grant),
        "export-overwrite-rejected",
    )
    assert rejected.status_code == 409
    assert "旧稿" in destination.read_text("utf-8")
    assert "新稿" not in destination.read_text("utf-8")

    overwritten = post_export(
        client,
        headers,
        project["projectId"],
        export_payload(
            [chapter["id"]], destination, overwrite_grant, OVERWRITE_CONFIRMATION
        ),
        "export-overwrite-confirmed",
    )
    assert overwritten.status_code == 201, overwritten.text
    assert "新稿" in destination.read_text("utf-8")


def test_export_write_failure_returns_409_and_preserves_authoritative_files(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    project_root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, project_root)
    chapter = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-chapter"
    )
    save_body(client, headers, project["projectId"], chapter, "正文", "save-body")
    authoritative_before = {
        path: path.read_bytes()
        for path in project_root.rglob("*")
        if path.is_file() and ".recovery" not in path.parts
    }
    destination = tmp_path / "导出" / "作品.md"
    grant = issue_export_grant(client, headers, project["projectId"], destination)

    def fail_write(*args, **kwargs):
        raise ConflictError("Export target write failed")

    monkeypatch.setattr(AtomicFileWriter, "write_text", fail_write)
    response = post_export(
        client,
        headers,
        project["projectId"],
        export_payload([chapter["id"]], destination, grant),
        "export-failed",
    )

    assert response.status_code == 409
    assert not destination.exists()
    assert all(path.read_bytes() == content for path, content in authoritative_before.items())


def post_backup(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    target: Path,
    grant: str,
    kind: str,
    base_backup_id: str | None,
    key: str,
):
    payload = {
        "target": str(target),
        "oneTimeGrant": grant,
        "kind": kind,
        "baseBackupId": base_backup_id,
    }
    return client.post(
        f"/api/v1/projects/{project_id}/backups",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )


def post_restore(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    backup_target: Path,
    backup_id: str,
    destination: Path,
    grant: str,
    key: str,
):
    return client.post(
        f"/api/v1/projects/{project_id}/backup-restores",
        headers={**headers, "Idempotency-Key": key},
        json={
            "backupTarget": str(backup_target),
            "backupId": backup_id,
            "destination": str(destination),
            "oneTimeGrant": grant,
        },
    )


def read_manifest(target: Path, backup_id: str) -> dict:
    return json.loads((target / backup_id / "backup-manifest.json").read_text("utf-8"))


def create_backup(client, headers, project_id, target, kind, parent_id, key):
    grant = issue_target_grant(client, headers, project_id, GrantKind.BACKUP, target)
    response = post_backup(
        client, headers, project_id, target, grant, kind, parent_id, key
    )
    assert response.status_code == 201, response.text
    return response.json()["data"], grant


def build_backup_chain(client, auth_headers, tmp_path):
    project_root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, project_root)
    chapter = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-backup-chapter"
    )
    first_save = save_body(
        client, headers, project["projectId"], chapter, "第一版", "save-backup-first"
    )
    (project_root / "08-素材" / "参考.bin").write_bytes(b"\x00\x01asset")
    (project_root / ".index.db").write_bytes(b"rebuildable")
    target = tmp_path / "备份"
    full, _ = create_backup(
        client, headers, project["projectId"], target, "full", None, "backup-full"
    )
    edit_and_save(
        client, headers, project["projectId"], chapter["id"], first_save["fileHash"],
        1, "第二版", 0, 3, "save-backup-second",
    )
    incremental, grant = create_backup(
        client, headers, project["projectId"], target, "incremental",
        full["backupId"], "backup-incremental",
    )
    return {
        "projectRoot": project_root, "project": project, "headers": headers,
        "chapter": chapter, "target": target, "full": full,
        "incremental": incremental, "incrementalGrant": grant,
    }


def test_backup_full_incremental_chain_returns_complete_manifests(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    chapter = state["chapter"]
    full_manifest = read_manifest(state["target"], state["full"]["backupId"])
    entries = {entry["path"]: entry for entry in full_manifest["entries"]}
    incremental_manifest = read_manifest(
        state["target"], state["incremental"]["backupId"]
    )
    incremental_entries = {
        entry["path"]: entry for entry in incremental_manifest["entries"]
    }
    assert full_manifest["baseBackupId"] is None
    assert full_manifest["fileCount"] == len(full_manifest["entries"])
    assert full_manifest["totalBytes"] == sum(
        entry["size"] for entry in full_manifest["entries"]
    )
    assert chapter["relativePath"] in entries
    assert f".recovery/{chapter['id']}.log" in entries
    assert f".recovery/{chapter['id']}.checkpoint.json" in entries
    assert "08-素材/参考.bin" in entries
    assert ".index.db" not in entries
    assert all(entry["op"] == "add" for entry in full_manifest["entries"])
    assert state["full"]["independentFaultDomain"] is False
    assert state["full"]["rpoVerified"] is False
    assert incremental_manifest["baseBackupId"] == state["full"]["backupId"]
    assert incremental_entries[chapter["relativePath"]]["op"] == "update"


def test_backup_idempotent_retry_returns_original_package(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    retry = post_backup(
        client, state["headers"], state["project"]["projectId"], state["target"],
        state["incrementalGrant"], "incremental", state["full"]["backupId"],
        "backup-incremental",
    )
    assert retry.status_code == 201
    assert retry.json()["data"]["backupId"] == state["incremental"]["backupId"]


def test_restore_complete_chain_returns_openable_independent_project(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    source_before = {
        path.relative_to(state["projectRoot"]): path.read_bytes()
        for path in state["projectRoot"].rglob("*") if path.is_file()
    }
    destination = tmp_path / "新目录恢复"
    grant = issue_target_grant(
        client, state["headers"], state["project"]["projectId"],
        GrantKind.RESTORE, destination,
    )
    restored = post_restore(
        client, state["headers"], state["project"]["projectId"], state["target"],
        state["incremental"]["backupId"], destination, grant, "restore-complete",
    )
    assert restored.status_code == 201, restored.text
    result = restored.json()["data"]
    restored_id = result["projectId"]
    assert result["verified"] is True
    assert restored_id != state["project"]["projectId"]
    assert json.loads((destination / "project.json").read_text("utf-8"))["projectId"] == restored_id
    assert read_manifest(state["target"], state["incremental"]["backupId"])["projectId"] == state["project"]["projectId"]
    assert "第二版" in (destination / state["chapter"]["relativePath"]).read_text("utf-8")
    assert (destination / "08-素材" / "参考.bin").read_bytes() == b"\x00\x01asset"
    assert not (destination / ".index.db").exists()

    restored_project, restored_headers = open_project(client, auth_headers, destination)
    assert restored_project["projectId"] == restored_id
    chapters = client.get(f"/api/v1/projects/{restored_id}/chapters", headers=restored_headers)
    assert chapters.status_code == 200, chapters.text
    assert len(chapters.json()["data"]) == 1
    detail = client.get(
        f"/api/v1/projects/{restored_id}/chapters/{state['chapter']['id']}",
        headers=restored_headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["body"] == "第二版"

    source_project, _ = open_project(client, auth_headers, state["projectRoot"])
    assert source_project["projectId"] == state["project"]["projectId"]
    assert all(
        (state["projectRoot"] / relative).read_bytes() == content
        for relative, content in source_before.items()
    )


def test_restore_idempotent_retry_keeps_forked_project_id(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    destination = tmp_path / "幂等恢复"
    grant = issue_target_grant(
        client, state["headers"], state["project"]["projectId"],
        GrantKind.RESTORE, destination,
    )
    first = post_restore(
        client, state["headers"], state["project"]["projectId"], state["target"],
        state["incremental"]["backupId"], destination, grant, "restore-fork-idempotent",
    )
    retry = post_restore(
        client, state["headers"], state["project"]["projectId"], state["target"],
        state["incremental"]["backupId"], destination, grant, "restore-fork-idempotent",
    )
    assert first.status_code == 201, first.text
    assert retry.status_code == 201, retry.text
    restored_id = first.json()["data"]["projectId"]
    assert restored_id != state["project"]["projectId"]
    assert retry.json()["data"]["projectId"] == restored_id
    assert json.loads((destination / "project.json").read_text("utf-8"))["projectId"] == restored_id


def test_backup_incremental_delete_restores_absent_file(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project_root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, project_root)
    first = create_volume_chapter(
        client, headers, project["projectId"], "保留", "卷一", "create-keep"
    )
    second = create_volume_chapter(
        client, headers, project["projectId"], "删除", "卷一", "create-delete"
    )
    backup_target = tmp_path / "备份"
    full_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    full = post_backup(
        client, headers, project["projectId"], backup_target, full_grant,
        "full", None, "backup-delete-full",
    ).json()["data"]
    (project_root / second["relativePath"]).unlink()
    incremental_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    incremental_response = post_backup(
        client, headers, project["projectId"], backup_target, incremental_grant,
        "incremental", full["backupId"], "backup-delete-incremental",
    )
    assert incremental_response.status_code == 201, incremental_response.text
    incremental = incremental_response.json()["data"]
    entries = read_manifest(backup_target, incremental["backupId"])["entries"]
    delete_entry = next(entry for entry in entries if entry["op"] == "delete")
    assert delete_entry["path"] == second["relativePath"]
    assert delete_entry["hash"] is None
    assert delete_entry["size"] == 0

    destination = tmp_path / "删除项恢复"
    restore_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.RESTORE, destination
    )
    restored = post_restore(
        client, headers, project["projectId"], backup_target,
        incremental["backupId"], destination, restore_grant, "restore-delete",
    )
    assert restored.status_code == 201, restored.text
    assert (destination / first["relativePath"]).is_file()
    assert not (destination / second["relativePath"]).exists()


def test_restore_missing_parent_returns_409_and_creates_nothing(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    backup_target = tmp_path / "备份"
    full_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    full = post_backup(
        client, headers, project["projectId"], backup_target, full_grant,
        "full", None, "backup-parent-full",
    ).json()["data"]
    incremental_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    incremental = post_backup(
        client, headers, project["projectId"], backup_target, incremental_grant,
        "incremental", full["backupId"], "backup-parent-incremental",
    ).json()["data"]
    (backup_target / full["backupId"] / "backup-manifest.json").unlink()
    destination = tmp_path / "缺父恢复"
    restore_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.RESTORE, destination
    )

    response = post_restore(
        client, headers, project["projectId"], backup_target,
        incremental["backupId"], destination, restore_grant, "restore-missing-parent",
    )

    assert response.status_code == 409
    assert not destination.exists()


def test_restore_tampered_payload_returns_409_and_preserves_source(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project_root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, project_root)
    chapter = create_volume_chapter(
        client, headers, project["projectId"], "开篇", "卷一", "create-tampered"
    )
    source_before = (project_root / chapter["relativePath"]).read_bytes()
    backup_target = tmp_path / "备份"
    full_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    full = post_backup(
        client, headers, project["projectId"], backup_target, full_grant,
        "full", None, "backup-tampered-full",
    ).json()["data"]
    payload = backup_target / full["backupId"] / "payload" / chapter["relativePath"]
    payload.write_bytes(b"tampered")
    destination = tmp_path / "篡改恢复"
    restore_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.RESTORE, destination
    )

    response = post_restore(
        client, headers, project["projectId"], backup_target,
        full["backupId"], destination, restore_grant, "restore-tampered",
    )

    assert response.status_code == 409
    assert not destination.exists()
    assert (project_root / chapter["relativePath"]).read_bytes() == source_before


def test_backup_revoked_grant_stops_package_and_skips_success_index(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    backup_target = tmp_path / "备份"
    token = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    context = client.app.state.project_service.context_for(
        UUID(project["projectId"]), headers["X-Page-Token"]
    )
    grant = client.app.state.project_service.one_time_grant_for(
        context, token, GrantKind.BACKUP
    )
    original_write = AtomicFileWriter.write_bytes

    def revoke_after_write(self, path, data, before_state, before_hash):
        result = original_write(self, path, data, before_state, before_hash)
        grant.revoked = True
        return result

    monkeypatch.setattr(AtomicFileWriter, "write_bytes", revoke_after_write)
    response = post_backup(
        client, headers, project["projectId"], backup_target, token,
        "full", None, "backup-revoked",
    )

    assert response.status_code == 403
    assert not (backup_target / "backup-index.json").exists()


def test_backup_failure_does_not_replace_last_successful_backup(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    backup_target = tmp_path / "备份"
    full_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    full_response = post_backup(
        client, headers, project["projectId"], backup_target, full_grant,
        "full", None, "backup-success-before-failure",
    )
    assert full_response.status_code == 201, full_response.text
    full = full_response.json()["data"]
    index_before = (backup_target / "backup-index.json").read_bytes()
    incremental_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )

    def fail_write(*args, **kwargs):
        raise ConflictError("Backup target is not writable")

    monkeypatch.setattr(AtomicFileWriter, "write_bytes", fail_write)
    failed = post_backup(
        client, headers, project["projectId"], backup_target, incremental_grant,
        "incremental", full["backupId"], "backup-failed-after-success",
    )

    assert failed.status_code == 409
    assert (backup_target / "backup-index.json").read_bytes() == index_before
    reused = post_backup(
        client, headers, project["projectId"], backup_target, full_grant,
        "full", None, "backup-reused-grant",
    )
    assert reused.status_code == 403


def test_restore_existing_destination_returns_409_and_preserves_contents(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    backup_target = tmp_path / "备份"
    grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    backup = post_backup(
        client, headers, project["projectId"], backup_target, grant,
        "full", None, "backup-existing-destination",
    ).json()["data"]
    destination = tmp_path / "已有目录"
    destination.mkdir()
    sentinel = destination / "保留.txt"
    sentinel.write_text("do not overwrite", encoding="utf-8")
    restore_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.RESTORE, destination
    )

    response = post_restore(
        client, headers, project["projectId"], backup_target,
        backup["backupId"], destination, restore_grant, "restore-existing",
    )

    assert response.status_code == 409
    assert sentinel.read_text("utf-8") == "do not overwrite"


def test_restore_tampered_manifest_returns_409_before_creating_destination(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    backup_target = tmp_path / "备份"
    grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.BACKUP, backup_target
    )
    backup = post_backup(
        client, headers, project["projectId"], backup_target, grant,
        "full", None, "backup-manifest-tamper",
    ).json()["data"]
    manifest_path = backup_target / backup["backupId"] / "backup-manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    manifest["fileCount"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    destination = tmp_path / "清单篡改恢复"
    restore_grant = issue_target_grant(
        client, headers, project["projectId"], GrantKind.RESTORE, destination
    )

    response = post_restore(
        client, headers, project["projectId"], backup_target,
        backup["backupId"], destination, restore_grant, "restore-manifest-tamper",
    )

    assert response.status_code == 409
    assert not destination.exists()


def test_backup_status_records_last_success_and_independent_disk(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch,
):
    from app.storage import backup as backup_storage

    monkeypatch.setattr(
        backup_storage,
        "_fault_domain_profile",
        lambda project_root, target: ("independent-disk", True, True),
    )
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    project_id = project["projectId"]
    create_volume_chapter(
        client, headers, project_id, "开篇", "卷一", "status-backup-chapter"
    )
    target = tmp_path / "第二块盘"

    empty = client.get(
        f"/api/v1/projects/{project_id}/backup-status", headers=headers
    )
    assert empty.status_code == 200, empty.text
    assert empty.json()["data"]["lastSuccessAt"] is None
    assert empty.json()["data"]["targets"] == []

    full, _ = create_backup(
        client, headers, project_id, target, "full", None, "status-backup-full"
    )
    assert full["faultDomain"] == "independent-disk"
    assert full["independentFaultDomain"] is True
    assert full["rpoVerified"] is True

    status = client.get(
        f"/api/v1/projects/{project_id}/backup-status", headers=headers
    ).json()["data"]
    assert status["lastBackupId"] == full["backupId"]
    assert status["lastSuccessAt"] == full["timestamp"]
    assert status["lastKind"] == "full"
    assert status["lastTarget"] == str(target)
    assert status["targets"][0] == str(target)
    assert status["faultDomain"] == "independent-disk"
    assert status["independentFaultDomain"] is True
    assert status["rpoVerified"] is True
    persisted = json.loads((root / "project.json").read_text("utf-8"))
    assert persisted["backup"]["lastBackupId"] == full["backupId"]
    assert persisted["backup"]["lastIndependentFaultDomain"] is True

    grant = issue_target_grant(
        client, headers, project_id, GrantKind.RESTORE, target
    )
    listed = client.post(
        f"/api/v1/projects/{project_id}/backup-lookups",
        headers=headers,
        json={"target": str(target), "oneTimeGrant": grant},
    )
    assert listed.status_code == 200, listed.text
    first = listed.json()["data"][0]
    assert first["faultDomain"] == "independent-disk"
    assert first["independentFaultDomain"] is True
    assert first["rpoVerified"] is True


def test_backup_status_defaults_to_same_volume_and_restore_fork_clears_history(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    state = build_backup_chain(client, auth_headers, tmp_path)
    project_id = state["project"]["projectId"]
    status = client.get(
        f"/api/v1/projects/{project_id}/backup-status", headers=state["headers"]
    ).json()["data"]
    assert status["lastBackupId"] == state["incremental"]["backupId"]
    assert status["faultDomain"] == "same-volume"
    assert status["independentFaultDomain"] is False
    assert status["rpoVerified"] is False

    destination = tmp_path / "恢复不带备份历史"
    grant = issue_target_grant(
        client, state["headers"], project_id, GrantKind.RESTORE, destination
    )
    restored = post_restore(
        client, state["headers"], project_id, state["target"],
        state["incremental"]["backupId"], destination, grant, "restore-clear-history",
    )
    assert restored.status_code == 201, restored.text
    restored_id = restored.json()["data"]["projectId"]
    restored_project, restored_headers = open_project(client, auth_headers, destination)
    assert restored_project["projectId"] == restored_id
    restored_status = client.get(
        f"/api/v1/projects/{restored_id}/backup-status", headers=restored_headers
    ).json()["data"]
    assert restored_status["lastSuccessAt"] is None
    assert restored_status["targets"] == []
    restored_config = json.loads((destination / "project.json").read_text("utf-8"))
    assert restored_config["backup"]["lastRunAt"] is None
