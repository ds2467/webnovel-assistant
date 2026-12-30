import type {
  MaterialDeleteResult,
  MaterialInput,
  MaterialRecord,
  MaterialView,
  MaterialWriteResult,
  NameMatch,
  SearchIndexStatus,
  SearchResult,
  SummaryGenerateOptions,
  SummaryView,
  SummaryWriteResult,
  ForeshadowInput,
  ForeshadowView,
  ConsistencyAiCheckInput,
  ConsistencyAiCheckResult,
  ConsistencyReport,
  ContextPreview,
  VersionComparison,
} from "../types";
import type { ApiRuntime } from "./core";

export const materialsMethods = {
  // S1: materials, search, and name dictionary
  listMaterials(this: ApiRuntime, projectId: string): Promise<MaterialRecord[]> {
    return this.request(`/api/v1/projects/${projectId}/materials`);
  },

  getMaterial(this: ApiRuntime, projectId: string, materialId: string): Promise<MaterialView> {
    return this.request(`/api/v1/projects/${projectId}/materials/${materialId}`);
  },

  createMaterial(this: ApiRuntime, projectId: string, payload: MaterialInput): Promise<MaterialWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/materials`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  updateMaterial(this: ApiRuntime, projectId: string, materialId: string, payload: Partial<MaterialInput>, fileHash: string): Promise<MaterialWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/materials/${materialId}`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify(payload),
    }, true);
  },

  deleteMaterial(this: ApiRuntime, projectId: string, materialId: string, fileHash: string): Promise<MaterialDeleteResult> {
    return this.request(`/api/v1/projects/${projectId}/materials/${materialId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  search(this: ApiRuntime, projectId: string, query: string, kind?: SearchResult["kind"], volume?: string, semantic?: boolean): Promise<SearchResult[]> {
    const params = new URLSearchParams({ query });
    if (kind) params.set("kind", kind);
    if (volume) params.set("volume", volume);
    if (semantic) params.set("semantic", "true");
    return this.request(`/api/v1/projects/${projectId}/search?${params}`);
  },

  rebuildSearchIndex(this: ApiRuntime, projectId: string): Promise<SearchIndexStatus> {
    return this.request(`/api/v1/projects/${projectId}/search/index-rebuilds`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
    }, true);
  },

  matchNames(this: ApiRuntime, projectId: string, text: string): Promise<NameMatch[]> {
    return this.request(`/api/v1/projects/${projectId}/name-matches`, {
      method: "POST", body: JSON.stringify({ text }),
    });
  },

  // S1: summaries and review
  listSummaries(this: ApiRuntime, projectId: string): Promise<SummaryView[]> {
    return this.request(`/api/v1/projects/${projectId}/summaries`);
  },

  generateChapterSummary(this: ApiRuntime, projectId: string, chapterId: string, options: SummaryGenerateOptions = {}): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/summary-generations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(options),
    }, true);
  },

  generateVolumeSummary(this: ApiRuntime, projectId: string, volume: string, options: SummaryGenerateOptions = {}): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/volumes/${encodeURIComponent(volume)}/summary-generations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(options),
    }, true);
  },

  generateBookSummary(this: ApiRuntime, projectId: string, options: SummaryGenerateOptions = {}): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/book/summary-generations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(options),
    }, true);
  },

  updateManualSummary(this: ApiRuntime, projectId: string, summaryId: string, text: string): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/summaries/${summaryId}`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ text }),
    }, true);
  },

  adoptSummaryCandidate(this: ApiRuntime, projectId: string, candidateId: string): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/summary-candidates/${candidateId}/adoptions`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认采纳" }),
    }, true);
  },

  // S1: foreshadow ledger
  listForeshadows(this: ApiRuntime, projectId: string, currentChapterId?: string): Promise<ForeshadowView[]> {
    const params = currentChapterId ? `?${new URLSearchParams({ currentChapterId })}` : "";
    return this.request(`/api/v1/projects/${projectId}/foreshadows${params}`);
  },

  createForeshadow(this: ApiRuntime, projectId: string, payload: ForeshadowInput): Promise<ForeshadowView> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(payload),
    }, true);
  },

  updateForeshadow(this: ApiRuntime, projectId: string, foreshadowId: string, payload: Partial<ForeshadowInput>): Promise<ForeshadowView> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows/${foreshadowId}`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(payload),
    }, true);
  },

  resolveForeshadow(this: ApiRuntime, projectId: string, foreshadowId: string, chapterId: string): Promise<ForeshadowView> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows/${foreshadowId}/resolution`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ resolvedChapterId: chapterId, confirmation: "确认回收" }),
    }, true);
  },

  deleteForeshadow(this: ApiRuntime, projectId: string, foreshadowId: string): Promise<ForeshadowView[]> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows/${foreshadowId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  checkConsistency(this: ApiRuntime, projectId: string, chapterId?: string): Promise<ConsistencyReport> {
    return this.request(`/api/v1/projects/${projectId}/consistency-checks`, {
      method: "POST", body: JSON.stringify({ chapterId: chapterId ?? null }),
    });
  },

  getConsistencyAiContextPreview(this: ApiRuntime, projectId: string, chapterId?: string): Promise<ContextPreview> {
    const query = chapterId ? `?chapterId=${encodeURIComponent(chapterId)}` : "";
    return this.request(`/api/v1/projects/${projectId}/consistency-checks/ai/context-preview${query}`);
  },

  checkConsistencyAi(this: ApiRuntime, projectId: string, payload: ConsistencyAiCheckInput): Promise<ConsistencyAiCheckResult> {
    return this.request(`/api/v1/projects/${projectId}/consistency-checks/ai`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  compareVersions(this: ApiRuntime, projectId: string, chapterId: string, leftSnapshotId: string, rightSnapshotId?: string): Promise<VersionComparison> {
    const params = new URLSearchParams({ leftSnapshotId });
    if (rightSnapshotId) params.set("rightSnapshotId", rightSnapshotId);
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/comparisons?${params}`);
  },
};
