"""Studio tools: TXT/studio library, rewrite, compliance, book meta, book analysis, creative toolbox and trash contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.contracts.base import ContractModel
from app.contracts.chapter import ChapterMetadata
from app.contracts.ai import BannedHitView, ContextPreview, CreativeBriefFields, PromptTemplateFields
from app.contracts.settings import OutlineDocument, SettingEntryType

# Studio framework: TXT-only book import into a newly opened work.
# ---------------------------------------------------------------------------

TXT_IMPORT_MAX_CHARS = 2_000_000
DOCUMENT_IMPORT_BASE64_MAX_CHARS = 8_000_000
ImportFormat = Literal["txt", "markdown", "docx"]


class TxtImportRequest(ContractModel):
    """Plain-text manuscript read by the client; the server only stores chapters."""

    filename: str = Field(min_length=1, max_length=260)
    content: str = Field(min_length=1, max_length=TXT_IMPORT_MAX_CHARS)


class DocumentImportRequest(ContractModel):
    """TXT / Markdown text or DOCX base64 uploaded for parsing and import."""

    filename: str = Field(min_length=1, max_length=260)
    content: str = Field(default="", max_length=TXT_IMPORT_MAX_CHARS)
    content_base64: str = Field(default="", max_length=DOCUMENT_IMPORT_BASE64_MAX_CHARS)

    @model_validator(mode="after")
    def validate_source(self):
        if bool(self.content) == bool(self.content_base64):
            raise ValueError("content 与 contentBase64 必须二选一")
        return self


class DocumentImportChapterPreview(ContractModel):
    title: str
    char_count: int = Field(ge=0)
    preview: str = ""


class DocumentImportPreview(ContractModel):
    filename: str
    format: ImportFormat
    chapter_count: int = Field(ge=0)
    total_chars: int = Field(ge=0)
    chapters: list[DocumentImportChapterPreview] = Field(default_factory=list)
    note: str = ""


class TxtImportResult(ContractModel):
    volume: str
    chapter_count: int = Field(ge=0)
    total_words: int = Field(ge=0)
    chapters: list[ChapterMetadata] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Studio local library: author prompts, knowledge cards and UI preferences.
# Persisted as plain JSON files under %LOCALAPPDATA%\ShimoWritingWorkbench,
# beside the model credential — never inside a project root, backup or export.
# ---------------------------------------------------------------------------

LIBRARY_CONTENT_MAX_CHARS = 50_000
LIBRARY_TITLE_MAX_CHARS = 120


class PromptCard(ContractModel):
    """One prompt template kept in the local studio library."""

    id: str = Field(pattern=r"^prompt-[0-9a-f]{32}$")
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    category: str = Field(default="", max_length=40)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)
    builtin: bool = False
    updated_at: datetime


class PromptCardInput(ContractModel):
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    category: str = Field(default="", max_length=40)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.title.strip() or not self.content.strip():
            raise ValueError("Prompt title and content must not be blank")
        return self


class KnowledgeCard(ContractModel):
    """One author-written knowledge card kept in the local studio library."""

    id: str = Field(pattern=r"^card-[0-9a-f]{32}$")
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    tag: str = Field(default="", max_length=30)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)
    updated_at: datetime


class KnowledgeCardInput(ContractModel):
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    tag: str = Field(default="", max_length=30)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.title.strip() or not self.content.strip():
            raise ValueError("Knowledge card title and content must not be blank")
        return self


class PromptLibraryDocument(ContractModel):
    """Sole authority at %LOCALAPPDATA%/ShimoWritingWorkbench/library/prompts.json.

    Keep this shape frozen: older packaged builds read it with ``extra="forbid"``,
    so new bookkeeping lives in ``LibraryLocalState`` (library-state.json) instead.
    """

    schema_version: int = 1
    items: list[PromptCard] = Field(default_factory=list)


class KnowledgeLibraryDocument(ContractModel):
    """Sole authority at .../library/knowledge-cards.json."""

    schema_version: int = 1
    items: list[KnowledgeCard] = Field(default_factory=list)


class LibraryLocalState(ContractModel):
    """本机账号库的「已做过决定」状态，单独落在 library/library-state.json。

    * ``removed_builtin_ids``：作者主动删掉的内置提示词 ID，不再自动补种；
    * ``disabled_builtin``：作者主动卸载的内置插件包 ID，不再自动装回。

    独立成文件，是为了不往 prompts.json / marketplace.json 里塞新字段——
    旧版已打包客户端读这两个文件时是 extra="forbid"，多一个字段就报「数据损坏」。
    """

    schema_version: int = 1
    removed_builtin_ids: list[str] = Field(default_factory=list)
    disabled_builtin: list[str] = Field(default_factory=list)


# Right-rail tabs whose dragged width is remembered. Keep in sync with
# frontend/src/useAssistantRail.ts TAB_ORDER.
RAIL_PREFERENCE_TABS = ("materials", "continue", "review", "outline", "deflavor", "draft")
RAIL_WIDTH_MIN = 220
RAIL_WIDTH_MAX = 560


class UiPreferences(ContractModel):
    """Small UI choices that must survive an app restart (not project data)."""

    schema_version: int = 1
    nav_collapsed: bool | None = None
    guide_dismissed: bool | None = None
    rail_widths: dict[str, int] = Field(default_factory=dict)


class UiPreferencesUpdate(ContractModel):
    """Partial update: only the fields present in the payload are changed."""

    nav_collapsed: bool | None = None
    guide_dismissed: bool | None = None
    rail_widths: dict[str, int] | None = None


# ---------------------------------------------------------------------------
# P0-1: selection-scoped AI rewrite (advisory only; never persists prose)
# ---------------------------------------------------------------------------

RewriteAction = Literal["expand", "shrink", "polish", "dialogue", "style"]


class RewritePreviewRequest(ContractModel):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    selection: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.selection.strip():
            raise ValueError("Selection must not be blank")
        return self


class RewriteGenerateRequest(PromptTemplateFields):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    action: RewriteAction
    selection: str = Field(min_length=1, max_length=2000)
    instruction: str = Field(default="", max_length=300)
    styleTarget: str | None = Field(default=None, max_length=80)
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.selection.strip():
            raise ValueError("Selection must not be blank")
        if self.action == "style" and not (self.styleTarget or "").strip():
            raise ValueError("Style conversion requires a style target")
        return self


class RewriteGenerateResult(ContractModel):
    chapterId: str
    action: RewriteAction
    text: str
    filteredHits: list[BannedHitView] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    originalChars: int = Field(default=0, ge=0)
    rewrittenChars: int = Field(default=0, ge=0)
    note: str = ""


# ---------------------------------------------------------------------------
# P0-2: local compliance check + deterministic one-click formatting
# ---------------------------------------------------------------------------

TEXT_AUDIT_MAX_CHARS = 200_000


class TextAuditRequest(ContractModel):
    text: str = Field(default="", max_length=TEXT_AUDIT_MAX_CHARS)


class ComplianceIssue(ContractModel):
    category: Literal["risk", "typo", "repetition", "punctuation", "paragraph"]
    severity: Literal["high", "medium", "low"]
    message: str
    excerpt: str = ""
    start: int = Field(default=0, ge=0)
    end: int = Field(default=0, ge=0)
    suggestion: str = ""


class ComplianceCheckResult(ContractModel):
    issueCount: int = Field(default=0, ge=0)
    highCount: int = Field(default=0, ge=0)
    mediumCount: int = Field(default=0, ge=0)
    lowCount: int = Field(default=0, ge=0)
    issues: list[ComplianceIssue] = Field(default_factory=list)


class FormatRequest(ContractModel):
    text: str = Field(default="", max_length=TEXT_AUDIT_MAX_CHARS)
    indent: bool = True
    normalizePunctuation: bool = True
    trimTrailing: bool = True
    collapseBlankLines: bool = True


class FormatResult(ContractModel):
    text: str
    totalParagraphs: int = Field(default=0, ge=0)
    changedParagraphs: int = Field(default=0, ge=0)


# ---------------------------------------------------------------------------
# P0-3: book metadata generators (title / synopsis suggestions)
# ---------------------------------------------------------------------------

BookMetaKind = Literal["title", "synopsis"]


class BookMetaGenerateRequest(CreativeBriefFields):
    kind: BookMetaKind
    count: int | None = Field(default=None, ge=1, le=10)
    consentSendContext: bool = False


class BookMetaSuggestion(ContractModel):
    text: str
    note: str = ""


class BookMetaGenerateResult(ContractModel):
    kind: BookMetaKind
    items: list[BookMetaSuggestion] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    note: str = ""


# ---------------------------------------------------------------------------
# P1-4: AI 拆书 (app-level read-only reference analysis, never on the shelf)
# ---------------------------------------------------------------------------

BOOK_ANALYSIS_DELETE_CONFIRMATION = "确认删除"
BOOK_ANALYSIS_MAX_CHARS = 1_500_000


class BookAnalysisImportRequest(ContractModel):
    filename: str = Field(min_length=1, max_length=260)
    content: str = Field(min_length=1)
    title: str = Field(default="", max_length=200)


class BookAnalysisGenerateRequest(ContractModel):
    consent_send_context: bool = False
    instruction: str = Field(default="", max_length=500)


class BookAnalysisCharacter(ContractModel):
    name: str = ""
    role: str = ""
    arc: str = ""


class BookAnalysisReport(ContractModel):
    summary: str = ""
    structure: str = ""
    pacing: str = ""
    characters: list[BookAnalysisCharacter] = Field(default_factory=list)
    hooks: list[str] = Field(default_factory=list)
    style: str = ""
    techniques: list[str] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list)


class BookAnalysisRecord(ContractModel):
    id: str = Field(pattern=r"^ba-[0-9a-f]{12}$")
    title: str
    filename: str
    char_count: int = Field(ge=0)
    chapter_count: int = Field(ge=0)
    chapter_titles: list[str] = Field(default_factory=list)
    excerpt: str = ""
    text_hash: str
    report: BookAnalysisReport | None = None
    model: str = ""
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime


class BookAnalysisLibraryDocument(ContractModel):
    items: list[BookAnalysisRecord] = Field(default_factory=list)


class BookAnalysisGenerateResult(ContractModel):
    analysis: BookAnalysisRecord
    latency_ms: int = Field(ge=0)
    model: str
    total_tokens: int = Field(ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    context_preview: ContextPreview
    note: str = ""


BookAnalysisConvertTarget = Literal["settings", "characters", "outline"]


class BookAnalysisConvertRequest(ContractModel):
    """Convert a saved book-analysis report into project bible/outline data."""

    targets: list[BookAnalysisConvertTarget] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_unique_targets(self):
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("targets 不能重复")
        return self


class BookAnalysisConvertResult(ContractModel):
    settings_created: list[str] = Field(default_factory=list)
    characters_created: list[str] = Field(default_factory=list)
    outline_created: bool = False
    outline_volume_title: str = ""
    outline_chapters_created: int = Field(default=0, ge=0)
    skipped: list[str] = Field(default_factory=list)
    note: str = ""


# ---------------------------------------------------------------------------
# P2-20: structured reuse of book-analysis reports as reusable templates
# ---------------------------------------------------------------------------

BOOK_TEMPLATE_DELETE_CONFIRMATION = "确认删除"


class BookTemplateCreateRequest(ContractModel):
    name: str = Field(min_length=1, max_length=200)


class BookTemplateUpdateRequest(ContractModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=4000)
    structure: str | None = Field(default=None, max_length=4000)
    pacing: str | None = Field(default=None, max_length=4000)
    characters: list[BookAnalysisCharacter] | None = Field(default=None, max_length=30)
    hooks: list[str] | None = Field(default=None, max_length=30)
    style: str | None = Field(default=None, max_length=4000)
    techniques: list[str] | None = Field(default=None, max_length=30)
    advice: list[str] | None = Field(default=None, max_length=30)


class BookTemplate(ContractModel):
    id: str = Field(pattern=r"^bt-[0-9a-f]{12}$")
    name: str
    source_analysis_id: str | None = None
    source_title: str = ""
    summary: str = ""
    structure: str = ""
    pacing: str = ""
    characters: list[BookAnalysisCharacter] = Field(default_factory=list)
    hooks: list[str] = Field(default_factory=list)
    style: str = ""
    techniques: list[str] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class BookTemplateLibraryDocument(ContractModel):
    items: list[BookTemplate] = Field(default_factory=list)


class BookTemplateApplyRequest(ContractModel):
    targets: list[BookAnalysisConvertTarget] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_unique_targets(self):
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("targets 不能重复")
        return self


class BookTemplateApplyResult(ContractModel):
    template_id: str
    template_name: str
    settings_created: list[str] = Field(default_factory=list)
    characters_created: list[str] = Field(default_factory=list)
    outline_created: bool = False
    outline_volume_title: str = ""
    outline_chapters_created: int = Field(default=0, ge=0)
    skipped: list[str] = Field(default_factory=list)
    note: str = ""


# ---------------------------------------------------------------------------
# P1-5: creative toolbox (golden opening / golden finger & brainstorm / names)
# ---------------------------------------------------------------------------

CreativeKind = Literal["opening", "golden_finger", "names", "outline"]


class CreativeGenerateRequest(CreativeBriefFields):
    kind: CreativeKind
    count: int | None = Field(default=None, ge=1, le=20)
    consent_send_context: bool = False


class CreativeSuggestion(ContractModel):
    text: str
    note: str = ""


class CreativeGenerateResult(ContractModel):
    kind: CreativeKind
    items: list[CreativeSuggestion] = Field(default_factory=list)
    latency_ms: int = Field(ge=0)
    model: str
    total_tokens: int = Field(ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    context_preview: ContextPreview
    note: str = ""


# ---------------------------------------------------------------------------
# Standalone creative studio: free-form idea scratchpad (outside every project)
# ---------------------------------------------------------------------------

CreativeStudioKind = Literal[
    "opening", "golden_finger", "names", "outline",
    "book_title", "book_synopsis", "detailed_outline",
]


class CreativeBibleEntry(ContractModel):
    id: str = Field(default="", max_length=80)
    type: SettingEntryType = SettingEntryType.WORLDVIEW
    name: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=4000)


class CreativeStudioDraft(ContractModel):
    idea: str = Field(default="", max_length=6000)
    working_title: str = Field(default="", max_length=200)
    synopsis: str = Field(default="", max_length=2000)
    memo: str = Field(default="", max_length=6000)
    outline: OutlineDocument = Field(default_factory=OutlineDocument)
    bible_entries: list[CreativeBibleEntry] = Field(default_factory=list, max_length=200)


class CreativeStudioDocument(CreativeStudioDraft):
    updated_at: datetime | None = None


class CreativeStudioGenerateRequest(CreativeBriefFields):
    kind: CreativeStudioKind
    count: int | None = Field(default=None, ge=1, le=20)
    consent_send_context: bool = False
    draft: CreativeStudioDraft = Field(default_factory=CreativeStudioDraft)


class CreativeStudioPreviewRequest(ContractModel):
    draft: CreativeStudioDraft = Field(default_factory=CreativeStudioDraft)
    knowledge_card_ids: list[str] = Field(default_factory=list, max_length=20)
    include_memo: bool | None = None
    reference_entry_ids: list[str] | None = Field(default=None, max_length=100)


# ---------------------------------------------------------------------------
# P2-9: recoverable trash for deleted chapters and local project folders
# ---------------------------------------------------------------------------

TRASH_DELETE_CONFIRMATION = "确认彻底删除"
TrashKind = Literal["chapter", "project"]


class TrashEntry(ContractModel):
    """One recoverable item under the app-level local trash index."""

    trash_id: str = Field(pattern=r"^trash-[0-9a-f]{32}$")
    kind: TrashKind
    title: str = Field(min_length=1, max_length=300)
    project_id: str
    project_name: str = ""
    root: str = ""
    platform: str = "无"
    chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    detail: str = ""
    deleted_at: datetime


class TrashDocument(ContractModel):
    schema_version: int = 1
    entries: list[TrashEntry] = Field(default_factory=list)


class TrashRestoreResult(ContractModel):
    trash_id: str
    kind: TrashKind
    project_id: str
    project_name: str = ""
    chapter_id: str | None = None
    message: str = ""


class CreativeStudioGenerateResult(ContractModel):
    kind: CreativeStudioKind
    items: list[CreativeSuggestion] = Field(default_factory=list)
    latency_ms: int = Field(ge=0)
    model: str
    total_tokens: int = Field(ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    context_preview: ContextPreview
    note: str = ""

__all__ = [
    "TXT_IMPORT_MAX_CHARS",
    "DOCUMENT_IMPORT_BASE64_MAX_CHARS",
    "ImportFormat",
    "TxtImportRequest",
    "DocumentImportRequest",
    "DocumentImportChapterPreview",
    "DocumentImportPreview",
    "TxtImportResult",
    "LIBRARY_CONTENT_MAX_CHARS",
    "LIBRARY_TITLE_MAX_CHARS",
    "PromptCard",
    "PromptCardInput",
    "KnowledgeCard",
    "KnowledgeCardInput",
    "PromptLibraryDocument",
    "KnowledgeLibraryDocument",
    "LibraryLocalState",
    "RAIL_PREFERENCE_TABS",
    "RAIL_WIDTH_MIN",
    "RAIL_WIDTH_MAX",
    "UiPreferences",
    "UiPreferencesUpdate",
    "RewriteAction",
    "RewritePreviewRequest",
    "RewriteGenerateRequest",
    "RewriteGenerateResult",
    "TEXT_AUDIT_MAX_CHARS",
    "TextAuditRequest",
    "ComplianceIssue",
    "ComplianceCheckResult",
    "FormatRequest",
    "FormatResult",
    "BookMetaKind",
    "BookMetaGenerateRequest",
    "BookMetaSuggestion",
    "BookMetaGenerateResult",
    "BOOK_ANALYSIS_DELETE_CONFIRMATION",
    "BOOK_ANALYSIS_MAX_CHARS",
    "BookAnalysisImportRequest",
    "BookAnalysisGenerateRequest",
    "BookAnalysisCharacter",
    "BookAnalysisReport",
    "BookAnalysisRecord",
    "BookAnalysisLibraryDocument",
    "BookAnalysisGenerateResult",
    "BookAnalysisConvertTarget",
    "BookAnalysisConvertRequest",
    "BookAnalysisConvertResult",
    "BOOK_TEMPLATE_DELETE_CONFIRMATION",
    "BookTemplateCreateRequest",
    "BookTemplateUpdateRequest",
    "BookTemplate",
    "BookTemplateLibraryDocument",
    "BookTemplateApplyRequest",
    "BookTemplateApplyResult",
    "CreativeKind",
    "CreativeGenerateRequest",
    "CreativeSuggestion",
    "CreativeGenerateResult",
    "CreativeStudioKind",
    "CreativeBibleEntry",
    "CreativeStudioDraft",
    "CreativeStudioDocument",
    "CreativeStudioGenerateRequest",
    "CreativeStudioPreviewRequest",
    "TRASH_DELETE_CONFIRMATION",
    "TrashKind",
    "TrashEntry",
    "TrashDocument",
    "TrashRestoreResult",
    "CreativeStudioGenerateResult",
]
