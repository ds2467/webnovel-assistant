import type {
  BookAnalysisGenerateInput,
  BookAnalysisGenerateResult,
  BookAnalysisImportInput,
  BookAnalysisRecord,
  BookAnalysisConvertInput,
  BookAnalysisConvertResult,
  BookTemplate,
  BookTemplateApplyResult,
  BookTemplateCreateInput,
  BookTemplateUpdateInput,
  ContextPreview,
  KnowledgeCard,
  KnowledgeCardInput,
  MarketplaceView,
  OnlineMarketplaceView,
  OnlinePackInstallResult,
  OnlinePackPublishResult,
  OnlinePackRatingResult,
  OnlinePackSort,
  OnlinePackUnpublishResult,
  PluginInstallResult,
  PluginPackage,
  PluginUninstallResult,
  PromptCard,
  PromptCardInput,
  SeriesInput,
  SeriesSharedEntryInput,
  SeriesSyncResult,
  SeriesView,
  SkillGenerateRequest,
  SkillGenerateResult,
  TrashEntry,
  TrashRestoreResult,
  UiPreferences,
  UiPreferencesUpdate,
} from "../types";
import type { ApiRuntime, StreamHandlers } from "./core";
import { postGenerate } from "./ai";

export const libraryMethods = {
  // P1-4: AI 拆书 (app-level; never creates a shelf project).
  listBookAnalyses(this: ApiRuntime): Promise<BookAnalysisRecord[]> {
    return this.request("/api/v1/book-analyses");
  },

  importBookAnalysis(this: ApiRuntime, payload: BookAnalysisImportInput): Promise<BookAnalysisRecord> {
    return this.request("/api/v1/book-analyses", {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  getBookAnalysis(this: ApiRuntime, analysisId: string): Promise<BookAnalysisRecord> {
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}`);
  },

  getBookAnalysisContextPreview(this: ApiRuntime, analysisId: string, instruction = ""): Promise<ContextPreview> {
    const query = instruction ? `?instruction=${encodeURIComponent(instruction)}` : "";
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}/context-preview${query}`);
  },

  generateBookAnalysis(this: ApiRuntime,
    analysisId: string, payload: BookAnalysisGenerateInput, stream?: StreamHandlers,
  ): Promise<BookAnalysisGenerateResult> {
    return postGenerate<BookAnalysisGenerateResult>(
      this, `/api/v1/book-analyses/${encodeURIComponent(analysisId)}/generate`, payload, stream,
    );
  },

  deleteBookAnalysis(this: ApiRuntime, analysisId: string): Promise<void> {
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  convertBookAnalysis(this: ApiRuntime,
    projectId: string, analysisId: string, payload: BookAnalysisConvertInput,
  ): Promise<BookAnalysisConvertResult> {
    return this.request(
      `/api/v1/projects/${projectId}/book-analyses/${encodeURIComponent(analysisId)}/convert`,
      {
        method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  },

  // P2-20: structured book templates.
  listBookTemplates(this: ApiRuntime): Promise<BookTemplate[]> {
    return this.request("/api/v1/book-templates");
  },

  createBookTemplate(this: ApiRuntime,
    analysisId: string, payload: BookTemplateCreateInput,
  ): Promise<BookTemplate> {
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}/templates`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  updateBookTemplate(this: ApiRuntime,
    templateId: string, payload: BookTemplateUpdateInput,
  ): Promise<BookTemplate> {
    return this.request(`/api/v1/book-templates/${encodeURIComponent(templateId)}`, {
      method: "PATCH", body: JSON.stringify(payload),
    }, true);
  },

  deleteBookTemplate(this: ApiRuntime, templateId: string): Promise<void> {
    return this.request(`/api/v1/book-templates/${encodeURIComponent(templateId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  applyBookTemplate(this: ApiRuntime, projectId: string, templateId: string,
    targets: ("settings" | "characters" | "outline")[] = ["settings", "characters", "outline"],
  ): Promise<BookTemplateApplyResult> {
    return this.request(
      `/api/v1/projects/${projectId}/book-templates/${encodeURIComponent(templateId)}/apply`,
      {
        method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ targets }),
      },
      true,
    );
  },

  // P2-19: multi-book series / shared worldview.
  listSeries(this: ApiRuntime): Promise<SeriesView[]> {
    return this.request("/api/v1/series");
  },

  createSeries(this: ApiRuntime, payload: SeriesInput): Promise<SeriesView> {
    return this.request("/api/v1/series", {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  },

  updateSeries(this: ApiRuntime, seriesId: string,
    payload: Partial<SeriesInput>,
  ): Promise<SeriesView> {
    return this.request(`/api/v1/series/${encodeURIComponent(seriesId)}`, {
      method: "PATCH", body: JSON.stringify(payload),
    }, true);
  },

  deleteSeries(this: ApiRuntime, seriesId: string): Promise<void> {
    return this.request(`/api/v1/series/${encodeURIComponent(seriesId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  addSeriesSharedEntry(this: ApiRuntime, seriesId: string,
    payload: SeriesSharedEntryInput,
  ): Promise<SeriesView> {
    return this.request(`/api/v1/series/${encodeURIComponent(seriesId)}/shared-entries`, {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  },

  deleteSeriesSharedEntry(this: ApiRuntime, seriesId: string, entryId: string): Promise<SeriesView> {
    return this.request(
      `/api/v1/series/${encodeURIComponent(seriesId)}/shared-entries/${encodeURIComponent(entryId)}`,
      { method: "DELETE" },
      true,
    );
  },

  syncSeriesToProject(this: ApiRuntime, projectId: string): Promise<SeriesSyncResult> {
    return this.request(`/api/v1/projects/${projectId}/series/sync`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
    }, true);
  },

  // Studio local library: prompts / knowledge cards / UI preferences persisted
  // by the local backend under %LOCALAPPDATA% (survives restarts; not browser storage).
  listPrompts(this: ApiRuntime): Promise<PromptCard[]> {
    return this.request("/api/v1/library/prompts");
  },

  createPrompt(this: ApiRuntime, payload: PromptCardInput): Promise<PromptCard> {
    return this.request("/api/v1/library/prompts", {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  },

  updatePrompt(this: ApiRuntime, promptId: string, payload: PromptCardInput): Promise<PromptCard> {
    return this.request(`/api/v1/library/prompts/${encodeURIComponent(promptId)}`, {
      method: "PUT", body: JSON.stringify(payload),
    }, true);
  },

  deletePrompt(this: ApiRuntime, promptId: string): Promise<void> {
    return this.request(`/api/v1/library/prompts/${encodeURIComponent(promptId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  restoreBuiltinPrompts(this: ApiRuntime): Promise<PromptCard[]> {
    return this.request("/api/v1/library/prompts/builtin", {
      method: "POST", body: "{}",
    }, true);
  },

  listKnowledgeCards(this: ApiRuntime): Promise<KnowledgeCard[]> {
    return this.request("/api/v1/library/knowledge-cards");
  },

  createKnowledgeCard(this: ApiRuntime, payload: KnowledgeCardInput): Promise<KnowledgeCard> {
    return this.request("/api/v1/library/knowledge-cards", {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  },

  updateKnowledgeCard(this: ApiRuntime, cardId: string, payload: KnowledgeCardInput): Promise<KnowledgeCard> {
    return this.request(`/api/v1/library/knowledge-cards/${encodeURIComponent(cardId)}`, {
      method: "PUT", body: JSON.stringify(payload),
    }, true);
  },

  deleteKnowledgeCard(this: ApiRuntime, cardId: string): Promise<void> {
    return this.request(`/api/v1/library/knowledge-cards/${encodeURIComponent(cardId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  // P3-28: local template / plugin marketplace (declarative packs only)
  getMarketplace(this: ApiRuntime): Promise<MarketplaceView> {
    return this.request("/api/v1/marketplace");
  },

  importMarketplacePlugin(this: ApiRuntime, payload: PluginPackage): Promise<MarketplaceView> {
    return this.request("/api/v1/marketplace/plugins", {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  },

  installMarketplacePack(this: ApiRuntime, packId: string): Promise<PluginInstallResult> {
    return this.request(`/api/v1/marketplace/packs/${encodeURIComponent(packId)}/install`, {
      method: "POST", body: "{}",
    }, true);
  },

  uninstallMarketplacePack(this: ApiRuntime, packId: string): Promise<PluginUninstallResult> {
    return this.request(`/api/v1/marketplace/packs/${encodeURIComponent(packId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  deleteMarketplacePlugin(this: ApiRuntime, packId: string): Promise<MarketplaceView> {
    return this.request(`/api/v1/marketplace/plugins/${encodeURIComponent(packId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  // AI 生成技能包（只返回预览，保存走导入 + 安装通道）；导出插件包用于分享。
  generateSkillPack(this: ApiRuntime, payload: SkillGenerateRequest, stream?: StreamHandlers): Promise<SkillGenerateResult> {
    return postGenerate<SkillGenerateResult>(this, "/api/v1/marketplace/skills/generate", payload, stream);
  },

  exportMarketplacePack(this: ApiRuntime, packId: string): Promise<PluginPackage> {
    return this.request(`/api/v1/marketplace/packs/${encodeURIComponent(packId)}/export`);
  },

  // B4: online skill plaza (proxied to the central service; read-only list works without login).
  getOnlineMarketplace(
    this: ApiRuntime, query = "", tag = "", sort: OnlinePackSort = "hot",
  ): Promise<OnlineMarketplaceView> {
    const params = new URLSearchParams();
    if (query.trim()) params.set("query", query.trim());
    if (tag.trim()) params.set("tag", tag.trim());
    if (sort !== "hot") params.set("sort", sort);
    const suffix = params.toString();
    return this.request(`/api/v1/marketplace/online${suffix ? `?${suffix}` : ""}`);
  },

  publishOnlinePack(this: ApiRuntime, packId: string): Promise<OnlinePackPublishResult> {
    return this.request("/api/v1/marketplace/online/publish", {
      method: "POST", body: JSON.stringify({ packId }),
    }, true);
  },

  installOnlinePack(this: ApiRuntime, packId: string): Promise<OnlinePackInstallResult> {
    return this.request(`/api/v1/marketplace/online/packs/${encodeURIComponent(packId)}/install`, {
      method: "POST", body: "{}",
    }, true);
  },

  rateOnlinePack(this: ApiRuntime, packId: string, stars: number, comment = ""): Promise<OnlinePackRatingResult> {
    return this.request(`/api/v1/marketplace/online/packs/${encodeURIComponent(packId)}/ratings`, {
      method: "POST", body: JSON.stringify({ stars, comment }),
    }, true);
  },

  unpublishOnlinePack(this: ApiRuntime, packId: string): Promise<OnlinePackUnpublishResult> {
    return this.request(`/api/v1/marketplace/online/packs/${encodeURIComponent(packId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认下架" }),
    }, true);
  },

  // P2-9: app-level recoverable trash.
  listTrash(this: ApiRuntime): Promise<TrashEntry[]> {
    return this.request("/api/v1/trash");
  },

  restoreTrash(this: ApiRuntime, trashId: string): Promise<TrashRestoreResult> {
    return this.request(`/api/v1/trash/${encodeURIComponent(trashId)}/restore`, {
      method: "POST", body: "{}",
    }, true);
  },

  deleteTrashPermanent(this: ApiRuntime, trashId: string): Promise<void> {
    return this.request(`/api/v1/trash/${encodeURIComponent(trashId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认彻底删除" }),
    }, true);
  },

  getPreferences(this: ApiRuntime): Promise<UiPreferences> {
    return this.request("/api/v1/preferences");
  },

  savePreferences(this: ApiRuntime, payload: UiPreferencesUpdate): Promise<UiPreferences> {
    return this.request("/api/v1/preferences", {
      method: "PUT", body: JSON.stringify(payload),
    }, true);
  },
};
