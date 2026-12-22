"""P3-28: local template / plugin market.

All packs are declarative JSON (prompt templates + knowledge cards). Imported
packages can never carry executable code; installing writes deterministic card
IDs into the studio prompt/knowledge libraries so reinstall and uninstall stay
reversible and idempotent.
"""

from __future__ import annotations

from datetime import datetime, timezone
import threading
from uuid import NAMESPACE_URL, uuid5

from app.domain.marketplace_packs import builtin_packs
from app.models import (
    BusinessRuleError,
    InstalledPackRecord,
    KnowledgeCard,
    MarketPackView,
    MarketplaceDocument,
    MarketplaceView,
    NotFoundError,
    PluginInstallResult,
    PluginKnowledgeItem,
    PluginPackage,
    PluginPromptItem,
    PluginUninstallResult,
    PromptCard,
)
from app.storage.local_library import LocalLibraryStore
from app.use_cases.local_library import LocalLibraryService

DELETE_CONFIRMATION = "确认删除"


def _stable_id(prefix: str, pack_id: str, section: str, index: int) -> str:
    digest = uuid5(NAMESPACE_URL, f"shimo-market:{pack_id}:{section}:{index}").hex
    return f"{prefix}-{digest}"


class MarketplaceService:
    def __init__(self, store: LocalLibraryStore):
        self._store = store
        self._lock = threading.RLock()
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
            return self._view(self._store.load_marketplace())

    def import_package(self, payload: PluginPackage) -> MarketplaceView:
        name = payload.name.strip()
        if not name:
            raise BusinessRuleError("插件包名称不能为空")
        cleaned = payload.model_copy(update={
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

    def install(self, pack_id: str) -> PluginInstallResult:
        with self._lock:
            # Ensure the prompt file is seeded with shipped cards before adding.
            self._library.list_prompts()
            document = self._store.load_marketplace()
            pack = self._find_package(document, pack_id)
            if any(item.pack_id == pack_id for item in document.installed):
                raise BusinessRuleError("该模板包已经安装")
            now = datetime.now(timezone.utc)
            prompts_doc = self._store.load_prompts()
            knowledge_doc = self._store.load_knowledge()
            existing_prompt_ids = {item.id for item in prompts_doc.items}
            existing_card_ids = {item.id for item in knowledge_doc.items}
            prompt_ids: list[str] = []
            card_ids: list[str] = []
            prompts_added = 0
            cards_added = 0
            for index, prompt in enumerate(pack.prompts):
                card_id = _stable_id("prompt", pack.id, "p", index)
                prompt_ids.append(card_id)
                if card_id in existing_prompt_ids:
                    continue
                prompts_doc.items.append(PromptCard(
                    id=card_id, title=prompt.title[:120],
                    category=(prompt.category or pack.name)[:40],
                    content=prompt.content[:50_000],
                    builtin=False, updated_at=now,
                ))
                existing_prompt_ids.add(card_id)
                prompts_added += 1
            for index, card in enumerate(pack.knowledge_cards):
                card_id = _stable_id("card", pack.id, "k", index)
                card_ids.append(card_id)
                if card_id in existing_card_ids:
                    continue
                knowledge_doc.items.append(KnowledgeCard(
                    id=card_id, title=card.title[:120],
                    tag=(card.tag or pack.name)[:30],
                    content=card.content[:50_000], updated_at=now,
                ))
                existing_card_ids.add(card_id)
                cards_added += 1
            if prompts_added:
                self._store.save_prompts(prompts_doc)
            if cards_added:
                self._store.save_knowledge(knowledge_doc)
            document.installed.append(InstalledPackRecord(
                pack_id=pack.id, name=pack.name, version=pack.version,
                installed_at=now, prompt_ids=prompt_ids, card_ids=card_ids,
            ))
            self._store.save_marketplace(document)
            return PluginInstallResult(
                pack_id=pack.id, prompts_added=prompts_added,
                cards_added=cards_added, installed_at=now,
            )

    def uninstall(self, pack_id: str, confirmation: str) -> PluginUninstallResult:
        if confirmation != DELETE_CONFIRMATION:
            raise BusinessRuleError("卸载模板包需要明确确认")
        with self._lock:
            document = self._store.load_marketplace()
            record = next((item for item in document.installed if item.pack_id == pack_id), None)
            if record is None:
                raise NotFoundError("该模板包尚未安装")
            prompts_doc = self._store.load_prompts()
            knowledge_doc = self._store.load_knowledge()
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
            self._store.save_marketplace(document)
            return PluginUninstallResult(
                pack_id=pack_id, prompts_removed=prompts_removed, cards_removed=cards_removed,
            )