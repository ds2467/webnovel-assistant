import type {
  AutoBackupResult,
  AutoBackupSettingsInput,
  BackupResult,
  BackupStatus,
  BannedTermInput,
  BookAnalysisGenerateInput,
  BookAnalysisGenerateResult,
  BookAnalysisImportInput,
  BookAnalysisRecord,
  BookAnalysisConvertInput,
  BookAnalysisConvertResult,
  DocumentImportInput,
  DocumentImportPreview,
  BookMetaGenerateInput,
  BookMetaGenerateResult,
  CreativeGenerateInput,
  CreativeGenerateResult,
  CreativeStudioDocument,
  CreativeStudioDraft,
  CreativeStudioGenerateInput,
  CreativeStudioGenerateResult,
  ComplianceCheckResult,
  FormatInput,
  FormatResult,
  ProjectMetadataInput,
  RewriteGenerateInput,
  RewriteGenerateResult,
  RewritePreviewInput,
  CandidateAdoptResult,
  CandidateCreateInput,
  CandidateMode,
  CandidateRollbackResult,
  CandidateView,
  BibleDocumentResponse,
  MemoDocument,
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
  VolumeInfo,
  WritingStats,
  GrantToken,
  HealthReport,
  OutlineDocument,
  Project,
  ProjectSummary,
  ReferenceSelection,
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
  CostBudgetInput,
  CostLedgerView,
  DeflavorGenerateInput,
  DeflavorGenerateResult,
  DraftGenerateInput,
  DraftGenerateResult,
  EmergenceAdoptResult,
  EmergenceGenerateInput,
  EmergenceStateInput,
  EmergenceView,
  FilterPreviewResult,
  KnowledgeCard,
  KnowledgeCardInput,
  ModelConfigInput,
  ModelConfigView,
  OutlineGenerateInput,
  OutlineResult,
  ProjectOverview,
  PromptCard,
  PromptCardInput,
  ReviewGenerateInput,
  ReviewResult,
  StyleProfileView,
  StyleImitationDraft,
  StyleImitationExtractInput,
  StyleImitationExtractResult,
  StyleSampleInput,
  TrashEntry,
  TrashRestoreResult,
  TxtImportInput,
  TxtImportResult,
  UiPreferences,
  UiPreferencesUpdate,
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

  getProjectOverview(projectId: string): Promise<ProjectOverview> {
    return this.request(`/api/v1/projects/${projectId}/overview`);
  }

  getWritingStats(projectId: string): Promise<WritingStats> {
    return this.request(`/api/v1/projects/${projectId}/stats`);
  }

  listVolumes(projectId: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes`);
  }

  addVolume(projectId: string, name: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes`, {
      method: "POST",
      body: JSON.stringify({ name }),
    }, true);
  }

  renameVolume(projectId: string, volume: string, name: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes/${encodeURIComponent(volume)}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }, true);
  }

  deleteVolume(projectId: string, volume: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes/${encodeURIComponent(volume)}`, {
      method: "DELETE",
    }, true);
  }

  reorderVolumes(projectId: string, names: string[]): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes/order`, {
      method: "PUT",
      body: JSON.stringify({ names }),
    }, true);
  }

  moveChapter(projectId: string, chapterId: string, volume: string, position: number): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/moves`, {
      method: "POST",
      body: JSON.stringify({ volume, position }),
    }, true);
  }

  renameProject(projectId: string, name: string): Promise<ProjectSummary> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }, true);
  }

  updateProjectMetadata(projectId: string, payload: ProjectMetadataInput): Promise<ProjectSummary> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }, true);
  }

  updateShelfState(
    projectId: string,
    payload: { pinned?: boolean; archived?: boolean },
  ): Promise<ProjectSummary> {
    return this.request(`/api/v1/projects/${projectId}/shelf`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  }

  deleteProject(
    projectId: string,
    payload: { confirmation: string; deleteFiles: boolean; confirmName: string },
  ): Promise<void> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "DELETE",
      body: JSON.stringify(payload),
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

  setChapterStatus(projectId: string, chapterId: string, status: "草稿" | "定稿", fileHash: string): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}`, {
      method: "PATCH",
      headers: { "Idempotency-Key": crypto.randomUUID(), "If-Match": fileHash },
      body: JSON.stringify({ status }),
    }, true);
  }

  deleteChapter(projectId: string, chapterId: string, fileHash: string): Promise<TrashEntry | null> {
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

  renameSnapshot(projectId: string, chapterId: string, snapshotId: string, name: string): Promise<Snapshot> {
    return this.request(
      `/api/v1/projects/${projectId}/chapters/${chapterId}/snapshots/${snapshotId}`,
      {
        method: "PATCH",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ name }),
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

  exportChapters(
    projectId: string,
    chapterIds: string[],
    destination: string,
    oneTimeGrant: string,
    format: ExportFormat,
    overwriteConfirmation?: string,
    include?: { includeOutline?: boolean; includeSettings?: boolean },
  ): Promise<ExportResult> {
    return this.request(
      `/api/v1/projects/${projectId}/exports`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          chapterIds, destination, oneTimeGrant, format, overwriteConfirmation,
          ...(include?.includeOutline ? { includeOutline: true } : {}),
          ...(include?.includeSettings ? { includeSettings: true } : {}),
        }),
      },
      true,
    );
  }

  getBackupStatus(projectId: string): Promise<BackupStatus> {
    return this.request(`/api/v1/projects/${projectId}/backup-status`);
  }

  updateBackupSettings(projectId: string, payload: AutoBackupSettingsInput): Promise<BackupStatus> {
    return this.request(`/api/v1/projects/${projectId}/backup-settings`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  }

  runAutoBackup(projectId: string): Promise<AutoBackupResult> {
    return this.request(`/api/v1/projects/${projectId}/auto-backups`, {
      method: "POST",
    }, true);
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
  getMemo(projectId: string): Promise<MemoDocument> {
    return this.request(`/api/v1/projects/${projectId}/memo`);
  }

  getEmergence(projectId: string): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence`);
  }

  updateEmergenceState(projectId: string, payload: EmergenceStateInput): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/state`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  }

  syncEmergenceCharacters(projectId: string, expectedRevision: number): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/sync-characters`, {
      method: "POST",
      body: JSON.stringify({ expectedRevision }),
    }, true);
  }

  generateEmergencePreview(
    projectId: string, payload: EmergenceGenerateInput,
  ): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/preview`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  discardEmergencePreview(projectId: string, previewId: string): Promise<EmergenceView> {
    return this.request(`/api/v1/projects/${projectId}/emergence/preview/discard`, {
      method: "POST",
      body: JSON.stringify({ previewId }),
    }, true);
  }

  adoptEmergencePreview(
    projectId: string, payload: { previewId: string; expectedRevision: number; confirmation: string },
  ): Promise<EmergenceAdoptResult> {
    return this.request(`/api/v1/projects/${projectId}/emergence/adopt`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  updateMemo(projectId: string, content: string, sourceHash: string | null): Promise<MemoDocument> {
    return this.request(
      `/api/v1/projects/${projectId}/memo`,
      { method: "PUT", body: JSON.stringify({ content, sourceHash }) },
      true,
    );
  }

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

  extractStyleImitation(projectId: string, payload: StyleImitationExtractInput): Promise<StyleImitationExtractResult> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/imitations/extract`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  saveStyleImitation(projectId: string, payload: StyleImitationDraft): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/imitations`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  deleteStyleImitation(projectId: string, imitationId: string): Promise<StyleProfileView> {
    return this.request(`/api/v1/projects/${projectId}/style-profile/imitations/${imitationId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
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

  // Studio framework: import a TXT / Markdown / DOCX book as chapters.
  previewImport(payload: DocumentImportInput): Promise<DocumentImportPreview> {
    return this.request("/api/v1/imports/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }, true);
  }

  importDocument(projectId: string, payload: DocumentImportInput): Promise<TxtImportResult> {
    return this.request(`/api/v1/projects/${projectId}/imports/document`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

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

  saveCostBudget(projectId: string, payload: CostBudgetInput): Promise<CostLedgerView> {
    return this.request(`/api/v1/projects/${projectId}/cost-ledger/budget`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  }

  getOutlineAiContextPreview(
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

  // P0-1: selection rewrite (context preview + generate).
  getRewriteContextPreview(projectId: string, payload: RewritePreviewInput): Promise<ContextPreview> {
    return this.request(`/api/v1/projects/${projectId}/rewrite/context-preview`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  generateRewrite(projectId: string, payload: RewriteGenerateInput): Promise<RewriteGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/rewrite/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  // P0-2: local compliance check + formatting preview (no model, no cost).
  checkCompliance(projectId: string, text: string): Promise<ComplianceCheckResult> {
    return this.request(`/api/v1/projects/${projectId}/compliance/check`, {
      method: "POST",
      body: JSON.stringify({ text }),
    });
  }

  previewFormat(projectId: string, payload: FormatInput): Promise<FormatResult> {
    return this.request(`/api/v1/projects/${projectId}/compliance/format`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  // P0-3: book metadata generators (title / synopsis).
  getBookMetaContextPreview(
    projectId: string, cards: string[] = [], selection?: ReferenceSelection,
  ): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/book-meta/context-preview${this.previewQuery(cards, selection)}`,
    );
  }

  generateBookMeta(projectId: string, payload: BookMetaGenerateInput): Promise<BookMetaGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/book-meta/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  // P1-5: creative toolbox (golden opening / golden finger / names).
  getCreativeContextPreview(
    projectId: string, cards: string[] = [], selection?: ReferenceSelection,
  ): Promise<ContextPreview> {
    return this.request(
      `/api/v1/projects/${projectId}/creative/context-preview${this.previewQuery(cards, selection)}`,
    );
  }

  private previewQuery(cards: string[], selection?: ReferenceSelection): string {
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

  generateCreative(projectId: string, payload: CreativeGenerateInput): Promise<CreativeGenerateResult> {
    return this.request(`/api/v1/projects/${projectId}/creative/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  // Standalone creative studio (app-level idea scratchpad; no project required).
  getCreativeStudio(): Promise<CreativeStudioDocument> {
    return this.request("/api/v1/creative/studio");
  }

  saveCreativeStudio(draft: CreativeStudioDraft): Promise<CreativeStudioDocument> {
    return this.request("/api/v1/creative/studio", {
      method: "PUT", body: JSON.stringify(draft),
    }, true);
  }

  previewCreativeStudio(
    draft: CreativeStudioDraft,
    knowledgeCardIds: string[] = [],
    selection?: ReferenceSelection,
  ): Promise<ContextPreview> {
    const body: Record<string, unknown> = { draft, knowledgeCardIds };
    if (typeof selection?.includeMemo === "boolean") body.includeMemo = selection.includeMemo;
    if (selection?.referenceEntryIds !== undefined) {
      body.referenceEntryIds = selection.referenceEntryIds;
    }
    return this.request("/api/v1/creative/studio/context-preview", {
      method: "POST", body: JSON.stringify(body),
    });
  }

  generateCreativeStudio(payload: CreativeStudioGenerateInput): Promise<CreativeStudioGenerateResult> {
    return this.request("/api/v1/creative/studio/generate", {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  // P1-4: AI 拆书 (app-level; never creates a shelf project).
  listBookAnalyses(): Promise<BookAnalysisRecord[]> {
    return this.request("/api/v1/book-analyses");
  }

  importBookAnalysis(payload: BookAnalysisImportInput): Promise<BookAnalysisRecord> {
    return this.request("/api/v1/book-analyses", {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  getBookAnalysis(analysisId: string): Promise<BookAnalysisRecord> {
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}`);
  }

  getBookAnalysisContextPreview(analysisId: string, instruction = ""): Promise<ContextPreview> {
    const query = instruction ? `?instruction=${encodeURIComponent(instruction)}` : "";
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}/context-preview${query}`);
  }

  generateBookAnalysis(
    analysisId: string, payload: BookAnalysisGenerateInput,
  ): Promise<BookAnalysisGenerateResult> {
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}/generate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  }

  deleteBookAnalysis(analysisId: string): Promise<void> {
    return this.request(`/api/v1/book-analyses/${encodeURIComponent(analysisId)}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  }

  convertBookAnalysis(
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
  }

  // Studio local library: prompts / knowledge cards / UI preferences persisted
  // by the local backend under %LOCALAPPDATA% (survives restarts; not browser storage).
  listPrompts(): Promise<PromptCard[]> {
    return this.request("/api/v1/library/prompts");
  }

  createPrompt(payload: PromptCardInput): Promise<PromptCard> {
    return this.request("/api/v1/library/prompts", {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  }

  updatePrompt(promptId: string, payload: PromptCardInput): Promise<PromptCard> {
    return this.request(`/api/v1/library/prompts/${encodeURIComponent(promptId)}`, {
      method: "PUT", body: JSON.stringify(payload),
    }, true);
  }

  deletePrompt(promptId: string): Promise<void> {
    return this.request(`/api/v1/library/prompts/${encodeURIComponent(promptId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  }

  restoreBuiltinPrompts(): Promise<PromptCard[]> {
    return this.request("/api/v1/library/prompts/builtin", {
      method: "POST", body: "{}",
    }, true);
  }

  listKnowledgeCards(): Promise<KnowledgeCard[]> {
    return this.request("/api/v1/library/knowledge-cards");
  }

  createKnowledgeCard(payload: KnowledgeCardInput): Promise<KnowledgeCard> {
    return this.request("/api/v1/library/knowledge-cards", {
      method: "POST", body: JSON.stringify(payload),
    }, true);
  }

  updateKnowledgeCard(cardId: string, payload: KnowledgeCardInput): Promise<KnowledgeCard> {
    return this.request(`/api/v1/library/knowledge-cards/${encodeURIComponent(cardId)}`, {
      method: "PUT", body: JSON.stringify(payload),
    }, true);
  }

  deleteKnowledgeCard(cardId: string): Promise<void> {
    return this.request(`/api/v1/library/knowledge-cards/${encodeURIComponent(cardId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认删除" }),
    }, true);
  }

  // P2-9: app-level recoverable trash.
  listTrash(): Promise<TrashEntry[]> {
    return this.request("/api/v1/trash");
  }

  restoreTrash(trashId: string): Promise<TrashRestoreResult> {
    return this.request(`/api/v1/trash/${encodeURIComponent(trashId)}/restore`, {
      method: "POST", body: "{}",
    }, true);
  }

  deleteTrashPermanent(trashId: string): Promise<void> {
    return this.request(`/api/v1/trash/${encodeURIComponent(trashId)}`, {
      method: "DELETE", body: JSON.stringify({ confirmation: "确认彻底删除" }),
    }, true);
  }

  getPreferences(): Promise<UiPreferences> {
    return this.request("/api/v1/preferences");
  }

  savePreferences(payload: UiPreferencesUpdate): Promise<UiPreferences> {
    return this.request("/api/v1/preferences", {
      method: "PUT", body: JSON.stringify(payload),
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
