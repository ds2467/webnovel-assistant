"""P3-28: local template / plugin market.

All packs are declarative JSON (prompt templates + knowledge cards). Imported
packages can never carry executable code; installing writes deterministic card
IDs into the studio prompt/knowledge libraries so reinstall and uninstall stay
reversible and idempotent.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.domain.marketplace_packs import builtin_packs
from app.models import (
    BusinessRuleError,
    InstalledPackRecord,
    MarketPackView,
    MarketplaceDocument,
    MarketplaceView,
    NotFoundError,
    PluginInstallResult,
    PluginKnowledgeItem,
    PluginPackage,
    PluginPromptItem,
    PluginUninstallResult,
)
from app.storage.local_library import LocalLibraryStore
from app.use_cases.library_seed import append_pack_items, ensure_builtin_library
from app.use_cases.local_library import LocalLibraryService

DELETE_CONFIRMATION = "确认删除"


class MarketplaceService:
    def __init__(self, store: LocalLibraryStore):
        self._store = store
        self._lock = store.lock
        self._library = LocalLibraryService(store)

    def _all_packages(self, document: MarketplaceDocument) -> list[tuple[PluginPackage, bool]]:
        builtin = [(item, True) for item in builtin_packs()]
        imported = [(item, False) for item in document.packages]
        return [*builtin, *imported]

    def _find_package(self, document: MarketplaceDocument, pack_id: str) -> PluginPackage:
        for item, _ in self._all_packages(document):
            if item.id == pack_id:
                return item
        raise NotFoundError("模板包或插件不存在")

    def _view(self, document: MarketplaceDocument) -> MarketplaceView:
        installed = {item.pack_id: item for item in document.installed}
        packs: list[MarketPackView] = []
        for pack, builtin in self._all_packages(document):
            record = installed.get(pack.id)
            packs.append(MarketPackView(
                id=pack.id,
                name=pack.name,
                version=pack.version,
                author=pack.author,
                description=pack.description,
                kind=pack.kind,
                tags=list(pack.tags),
                prompt_count=len(pack.prompts),
                card_count=len(pack.knowledge_cards),
                prompt_titles=[item.title for item in pack.prompts],
                card_titles=[item.title for item in pack.knowledge_cards],
                builtin=builtin,
                installed=record is not None,
                installed_at=record.installed_at if record else None,
            ))
        return MarketplaceView(
            packs=packs,
            installed_count=len(document.installed),
            prompt_count=sum(item.prompt_count for item in packs if item.installed),
            card_count=sum(item.card_count for item in packs if item.installed),
        )

    def list_view(self) -> MarketplaceView:
        with self._lock:
            ensure_builtin_library(self._store)
            return self._view(self._store.load_marketplace())

    def _clean_package(self, payload: PluginPackage) -> PluginPackage:
        name = payload.name.strip()
        if not name:
            raise BusinessRuleError("插件包名称不能为空")
        return payload.model_copy(update={
            "name": name,
            "author": payload.author.strip(),
            "description": payload.description.strip(),
            "tags": [str(tag).strip()[:30] for tag in payload.tags if str(tag).strip()][:12],
            "prompts": [
                PluginPromptItem(
                    title=item.title.strip(), category=item.category.strip(),
                    content=item.content.strip(),
                )
                for item in payload.prompts
            ],
            "knowledge_cards": [
                PluginKnowledgeItem(
                    title=item.title.strip(), tag=item.tag.strip(),
                    content=item.content.strip(),
                )
                for item in payload.knowledge_cards
            ],
        })

    def import_package(self, payload: PluginPackage) -> MarketplaceView:
        cleaned = self._clean_package(payload)
        with self._lock:
            document = self._store.load_marketplace()
            if any(item.id == cleaned.id for item, _ in self._all_packages(document)):
                raise BusinessRuleError("已存在同 ID 的模板包或插件，请更换 ID 或先移除旧包")
            if any(item.name == cleaned.name for item, _ in self._all_packages(document)):
                raise BusinessRuleError("已存在同名模板包或插件")
            document.packages.append(cleaned)
            self._store.save_marketplace(document)
            return self._view(document)

    def delete_package(self, pack_id: str, confirmation: str) -> MarketplaceView:
        if confirmation != DELETE_CONFIRMATION:
            raise BusinessRuleError("移除插件包需要明确确认")
        with self._lock:
            document = self._store.load_marketplace()
            if any(item.id == pack_id for item in builtin_packs()):
                raise BusinessRuleError("内置模板包不可移除，可先卸载已安装内容")
            if any(item.pack_id == pack_id for item in document.installed):
                raise BusinessRuleError("请先卸载该插件包，再移除插件")
            remaining = [item for item in document.packages if item.id != pack_id]
            if len(remaining) == len(document.packages):
                raise NotFoundError("插件包不存在或已被移除")
            document.packages = remaining
            self._store.save_marketplace(document)
            return self._view(document)

    def _install_locked(
        self, document: MarketplaceDocument, pack: PluginPackage
    ) -> PluginInstallResult:
        """Write pack items into the library and record the install (caller holds lock)."""

        now = datetime.now(timezone.utc)
        prompts_doc = self._store.load_prompts()
        knowledge_doc = self._store.load_knowledge()
        prompt_ids, card_ids, prompts_added, cards_added = append_pack_items(
            pack, prompts_doc, knowledge_doc, now,
        )
        if prompts_added:
            self._store.save_prompts(prompts_doc)
        if cards_added:
            self._store.save_knowledge(knowledge_doc)
        document.installed.append(InstalledPackRecord(
            pack_id=pack.id, name=pack.name, version=pack.version,
            installed_at=now, prompt_ids=prompt_ids, card_ids=card_ids,
        ))
        state = self._store.load_state()
        if pack.id in state.disabled_builtin:
            state = state.model_copy(update={
                "disabled_builtin": [item for item in state.disabled_builtin if item != pack.id],
            })
            self._store.save_state(state)
        self._store.save_marketplace(document)
        return PluginInstallResult(
            pack_id=pack.id, prompts_added=prompts_added,
            cards_added=cards_added, installed_at=now,
        )

    def _uninstall_locked(
        self, document: MarketplaceDocument, pack_id: str
    ) -> PluginUninstallResult:
        """Remove an installed pack's items (caller holds lock and confirmed)."""

        prompts_doc = self._store.load_prompts()
        knowledge_doc = self._store.load_knowledge()
        record = next((item for item in document.installed if item.pack_id == pack_id), None)
        if record is None:
            raise NotFoundError("该模板包尚未安装")
        prompt_set = set(record.prompt_ids)
        card_set = set(record.card_ids)
        remaining_prompts = [item for item in prompts_doc.items if item.id not in prompt_set]
        remaining_cards = [item for item in knowledge_doc.items if item.id not in card_set]
        prompts_removed = len(prompts_doc.items) - len(remaining_prompts)
        cards_removed = len(knowledge_doc.items) - len(remaining_cards)
        if prompts_removed:
            prompts_doc.items = remaining_prompts
            self._store.save_prompts(prompts_doc)
        if cards_removed:
            knowledge_doc.items = remaining_cards
            self._store.save_knowledge(knowledge_doc)
        document.installed = [item for item in document.installed if item.pack_id != pack_id]
        if any(item.id == pack_id for item in builtin_packs()):
            # 作者主动卸载的内置包不再自动装回，可在市场里重新安装。
            state = self._store.load_state()
            if pack_id not in state.disabled_builtin:
                state = state.model_copy(update={
                    "disabled_builtin": [*state.disabled_builtin, pack_id],
                })
                self._store.save_state(state)
        self._store.save_marketplace(document)
        return PluginUninstallResult(
            pack_id=pack_id, prompts_removed=prompts_removed, cards_removed=cards_removed,
        )

    def install(self, pack_id: str) -> PluginInstallResult:
        with self._lock:
            # Make sure shipped prompt templates exist, without auto-installing packs
            # (a built-in pack that was never uninstalled reports「已经安装」below).
            self._library.ensure_builtin_prompts()
            document = self._store.load_marketplace()
            pack = self._find_package(document, pack_id)
            if any(item.pack_id == pack_id for item in document.installed):
                raise BusinessRuleError("该模板包已经安装")
            return self._install_locked(document, pack)

    def uninstall(self, pack_id: str, confirmation: str) -> PluginUninstallResult:
        if confirmation != DELETE_CONFIRMATION:
            raise BusinessRuleError("卸载模板包需要明确确认")
        with self._lock:
            document = self._store.load_marketplace()
            if not any(item.pack_id == pack_id for item in document.installed):
                raise NotFoundError("该模板包尚未安装")
            return self._uninstall_locked(document, pack_id)

    def install_online_package(
        self, payload: PluginPackage
    ) -> tuple[PluginInstallResult, str]:
        """B4: install a pack downloaded from the online plaza (import + install).

        Returns ``(install_result, note)``. Reinstalling the same version is a
        no-op that reports the original ``installed_at``; a different version
        under the same ID replaces the previously imported package (built-in
        packs are never overwritten).
        """

        cleaned = self._clean_package(payload)
        with self._lock:
            self._library.ensure_builtin_prompts()
            document = self._store.load_marketplace()
            all_packs = self._all_packages(document)
            existing = next((item for item, _ in all_packs if item.id == cleaned.id), None)
            existing_builtin = any(
                item.id == cleaned.id for item, builtin in all_packs if builtin
            )
            record = next(
                (item for item in document.installed if item.pack_id == cleaned.id), None
            )
            if existing is not None and existing.model_dump() == cleaned.model_dump():
                if record is not None:
                    return (
                        PluginInstallResult(
                            pack_id=cleaned.id, prompts_added=0, cards_added=0,
                            installed_at=record.installed_at,
                        ),
                        "本地已安装相同版本的技能包，无需重复安装",
                    )
                # identical built-in pack that the author uninstalled: reinstall below
                return self._install_locked(document, cleaned), "已重新安装到本地"
            if existing is not None:
                if existing_builtin:
                    raise BusinessRuleError(
                        "本地已有同 ID 的内置技能包，无法用在线技能包覆盖；请更换技能包 ID"
                    )
                if record is not None:
                    self._uninstall_locked(document, cleaned.id)
                document.packages = [
                    item for item in document.packages if item.id != cleaned.id
                ]
                document.packages.append(cleaned)
                self._store.save_marketplace(document)
                return self._install_locked(document, cleaned), "已更新本地技能包并重新安装"
            document.packages.append(cleaned)
            self._store.save_marketplace(document)
            if any(item.pack_id == cleaned.id for item in document.installed):
                return self._install_locked(document, cleaned), "已安装到本地"
            return self._install_locked(document, cleaned), "已下载并安装到本地"

    def export_package(self, pack_id: str) -> PluginPackage:
        """导出插件包为可分享给别人的 JSON 载荷（内置包也可导出）。"""

        with self._lock:
            document = self._store.load_marketplace()
            return self._find_package(document, pack_id)