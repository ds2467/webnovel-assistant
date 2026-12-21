import type {
  BookAnalysisGenerateInput,
  BookAnalysisGenerateResult,
  BookAnalysisImportInput,
  BookAnalysisRecord,
  BookAnalysisConvertInput,
  BookAnalysisConvertResult,
  ContextPreview,
  KnowledgeCard,
  KnowledgeCardInput,
  PromptCard,
  PromptCardInput,
  TrashEntry,
  TrashRestoreResult,
  UiPreferences,
  UiPreferencesUpdate,
} from "../types";
import type { ApiRuntime } from "./core";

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
    analysisId: string, payload: BookAnalysisGenerateInput,
  ): Promise<BookAnalysisGenerateResult> {
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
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
