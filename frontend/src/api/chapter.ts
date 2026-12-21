import type {
  CandidateAdoptResult,
  CandidateCreateInput,
  CandidateMode,
  CandidateRollbackResult,
  CandidateView,
  ChapterMetadata,
  ChapterRecord,
  ChapterStatus,
  EditBatch,
  ConflictCopy,
  ConflictCopyContent,
  ConflictResolutionResult,
  QuarantineItem,
  RecoveryCandidate,
  RecoveryDisposeRequest,
  RecoveryDisposeResult,
  RecoveryHealth,
  RecoveryReceipt,
  SaveResult,
  Snapshot,
  TrashEntry,
} from "../types";
import type { ApiRuntime } from "./core";

export const chapterMethods = {
  listChapters(this: ApiRuntime, projectId: string): Promise<ChapterMetadata[]> {
    return this.request(`/api/v1/projects/${projectId}/chapters`);
  },

  getChapter(this: ApiRuntime, projectId: string, chapterId: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`);
  },

  createChapter(this: ApiRuntime, projectId: string, title: string, volume: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ title, volume }),
    }, true);
  },

  renameChapter(this: ApiRuntime, projectId: string, chapterId: string, title: string, fileHash: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`, {
      method: "PATCH",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ title }),
    }, true);
  },

  setChapterStatus(this: ApiRuntime, projectId: string, chapterId: string, status: ChapterStatus, fileHash: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`, {
      method: "PATCH",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ status }),
    }, true);
  },

  deleteChapter(this: ApiRuntime, projectId: string, chapterId: string, fileHash: string): Promise<TrashEntry | null> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`, {
      method: "DELETE",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  },

  appendEdit(this: ApiRuntime, projectId: string, chapterId: string, batch: EditBatch, key: string) {
    return this.request<RecoveryReceipt>(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/edits`,
      {
        method: "POST",
        headers: { "Idempotency-Key": key, "If-Match": batch.baseFileHash },
        body: JSON.stringify(batch),
      },
      true,
    );
  },

  saveChapter(this: ApiRuntime, projectId: string, chapterId: string, fileHash: string): Promise<SaveResult> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/saves`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: "{}",
    }, true);
  },

  recoveryCandidates(this: ApiRuntime, projectId: string, chapterId: string): Promise<RecoveryCandidate[]> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/recovery-candidates`,
    );
  },

  adoptRecovery(this: ApiRuntime, projectId: string, chapterId: string, fileHash: string): Promise<SaveResult> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/recovery-adoptions`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
        body: JSON.stringify({ confirmation: "确认恢复" }),
      },
      true,
    );
  },

  recoveryHealth(this: ApiRuntime, projectId: string): Promise<RecoveryHealth[]> {
    return this.request(`/api/v1/projects/${projectId}/recovery-health`);
  },

  disposeRecovery(this: ApiRuntime, projectId: string, request: RecoveryDisposeRequest): Promise<RecoveryDisposeResult> {
    return this.request(
      `/api/v1/projects/${projectId}/recovery-disposal`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(request),
      },
      true,
    );
  },

  listConflictCopies(this: ApiRuntime, projectId: string): Promise<ConflictCopy[]> {
    return this.request(`/api/v1/projects/${projectId}/conflict-copies`);
  },

  readConflictCopy(this: ApiRuntime, projectId: string, name: string): Promise<ConflictCopyContent> {
    return this.request(
      `/api/v1/projects/${projectId}/conflict-copies/${encodeURIComponent(name)}`,
    );
  },

  /** Exit a chapter frozen by an external change without losing either side. */
  resolveConflict(this: ApiRuntime,
    projectId: string,
    chapterId: string,
    resolution: "keep_disk" | "keep_memory",
    expectedFileHash = "",
  ): Promise<ConflictResolutionResult> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/conflict-resolutions`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          resolution,
          expectedFileHash,
          confirmation: resolution === "keep_memory" ? "确认以内存稿覆盖" : "",
        }),
      },
      true,
    );
  },

  listQuarantine(this: ApiRuntime, projectId: string): Promise<QuarantineItem[]> {
    return this.request(`/api/v1/projects/${projectId}/recovery-quarantine`);
  },

  disposeQuarantine(this: ApiRuntime, projectId: string, confirmation: string, folders?: string[]) {
    return this.request(
      `/api/v1/projects/${projectId}/recovery-quarantine/disposal`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation, folders: folders ?? null }),
      },
      true,
    );
  },

  disposeConflictCopies(this: ApiRuntime, projectId: string, confirmation: string, names?: string[]) {
    return this.request(
      `/api/v1/projects/${projectId}/conflict-copies/disposal`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation, names: names ?? null }),
      },
      true,
    );
  },

  listSnapshots(this: ApiRuntime, projectId: string, chapterId: string): Promise<Snapshot[]> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/snapshots`,
    );
  },

  createSnapshot(this: ApiRuntime, projectId: string, chapterId: string, reason: string): Promise<Snapshot> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/snapshots`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ reason }),
      },
      true,
    );
  },

  renameSnapshot(this: ApiRuntime, projectId: string, chapterId: string, snapshotId: string, name: string): Promise<Snapshot> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/snapshots/${snapshotId}`,
      {
        method: "PATCH",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ name }),
      },
      true,
    );
  },

  // A9: chapter text candidates (propose -> adopt -> roll back)
  listCandidates(this: ApiRuntime, projectId: string, chapterId: string): Promise<CandidateView[]> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/candidates`);
  },

  createCandidate(this: ApiRuntime, projectId: string, chapterId: string, payload: CandidateCreateInput): Promise<CandidateView> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/candidates`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  },

  adoptCandidate(this: ApiRuntime,
    projectId: string, chapterId: string, candidateId: string,
    mode: CandidateMode, confirmation: string, fileHash: string,
  ): Promise<CandidateAdoptResult> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/candidates/${candidateId}/adoptions`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
        body: JSON.stringify({ mode, confirmation }),
      },
      true,
    );
  },

  dismissCandidate(this: ApiRuntime, projectId: string, chapterId: string, candidateId: string): Promise<CandidateView> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/candidates/${candidateId}/dismissals`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: "{}",
      },
      true,
    );
  },

  rollbackCandidate(this: ApiRuntime, projectId: string, chapterId: string, candidateId: string, fileHash: string): Promise<CandidateRollbackResult> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/candidates/${candidateId}/rollbacks`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
        body: JSON.stringify({ confirmation: "确认回滚" }),
      },
      true,
    );
  },

  rollbackSnapshot(this: ApiRuntime, projectId: string, snapshotId: string, fileHash: string): Promise<SaveResult> {
    return this.request(
      `/api/v1/projects/${projectId}/snapshot-rollbacks`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
        body: JSON.stringify({ snapshotId, confirmation: "确认回滚" }),
      },
      true,
    );
  },
};
