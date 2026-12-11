import type {
  BackupResult,
  BibleDocumentResponse,
  ChapterCard,
  ChapterCardInput,
  ChapterMetadata,
  ChapterRecord,
  DerivativeInfo,
  EditBatch,
  ExportResult,
  GrantToken,
  HealthReport,
  OutlineDocument,
  Project,
  RecoveryCandidate,
  RecoveryReceipt,
  RestoreResult,
  SaveResult,
  SessionInfo,
  SettingEntryInput,
  ShellBootstrap,
  Snapshot,
} from "../types";

interface ApiEnvelope<T> {
  code: number | string;
  message: string;
  data: T;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Keep credentials in memory and expose only the workbench API operations. */
export class WorkbenchApi {
  private session: SessionInfo | null = null;

  constructor(
    private readonly bootstrap: ShellBootstrap,
    private readonly fetcher: typeof fetch = globalThis.fetch.bind(globalThis),
  ) {}

  async createProject(root: string, name: string): Promise<Project> {
    return this.request("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify({ root, name, platform: "无" }),
    }, true);
  }

  async openSession(projectId: string): Promise<SessionInfo> {
    const session = await this.request<SessionInfo>(`/api/v1/projects/${projectId}/sessions`, {
      method: "POST",
    }, true);
    this.session = session;
    return session;
  }

  listChapters(projectId: string): Promise<ChapterMetadata[]> {
    return this.request(`/api/v1/projects/${projectId}/chapters`);
  }

  getChapter(projectId: string, chapterId: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`);
  }

  createChapter(projectId: string, title: string, volume: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ title, volume }),
    }, true);
  }

  appendEdit(projectId: string, chapterId: string, batch: EditBatch, key: string) {
    return this.request<RecoveryReceipt>(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/edits`,
      {
        method: "POST",
        headers: { "Idempotency-Key": key, "If-Match": batch.baseFileHash },
        body: JSON.stringify(batch),
      },
      true,
    );
  }

  saveChapter(projectId: string, chapterId: string, fileHash: string): Promise<SaveResult> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/saves`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: "{}",
    }, true);
  }

  recoveryCandidates(projectId: string, chapterId: string): Promise<RecoveryCandidate[]> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/recovery-candidates`,
    );
  }

  adoptRecovery(projectId: string, chapterId: string, fileHash: string): Promise<SaveResult> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/recovery-adoptions`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
        body: JSON.stringify({ confirmation: "确认恢复" }),
      },
      true,
    );
  }

  listSnapshots(projectId: string, chapterId: string): Promise<Snapshot[]> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/snapshots`,
    );
  }

  createSnapshot(projectId: string, chapterId: string, reason: string): Promise<Snapshot> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/snapshots`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ reason }),
      },
      true,
    );
  }

  rollbackSnapshot(projectId: string, snapshotId: string, fileHash: string): Promise<SaveResult> {
    return this.request(
      `/api/v1/projects/${projectId}/snapshot-rollbacks`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
        body: JSON.stringify({ snapshotId, confirmation: "确认回滚" }),
      },
      true,
    );
  }

  issueGrant(projectId: string, kind: "export" | "backup" | "restore", root: string): Promise<GrantToken> {
    return this.request(
      `/api/v1/projects/${projectId}/grants`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ kind, root }),
      },
      true,
    );
  }

  exportMarkdown(projectId: string, chapterIds: string[], destination: string, oneTimeGrant: string, overwriteConfirmation?: string): Promise<ExportResult> {
    return this.request(
      `/api/v1/projects/${projectId}/exports`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ chapterIds, destination, oneTimeGrant, overwriteConfirmation }),
      },
      true,
    );
  }

  createBackup(projectId: string, target: string, oneTimeGrant: string): Promise<BackupResult> {
    return this.request(
      `/api/v1/projects/${projectId}/backups`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ target, oneTimeGrant, kind: "full" }),
      },
      true,
    );
  }

  listBackups(projectId: string, target: string, oneTimeGrant: string): Promise<BackupResult[]> {
    return this.request(
      `/api/v1/projects/${projectId}/backup-lookups`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ target, oneTimeGrant }),
      },
      true,
    );
  }

  restoreBackup(projectId: string, backupTarget: string, backupId: string, destination: string, oneTimeGrant: string): Promise<RestoreResult> {
    return this.request(
      `/api/v1/projects/${projectId}/backup-restores`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ backupTarget, backupId, destination, oneTimeGrant }),
      },
      true,
    );
  }

  // S1: bible single-source setting domain
  getBible(projectId: string): Promise<BibleDocumentResponse> {
    return this.request(`/api/v1/projects/${projectId}/bible`);
  }

  createBibleEntry(projectId: string, payload: SettingEntryInput): Promise<BibleDocumentResponse> {
    return this.request(
      `/api/v1/projects/${projectId}/bible/entries`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  }

  updateBibleEntry(projectId: string, entryId: string, payload: Partial<SettingEntryInput>): Promise<BibleDocumentResponse> {
    return this.request(
      `/api/v1/projects/${projectId}/bible/entries/${entryId}`,
      {
        method: "PATCH",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  }

  deleteBibleEntry(projectId: string, entryId: string, confirmation: string): Promise<BibleDocumentResponse> {
    return this.request(
      `/api/v1/projects/${projectId}/bible/entries/${entryId}`,
      {
        method: "DELETE",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation }),
      },
      true,
    );
  }

  getDerivatives(projectId: string): Promise<DerivativeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/settings/derivatives`);
  }

  regenerateDerivatives(projectId: string): Promise<DerivativeInfo[]> {
    return this.request(
      `/api/v1/projects/${projectId}/settings/regenerate`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
      },
      true,
    );
  }

  getHealth(projectId: string): Promise<HealthReport> {
    return this.request(`/api/v1/projects/${projectId}/health`);
  }

  // S1: outline & chapter-card domain
  getOutline(projectId: string): Promise<OutlineDocument> {
    return this.request(`/api/v1/projects/${projectId}/outline`);
  }

  updateOutline(projectId: string, payload: OutlineDocument): Promise<OutlineDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/outline`,
      {
        method: "PUT",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  }

  listCards(projectId: string): Promise<ChapterCard[]> {
    return this.request(`/api/v1/projects/${projectId}/cards`);
  }

  getCard(projectId: string, chapterId: string): Promise<ChapterCard> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/card`);
  }

  upsertCard(projectId: string, chapterId: string, payload: ChapterCardInput): Promise<ChapterCard> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/card`,
      {
        method: "PUT",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  }

  deleteCard(projectId: string, chapterId: string, confirmation: string): Promise<ChapterCard[]> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/card`,
      {
        method: "DELETE",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation }),
      },
      true,
    );
  }

  private async request<T>(path: string, init: RequestInit = {}, write = false): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${this.bootstrap.startupToken}`);
    if (init.body) headers.set("Content-Type", "application/json");
    if (write) headers.set("X-CSRF-Token", this.session?.csrfToken ?? this.bootstrap.csrfToken);
    if (this.session) headers.set("X-Page-Token", this.session.pageToken);
    const response = await this.fetcher(path, { ...init, headers });
    const envelope = await this.readEnvelope<T>(response);
    if (!response.ok) {
      throw new ApiError(envelope.message, String(envelope.code), response.status);
    }
    return envelope.data;
  }

  private async readEnvelope<T>(response: Response): Promise<ApiEnvelope<T>> {
    try {
      return await response.json() as ApiEnvelope<T>;
    } catch {
      throw new ApiError("本地服务返回了无法识别的响应", "INVALID_RESPONSE", response.status);
    }
  }
}
