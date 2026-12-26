"""内置插件包与内置提示词的默认播种：让每个账号开箱即见。

此前内置插件包只出现在市场列表里，需要手动安装才会写入账号的提示词/知识卡库；
内置提示词也只在 prompts.json 首次创建时播种一次，后续版本新增的内置模板对老
账号永远不可见。这里用一个幂等的 ``ensure_builtin_library`` 统一兜底：

* 未安装、也未被作者主动卸载（``disabled_builtin``）的内置包自动写入账号库；
* 已从代码中下架的历史内置包（连同它写进库里的条目）自动清理；
* 作者主动卸载过的内置包不会复活，除非在模板与插件市场里重新安装；
* 作者主动删除的内置提示词由 ``removed_builtin_ids`` 记住，不再自动补回。

本模块只依赖领域定义、契约与存储，不依赖 LocalLibraryService / MarketplaceService，
避免循环导入。
"""

from __future__ import annotations

from datetime import datetime, timezone
import threading
from uuid import NAMESPACE_URL, uuid5

from app.domain.marketplace_packs import builtin_packs
from app.models import (
    InstalledPackRecord,
    KnowledgeCard,
    KnowledgeLibraryDocument,
    MarketplaceDocument,
    PluginPackage,
    PromptCard,
    PromptLibraryDocument,
)
from app.storage.local_library import LocalLibraryStore

_LOCK = threading.RLock()


def stable_item_id(prefix: str, pack_id: str, section: str, index: int) -> str:
    """Deterministic card id for an item in a pack: reinstall stays idempotent."""

    digest = uuid5(NAMESPACE_URL, f"shimo-market:{pack_id}:{section}:{index}").hex
    return f"{prefix}-{digest}"


def append_pack_items(
    pack: PluginPackage,
    prompts_document: PromptLibraryDocument,
    knowledge_document: KnowledgeLibraryDocument,
    now: datetime,
) -> tuple[list[str], list[str], int, int]:
    """把包内提示词与知识卡写进库文档（按稳定 ID 去重）。

    Returns ``(prompt_ids, card_ids, prompts_added, cards_added)``.
    """

    existing_prompts = {item.id for item in prompts_document.items}
    existing_cards = {item.id for item in knowledge_document.items}
    prompt_ids: list[str] = []
    card_ids: list[str] = []
    prompts_added = 0
    cards_added = 0
    for index, prompt in enumerate(pack.prompts):
        item_id = stable_item_id("prompt", pack.id, "p", index)
        prompt_ids.append(item_id)
        if item_id in existing_prompts:
            continue
        prompts_document.items.append(PromptCard(
            id=item_id, title=prompt.title[:120],
            category=(prompt.category or pack.name)[:40],
            content=prompt.content[:50_000],
            builtin=False, updated_at=now,
        ))
        existing_prompts.add(item_id)
        prompts_added += 1
    for index, card in enumerate(pack.knowledge_cards):
        item_id = stable_item_id("card", pack.id, "k", index)
        card_ids.append(item_id)
        if item_id in existing_cards:
            continue
        knowledge_document.items.append(KnowledgeCard(
            id=item_id, title=card.title[:120],
            tag=(card.tag or pack.name)[:30],
            content=card.content[:50_000], updated_at=now,
        ))
        existing_cards.add(item_id)
        cards_added += 1
    return prompt_ids, card_ids, prompts_added, cards_added


def _prune_stale_installed(store: LocalLibraryStore, document: MarketplaceDocument) -> bool:
    """清理已下架内置包的安装记录及其写入的条目。"""

    known = {pack.id for pack in builtin_packs()} | {pack.id for pack in document.packages}
    stale = [record for record in document.installed if record.pack_id not in known]
    if not stale:
        return False
    stale_prompt_ids = {item for record in stale for item in record.prompt_ids}
    stale_card_ids = {item for record in stale for item in record.card_ids}
    prompts_document = store.load_prompts()
    knowledge_document = store.load_knowledge()
    remaining_prompts = [item for item in prompts_document.items if item.id not in stale_prompt_ids]
    remaining_cards = [item for item in knowledge_document.items if item.id not in stale_card_ids]
    if len(remaining_prompts) != len(prompts_document.items):
        prompts_document.items = remaining_prompts
        store.save_prompts(prompts_document)
    if len(remaining_cards) != len(knowledge_document.items):
        knowledge_document.items = remaining_cards
        store.save_knowledge(knowledge_document)
    document.installed = [record for record in document.installed if record.pack_id in known]
    return True


def ensure_builtin_library(store: LocalLibraryStore) -> None:
    """幂等：内置插件包对所有账号默认生效，并清理下架包残留。"""

    with _LOCK:
        document = store.load_marketplace()
        state = store.load_state()
        changed = _prune_stale_installed(store, document)
        installed_ids = {record.pack_id for record in document.installed}
        disabled = set(state.disabled_builtin)
        now = datetime.now(timezone.utc)
        for pack in builtin_packs():
            if pack.id in installed_ids or pack.id in disabled:
                continue
            prompts_document = store.load_prompts()
            knowledge_document = store.load_knowledge()
            prompt_ids, card_ids, prompts_added, cards_added = append_pack_items(
                pack, prompts_document, knowledge_document, now,
            )
            if prompts_added:
                store.save_prompts(prompts_document)
            if cards_added:
                store.save_knowledge(knowledge_document)
            document.installed.append(InstalledPackRecord(
                pack_id=pack.id, name=pack.name, version=pack.version,
                installed_at=now, prompt_ids=prompt_ids, card_ids=card_ids,
            ))
            changed = True
        if changed:
            store.save_marketplace(document)