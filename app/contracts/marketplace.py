"""P3-28: local template / plugin market contracts (declarative packs only)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.contracts.base import ContractModel

PluginKind = Literal["template", "plugin", "pack"]
PACK_ID_PATTERN = r"^[a-z0-9][a-z0-9-]{1,47}$"


class PluginPromptItem(ContractModel):
    title: str = Field(min_length=1, max_length=120)
    category: str = Field(default="", max_length=40)
    content: str = Field(min_length=1, max_length=6000)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.title.strip() or not self.content.strip():
            raise ValueError("提示词模板标题和内容不能为空")
        return self


class PluginKnowledgeItem(ContractModel):
    title: str = Field(min_length=1, max_length=120)
    tag: str = Field(default="", max_length=30)
    content: str = Field(min_length=1, max_length=6000)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.title.strip() or not self.content.strip():
            raise ValueError("知识卡标题和内容不能为空")
        return self


class PluginPackage(ContractModel):
    """A declarative pack: prompts and knowledge cards, never executable code."""

    schema_version: int = 1
    id: str = Field(pattern=PACK_ID_PATTERN)
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(default="1.0.0", min_length=1, max_length=30)
    author: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=1000)
    kind: PluginKind = "pack"
    tags: list[str] = Field(default_factory=list, max_length=12)
    prompts: list[PluginPromptItem] = Field(default_factory=list, max_length=30)
    knowledge_cards: list[PluginKnowledgeItem] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_content(self):
        if not self.prompts and not self.knowledge_cards:
            raise ValueError("插件包至少需要一条提示词模板或知识卡")
        return self


class InstalledPackRecord(ContractModel):
    pack_id: str
    name: str
    version: str
    installed_at: datetime
    prompt_ids: list[str] = Field(default_factory=list)
    card_ids: list[str] = Field(default_factory=list)


class MarketplaceDocument(ContractModel):
    schema_version: int = 1
    packages: list[PluginPackage] = Field(default_factory=list)
    installed: list[InstalledPackRecord] = Field(default_factory=list)


class MarketPackView(ContractModel):
    id: str
    name: str
    version: str
    author: str = ""
    description: str = ""
    kind: PluginKind = "pack"
    tags: list[str] = Field(default_factory=list)
    prompt_count: int = 0
    card_count: int = 0
    prompt_titles: list[str] = Field(default_factory=list)
    card_titles: list[str] = Field(default_factory=list)
    builtin: bool = False
    installed: bool = False
    installed_at: datetime | None = None


class MarketplaceView(ContractModel):
    packs: list[MarketPackView] = Field(default_factory=list)
    installed_count: int = 0
    prompt_count: int = 0
    card_count: int = 0


class PluginInstallResult(ContractModel):
    pack_id: str
    prompts_added: int = Field(ge=0)
    cards_added: int = Field(ge=0)
    installed_at: datetime


class PluginUninstallResult(ContractModel):
    pack_id: str
    prompts_removed: int = Field(ge=0)
    cards_removed: int = Field(ge=0)


SKILL_IDEA_MAX_CHARS = 2000


class SkillGenerateRequest(ContractModel):
    """作者用一段话描述想要的写作技能，由模型生成技能包预览。"""

    idea: str = Field(min_length=1, max_length=SKILL_IDEA_MAX_CHARS)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.idea.strip():
            raise ValueError("请先写下想要的技能描述")
        return self


class SkillGenerateResult(ContractModel):
    """AI 生成的技能包预览：只是草稿，保存前不会写入素材库或市场。"""

    package: PluginPackage
    model: str = ""
    latency_ms: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    note: str = ""


__all__ = [
    "PluginKind",
    "PACK_ID_PATTERN",
    "PluginPromptItem",
    "PluginKnowledgeItem",
    "PluginPackage",
    "InstalledPackRecord",
    "MarketplaceDocument",
    "MarketPackView",
    "MarketplaceView",
    "PluginInstallResult",
    "PluginUninstallResult",
    "SKILL_IDEA_MAX_CHARS",
    "SkillGenerateRequest",
    "SkillGenerateResult",
]