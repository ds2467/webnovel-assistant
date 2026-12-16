import type {
  BackupResult,
  BackupStatus,
  BannedTermInput,
  CandidateAdoptResult,
  CandidateCreateInput,
  CandidateMode,
  CandidateRollbackResult,
  CandidateView,
  BibleDocumentResponse,
  ChapterCard,
  ColdStartApplyResult,
  ColdStartPick,
  ColdStartScanResult,
  ChapterCardInput,
  ChapterMetadata,
  ChapterRecord,
  DerivativeInfo,
  EditBatch,
  ExportFormat,
  ExportResult,
  GrantToken,
  HealthReport,
  OutlineDocument,
  Project,
  ProjectSummary,
  ConflictCopy,
  ConflictCopyContent,
  ConflictResolutionResult,
  QuarantineItem,
  RecoveryCandidate,
  RecoveryDisposeRequest,
  RecoveryDisposeResult,
  RecoveryHealth,
  RecoveryReceipt,
  RestoreResult,
  SaveResult,
  SessionInfo,
  SettingEntryInput,
  ShellBootstrap,
  Snapshot,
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
  ConsistencyReport,
  ConnectionCheckResult,
  ContextPreview,
  ContinueGenerateInput,
  ContinueGenerateResult,
  CostLedgerView,
  DeflavorGenerateInput,
  DeflavorGenerateResult,
  DraftGenerateInput,
  DraftGenerateResult,
  FilterPreviewResult,
  ModelConfigInput,
  ModelConfigView,
  OutlineGenerateInput,
  OutlineResult,
  ReviewGenerateInput,
  ReviewResult,
  StyleProfileView,
  StyleSampleInput,
  TxtImportInput,
  TxtImportResult,
  VersionComparison,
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

  listProjects(): Promise<ProjectSummary[]> {
    return this.request("/api/v1/projects");
  }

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

  renameChapter(projectId: string, chapterId: string, title: string, fileHash: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`, {
      method: "PATCH",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ title }),
    }, true);
  }

  deleteChapter(projectId: string, chapterId: string, fileHash: string): Promise<void> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`, {
      method: "DELETE",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ confirmation: "确认删除" }),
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

  recoveryHealth(projectId: string): Promise<RecoveryHealth[]> {
    return this.request(`/api/v1/projects/${projectId}/recovery-health`);
  }

  disposeRecovery(projectId: string, request: RecoveryDisposeRequest): Promise<RecoveryDisposeResult> {
    return this.request(
      `/api/v1/projects/${projectId}/recovery-disposal`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(request),
      },
      true,
    );
  }

  listConflictCopies(projectId: string): Promise<ConflictCopy[]> {
    return this.request(`/api/v1/projects/${projectId}/conflict-copies`);
  }

  readConflictCopy(projectId: string, name: string): Promise<ConflictCopyContent> {
    return this.request(
      `/api/v1/projects/${projectId}/conflict-copies/${encodeURIComponent(name)}`,
    );
  }

  /** Exit a chapter frozen by an external change without losing either side. */
  resolveConflict(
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
  }

  listQuarantine(projectId: string): Promise<QuarantineItem[]> {
    return this.request(`/api/v1/projects/${projectId}/recovery-quarantine`);
  }

  disposeQuarantine(projectId: string, confirmation: string, folders?: string[]) {
    return this.request(
      `/api/v1/projects/${projectId}/recovery-quarantine/disposal`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation, folders: folders ?? null }),
      },
      true,
    );
  }

  disposeConflictCopies(projectId: string, confirmation: string, names?: string[]) {
    return this.request(
      `/api/v1/projects/${projectId}/conflict-copies/disposal`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ confirmation, names: names ?? null }),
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

  // A9: chapter text candidates (propose -> adopt -> roll back)
  listCandidates(projectId: string, chapterId: string): Promise<CandidateView[]> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/candidates`);
  }

  createCandidate(projectId: string, chapterId: string, payload: CandidateCreateInput): Promise<CandidateView> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/candidates`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(payload),
      },
      true,
    );
  }

  adoptCandidate(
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
  }

  dismissCandidate(projectId: string, chapterId: string, candidateId: string): Promise<CandidateView> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/candidates/${candidateId}/dismissals`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: "{}",
      },
      true,
    );
  }

  rollbackCandidate(projectId: string, chapterId: string, candidateId: string, fileHash: string): Promise<CandidateRollbackResult> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/candidates/${candidateId}/rollbacks`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
        body: JSON.stringify({ confirmation: "确认回滚" }),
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

  exportChapters(projectId: string, chapterIds: string[], destination: string, oneTimeGrant: string, format: ExportFormat, overwriteConfirmation?: string): Promise<ExportResult> {
    return this.request(
      `/api/v1/projects/${projectId}/exports`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ chapterIds, destination, oneTimeGrant, format, overwriteConfirmation }),
      },
      true,
    );
  }

  getBackupStatus(projectId: string): Promise<BackupStatus> {
    return this.request(`/api/v1/projects/${projectId}/backup-status`);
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

  scanColdStart(projectId: string): Promise<ColdStartScanResult> {
    return this.request(`/api/v1/projects/${projectId}/bible/cold-start`);
  }

  applyColdStart(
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
        method: "PATCH",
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
        method: "PATCH",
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

  // S1: materials, search, and name dictionary
  listMaterials(projectId: string): Promise<MaterialRecord[]> {
    return this.request(`/api/v1/projects/${projectId}/materials`);
  }

  getMaterial(projectId: string, materialId: string): Promise<MaterialView> {
    return this.request(`/api/v1/projects/${projectId}/materials/${materialId}`);
  }

  createMaterial(projectId: string, payload: MaterialInput): Promise<MaterialWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/materials`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  updateMaterial(projectId: string, materialId: string, payload: Partial<MaterialInput>, fileHash: string): Promise<MaterialWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/materials/${materialId}`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify(payload),
    }, true);
  }

  deleteMaterial(projectId: string, materialId: string, fileHash: string): Promise<MaterialDeleteResult> {
    return this.request(`/api/v1/projects/${projectId}/materials/${materialId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  }

  search(projectId: string, query: string, kind?: "chapter" | "material" | "setting", volume?: string): Promise<SearchResult[]> {
    const params = new URLSearchParams({ query });
    if (kind) params.set("kind", kind);
    if (volume) params.set("volume", volume);
    return this.request(`/api/v1/projects/${projectId}/search?${params}`);
  }

  rebuildSearchIndex(projectId: string): Promise<SearchIndexStatus> {
    return this.request(`/api/v1/projects/${projectId}/search/index-rebuilds`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
    }, true);
  }

  matchNames(projectId: string, text: string): Promise<NameMatch[]> {
    return this.request(`/api/v1/projects/${projectId}/name-matches`, {
      method: "POST", body: JSON.stringify({ text }),
    });
  }

  // S1: summaries and review
  listSummaries(projectId: string): Promise<SummaryView[]> {
    return this.request(`/api/v1/projects/${projectId}/summaries`);
  }

  generateChapterSummary(projectId: string, chapterId: string, options: SummaryGenerateOptions = {}): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/summary-generations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(options),
    }, true);
  }

  generateVolumeSummary(projectId: string, volume: string, options: SummaryGenerateOptions = {}): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/volumes/${encodeURIComponent(volume)}/summary-generations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(options),
    }, true);
  }

  generateBookSummary(projectId: string, options: SummaryGenerateOptions = {}): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/book/summary-generations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(options),
    }, true);
  }

  updateManualSummary(projectId: string, summaryId: string, text: string): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/summaries/${summaryId}`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ text }),
    }, true);
  }

  adoptSummaryCandidate(projectId: string, candidateId: string): Promise<SummaryWriteResult> {
    return this.request(`/api/v1/projects/${projectId}/summary-candidates/${candidateId}/adoptions`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认采纳" }),
    }, true);
  }

  // S1: foreshadow ledger
  listForeshadows(projectId: string, currentChapterId?: string): Promise<ForeshadowView[]> {
    const params = currentChapterId ? `?${new URLSearchParams({ currentChapterId })}` : "";
    return this.request(`/api/v1/projects/${projectId}/foreshadows${params}`);
  }

  createForeshadow(projectId: string, payload: ForeshadowInput): Promise<ForeshadowView> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(payload),
    }, true);
  }

  updateForeshadow(projectId: string, foreshadowId: string, payload: Partial<ForeshadowInput>): Promise<ForeshadowView> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows/${foreshadowId}`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(payload),
    }, true);
  }

  resolveForeshadow(projectId: string, foreshadowId: string, chapterId: string): Promise<ForeshadowView> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows/${foreshadowId}/resolution`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ resolvedChapterId: chapterId, confirmation: "确认回收" }),
    }, true);
  }

  deleteForeshadow(projectId: string, foreshadowId: string): Promise<ForeshadowView[]> {
    return this.request(`/api/v1/projects/${projectId}/foreshadows/${foreshadowId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  }

  checkConsistency(projectId: string, chapterId?: string): Promise<ConsistencyReport> {
    return this.request(`/api/v1/projects/${projectId}/consistency-checks`, {
      method: "POST", body: JSON.stringify({ chapterId: chapterId ?? null }),
    });
  }

  compareVersions(projectId: string, chapterId: string, leftSnapshotId: string, rightSnapshotId?: string): Promise<VersionComparison> {
    const params = new URLSearchParams({ leftSnapshotId });
    if (rightSnapshotId) params.set("rightSnapshotId", rightSnapshotId);
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/comparisons?${params}`);
  }

  // 2.0 A10: local style profile (deterministic; no model call)
  getStyleProfile(projectId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile`);
  }

  createStyleSample(projectId: string, payload: StyleSampleInput): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/samples`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  deleteStyleSample(projectId: string, sampleId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/samples/${sampleId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  }

  createBannedTerm(projectId: string, payload: BannedTermInput): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/banned`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  deleteBannedTerm(projectId: string, termId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/banned/${termId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  }

  updateStyleTargets(projectId: string, payload: { avgSentenceChars?: number | null; dialogueRatio?: number | null }): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/targets`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  filterStyleText(projectId: string, text: string): Promise<FilterPreviewResult> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/filter-preview`, {
      method: "POST", body: JSON.stringify({ text }),
    });
  }

  // 2.0 A13/A14/A15: model config, context preview, candidate drafts.
  getModelConfig(): Promise<ModelConfigView> {
    return this.request("/api/v1/model/config");
  }

  saveModelConfig(payload: ModelConfigInput): Promise<ModelConfigView> {
    return this.request("/api/v1/model/config", {
      method: "PUT", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  checkModelConnection(): Promise<ConnectionCheckResult> {
    return this.request("/api/v1/model/check", { method: "POST" }, true);
  }

  getDraftContextPreview(projectId: string, chapterId: string): Promise<ContextPreview> {
    return this.request(`/api/v1/projects/${projectId}/draft/context-preview?chapterId=${encodeURIComponent(chapterId)}`);
  }

  generateDraft(projectId: string, payload: DraftGenerateInput): Promise<DraftGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/draft/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  getContinueContextPreview(
    projectId: string, chapterId: string, tailChars: number,
  ): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/continue/context-preview`
      + `?chapterId=${encodeURIComponent(chapterId)}&tailChars=${tailChars}`,
    );
  }

  generateContinue(projectId: string, payload: ContinueGenerateInput): Promise<ContinueGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/continue/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  getReviewContextPreview(projectId: string, chapterId: string): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/review/context-preview?chapterId=${encodeURIComponent(chapterId)}`,
    );
  }

  generateReview(projectId: string, payload: ReviewGenerateInput): Promise<ReviewResult> {
    return this.request(`/api/v1/projects/${projectId}/review/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  // Studio framework: import a plain-text book as chapters (TXT only).
  importTxt(projectId: string, payload: TxtImportInput): Promise<TxtImportResult> {
    return this.request(`/api/v1/projects/${projectId}/imports/txt`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  // 2.0 extension: persistent cost ledger, AI detailed outline, AI de-flavor.
  getCostLedger(projectId: string): Promise<CostLedgerView> {
    return this.request(`/api/v1/projects/${projectId}/cost-ledger`);
  }

  getOutlineAiContextPreview(projectId: string, chapterId: string): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/outline-ai/context-preview?chapterId=${encodeURIComponent(chapterId)}`,
    );
  }

  generateOutlineAi(projectId: string, payload: OutlineGenerateInput): Promise<OutlineResult> {
    return this.request(`/api/v1/projects/${projectId}/outline-ai/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  getDeflavorContextPreview(projectId: string, chapterId: string): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/deflavor/context-preview?chapterId=${encodeURIComponent(chapterId)}`,
    );
  }

  generateDeflavor(projectId: string, payload: DeflavorGenerateInput): Promise<DeflavorGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/deflavor/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  private async request<T>(path: string, init: RequestInit = {}, write = false): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${this.bootstrap.startupToken}`);
    if (init.body) headers.set("Content-Type", "application/json");
    if (write) headers.set("X-CSRF-Token", this.session?.csrfToken ?? this.bootstrap.csrfToken);
    if (this.session) headers.set("X-Page-Token", this.session.pageToken);
    const response = await this.fetcher(path, { ...init, headers });
    if (response.status === 204) return undefined as T;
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
