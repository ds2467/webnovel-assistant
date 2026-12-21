"""P0-2 API: local compliance check + formatting preview (no model, no writes)."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import open_project


def test_compliance_check_reports_issues_and_requires_session(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品合规")
    pid = project["projectId"]

    # Without a page session the project boundary closes.
    no_session = client.post(
        f"/api/v1/projects/{pid}/compliance/check", headers=auth_headers,
        json={"text": "正文"},
    )
    assert no_session.status_code in (401, 403), no_session.text

    resp = client.post(
        f"/api/v1/projects/{pid}/compliance/check", headers=headers,
        json={"text": "他即然说加微信,真的吗...“没关完"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["issueCount"] == len(data["issues"])
    assert data["highCount"] >= 1
    assert any(issue["category"] == "risk" for issue in data["issues"])
    assert any(issue["category"] == "typo" for issue in data["issues"])
    assert any(issue["category"] == "punctuation" for issue in data["issues"])

    clean = client.post(
        f"/api/v1/projects/{pid}/compliance/check", headers=headers,
        json={"text": "雨夜里，他推开了门。"},
    )
    assert clean.status_code == 200, clean.text
    assert clean.json()["data"]["issueCount"] == 0


def test_compliance_format_preview_is_idempotent(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品排版")
    pid = project["projectId"]

    resp = client.post(
        f"/api/v1/projects/{pid}/compliance/format", headers=headers,
        json={"text": "第一段,他说:好...  \n\n\n第二段!版本 2.0 保留."},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["totalParagraphs"] == 2
    assert data["changedParagraphs"] == 2
    assert data["text"] == "　　第一段，他说：好……\n　　第二段！版本 2.0 保留。"

    again = client.post(
        f"/api/v1/projects/{pid}/compliance/format", headers=headers,
        json={"text": data["text"]},
    )
    assert again.status_code == 200, again.text
    assert again.json()["data"]["changedParagraphs"] == 0

    raw = client.post(
        f"/api/v1/projects/{pid}/compliance/format", headers=headers,
        json={"text": "甲,乙。", "indent": False, "normalizePunctuation": False},
    )
    assert raw.status_code == 200, raw.text
    assert raw.json()["data"]["text"] == "甲,乙。"