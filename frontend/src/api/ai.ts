import type {
  DocumentImportInput,
  DocumentImportPreview,
  BookMetaGenerateInput,
  BookMetaGenerateResult,
  CreativeGenerateInput,
  CreativeGenerateResult,
  ComplianceCheckResult,
  FormatInput,
  FormatResult,
  RewriteGenerateInput,
  RewriteGenerateResult,
  RewritePreviewInput,
  ReferenceSelection,
  ConnectionCheckResult,
  ContextPreview,
  ContinueGenerateInput,
  ContinueGenerateResult,
  CostBudgetInput,
  CostLedgerView,
  DeflavorGenerateInput,
  DeflavorGenerateResult,
  DraftGenerateInput,
  DraftGenerateResult,
  ModelConfigInput,
  ModelConfigView,
  OutlineGenerateInput,
  OutlineResult,
  ReviewGenerateInput,
  ReviewResult,
  TxtImportInput,
  TxtImportResult,
} from "../types";
import type { ApiRuntime } from "./core";
import type { ModelMineView } from "../types/aiService";

export const aiMethods = {
  // 2.0 A13/A14/A15: model config, context preview, candidate drafts.
  getModelConfig(this: ApiRuntime): Promise<ModelConfigView> {
    return this.request("/api/v1/model/config");
  },

  getAiService(this: ApiRuntime): Promise<ModelMineView> {
    return this.request("/api/v1/ai/service");
  },

  requestAiService(this: ApiRuntime, channelId: string): Promise<ModelMineView> {
    return this.request("/api/v1/ai/service/request", {
      method: "POST", body: JSON.stringify({ channelId }),
    }, true);
  },

  getAiServiceChannel(this: ApiRuntime): Promise<{ channelId: string }> {
    return this.request("/api/v1/ai/service/channel");
  },

  setAiServiceChannel(this: ApiRuntime, channelId: string): Promise<{ channelId: string }> {
    return this.request("/api/v1/ai/service/channel", {
      method: "PUT", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ channelId }),
    }, true);
  },

  saveModelConfig(this: ApiRuntime, payload: ModelConfigInput): Promise<ModelConfigView> {
    return this.request("/api/v1/model/config", {
      method: "PUT", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  checkModelConnection(this: ApiRuntime): Promise<ConnectionCheckResult> {
    return this.request("/api/v1/model/check", { method: "POST" }, true);
  },

  saveModelProfile(
    this: ApiRuntime, profileId: string, payload: ModelConfigInput & { name: string },
  ): Promise<ModelConfigView> {
    return this.request(`/api/v1/model/profiles/${encodeURIComponent(profileId)}`, {
      method: "PUT", body: JSON.stringify(payload),
    }, true);
  },

  activateModelProfile(this: ApiRuntime, profileId: string): Promise<ModelConfigView> {
    return this.request(
      `/api/v1/model/profiles/${encodeURIComponent(profileId)}/activate`,
      { method: "POST" }, true,
    );
  },

  deleteModelProfile(this: ApiRuntime, profileId: string): Promise<ModelConfigView> {
    return this.request(
      `/api/v1/model/profiles/${encodeURIComponent(profileId)}`,
      { method: "DELETE" }, true,
    );
  },

  getDraftContextPreview(this: ApiRuntime, projectId: string, chapterId: string): Promise<ContextPreview> {
    return this.request(`/api/v1/projects/${projectId}/draft/context-preview?chapterId=${encodeURIComponent(chapterId)}`);
  },

  generateDraft(this: ApiRuntime, projectId: string, payload: DraftGenerateInput): Promise<DraftGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/draft/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  getContinueContextPreview(this: ApiRuntime,
    projectId: string, chapterId: string, tailChars: number,
  ): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/continue/context-preview`
      + `?chapterId=${encodeURIComponent(chapterId)}&tailChars=${tailChars}`,
    );
  },

  generateContinue(this: ApiRuntime, projectId: string, payload: ContinueGenerateInput): Promise<ContinueGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/continue/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  getReviewContextPreview(this: ApiRuntime, projectId: string, chapterId: string): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/review/context-preview?chapterId=${encodeURIComponent(chapterId)}`,
    );
  },

  generateReview(this: ApiRuntime, projectId: string, payload: ReviewGenerateInput): Promise<ReviewResult> {
    return this.request(`/api/v1/projects/${projectId}/review/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  // Studio framework: import a TXT / Markdown / DOCX book as chapters.
  previewImport(this: ApiRuntime, payload: DocumentImportInput): Promise<DocumentImportPreview> {
    return this.request("/api/v1/imports/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }, true);
  },

  importDocument(this: ApiRuntime, projectId: string, payload: DocumentImportInput): Promise<TxtImportResult> {
    return this.request(`/api/v1/projects/${projectId}/imports/document`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  importTxt(this: ApiRuntime, projectId: string, payload: TxtImportInput): Promise<TxtImportResult> {
    return this.request(`/api/v1/projects/${projectId}/imports/txt`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  // 2.0 extension: persistent cost ledger, AI detailed outline, AI de-flavor.
  getCostLedger(this: ApiRuntime, projectId: string): Promise<CostLedgerView> {
    return this.request(`/api/v1/projects/${projectId}/cost-ledger`);
  },

  saveCostBudget(this: ApiRuntime, projectId: string, payload: CostBudgetInput): Promise<CostLedgerView> {
    return this.request(`/api/v1/projects/${projectId}/cost-ledger/budget`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  },

  getOutlineAiContextPreview(this: ApiRuntime,
    projectId: string, chapterId: string, cards: string[] = [], selection?: ReferenceSelection,
  ): Promise<ContextPreview> {
    const params = new URLSearchParams({ chapterId });
    if (cards.length > 0) params.set("cards", cards.join(","));
    if (typeof selection?.includeMemo === "boolean") {
      params.set("includeMemo", selection.includeMemo ? "true" : "false");
    }
    if (selection?.referenceEntryIds !== undefined) {
      params.set("entries", selection.referenceEntryIds.join(","));
    }
    return this.request(
      `/api/v1/projects/${projectId}/outline-ai/context-preview?${params.toString()}`,
    );
  },

  generateOutlineAi(this: ApiRuntime, projectId: string, payload: OutlineGenerateInput): Promise<OutlineResult> {
    return this.request(`/api/v1/projects/${projectId}/outline-ai/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  getDeflavorContextPreview(this: ApiRuntime, projectId: string, chapterId: string): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/deflavor/context-preview?chapterId=${encodeURIComponent(chapterId)}`,
    );
  },

  generateDeflavor(this: ApiRuntime, projectId: string, payload: DeflavorGenerateInput): Promise<DeflavorGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/deflavor/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  // P0-1: selection rewrite (context preview + generate).
  getRewriteContextPreview(this: ApiRuntime, projectId: string, payload: RewritePreviewInput): Promise<ContextPreview> {
    return this.request(`/api/v1/projects/${projectId}/rewrite/context-preview`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  generateRewrite(this: ApiRuntime, projectId: string, payload: RewriteGenerateInput): Promise<RewriteGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/rewrite/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  // P0-2: local compliance check + formatting preview (no model, no cost).
  checkCompliance(this: ApiRuntime, projectId: string, text: string): Promise<ComplianceCheckResult> {
    return this.request(`/api/v1/projects/${projectId}/compliance/check`, {
      method: "POST",
      body: JSON.stringify({ text }),
    });
  },

  previewFormat(this: ApiRuntime, projectId: string, payload: FormatInput): Promise<FormatResult> {
    return this.request(`/api/v1/projects/${projectId}/compliance/format`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // P0-3: book metadata generators (title / synopsis).
  getBookMetaContextPreview(this: ApiRuntime,
    projectId: string, cards: string[] = [], selection?: ReferenceSelection,
  ): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/book-meta/context-preview${previewQuery(cards, selection)}`,
    );
  },

  generateBookMeta(this: ApiRuntime, projectId: string, payload: BookMetaGenerateInput): Promise<BookMetaGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/book-meta/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  // P1-5: creative toolbox (golden opening / golden finger / names).
  getCreativeContextPreview(this: ApiRuntime,
    projectId: string, cards: string[] = [], selection?: ReferenceSelection,
  ): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/creative/context-preview${previewQuery(cards, selection)}`,
    );
  },

  generateCreative(this: ApiRuntime, projectId: string, payload: CreativeGenerateInput): Promise<CreativeGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/creative/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },
};

function previewQuery(cards: string[], selection?: ReferenceSelection): string {
  const params = new URLSearchParams();
  if (cards.length > 0) params.set("cards", cards.join(","));
  if (typeof selection?.includeMemo === "boolean") {
    params.set("includeMemo", selection.includeMemo ? "true" : "false");
  }
  if (selection?.referenceEntryIds !== undefined) {
    params.set("entries", selection.referenceEntryIds.join(","));
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}
