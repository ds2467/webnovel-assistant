import type {
  BibleDocumentResponse,
  MemoDocument,
  MemoListDocument,
  ChapterCard,
  ColdStartApplyResult,
  ColdStartPick,
  ColdStartScanResult,
  ChapterCardInput,
  DerivativeInfo,
  HealthReport,
  OutlineDocument,
  SettingEntryInput,
  EmergenceAdoptResult,
  EmergenceGenerateInput,
  EmergenceStateInput,
  EmergenceView,
  ReviewNoteDocument,
  ReviewNoteInput,
  ReviewPackage,
  ReviewImportResult,
  SubmissionDocument,
  SubmissionInput,
} from "../types";
import type { ApiRuntime } from "./core";

export const settingsMethods = {
  // S1: bible single-source setting domain
  getMemo(this: ApiRuntime, projectId: string): Promise<MemoDocument> {
    return this.request(`/api/v1/projects/${projectId}/memo`);
  },

  getMemos(this: ApiRuntime, projectId: string): Promise<MemoListDocument> {
    return this.request(`/api/v1/projects/${projectId}/memos`);
  },

  createMemo(this: ApiRuntime,
    projectId: string,
    payload: { title: string; content?: string; sourceHash?: string | null },
  ): Promise<MemoListDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/memos`,
      { method: "POST", body: JSON.stringify(payload) },
      true,
    );
  },

  updateMemoItem(this: ApiRuntime,
    projectId: string,
    memoId: string,
    payload: { title?: string; content: string; sourceHash?: string | null },
  ): Promise<MemoListDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/memos/${encodeURIComponent(memoId)}`,
      { method: "PUT", body: JSON.stringify(payload) },
      true,
    );
  },

  deleteMemo(this: ApiRuntime,
    projectId: string,
    memoId: string,
    sourceHash: string | null,
  ): Promise<MemoListDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/memos/${encodeURIComponent(memoId)}`,
      {
        method: "DELETE",
        body: JSON.stringify({ confirmation: "确认删除", sourceHash }),
      },
      true,
    );
  },

  getEmergence(this: ApiRuntime, projectId: string): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence`);
  },

  updateEmergenceState(this: ApiRuntime, projectId: string, payload: EmergenceStateInput): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/state`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  },

  syncEmergenceCharacters(this: ApiRuntime, projectId: string, expectedRevision: number): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/sync-characters`, {
      method: "POST",
      body: JSON.stringify({ expectedRevision }),
    }, true);
  },

  generateEmergencePreview(this: ApiRuntime,
    projectId: string, payload: EmergenceGenerateInput,
  ): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/preview`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  discardEmergencePreview(this: ApiRuntime, projectId: string, previewId: string): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/preview/discard`, {
      method: "POST",
      body: JSON.stringify({ previewId }),
    }, true);
  },

  adoptEmergencePreview(this: ApiRuntime,
    projectId: string, payload: { previewId: string; expectedRevision: number; confirmation: string },
  ): Promise<EmergenceAdoptResult> {
    return this.request(`/api/v1/projects/${projectId}/emergence/adopt`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  updateMemo(this: ApiRuntime, projectId: string, content: string, sourceHash: string | null): Promise<MemoDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/memo`,
      { method: "PUT", body: JSON.stringify({ content, sourceHash }) },
      true,
    );
  },

  getBible(this: ApiRuntime, projectId: string): Promise<BibleDocumentResponse> {
    return this.request(`/api/v1/projects/${projectId}/bible`);
  },

  scanColdStart(this: ApiRuntime, projectId: string): Promise<ColdStartScanResult> {
    return this.request(`/api/v1/projects/${projectId}/bible/cold-start`);
  },

  applyColdStart(this: ApiRuntime,
    projectId: string,
    payload: { adopt: ColdStartPick[]; ignore: string[] },
  ): Promise<ColdStartApplyResult> {
    return this.request(
      `/api/v1/projects/${projectId}/bible/cold-start`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  },

  createBibleEntry(this: ApiRuntime, projectId: string, payload: SettingEntryInput): Promise<BibleDocumentResponse> {
    return this.request(
      `/api/v1/projects/${projectId}/bible/entries`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  },

  updateBibleEntry(this: ApiRuntime, projectId: string, entryId: string, payload: Partial<SettingEntryInput>): Promise<BibleDocumentResponse> {
    return this.request(
      `/api/v1/projects/${projectId}/bible/entries/${entryId}`,
      {
        method: "PATCH",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  },

  deleteBibleEntry(this: ApiRuntime, projectId: string, entryId: string, confirmation: string): Promise<BibleDocumentResponse> {
    return this.request(
      `/api/v1/projects/${projectId}/bible/entries/${entryId}`,
      {
        method: "DELETE",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation }),
      },
      true,
    );
  },

  getDerivatives(this: ApiRuntime, projectId: string): Promise<DerivativeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/settings/derivatives`);
  },

  regenerateDerivatives(this: ApiRuntime, projectId: string): Promise<DerivativeInfo[]> {
    return this.request(
      `/api/v1/projects/${projectId}/settings/regenerate`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
      },
      true,
    );
  },

  getHealth(this: ApiRuntime, projectId: string): Promise<HealthReport> {
    return this.request(`/api/v1/projects/${projectId}/health`);
  },

  repairChapterPaths(this: ApiRuntime, projectId: string): Promise<{ repaired: number; chapterIds: string[] }> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/path-repairs`,
      { method: "POST" },
      true,
    );
  },

  // P3-26: collaborative review notes and review packages
  listReviewNotes(this: ApiRuntime, projectId: string): Promise<ReviewNoteDocument> {
    return this.request(`/api/v1/projects/${projectId}/review-notes`);
  },

  createReviewNote(this: ApiRuntime, projectId: string, payload: ReviewNoteInput): Promise<ReviewNoteDocument> {
    return this.request(`/api/v1/projects/${projectId}/review-notes`, {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  },

  updateReviewNote(
    this: ApiRuntime,
    projectId: string,
    noteId: string,
    payload: { author?: string; quote?: string; body?: string; status?: "open" | "resolved" },
  ): Promise<ReviewNoteDocument> {
    return this.request(`/api/v1/projects/${projectId}/review-notes/${noteId}`, {
      method: "PATCH", body: JSON.stringify(payload),
    }, true);
  },

  deleteReviewNote(this: ApiRuntime, projectId: string, noteId: string): Promise<ReviewNoteDocument> {
    return this.request(`/api/v1/projects/${projectId}/review-notes/${noteId}`, {
      method: "DELETE",
    }, true);
  },

  exportReviewNotes(this: ApiRuntime, projectId: string): Promise<ReviewPackage> {
    return this.request(`/api/v1/projects/${projectId}/review-notes/package`);
  },

  importReviewNotes(
    this: ApiRuntime, projectId: string, notes: ReviewNoteInput[],
  ): Promise<ReviewImportResult> {
    return this.request(`/api/v1/projects/${projectId}/review-notes/import`, {
      method: "POST", body: JSON.stringify({ notes }),
    }, true);
  },

  // S1: outline & chapter-card domain
  getOutline(this: ApiRuntime, projectId: string): Promise<OutlineDocument> {
    return this.request(`/api/v1/projects/${projectId}/outline`);
  },

  updateOutline(this: ApiRuntime, projectId: string, payload: OutlineDocument): Promise<OutlineDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/outline`,
      {
        method: "PATCH",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  },

  listCards(this: ApiRuntime, projectId: string): Promise<ChapterCard[]> {
    return this.request(`/api/v1/projects/${projectId}/cards`);
  },

  getCard(this: ApiRuntime, projectId: string, chapterId: string): Promise<ChapterCard> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/card`);
  },

  upsertCard(this: ApiRuntime, projectId: string, chapterId: string, payload: ChapterCardInput): Promise<ChapterCard> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/card`,
      {
        method: "PATCH",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  },

  deleteCard(this: ApiRuntime, projectId: string, chapterId: string, confirmation: string): Promise<ChapterCard[]> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/card`,
      {
        method: "DELETE",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation }),
      },
      true,
    );
  },

  // P3-27: per-project submission ledger
  listSubmissions(this: ApiRuntime, projectId: string): Promise<SubmissionDocument> {
    return this.request(`/api/v1/projects/${projectId}/submissions`);
  },

  createSubmission(this: ApiRuntime, projectId: string, payload: SubmissionInput): Promise<SubmissionDocument> {
    return this.request(`/api/v1/projects/${projectId}/submissions`, {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  },

  updateSubmission(this: ApiRuntime, projectId: string, submissionId: string,
    payload: Partial<SubmissionInput>,
  ): Promise<SubmissionDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/submissions/${encodeURIComponent(submissionId)}`,
      { method: "PATCH", body: JSON.stringify(payload) },
      true,
    );
  },

  deleteSubmission(this: ApiRuntime, projectId: string, submissionId: string): Promise<SubmissionDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/submissions/${encodeURIComponent(submissionId)}`,
      { method: "DELETE" },
      true,
    );
  },
};
