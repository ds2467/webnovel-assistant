import type {
  BannedTermInput,
  FilterPreviewResult,
  StyleProfileView,
  StyleImitationDraft,
  StyleImitationExtractInput,
  StyleImitationExtractResult,
  StyleSampleInput,
} from "../types";
import type { ApiRuntime } from "./core";

export const styleMethods = {
  // 2.0 A10: local style profile (deterministic; no model call)
  getStyleProfile(this: ApiRuntime, projectId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile`);
  },

  createStyleSample(this: ApiRuntime, projectId: string, payload: StyleSampleInput): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/samples`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  deleteStyleSample(this: ApiRuntime, projectId: string, sampleId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/samples/${sampleId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  createBannedTerm(this: ApiRuntime, projectId: string, payload: BannedTermInput): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/banned`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  deleteBannedTerm(this: ApiRuntime, projectId: string, termId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/banned/${termId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  updateStyleTargets(this: ApiRuntime, projectId: string, payload: { avgSentenceChars?: number | null; dialogueRatio?: number | null }): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/targets`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  filterStyleText(this: ApiRuntime, projectId: string, text: string): Promise<FilterPreviewResult> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/filter-preview`, {
      method: "POST", body: JSON.stringify({ text }),
    });
  },

  extractStyleImitation(this: ApiRuntime, projectId: string, payload: StyleImitationExtractInput): Promise<StyleImitationExtractResult> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/imitations/extract`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  saveStyleImitation(this: ApiRuntime, projectId: string, payload: StyleImitationDraft): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/imitations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  deleteStyleImitation(this: ApiRuntime, projectId: string, imitationId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/imitations/${imitationId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },
};
