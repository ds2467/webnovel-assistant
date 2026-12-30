"""B4: online skill marketplace — central registry + client-mode proxy/install/rate."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_client_auth import (
    BOOTSTRAP_HEADERS,
    _build_clients,
    _create_central_user,
)

NEW_GENRE_PACK_IDS = {
    "female-lead-romance", "female-lead-growth",
    "short-drama-hooks", "short-drama-rhythm",
    "suspense-clue-fairplay", "suspense-pacing-twist",
}
LOCAL_PACK = {
    "id": "author-pack-1",
    "name": "作者测试包",
    "version": "1.0.0",
    "author": "石三",
    "description": "用于在线广场回归测试的声明式技能包",
    "kind": "template",
    "tags": ["测试", "女频"],
    "prompts": [{"title": "上架模板", "category": "大纲", "content": "围绕{{主题}}写一个三章大纲。"}],
    "knowledgeCards": [{"title": "上架知识卡", "tag": "测试", "content": "一张用于在线广场测试的知识卡。"}],
}


def test_central_market_seeds_official_packs_and_public_browse(tmp_path: Path):
    central, _client = _build_clients(tmp_path)
    with central:
        listed = central.get("/api/central/market/packs")
        assert listed.status_code == 200, listed.text
        view = listed.json()["data"]
        assert view["available"] is True
        assert view["total"] == len(view["packs"]) == 12
        ids = {pack["id"] for pack in view["packs"]}
        assert NEW_GENRE_PACK_IDS <= ids
        assert all(pack["official"] for pack in view["packs"])
        assert all(pack["mine"] is False for pack in view["packs"])
        female = next(pack for pack in view["packs"] if pack["id"] == "female-lead-romance")
        assert female["name"] == "女频感情线心法包"
        assert female["promptCount"] == 2 and female["cardCount"] == 6
        assert female["ownerName"] == "拾墨官方" and female["downloads"] == 0
        assert female["ratingAverage"] == 0 and female["ratingCount"] == 0
        assert female["myRating"] is None

        filtered = central.get(
            "/api/central/market/packs",
            params={"query": "女频", "tag": "女频", "sort": "rating"},
        ).json()["data"]
        assert filtered["total"] == 2
        assert filtered["sort"] == "rating"
        assert all("女频" in pack["tags"] for pack in filtered["packs"])

        short_dramas = central.get(
            "/api/central/market/packs", params={"tag": "短剧"}
        ).json()["data"]
        assert short_dramas["total"] == 2

        detail = central.get("/api/central/market/packs/female-lead-growth")
        assert detail.status_code == 200
        assert detail.json()["data"]["name"] == "女频大女主成长线包"
        assert central.get("/api/central/market/packs/no-such-pack").status_code == 404

        # 写接口需要登录与 CSRF
        anonymous = central.post(
            "/api/central/market/packs",
            json={"package": {"id": "anon-pack", "name": "匿名包",
                              "prompts": [{"title": "t", "content": "c"}]}},
        )
        assert anonymous.status_code == 401
        assert central.post(
            "/api/central/market/packs/female-lead-romance/downloads", json={}
        ).status_code == 401
        assert central.post(
            "/api/central/market/packs/female-lead-romance/ratings",
            json={"stars": 5},
        ).status_code == 401


def test_client_online_plaza_publish_rate_install_and_unpublish(tmp_path: Path):
    central, client = _build_clients(tmp_path)
    with central, client:
        setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert setup.status_code == 201, setup.text
        headers = BOOTSTRAP_HEADERS

        # 1) 在线广场可用：官方 12 个包，支持搜索 / 标签 / 排序
        listed = client.get("/api/v1/marketplace/online", headers=headers)
        assert listed.status_code == 200, listed.text
        view = listed.json()["data"]
        assert view["available"] is True and view["total"] == 12
        assert any(pack["id"] == "female-lead-romance" and pack["official"] for pack in view["packs"])
        filtered = client.get(
            "/api/v1/marketplace/online",
            headers=headers,
            params={"query": "女频", "tag": "女频", "sort": "rating"},
        ).json()["data"]
        assert filtered["total"] == 2
        assert all("女频" in pack["tags"] for pack in filtered["packs"])

        # 2) 上架本地导入的技能包（写接口需 CSRF）
        imported = client.post("/api/v1/marketplace/plugins", headers=headers, json=LOCAL_PACK)
        assert imported.status_code == 201, imported.text
        no_csrf = client.post(
            "/api/v1/marketplace/online/publish",
            headers={"Authorization": headers["Authorization"]},
            json={"packId": "author-pack-1"},
        )
        assert no_csrf.status_code == 401
        published = client.post(
            "/api/v1/marketplace/online/publish",
            headers=headers,
            json={"packId": "author-pack-1"},
        )
        assert published.status_code == 200, published.text
        pack = published.json()["data"]["pack"]
        assert pack["id"] == "author-pack-1" and pack["mine"] is True and pack["official"] is False
        assert pack["ownerName"] == "石三"
        assert pack["promptTitles"] == ["上架模板"] and pack["cardTitles"] == ["上架知识卡"]
        # 不存在的本地包
        missing = client.post(
            "/api/v1/marketplace/online/publish", headers=headers, json={"packId": "missing-pack"}
        )
        assert missing.status_code == 404

        # 再次上架本人同一技能包视为更新，不产生重复
        updated_pack = {**LOCAL_PACK, "version": "1.1.0", "description": "更新后的描述"}
        assert client.post(
            "/api/v1/marketplace/plugins", headers=headers, json=updated_pack
        ).status_code == 422  # 本地同 ID 已存在（更新需走删除或在线安装覆盖）
        # 用另一个 ID 重新上架以便测试更新
        second = {**LOCAL_PACK, "id": "author-pack-2", "name": "作者测试包二"}
        assert client.post("/api/v1/marketplace/plugins", headers=headers, json=second).status_code == 201
        first_publish = client.post(
            "/api/v1/marketplace/online/publish", headers=headers, json={"packId": "author-pack-2"}
        )
        assert first_publish.status_code == 200
        republished = client.post(
            "/api/v1/marketplace/online/publish", headers=headers, json={"packId": "author-pack-2"}
        )
        assert republished.status_code == 200
        search = client.get(
            "/api/v1/marketplace/online", headers=headers, params={"query": "作者测试包二"}
        ).json()["data"]
        assert search["total"] == 1

        # 3) 另一个账号不能占用或覆盖已有 ID，但可以评分、下载与安装
        admin_session = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]
        _create_central_user(central, admin_session, "writer1")
        client.post("/api/auth/logout", headers=headers)
        login = client.post(
            "/api/auth/login",
            headers=headers,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        other_local = {**LOCAL_PACK, "name": "别人的测试包", "prompts": [
            {"title": "别的模板", "content": "别的正文"}
        ]}
        assert client.post("/api/v1/marketplace/plugins", headers=headers, json=other_local).status_code == 201
        conflict = client.post(
            "/api/v1/marketplace/online/publish", headers=headers, json={"packId": "author-pack-1"}
        )
        assert conflict.status_code == 422
        assert "已被其他作者占用" in conflict.json()["message"]
        official_conflict = client.post(
            "/api/v1/marketplace/online/publish",
            headers=headers,
            json={"packId": "female-lead-romance"},
        )
        assert official_conflict.status_code == 422
        assert "官方内置技能包不可被覆盖" in official_conflict.json()["message"]

        # 4) 评分：1–5 星，重复评分覆盖旧值，不重复计数
        rated = client.post(
            "/api/v1/marketplace/online/packs/author-pack-1/ratings",
            headers=headers,
            json={"stars": 5},
        )
        assert rated.status_code == 200, rated.text
        assert rated.json()["data"] == {
            "packId": "author-pack-1", "ratingAverage": 5.0, "ratingCount": 1, "myRating": 5,
        }
        re_rated = client.post(
            "/api/v1/marketplace/online/packs/author-pack-1/ratings",
            headers=headers,
            json={"stars": 3},
        ).json()["data"]
        assert re_rated == {
            "packId": "author-pack-1", "ratingAverage": 3.0, "ratingCount": 1, "myRating": 3,
        }
        invalid_stars = client.post(
            "/api/v1/marketplace/online/packs/author-pack-1/ratings",
            headers=headers,
            json={"stars": 6},
        )
        assert invalid_stars.status_code == 400
        missing_pack = client.post(
            "/api/v1/marketplace/online/packs/no-such-pack/ratings",
            headers=headers,
            json={"stars": 4},
        )
        assert missing_pack.status_code == 404

        # 5) 下载并安装到本地素材库
        installed = client.post(
            "/api/v1/marketplace/online/packs/author-pack-1/install", headers=headers
        )
        assert installed.status_code == 200, installed.text
        install = installed.json()["data"]
        assert install["packId"] == "author-pack-1"
        assert install["name"] == "作者测试包" and install["version"] == "1.0.0"
        assert install["promptsAdded"] == 1 and install["cardsAdded"] == 1
        assert install["downloads"] == 1
        assert install["ratingAverage"] == 3.0 and install["ratingCount"] == 1
        assert install["myRating"] == 3

        market = client.get("/api/v1/marketplace", headers=headers).json()["data"]
        mine = next(item for item in market["packs"] if item["id"] == "author-pack-1")
        assert mine["installed"] is True and mine["builtin"] is False
        assert mine["promptCount"] == 1 and mine["cardCount"] == 1
        prompts = client.get("/api/v1/library/prompts", headers=headers).json()["data"]
        cards = client.get("/api/v1/library/knowledge-cards", headers=headers).json()["data"]
        assert any(item["title"] == "上架模板" for item in prompts)
        assert any(item["title"] == "上架知识卡" for item in cards)

        # 重复安装同版本：不重复写入条目，下载次数仍递增
        reinstalled = client.post(
            "/api/v1/marketplace/online/packs/author-pack-1/install", headers=headers
        ).json()["data"]
        assert reinstalled["promptsAdded"] == 0 and reinstalled["cardsAdded"] == 0
        assert "已安装" in reinstalled["note"]
        assert reinstalled["downloads"] == 2
        prompts_after = client.get("/api/v1/library/prompts", headers=headers).json()["data"]
        assert len(prompts_after) == len(prompts)

        # 6) 下架：非作者无权下架；确认短语必须匹配；作者下架后从广场消失
        not_owner = client.request(
            "DELETE",
            "/api/v1/marketplace/online/packs/author-pack-1",
            headers=headers,
            json={"confirmation": "确认下架"},
        )
        assert not_owner.status_code == 403
        official_remove = client.request(
            "DELETE",
            "/api/v1/marketplace/online/packs/female-lead-romance",
            headers=headers,
            json={"confirmation": "确认下架"},
        )
        assert official_remove.status_code == 403

        client.post("/api/auth/logout", headers=headers)
        relogin = client.post(
            "/api/auth/login",
            headers=headers,
            json={"username": "author", "password": "strong-pass-1"},
        )
        assert relogin.status_code == 200, relogin.text
        no_confirm = client.request(
            "DELETE",
            "/api/v1/marketplace/online/packs/author-pack-1",
            headers=headers,
            json={"confirmation": "取消"},
        )
        assert no_confirm.status_code == 422
        removed = client.request(
            "DELETE",
            "/api/v1/marketplace/online/packs/author-pack-1",
            headers=headers,
            json={"confirmation": "确认下架"},
        )
        assert removed.status_code == 200, removed.text
        assert removed.json()["data"] == {"packId": "author-pack-1"}
        after = client.get(
            "/api/v1/marketplace/online", headers=headers, params={"query": "作者测试包"}
        ).json()["data"]
        assert all(item["id"] != "author-pack-1" for item in after["packs"])

        # 下架后可再次上架同一 ID
        again = client.post(
            "/api/v1/marketplace/online/publish", headers=headers, json={"packId": "author-pack-1"}
        )
        assert again.status_code == 200
        assert again.json()["data"]["pack"]["downloads"] == 0

        # 安装不存在的在线技能包 → 404
        missing_install = client.post(
            "/api/v1/marketplace/online/packs/no-such-pack/install", headers=headers
        )
        assert missing_install.status_code == 404


def test_online_plaza_reports_unavailable_in_personal_mode(
    client: TestClient, auth_headers: dict[str, str]
):
    listed = client.get("/api/v1/marketplace/online", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    view = listed.json()["data"]
    assert view["available"] is False
    assert view["packs"] == [] and view["total"] == 0
    assert "个人单机模式" in view["note"]

    publish = client.post(
        "/api/v1/marketplace/online/publish",
        headers=auth_headers,
        json={"packId": "suspense-starter"},
    )
    assert publish.status_code == 422
    assert "个人单机模式" in publish.json()["message"]
    install = client.post(
        "/api/v1/marketplace/online/packs/suspense-starter/install", headers=auth_headers
    )
    assert install.status_code == 422
    rate = client.post(
        "/api/v1/marketplace/online/packs/suspense-starter/ratings",
        headers=auth_headers,
        json={"stars": 5},
    )
    assert rate.status_code == 422
