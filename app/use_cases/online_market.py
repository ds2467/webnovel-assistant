"""B4: local orchestration for the online skill marketplace.

In client mode the local app proxies the central registry through
:class:`ClientSessionService`; in personal (single-machine) mode the online
plaza is simply unavailable and reports a friendly note. Installing a pack
from the plaza downloads the declarative package and writes it into the local
library via :meth:`MarketplaceService.install_online_package`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.contracts.marketplace import (
    ONLINE_UNPUBLISH_CONFIRMATION,
    OnlineMarketplaceView,
    OnlinePackDownloadResult,
    OnlinePackInstallResult,
    OnlinePackPublishResult,
    OnlinePackRatingRequest,
    OnlinePackRatingResult,
    OnlinePackUnpublishResult,
    OnlinePackView,
)
from app.models import BusinessRuleError, WorkbenchError
from app.use_cases.marketplace import MarketplaceService

if TYPE_CHECKING:
    from app.use_cases.client_auth import ClientSessionService

PERSONAL_MODE_NOTE = "当前为个人单机模式，未连接中央服务，无法访问在线技能广场。"
VALID_SORTS = {"hot", "new", "rating"}


class OnlineMarketService:
    def __init__(
        self,
        marketplace: MarketplaceService,
        sessions: "ClientSessionService | None" = None,
    ):
        self._marketplace = marketplace
        self._sessions = sessions

    def _require_sessions(self) -> "ClientSessionService":
        if self._sessions is None:
            raise BusinessRuleError(PERSONAL_MODE_NOTE)
        return self._sessions

    def list(self, *, query: str = "", tag: str = "", sort: str = "hot") -> OnlineMarketplaceView:
        effective_sort = sort if sort in VALID_SORTS else "hot"
        if self._sessions is None:
            return OnlineMarketplaceView(
                available=False,
                note=PERSONAL_MODE_NOTE,
                query=query.strip(),
                tag=tag.strip(),
                sort=effective_sort,
            )
        try:
            raw = self._sessions.market_list(
                query=query, tag=tag, sort=effective_sort
            )
        except WorkbenchError as exc:
            return OnlineMarketplaceView(
                available=False,
                note=f"无法访问在线技能广场：{exc}",
                query=query.strip(),
                tag=tag.strip(),
                sort=effective_sort,
            )
        return OnlineMarketplaceView.model_validate(raw)

    def publish(self, pack_id: str) -> OnlinePackPublishResult:
        sessions = self._require_sessions()
        package = self._marketplace.export_package(pack_id)
        raw = sessions.market_publish(package.model_dump(mode="json", by_alias=True))
        return OnlinePackPublishResult(pack=OnlinePackView.model_validate(raw))

    def install(self, pack_id: str) -> OnlinePackInstallResult:
        sessions = self._require_sessions()
        raw = sessions.market_download(pack_id)
        download = OnlinePackDownloadResult.model_validate(raw)
        result, note = self._marketplace.install_online_package(download.package)
        return OnlinePackInstallResult(
            pack_id=download.pack.id,
            name=download.pack.name,
            version=download.pack.version,
            prompts_added=result.prompts_added,
            cards_added=result.cards_added,
            installed_at=result.installed_at,
            downloads=download.pack.downloads,
            rating_average=download.pack.rating_average,
            rating_count=download.pack.rating_count,
            my_rating=download.pack.my_rating,
            note=note,
        )

    def rate(
        self, pack_id: str, payload: OnlinePackRatingRequest
    ) -> OnlinePackRatingResult:
        sessions = self._require_sessions()
        raw = sessions.market_rate(
            pack_id, payload.model_dump(mode="json", by_alias=True)
        )
        return OnlinePackRatingResult.model_validate(raw)

    def unpublish(self, pack_id: str, confirmation: str) -> OnlinePackUnpublishResult:
        if confirmation != ONLINE_UNPUBLISH_CONFIRMATION:
            raise BusinessRuleError(
                f"下架技能包需要明确确认「{ONLINE_UNPUBLISH_CONFIRMATION}」"
            )
        sessions = self._require_sessions()
        raw = sessions.market_unpublish(pack_id)
        return OnlinePackUnpublishResult.model_validate(raw)


__all__ = ["OnlineMarketService", "PERSONAL_MODE_NOTE"]
