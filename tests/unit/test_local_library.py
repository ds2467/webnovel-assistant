"""H1: local library use cases — prompts / knowledge cards / UI preferences.

These documents live in the app data directory (not inside any project), so they
must survive a fresh service instance and report damage instead of overwriting.
"""

import json
from pathlib import Path

import pytest

from app.models import (
    BusinessRuleError,
    ConflictError,
    KnowledgeCardInput,
    NotFoundError,
    PromptCardInput,
    RAIL_WIDTH_MAX,
    RAIL_WIDTH_MIN,
    UiPreferencesUpdate,
)
from app.storage.local_library import LocalLibraryStore
from app.use_cases.local_library import LocalLibraryService


def make_service(tmp_path: Path) -> tuple[LocalLibraryService, LocalLibraryStore]:
    store = LocalLibraryStore(tmp_path / "app-data")
    return LocalLibraryService(store), store


def test_prompts_and_cards_survive_a_fresh_service(tmp_path: Path):
    service, store = make_service(tmp_path)
    prompt = service.create_prompt(
        PromptCardInput(title="  爆款大纲  ", category=" 大纲 ", content=" 先列三幕。 ")
    )
    assert prompt.id.startswith("prompt-")
    assert (prompt.title, prompt.category, prompt.content) == ("爆款大纲", "大纲", "先列三幕。")

    card = service.create_knowledge_card(
        KnowledgeCardInput(title="三幕式结构", tag="结构", content="开端、对抗、结局。")
    )
    assert card.id.startswith("card-")
    assert store.prompts_path.exists() and store.knowledge_path.exists()

    reloaded = LocalLibraryService(LocalLibraryStore(tmp_path / "app-data"))
    prompts = reloaded.list_prompts()
    created = next(item for item in prompts if item.id == prompt.id)
    assert created.content == "先列三幕。"
    assert any(item.builtin for item in prompts)
    cards = reloaded.list_knowledge_cards()
    assert [item.id for item in cards] == [card.id]
    assert cards[0].tag == "结构"

    # Updated through a second instance is visible to the first.
    renamed = reloaded.update_prompt(prompt.id, PromptCardInput(title="新标题", category="", content="正文"))
    assert renamed.title == "新标题" and renamed.category == ""
    assert next(item for item in service.list_prompts() if item.id == prompt.id).title == "新标题"


def test_delete_requires_explicit_confirmation_and_existing_id(tmp_path: Path):
    service, _ = make_service(tmp_path)
    prompt = service.create_prompt(PromptCardInput(title="A", category="", content="B"))
    card = service.create_knowledge_card(KnowledgeCardInput(title="C", tag="", content="D"))

    with pytest.raises(BusinessRuleError):
        service.delete_prompt(prompt.id, "随便")
    with pytest.raises(BusinessRuleError):
        service.delete_knowledge_card(card.id, "")

    service.delete_prompt(prompt.id, "确认删除")
    assert all(item.id != prompt.id for item in service.list_prompts())
    with pytest.raises(NotFoundError):
        service.delete_prompt(prompt.id, "确认删除")
    with pytest.raises(NotFoundError):
        service.update_prompt(prompt.id, PromptCardInput(title="x", category="", content="y"))

    service.delete_knowledge_card(card.id, "确认删除")
    assert service.list_knowledge_cards() == []
    with pytest.raises(NotFoundError):
        service.update_knowledge_card(card.id, KnowledgeCardInput(title="x", tag="", content="y"))


def test_damaged_file_reports_conflict_without_overwriting(tmp_path: Path):
    service, store = make_service(tmp_path)
    store.prompts_path.parent.mkdir(parents=True, exist_ok=True)
    store.prompts_path.write_text("{ this is not json", "utf-8")

    with pytest.raises(ConflictError) as excinfo:
        service.list_prompts()
    assert "提示词" in str(excinfo.value)
    with pytest.raises(ConflictError):
        service.create_prompt(PromptCardInput(title="A", category="", content="B"))
    # The damaged file stays untouched for the author to back up.
    assert store.prompts_path.read_text("utf-8") == "{ this is not json"

    store.preferences_path.write_text("[]", "utf-8")
    with pytest.raises(ConflictError):
        service.get_preferences()


def test_preferences_partial_update_and_validation(tmp_path: Path):
    service, store = make_service(tmp_path)
    empty = service.get_preferences()
    assert empty.nav_collapsed is None and empty.rail_widths == {}

    saved = service.update_preferences(UiPreferencesUpdate(nav_collapsed=True))
    assert saved.nav_collapsed is True
    saved = service.update_preferences(UiPreferencesUpdate(rail_widths={"draft": 420}))
    assert saved.nav_collapsed is True and saved.rail_widths == {"draft": 420}
    saved = service.update_preferences(UiPreferencesUpdate(rail_widths={"review": RAIL_WIDTH_MIN}))
    assert saved.rail_widths == {"draft": 420, "review": RAIL_WIDTH_MIN}
    assert saved.nav_collapsed is True  # untouched by a rail-only update

    # Explicit null never clears a stored preference; an empty update is a no-op.
    assert service.update_preferences(UiPreferencesUpdate(nav_collapsed=None)).nav_collapsed is True
    assert service.update_preferences(UiPreferencesUpdate()) == saved

    with pytest.raises(BusinessRuleError):
        service.update_preferences(UiPreferencesUpdate(rail_widths={"unknown-tab": 300}))
    with pytest.raises(BusinessRuleError):
        service.update_preferences(UiPreferencesUpdate(rail_widths={"draft": RAIL_WIDTH_MAX + 1}))
    with pytest.raises(BusinessRuleError):
        service.update_preferences(UiPreferencesUpdate(rail_widths={"draft": RAIL_WIDTH_MIN - 1}))

    # Persisted on disk in camelCase and survives a fresh instance.
    raw = json.loads(store.preferences_path.read_text("utf-8"))
    assert raw["navCollapsed"] is True and raw["railWidths"] == {"draft": 420, "review": RAIL_WIDTH_MIN}
    fresh = LocalLibraryService(LocalLibraryStore(tmp_path / "app-data"))
    assert fresh.get_preferences().rail_widths == {"draft": 420, "review": RAIL_WIDTH_MIN}