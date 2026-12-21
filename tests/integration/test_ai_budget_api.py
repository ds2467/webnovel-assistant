"""AI budget API: set/clear caps, warn and block paid generations when reached."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_generation_idempotency import configure


def test_budget_caps_roundtrip_warn_and_block_generation(
    client: TestClient, auth_headers, tmp_path: Path
):
    # Every configured call reports 120+40 tokens => ¥0.0002 per call.
    calls = configure(client, tmp_path, ["第一次生成的草稿。", "预算恢复后的草稿。"])
    project, headers = open_project(client, auth_headers, tmp_path / "作品预算")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-budget")
    payload = {"chapterId": chapter["id"], "instruction": "冷静克制", "consentSendContext": True}

    initial = client.get(f"/api/v1/projects/{pid}/cost-ledger", headers=headers)
    assert initial.status_code == 200, initial.text
    assert initial.json()["data"]["budget"]["level"] == "unconfigured"

    # Invalid caps are rejected with a typed business rule error.
    bad = client.put(
        f"/api/v1/projects/{pid}/cost-ledger/budget",
        headers=headers,
        json={"dailyLimitCny": -1, "monthlyLimitCny": None},
    )
    assert bad.status_code == 422, bad.text
    assert bad.json()["code"] == "BUSINESS_RULE_FAILED"

    # Daily cap of one call's cost: the first call is allowed and exhausts it.
    saved = client.put(
        f"/api/v1/projects/{pid}/cost-ledger/budget",
        headers=headers,
        json={"dailyLimitCny": 0.0002, "monthlyLimitCny": 10},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["budget"]["level"] == "ok"
    assert saved.json()["data"]["budget"]["dailyLimitCny"] == 0.0002
    assert saved.json()["data"]["budget"]["monthlyLimitCny"] == 10

    first = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "budget-draft-1"},
        json=payload,
    )
    assert first.status_code == 200, first.text
    assert calls["n"] == 1

    after_first = client.get(f"/api/v1/projects/{pid}/cost-ledger", headers=headers).json()["data"]
    budget = after_first["budget"]
    assert budget["level"] == "exceeded"
    assert budget["todayCostCny"] == 0.0002 and budget["monthCostCny"] == 0.0002
    assert "今日 AI 预算已用完" in budget["message"]

    # The next paid call is blocked before reaching the provider.
    blocked = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "budget-draft-2"},
        json=payload,
    )
    assert blocked.status_code == 422, blocked.text
    assert blocked.json()["code"] == "AI_BUDGET_EXCEEDED"
    assert "今日 AI 预算已用完" in blocked.json()["message"]
    assert calls["n"] == 1
    ledger_after_block = client.get(
        f"/api/v1/projects/{pid}/cost-ledger", headers=headers
    ).json()["data"]
    assert ledger_after_block["totals"]["calls"] == 1

    # Replaying the already-paid key still returns the persisted result.
    replay = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "budget-draft-1"},
        json=payload,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    assert calls["n"] == 1

    # Warning band: raise the cap so current spend is 80% of it.
    warned = client.put(
        f"/api/v1/projects/{pid}/cost-ledger/budget",
        headers=headers,
        json={"dailyLimitCny": 0.00025, "monthlyLimitCny": None},
    )
    assert warned.status_code == 200, warned.text
    assert warned.json()["data"]["budget"]["level"] == "warning"
    assert "80%" in warned.json()["data"]["budget"]["message"]

    # Raising the daily cap lets generation proceed again; clearing works too.
    raised = client.put(
        f"/api/v1/projects/{pid}/cost-ledger/budget",
        headers=headers,
        json={"dailyLimitCny": 1, "monthlyLimitCny": None},
    )
    assert raised.json()["data"]["budget"]["level"] == "ok"
    second = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "budget-draft-3"},
        json=payload,
    )
    assert second.status_code == 200, second.text
    assert calls["n"] == 2

    cleared = client.put(
        f"/api/v1/projects/{pid}/cost-ledger/budget",
        headers=headers,
        json={"dailyLimitCny": None, "monthlyLimitCny": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["data"]["budget"]["level"] == "unconfigured"
    assert cleared.json()["data"]["budget"]["todayCostCny"] == 0.0004


def test_budget_route_requires_write_credentials(client: TestClient, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品预算鉴权")
    pid = project["projectId"]
    no_csrf = {key: value for key, value in headers.items() if key != "X-CSRF-Token"}
    response = client.put(
        f"/api/v1/projects/{pid}/cost-ledger/budget",
        headers=no_csrf,
        json={"dailyLimitCny": 1, "monthlyLimitCny": None},
    )
    assert response.status_code == 401, response.text