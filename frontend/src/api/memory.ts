import type {
  ContextPreview,
  MemoryAdoptResult,
  MemoryExtractResult,
  MemoryItem,
  MemoryRecallResult,
  MemoryView,
} from "../types";
import type { ApiRuntime, StreamHandlers } from "./core";
import { postGenerate } from "./ai";

const CONFIRM_PHRASE = "确认入典";

export const memoryMethods = {
  // B2: long-form memory 2.0 ledger, extraction, canon adoption and recall.
  getMemory(this: ApiRuntime, projectId: string): Promise<MemoryView> {
    return this.request(`/api/v1/projects/${projectId}/memory`);
  },

  updateMemorySettings(this: ApiRuntime, projectId: string, autoExtract: boolean): Promise<MemoryView> {
    return this.request(`/api/v1/projects/${projectId}/memory/settings`, {
      method: "PUT",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ autoExtract }),
    }, true);
  },

  getMemoryExtractionPreview(this: ApiRuntime,
    projectId: string, chapterId: string,
  ): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/memory/extraction-preview`
      + `?chapterId=${encodeURIComponent(chapterId)}`,
    );
  },

  extractMemory(this: ApiRuntime,
    projectId: string, chapterId: string, stream?: StreamHandlers,
  ): Promise<MemoryExtractResult> {
    return postGenerate<MemoryExtractResult>(
      this,
      `/api/v1/projects/${projectId}/memory/extractions`,
      { chapterId, consentSendContext: true },
      stream,
    );
  },

  confirmMemoryItem(this: ApiRuntime, projectId: string, itemId: string): Promise<MemoryAdoptResult> {
    return this.request(`/api/v1/projects/${projectId}/memory/items/${itemId}/confirm`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: CONFIRM_PHRASE }),
    }, true);
  },

  dismissMemoryItem(this: ApiRuntime, projectId: string, itemId: string, note = ""): Promise<MemoryItem> {
    return this.request(`/api/v1/projects/${projectId}/memory/items/${itemId}/dismiss`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ note }),
    }, true);
  },

  recallMemory(this: ApiRuntime, projectId: string, payload: {
    query: string; chapterId?: string; limit?: number;
  }): Promise<MemoryRecallResult> {
    return this.request(`/api/v1/projects/${projectId}/memory/recall`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
