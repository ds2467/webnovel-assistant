"""B4: central online skill marketplace (publish, browse, download, rate).

The plaza is a central-service registry of deterministic declarative packs
(prompt templates + knowledge cards). It intentionally carries no pricing or
revenue-sharing fields: authors share skills, ratings and download counts are
social signals only. All packs are validated through :class:`PluginPackage`
before they are stored, so nothing executable can ever be uploaded.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import threading

from app.contracts.marketplace import (
    OnlineMarketplaceView,
    OnlinePackDownloadResult,
    OnlinePackRatingRequest,
    OnlinePackRatingResult,
    OnlinePackUnpublishResult,
    OnlinePackView,
    PluginKnowledgeItem,
    PluginPackage,
    PluginPromptItem,
)
from app.domain.marketplace_packs import builtin_packs
from app.models import (
    AuthorizationError,
    BusinessRuleError,
    NotFoundError,
)
from app.storage.central_db import CentralDB

OFFICIAL_OWNER_ID = "official"
OFFICIAL_OWNER_NAME = "拾墨官方"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _clean_package(package: PluginPackage, fallback_author: str) -> PluginPackage:
    name = package.name.strip()
    if not name:
        raise BusinessRuleError("技能包名称不能为空")
    return package.model_copy(update={
        "name": name,
        "author": package.author.strip() or fallback_author,
        "description": package.description.strip(),
        "version": package.version.strip() or "1.0.0",
        "tags": [str(tag).strip()[:30] for tag in package.tags if str(tag).strip()][:12],
        "prompts": [
            PluginPromptItem(
                title=item.title.strip(),
                category=item.category.strip(),
                content=item.content.strip(),
            )
            for item in package.prompts
        ],
        "knowledge_cards": [
            PluginKnowledgeItem(
                title=item.title.strip(),
                tag=item.tag.strip(),
                content=item.content.strip(),
            )
            for item in package.knowledge_cards
        ],
    })


def _package_payload(package: PluginPackage) -> str:
    return json.dumps(package.model_dump(mode="json", by_alias=True), ensure_ascii=False)


class CentralMarketService:
    """Registry backing ``/api/central/market/*``."""

    def __init__(self, db: CentralDB):
        self._db = db
        self._lock = threading.RLock()
        self.ensure_seeded()

    # --- seeding ---------------------------------------------------------

    def ensure_seeded(self) -> None:
        """Ship the built-in official packs to the plaza; idempotent on restart."""

        with self._lock:
            now = _iso(_utc_now())
            with self._db.write() as conn:
                for pack in builtin_packs():
                    payload = _package_payload(pack)
                    row = conn.execute(
                        "SELECT package_json FROM market_packs WHERE id = ?", (pack.id,)
                    ).fetchone()
                    if row is None:
                        conn.execute(
                            """INSERT INTO market_packs (
                                   id, owner_id, owner_name, name, version, author,
                                   description, kind, tags, package_json, official,
                                   downloads, rating_sum, rating_count, created_at, updated_at
                               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 0, 0, ?, ?)""",
                            (
                                pack.id, OFFICIAL_OWNER_ID, OFFICIAL_OWNER_NAME,
                                pack.name, pack.version, pack.author or OFFICIAL_OWNER_NAME,
                                pack.description, pack.kind,
                                json.dumps(pack.tags, ensure_ascii=False), payload,
                                now, now,
                            ),
                        )
                    elif row["package_json"] != payload:
                        # 官方包内容随版本更新时同步到广场，但保留下载与评分。
                        conn.execute(
                            """UPDATE market_packs
                                  SET name = ?, version = ?, author = ?, description = ?,
                                      kind = ?, tags = ?, package_json = ?, official = 1,
                                      owner_id = ?, owner_name = ?, updated_at = ?
                                WHERE id = ?""",
                            (
                                pack.name, pack.version, pack.author or OFFICIAL_OWNER_NAME,
                                pack.description, pack.kind,
                                json.dumps(pack.tags, ensure_ascii=False), payload,
                                OFFICIAL_OWNER_ID, OFFICIAL_OWNER_NAME, now, pack.id,
                            ),
                        )

    # --- views -----------------------------------------------------------

    @staticmethod
    def _view(
        row,
        *,
        user_id: str | None = None,
        my_rating: int | None = None,
    ) -> OnlinePackView:
        package = PluginPackage.model_validate_json(row["package_json"])
        try:
            tags = [str(tag) for tag in json.loads(row["tags"] or "[]")]
        except ValueError:
            tags = []
        rating_count = int(row["rating_count"] or 0)
        rating_sum = int(row["rating_sum"] or 0)
        average = round(rating_sum / rating_count, 2) if rating_count else 0.0
        official = bool(row["official"]) or row["owner_id"] == OFFICIAL_OWNER_ID
        return OnlinePackView(
            id=row["id"],
            name=row["name"],
            version=row["version"],
            author=row["author"] or "",
            owner_name=row["owner_name"] or "",
            description=row["description"] or "",
            kind=package.kind if package.kind in {"template", "plugin", "pack"} else "pack",
            tags=tags,
            prompt_count=len(package.prompts),
            card_count=len(package.knowledge_cards),
            prompt_titles=[item.title for item in package.prompts],
            card_titles=[item.title for item in package.knowledge_cards],
            downloads=int(row["downloads"] or 0),
            rating_average=min(average, 5.0),
            rating_count=rating_count,
            my_rating=my_rating,
            mine=bool(user_id) and not official and row["owner_id"] == user_id,
            official=official,
            published_at=_parse(row["created_at"]),
            updated_at=_parse(row["updated_at"]),
        )

    def _my_ratings(self, user_id: str | None) -> dict[str, int]:
        if not user_id:
            return {}
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT pack_id, stars FROM market_pack_ratings WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        return {row["pack_id"]: int(row["stars"]) for row in rows}

    def _require_row(self, conn, pack_id: str):
        row = conn.execute(
            "SELECT * FROM market_packs WHERE id = ?", (pack_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("技能包不存在或已下架")
        return row

    # --- queries ---------------------------------------------------------

    def list_packs(
        self,
        *,
        query: str = "",
        tag: str = "",
        sort: str = "hot",
        user_id: str | None = None,
    ) -> OnlineMarketplaceView:
        keyword = (query or "").strip().lower()
        wanted_tag = (tag or "").strip()
        order = sort if sort in {"hot", "new", "rating"} else "hot"
        with self._db.read() as conn:
            rows = conn.execute("SELECT * FROM market_packs").fetchall()
        ratings = self._my_ratings(user_id)
        views: list[OnlinePackView] = []
        for row in rows:
            view = self._view(row, user_id=user_id, my_rating=ratings.get(row["id"]))
            if wanted_tag and wanted_tag not in view.tags:
                continue
            if keyword:
                haystack = " ".join([
                    view.id, view.name, view.description, view.author,
                    view.owner_name, " ".join(view.tags),
                ]).lower()
                if keyword not in haystack:
                    continue
            views.append(view)
        if order == "new":
            views.sort(key=lambda item: (item.updated_at, item.id), reverse=True)
        elif order == "rating":
            views.sort(
                key=lambda item: (
                    item.rating_average, item.rating_count, item.downloads, item.id
                ),
                reverse=True,
            )
        else:
            views.sort(
                key=lambda item: (
                    item.downloads, item.rating_average, item.rating_count, item.updated_at, item.id
                ),
                reverse=True,
            )
        return OnlineMarketplaceView(
            packs=views,
            total=len(views),
            query=(query or "").strip(),
            tag=wanted_tag,
            sort=order,
        )

    def get_pack(self, pack_id: str, *, user_id: str | None = None) -> OnlinePackView:
        with self._db.read() as conn:
            row = self._require_row(conn, pack_id)
        rating = None
        if user_id:
            with self._db.read() as conn:
                found = conn.execute(
                    "SELECT stars FROM market_pack_ratings WHERE pack_id = ? AND user_id = ?",
                    (pack_id, user_id),
                ).fetchone()
            rating = int(found["stars"]) if found else None
        return self._view(row, user_id=user_id, my_rating=rating)

    # --- mutations -------------------------------------------------------

    def publish(
        self,
        *,
        user_id: str,
        display_name: str,
        package: PluginPackage,
    ) -> OnlinePackView:
        cleaned = _clean_package(package, display_name or "匿名作者")
        payload = _package_payload(cleaned)
        now = _iso(_utc_now())
        with self._lock, self._db.write() as conn:
            row = conn.execute(
                "SELECT * FROM market_packs WHERE id = ?", (cleaned.id,)
            ).fetchone()
            if row is None:
                conn.execute(
                    """INSERT INTO market_packs (
                           id, owner_id, owner_name, name, version, author,
                           description, kind, tags, package_json, official,
                           downloads, rating_sum, rating_count, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?, ?)""",
                    (
                        cleaned.id, user_id, display_name or "", cleaned.name, cleaned.version,
                        cleaned.author, cleaned.description, cleaned.kind,
                        json.dumps(cleaned.tags, ensure_ascii=False), payload,
                        now, now,
                    ),
                )
            elif bool(row["official"]) or row["owner_id"] == OFFICIAL_OWNER_ID:
                raise BusinessRuleError("官方内置技能包不可被覆盖，请更换技能包 ID")
            elif row["owner_id"] != user_id:
                raise BusinessRuleError("该技能包 ID 已被其他作者占用，请更换 ID")
            else:
                conn.execute(
                    """UPDATE market_packs
                          SET owner_name = ?, name = ?, version = ?, author = ?,
                              description = ?, kind = ?, tags = ?, package_json = ?,
                              updated_at = ?
                        WHERE id = ?""",
                    (
                        display_name or "", cleaned.name, cleaned.version, cleaned.author,
                        cleaned.description, cleaned.kind,
                        json.dumps(cleaned.tags, ensure_ascii=False), payload,
                        now, cleaned.id,
                    ),
                )
        return self.get_pack(cleaned.id, user_id=user_id)

    def download(self, pack_id: str, *, user_id: str) -> OnlinePackDownloadResult:
        now = _iso(_utc_now())
        with self._lock, self._db.write() as conn:
            row = self._require_row(conn, pack_id)
            conn.execute(
                "UPDATE market_packs SET downloads = downloads + 1 WHERE id = ?",
                (pack_id,),
            )
            conn.execute(
                "INSERT INTO market_pack_downloads (pack_id, user_id, downloaded_at) VALUES (?, ?, ?)",
                (pack_id, user_id, now),
            )
            updated = conn.execute(
                "SELECT * FROM market_packs WHERE id = ?", (pack_id,)
            ).fetchone()
        package = PluginPackage.model_validate_json(row["package_json"])
        rating = None
        with self._db.read() as conn:
            found = conn.execute(
                "SELECT stars FROM market_pack_ratings WHERE pack_id = ? AND user_id = ?",
                (pack_id, user_id),
            ).fetchone()
        rating = int(found["stars"]) if found else None
        return OnlinePackDownloadResult(
            package=package,
            pack=self._view(updated, user_id=user_id, my_rating=rating),
        )

    def rate(
        self,
        pack_id: str,
        *,
        user_id: str,
        payload: OnlinePackRatingRequest,
    ) -> OnlinePackRatingResult:
        now = _iso(_utc_now())
        comment = payload.comment.strip()
        with self._lock, self._db.write() as conn:
            self._require_row(conn, pack_id)
            conn.execute(
                """INSERT INTO market_pack_ratings
                       (pack_id, user_id, stars, comment, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(pack_id, user_id) DO UPDATE SET
                       stars = excluded.stars,
                       comment = excluded.comment,
                       updated_at = excluded.updated_at""",
                (pack_id, user_id, payload.stars, comment, now, now),
            )
            conn.execute(
                """UPDATE market_packs
                      SET rating_sum = COALESCE(
                              (SELECT SUM(stars) FROM market_pack_ratings WHERE pack_id = ?), 0),
                          rating_count = (
                              SELECT COUNT(*) FROM market_pack_ratings WHERE pack_id = ?)
                    WHERE id = ?""",
                (pack_id, pack_id, pack_id),
            )
            row = conn.execute(
                "SELECT rating_sum, rating_count FROM market_packs WHERE id = ?",
                (pack_id,),
            ).fetchone()
        count = int(row["rating_count"] or 0)
        total = int(row["rating_sum"] or 0)
        return OnlinePackRatingResult(
            pack_id=pack_id,
            rating_average=round(total / count, 2) if count else 0.0,
            rating_count=count,
            my_rating=payload.stars,
        )

    def unpublish(
        self,
        pack_id: str,
        *,
        user_id: str,
        is_admin: bool = False,
    ) -> OnlinePackUnpublishResult:
        with self._lock, self._db.write() as conn:
            row = self._require_row(conn, pack_id)
            official = bool(row["official"]) or row["owner_id"] == OFFICIAL_OWNER_ID
            if official and not is_admin:
                raise AuthorizationError("官方内置技能包只能由管理员下架")
            if not official and row["owner_id"] != user_id and not is_admin:
                raise AuthorizationError("只能下架自己上架的技能包")
            conn.execute("DELETE FROM market_packs WHERE id = ?", (pack_id,))
        return OnlinePackUnpublishResult(pack_id=pack_id)


__all__ = [
    "CentralMarketService",
    "OFFICIAL_OWNER_ID",
    "OFFICIAL_OWNER_NAME",
]
