import type { CentralModelSummary } from "./types/aiService";

export interface Project {
  projectId: string;
  name: string;
}

export interface ProjectSummary extends Project {
  root: string;
  platform: "番茄" | "无";
  schemaVersion: number;
  createdAt?: string | null;
  pinned?: boolean;
  archived?: boolean;
  seriesId?: string | null;
}

export interface ProjectOverview {
  projectId: string;
  name: string;
  root: string;
  platform: "番茄" | "无";
  schemaVersion: number;
  createdAt?: string | null;
  chapterCount: number;
  totalWords: number;
  description?: string;
  tags?: string[];
  targetWords?: number | null;
  dailyGoalWords?: number | null;
  seriesId?: string | null;
}

export interface ProjectMetadataInput {
  name?: string;
  description?: string;
  tags?: string[];
  targetWords?: number | null;
  dailyGoalWords?: number | null;
  seriesId?: string | null;
}

export interface VolumeInfo {
  name: string;
  order: number;
  chapterCount: number;
  wordCount: number;
}

export interface DailyWritingStat {
  date: string;
  words: number;
  netWords: number;
  writes: number;
}

export interface WritingStats {
  totalWords: number;
  chapterCount: number;
  finishedCount: number;
  draftCount: number;
  targetWords: number | null;
  dailyGoalWords: number | null;
  todayWords: number;
  weekWords: number;
  streakDays: number;
  progressPercent: number;
  days: DailyWritingStat[];
}

export type ChapterStatus = "草稿" | "修改中" | "定稿" | "已发布";

export const CHAPTER_STATUSES: readonly ChapterStatus[] = ["草稿", "修改中", "定稿", "已发布"];

export interface ChapterMetadata {
  id: string;
  title: string;
  volume: string;
  order: number;
  wordCount: number;
  status: ChapterStatus;
  lastAppliedSeq: number;
  updatedAt: string;
  hasRecoveryCandidate?: boolean;
}

export interface ChapterRecord {
  id: string;
  title: string;
  volume: string;
  body: string;
  relativePath: string;
  fileHash: string;
  metadata: ChapterMetadata;
}

export interface SessionInfo {
  projectId: string;
  pageToken: string;
  csrfToken: string;
  readOnly: boolean;
  readOnlyReasons: string[];
  recoveryCandidates: number;
}

export interface TextOperation {
  start: number;
  end: number;
  text: string;
}

export interface ProvenanceOperation {
  origin: "human";
  start: number;
  end: number;
  newEnd: number;
}

export interface EditBatch {
  baseFileHash: string;
  editorRevision: number;
  textOps: TextOperation[];
  provenanceOps: ProvenanceOperation[];
}

export interface RecoveryReceipt {
  seq: number;
  requestHash: string;
  resultSeq: number;
  checksum: string;
  editorRevision: number;
}

export interface SaveResult {
  fileHash: string;
  contentHash: string;
  lastAppliedSeq: number;
}

export interface RecoveryCandidate {
  chapterId: string;
  body: string;
  lastAppliedSeq: number;
  baseFileHash: string;
}

export interface RecoveryHealth {
  chapterId: string;
  state: "clean" | "recoverable" | "invalid";
  code: string;
  message: string;
}

export interface RecoveryDisposeRequest {
  confirmation: string;
  chapterId?: string | null;
}

export interface RecoveryDisposeResult {
  confirmation: string;
  chapterId: string | null;
  quarantinedFiles: string[];
  remainingInvalid: number;
  readOnly: boolean;
  readOnlyReasons: string[];
}

export interface ConflictCopy {
  name: string;
  /** 章级冲突写入 -disk/-memory.md，同步冲突写入 -sync-local/-sync-remote.md，事务预检写入 -<index>.bin。 */
  kind: "chapter" | "journal" | "sync";
  size: number;
  chapterId: string;
  preview: string;
  modifiedAt: string;
}

export interface ConflictCopyContent {
  name: string;
  kind: "chapter" | "journal" | "sync";
  chapterId: string;
  body: string;
  binary: boolean;
}

export interface QuarantineItem {
  folder: string;
  chapterId: string;
  createdAt: string;
  files: string[];
  size: number;
}

export interface ConflictResolutionResult {
  resolution: "keep_disk" | "keep_memory";
  chapter: ChapterRecord;
  quarantinedFiles: string[];
  preservedFiles: string[];
  readOnly: boolean;
  readOnlyReasons: string[];
}

export interface ShellBootstrap {
  startupToken: string;
  csrfToken: string;
}

export interface Snapshot {
  snapshotId: string;
  chapterId: string;
  reason: string;
  /** Optional user-assigned display name; falls back to reason when empty. */
  name?: string;
  timestamp: string;
  wordCount: number;
  spanCount: number;
  contentHash: string;
  fileHash: string;
  snapshotFile: string;
}

export interface GrantToken {
  token: string;
}

export type ExportFormat = "markdown" | "txt" | "docx" | "epub";

export interface ExportResult {
  path: string;
  fileHash: string;
  wordCount: number;
  chapterIds: string[];
}

export type BackupFaultDomain = "same-volume" | "same-disk" | "independent-disk" | "unverified";

export interface BackupResult {
  backupId: string;
  baseBackupId: string | null;
  projectId: string;
  kind: "full" | "incremental";
  timestamp: string;
  target: string;
  manifestPath: string;
  fileCount: number;
  faultDomain: BackupFaultDomain;
  independentFaultDomain: boolean;
  rpoVerified: boolean;
}

export interface BackupStatus {
  lastSuccessAt: string | null;
  lastBackupId: string | null;
  lastKind: "full" | "incremental" | null;
  lastTarget: string | null;
  targets: string[];
  faultDomain: BackupFaultDomain | null;
  independentFaultDomain: boolean;
  rpoVerified: boolean;
  autoEnabled?: boolean;
  autoDir?: string | null;
  autoKeep?: number;
  lastAutoDate?: string | null;
  lastAutoError?: string;
}

export interface CloudSyncStatus {
  directory: string | null;
  configured: boolean;
  lastSyncAt: string | null;
  lastBackupId: string | null;
  lastAction: "push" | "pull" | null;
  remoteBackups: BackupResult[];
  latestRemoteAt: string | null;
}

export interface AutoBackupResult {
  ran: boolean;
  backup: BackupResult | null;
}

export interface AutoBackupSettingsInput {
  autoEnabled: boolean;
  autoDir?: string | null;
  autoKeep: number;
  oneTimeGrant?: string;
}

export interface RestoreResult {
  projectId: string;
  backupId: string;
  destination: string;
  fileCount: number;
  totalBytes: number;
  verified: boolean;
}

// S1: bible single-source setting domain
export type SettingEntryType =
  | "worldview"
  | "storyline"
  | "ending"
  | "character"
  | "relationship"
  | "timeline"
  | "rule";

export interface SettingEntry {
  id: string;
  type: SettingEntryType;
  name: string;
  aliases: string[];
  fields: Record<string, string>;
  refs: string[];
  body: string;
}

export interface BibleDocumentResponse {
  entries: SettingEntry[];
  sourceHash: string;
}

export interface MemoDocument {
  content: string;
  sourceHash: string;
}

export interface MemoItem {
  id: string;
  title: string;
  content: string;
  updatedAt: string;
}

export interface MemoListDocument {
  items: MemoItem[];
  sourceHash: string;
}

export interface DerivativeInfo {
  path: string;
  kind: string;
  sourceHash: string;
  stale: boolean;
}

export interface HealthIssue {
  severity: "error" | "warning";
  code: string;
  message: string;
  entryId: string | null;
}

export interface HealthReport {
  issues: HealthIssue[];
}

export interface SettingEntryInput {
  type: SettingEntryType;
  name: string;
  aliases?: string[];
  fields?: Record<string, string>;
  refs?: string[];
  body?: string;
}

// 1.2 T1-4: setting cold-start candidates (suggestions only until adopted).
export type ColdStartCategory = "character" | "place" | "faction" | "skill";

export interface NameCandidate {
  key: string;
  name: string;
  category: ColdStartCategory;
  type: SettingEntryType;
  count: number;
  samples: string[];
}

export interface ColdStartScanResult {
  candidates: NameCandidate[];
  chaptersScanned: number;
  wordsScanned: number;
  ignoredCount: number;
}

export interface ColdStartPick {
  key: string;
  name: string;
  type: SettingEntryType;
}

export interface ColdStartApplyResult {
  bible: BibleDocumentResponse;
  adopted: string[];
  ignored: string[];
  skipped: string[];
}

// S1: outline & chapter-card domain
export interface OutlineChapter {
  title: string;
  summary: string;
}

export interface OutlineVolume {
  title: string;
  summary: string;
  chapters: OutlineChapter[];
}

export interface OutlineDocument {
  volumes: OutlineVolume[];
}

export type ChapterCardStatus = "规划中" | "写作中" | "已完成";

export interface ChapterCard {
  chapterId: string;
  goal: string;
  pov: string;
  characters: string[];
  location: string[];
  dateInStory: string;
  foreshadowIds: string[];
  emotion: string;
  conflict: string;
  status: ChapterCardStatus;
  updatedAt: string | null;
  summary: string;
}

export interface ChapterCardInput {
  goal?: string;
  pov?: string;
  characters?: string[];
  location?: string[];
  dateInStory?: string;
  foreshadowIds?: string[];
  emotion?: string;
  conflict?: string;
  status?: ChapterCardStatus;
  summary?: string;
}

// S1: materials and rebuildable search
export interface MaterialRecord {
  id: string;
  title: string;
  path: string;
  tags: string[];
  contentHash: string;
  updatedAt: string;
}

export interface MaterialView extends MaterialRecord {
  body: string;
  fileHash: string;
}

export interface MaterialInput {
  title: string;
  tags: string[];
  body: string;
}

export interface MaterialWriteResult {
  material: MaterialView;
  indexUpdated: boolean;
}

export interface MaterialDeleteResult {
  materialId: string;
  indexUpdated: boolean;
}

export interface NameMatch {
  settingId: string;
  entryType: SettingEntryType;
  name: string;
  matchedTerms: string[];
  count: number;
}

export type SearchResultKind = "chapter" | "material" | "setting" | "summary" | "memory";

export interface SearchResult {
  kind: SearchResultKind;
  resourceId: string;
  title: string;
  volume: string;
  snippet: string;
  score: number;
  contentHash: string;
  /** B2: hybrid recall keeps lexical and vector contributions separately. */
  lexicalScore?: number;
  vectorScore?: number;
}

export interface SearchIndexStatus {
  documentCount: number;
  rebuiltAt: string;
}

// S1: summaries
export type SummaryKind = "chapter" | "volume" | "book";

export interface SummaryItem {
  summaryId: string;
  kind: SummaryKind;
  parentId: string;
  text: string;
  sourceHashes: Record<string, string>;
  origin: "local" | "semantic" | "manual";
  updatedAt: string;
}

export interface SummaryCandidate {
  candidateId: string;
  targetSummaryId: string;
  kind: SummaryKind;
  parentId: string;
  text: string;
  sourceHashes: Record<string, string>;
  createdAt: string;
}

export interface SummaryView {
  item: SummaryItem;
  stale: boolean;
  currentSourceHashes: Record<string, string>;
  candidates: SummaryCandidate[];
}

export interface SummaryWriteResult {
  item: SummaryItem;
  stale: boolean;
  candidate: SummaryCandidate | null;
}

export interface SummaryGenerateOptions {
  maxSentences?: number;
  maxChars?: number;
}

// S1: foreshadow ledger
export interface ForeshadowEntry {
  id: string;
  type: string;
  plantedChapterId: string;
  plantedExcerpt: string;
  entityRefs: string[];
  expectedVolume: string;
  expectedChapterStart: number | null;
  expectedChapterEnd: number | null;
  importance: "高" | "中" | "低";
  status: "未回收" | "已回收" | "已废弃";
  resolvedChapterId: string | null;
  notes: string;
}

export interface ForeshadowView {
  entry: ForeshadowEntry;
  plantedParagraph: number | null;
  due: boolean;
}

export interface ForeshadowInput {
  type: string;
  plantedChapterId: string;
  plantedExcerpt: string;
  entityRefs?: string[];
  expectedVolume?: string;
  expectedChapterStart?: number | null;
  expectedChapterEnd?: number | null;
  importance?: "高" | "中" | "低";
  notes?: string;
}

// S1: minimal consistency
export interface ConsistencyIssue {
  severity: "error" | "warning";
  code: string;
  message: string;
  chapterId: string | null;
  entityId: string | null;
  quote: string;
}

export type ConsistencyInputKey = "settings" | "cards" | "foreshadows" | "summaries";

export interface ConsistencyInputStatus {
  key: ConsistencyInputKey;
  label: string;
  count: number;
  ready: boolean;
}

export interface ConsistencyReadiness {
  ready: boolean;
  missing: ConsistencyInputKey[];
  inputs: ConsistencyInputStatus[];
}

export interface ConsistencyReport {
  chapterId: string | null;
  sourceHashes: Record<string, string>;
  generatedAt: string;
  mode: "rules";
  checkedChapterCount: number;
  readiness: ConsistencyReadiness;
  issues: ConsistencyIssue[];
}

export interface ConsistencyAiCheckInput {
  chapterId?: string | null;
  focus?: string;
  templateTitle?: string;
  templateContent?: string;
  consentSendContext: boolean;
}

export interface ConsistencyAiCheckResult {
  chapterId: string | null;
  checkedChapterCount: number;
  sourceHashes: Record<string, string>;
  generatedAt: string;
  ruleReport: ConsistencyReport;
  findings: ReviewFinding[];
  citedEntries: string[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
}

// S1: read-only comparisons
export interface InlineDiff {
  op: "equal" | "insert" | "delete" | "replace";
  leftStart: number;
  leftEnd: number;
  rightStart: number;
  rightEnd: number;
  leftText: string;
  rightText: string;
}

export interface SentenceDiff extends Omit<InlineDiff, "op"> {
  op: InlineDiff["op"];
  inline: InlineDiff[];
}

export interface ParagraphDiff extends Omit<InlineDiff, "op" | "leftText" | "rightText"> {
  op: InlineDiff["op"];
  leftText: string;
  rightText: string;
  sentences: SentenceDiff[];
}

export interface ComparisonSide {
  source: "snapshot" | "current";
  snapshotId: string | null;
  label: string;
  contentHash: string;
  fileHash: string;
  wordCount: number;
}

export interface ComparisonStats {
  equalParagraphs: number;
  addedParagraphs: number;
  deletedParagraphs: number;
  changedParagraphs: number;
}

// A9: chapter text candidates (suggestions only until adopted)
export type CandidateSource = "manual" | "ai";
export type CandidateStatus = "pending" | "adopted" | "dismissed" | "rolled_back";
export type CandidateMode = "replace" | "append";

export interface CandidateAdoption {
  mode: CandidateMode;
  adoptedAt: string;
  snapshotId: string;
  beforeFileHash: string;
  afterFileHash: string;
  beforeBodyHash: string;
  afterBodyHash: string;
}

export interface TextCandidate {
  candidateId: string;
  chapterId: string;
  title: string;
  source: CandidateSource;
  text: string;
  baseFileHash: string;
  status: CandidateStatus;
  createdAt: string;
  updatedAt: string;
  adoption: CandidateAdoption | null;
  rolledBackAt: string | null;
  /** True when the AI output hit its token limit and may be cut off mid-sentence. */
  truncated?: boolean;
}

export interface CandidateView {
  candidate: TextCandidate;
  stale: boolean;
}

export interface CandidateCreateInput {
  text: string;
  title?: string;
  source?: CandidateSource;
}

export interface CandidateAdoptResult {
  candidate: TextCandidate;
  snapshotId: string;
  fileHash: string;
  contentHash: string;
}

export interface CandidateRollbackResult {
  candidate: TextCandidate;
  fileHash: string;
  contentHash: string;
}

export interface VersionComparison {
  chapterId: string;
  left: ComparisonSide;
  right: ComparisonSide;
  operations: ParagraphDiff[];
  stats: ComparisonStats;
}

// 2.0 A10: local, deterministic style profile
export interface StyleSample {
  sampleId: string;
  label: string;
  text: string;
  sourceChapterId: string | null;
  wordCount: number;
  textHash: string;
  createdAt: string;
}

export interface BannedTerm {
  termId: string;
  term: string;
  note: string;
  createdAt: string;
}

export interface StyleTargets {
  avgSentenceChars: number | null;
  dialogueRatio: number | null;
}

export interface StyleDocument {
  samples: Record<string, StyleSample>;
  banned: Record<string, BannedTerm>;
  imitations?: Record<string, StyleImitationProfile>;
  targets: StyleTargets;
  updatedAt: string;
}

export interface StyleImitationDraft {
  label: string;
  summary: string;
  narrative: string;
  sentences: string;
  diction: string;
  dialogue: string;
  atmosphere: string;
  techniques: string[];
  avoid: string[];
  sourceHash: string;
}

export interface StyleImitationProfile extends StyleImitationDraft {
  imitationId: string;
  createdAt: string;
}

export interface StylePreset {
  id: string;
  label: string;
  description: string;
}

export interface StyleImitationExtractInput {
  label: string;
  text: string;
  consentSendContext: boolean;
}

export interface StyleImitationExtractResult {
  draft: StyleImitationDraft;
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  note: string;
}

export interface StyleParameters {
  sampleCount: number;
  totalSampleWords: number;
  avgSentenceChars: number;
  medianSentenceChars: number;
  dialogueRatio: number;
  avgParagraphChars: number;
  exclamationPer1k: number;
  ellipsisPer1k: number;
  sourceHash: string;
}

export type StyleReadinessLevel = "insufficient" | "provisional" | "ready";

export interface StyleReadiness {
  level: StyleReadinessLevel;
  ready: boolean;
  sampleCount: number;
  corpusWords: number;
  minSamples: number;
  minCorpusWords: number;
  missing: string[];
  note: string;
}

export interface StyleProfileView {
  document: StyleDocument;
  parameters: StyleParameters;
  readiness: StyleReadiness;
  corpusWords: number;
  corpusChapters: number;
  presets?: StylePreset[];
}

export interface StyleSampleInput {
  label: string;
  text: string;
  sourceChapterId?: string | null;
}

export interface BannedTermInput {
  term: string;
  note?: string;
}

export interface BannedHit {
  termId: string;
  term: string;
  start: number;
  end: number;
  excerpt: string;
}

export interface FilterPreviewResult {
  textLength: number;
  hitCount: number;
  hits: BannedHit[];
}

// 2.0 A13/A14/A15: model config, context preview and candidate drafts.
export interface ModelProfileView {
  id: string;
  name: string;
  provider: string;
  baseUrl: string;
  model: string;
  keyConfigured: boolean;
  keyLabel: string;
  active: boolean;
}

export interface ModelConfigView {
  provider: string;
  baseUrl: string;
  model: string;
  keyConfigured: boolean;
  keyLabel: string;
  profiles?: ModelProfileView[];
  activeProfileId?: string;
  stats: {
    calls: number;
    failedCalls: number;
    totalTokens: number;
    estimatedCostCny: number;
    lastErrorCode: string;
  };
  central?: CentralModelSummary | null;
}

export interface ModelConfigInput {
  provider: string;
  baseUrl: string;
  model: string;
  apiKey?: string;
}

export interface ReviewNote {
  id: string;
  chapterId: string;
  author: string;
  quote: string;
  body: string;
  status: "open" | "resolved";
  createdAt: string;
  updatedAt: string;
}

export interface ReviewNoteDocument {
  schemaVersion: number;
  notes: ReviewNote[];
  updatedAt: string | null;
}

export interface ReviewPackage {
  schemaVersion: number;
  projectName: string;
  exportedAt: string;
  notes: ReviewNote[];
}

export interface ReviewNoteInput {
  chapterId: string;
  author?: string;
  quote?: string;
  body: string;
}

export interface ReviewImportResult {
  imported: number;
  skipped: number;
  document: ReviewNoteDocument;
}

export interface ConnectionCheckResult {
  ok: boolean;
  latencyMs: number;
  model: string;
  code: string;
  message: string;
}

export interface ContextBlock {
  key: string;
  label: string;
  text: string;
  chars: number;
}

export interface ContextPreview {
  blocks: ContextBlock[];
  totalChars: number;
  estimatedPromptTokens: number;
  containsManuscript: boolean;
  styleSourceHash: string;
}

export interface DraftBannedHit {
  term: string;
  excerpt: string;
  start: number;
  end: number;
}

export interface DraftGenerateInput {
  chapterId: string;
  instruction?: string;
  templateTitle?: string;
  templateContent?: string;
  maxChars?: number;
  temperature?: number;
  consentSendContext: boolean;
}

export interface DraftGenerateResult {
  candidateId: string;
  chapterId: string;
  text: string;
  filteredHits: DraftBannedHit[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  readinessLevel: StyleReadinessLevel;
  note: string;
  /** True when the model stopped at its output-token limit. */
  truncated?: boolean;
}

// A11 extension: AI continuation (tail excerpt) and AI review (findings only).
export interface ContinueGenerateInput {
  chapterId: string;
  instruction?: string;
  templateTitle?: string;
  templateContent?: string;
  maxChars?: number;
  tailChars?: number;
  temperature?: number;
  consentSendContext: boolean;
}

export interface ContinueGenerateResult extends Omit<DraftGenerateResult, "readinessLevel"> {
  readinessLevel: StyleReadinessLevel;
  tailCharsSent: number;
}

export interface ReviewGenerateInput {
  chapterId: string;
  focus?: string;
  templateTitle?: string;
  templateContent?: string;
  consentSendContext: boolean;
}

export interface ReviewFinding {
  category: string;
  excerpt: string;
  reason: string;
  suggestion: string;
  source: string;
  chapterId?: string | null;
}

export interface ReviewResult {
  chapterId: string;
  findings: ReviewFinding[];
  citedEntries: string[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
}

// 2.0 A15 (persistent): per-project cost ledger (metadata only).
export type CostLedgerOperation = "draft" | "continue" | "review" | "outline" | "deflavor" | "rewrite" | "book_meta" | "emergence" | "creative" | "book_analysis" | "skill_pack" | "memory";

export interface CostLedgerEntry {
  entryId: string;
  timestamp: string;
  operation: CostLedgerOperation;
  chapterId: string | null;
  model: string;
  ok: boolean;
  errorCode: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  estimatedCostCny: number;
  latencyMs: number;
  usageReported: boolean;
  attempts: number;
}

export interface CostOperationTotals {
  calls: number;
  failedCalls: number;
  totalTokens: number;
  estimatedCostCny: number;
}

export interface CostLedgerTotals {
  calls: number;
  failedCalls: number;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  estimatedCostCny: number;
  lastErrorCode: string;
  byOperation: Record<string, CostOperationTotals>;
}

export interface CostLedgerView {
  totals: CostLedgerTotals;
  entries: CostLedgerEntry[];
  droppedEntries: number;
  maxEntries: number;
  updatedAt: string | null;
  budget?: CostBudgetStatus;
}

export type CostBudgetLevel = "unconfigured" | "ok" | "warning" | "exceeded";

export interface CostBudgetStatus {
  dailyLimitCny: number | null;
  monthlyLimitCny: number | null;
  todayCostCny: number;
  monthCostCny: number;
  dailyRatio: number | null;
  monthlyRatio: number | null;
  level: CostBudgetLevel;
  warningRatio: number;
  message: string;
}

export interface CostBudgetInput {
  dailyLimitCny: number | null;
  monthlyLimitCny: number | null;
}

// 2.0 right-rail extension: AI detailed outline (advisory) and AI de-flavor (candidate).
export interface OutlineScene {
  index: number;
  title: string;
  purpose: string;
  beats: string[];
  conflict: string;
  turn: string;
}

/** Rich, reusable creative brief shared by every AI creative generator. */
export interface ReferenceSelection {
  includeMemo?: boolean;
  referenceEntryIds?: string[];
}

export interface CreativeBriefFields {
  instruction?: string;
  templateTitle?: string;
  templateContent?: string;
  genre?: string;
  style?: string;
  premise?: string;
  coreDirective1?: string;
  coreDirective2?: string;
  extraNotes?: string;
  knowledgeCardIds?: string[];
  includeMemo?: boolean;
  referenceEntryIds?: string[];
}

export interface OutlineGenerateInput extends CreativeBriefFields {
  chapterId: string;
  sceneCount?: number;
  temperature?: number;
  consentSendContext: boolean;
}

export interface OutlineResult {
  chapterId: string;
  scenes: OutlineScene[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
}

export interface DeflavorGenerateInput {
  chapterId: string;
  instruction?: string;
  templateTitle?: string;
  templateContent?: string;
  consentSendContext: boolean;
}

export interface DeflavorGenerateResult {
  candidateId: string;
  chapterId: string;
  text: string;
  filteredHits: DraftBannedHit[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
  originalChars: number;
  rewrittenChars: number;
}

// Studio framework: book import (TXT / Markdown / DOCX).
export type ImportFormat = "txt" | "markdown" | "docx";

export interface TxtImportInput {
  filename: string;
  content: string;
}

export interface DocumentImportInput {
  filename: string;
  content?: string;
  contentBase64?: string;
}

export interface DocumentImportChapterPreview {
  title: string;
  charCount: number;
  preview: string;
}

export interface DocumentImportPreview {
  filename: string;
  format: ImportFormat;
  chapterCount: number;
  totalChars: number;
  chapters: DocumentImportChapterPreview[];
  note: string;
}

export interface TxtImportResult {
  volume: string;
  chapterCount: number;
  totalWords: number;
  chapters: ChapterMetadata[];
}

// Studio local library: author prompts, knowledge cards and UI preferences.
// Persisted by the local backend under %LOCALAPPDATA% (not browser localStorage).
export interface PromptCard {
  id: string;
  title: string;
  category: string;
  content: string;
  builtin?: boolean;
  updatedAt: string;
}

export interface PromptCardInput {
  title: string;
  category: string;
  content: string;
}

export interface KnowledgeCard {
  id: string;
  title: string;
  tag: string;
  content: string;
  updatedAt: string;
}

export interface KnowledgeCardInput {
  title: string;
  tag: string;
  content: string;
}

export interface UiPreferences {
  navCollapsed: boolean | null;
  guideDismissed?: boolean | null;
  railWidths: Record<string, number>;
}

export interface UiPreferencesUpdate {
  navCollapsed?: boolean | null;
  guideDismissed?: boolean | null;
  railWidths?: Record<string, number>;
}

// P2-9: recoverable local trash.
export interface TrashEntry {
  trashId: string;
  kind: "chapter" | "project";
  title: string;
  projectId: string;
  projectName: string;
  root: string;
  platform: string;
  chapterId: string | null;
  detail: string;
  deletedAt: string;
}

export interface TrashRestoreResult {
  trashId: string;
  kind: "chapter" | "project";
  projectId: string;
  projectName: string;
  chapterId: string | null;
  message: string;
}

// P0-1: selection-scoped AI rewrite (advisory; result never auto-applied).
export type RewriteAction = "expand" | "shrink" | "polish" | "dialogue" | "style";

export interface RewritePreviewInput {
  chapterId: string;
  selection: string;
}

export interface RewriteGenerateInput extends RewritePreviewInput {
  action: RewriteAction;
  instruction?: string;
  templateTitle?: string;
  templateContent?: string;
  styleTarget?: string;
  consentSendContext: boolean;
}

export interface RewriteGenerateResult {
  chapterId: string;
  action: RewriteAction;
  text: string;
  filteredHits: DraftBannedHit[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  originalChars: number;
  rewrittenChars: number;
  note: string;
}

// P0-2: local compliance check + deterministic formatting.
export interface ComplianceIssue {
  category: "risk" | "typo" | "repetition" | "punctuation" | "paragraph";
  severity: "high" | "medium" | "low";
  message: string;
  excerpt: string;
  start: number;
  end: number;
  suggestion: string;
}

export interface ComplianceCheckResult {
  issueCount: number;
  highCount: number;
  mediumCount: number;
  lowCount: number;
  issues: ComplianceIssue[];
}

export interface FormatInput {
  text: string;
  indent?: boolean;
  normalizePunctuation?: boolean;
  trimTrailing?: boolean;
  collapseBlankLines?: boolean;
}

export interface FormatResult {
  text: string;
  totalParagraphs: number;
  changedParagraphs: number;
}

// P0-3: book metadata generators (title / synopsis candidates).
export type BookMetaKind = "title" | "synopsis";

export interface BookMetaGenerateInput extends CreativeBriefFields {
  kind: BookMetaKind;
  count?: number;
  consentSendContext: boolean;
}

export interface BookMetaSuggestion {
  text: string;
  note: string;
}

export interface BookMetaGenerateResult {
  kind: BookMetaKind;
  items: BookMetaSuggestion[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
}

// World emergence: linked characters, rolling ledger and four-stage preview.
export type EmergenceLedgerKind = "debt" | "holding" | "favor" | "event";
export type EmergenceLedgerStatus = "已记" | "已了";

export interface EmergenceLedgerEntry {
  entryId: string;
  subject: string;
  counterparty: string;
  kind: EmergenceLedgerKind;
  description: string;
  amount: string;
  chapter: number;
  status: EmergenceLedgerStatus;
}

export interface EmergenceCharacterState {
  entryId: string;
  name: string;
  role: string;
  want: string;
  plan: string;
  secret: string;
}

export interface EmergenceAction {
  characterId: string;
  characterName: string;
  action: string;
  hiddenMotive: string;
}

export interface EmergenceLedgerDelta {
  op: "add" | "update" | "settle";
  entryId: string;
  subject: string;
  counterparty: string;
  kind: EmergenceLedgerKind;
  description: string;
  amount: string;
  chapter: number;
  keyword: string;
}

export interface EmergenceCollision {
  events: string[];
  winners: string[];
  losers: string[];
  ledgerDelta: EmergenceLedgerDelta[];
}

export interface EmergencePreview {
  previewId: string;
  chapterId: string;
  chapterNumber: number;
  chapterTitle: string;
  hint: string;
  baseRevision: number;
  actions: EmergenceAction[];
  collision: EmergenceCollision;
  title: string;
  prose: string;
  ledgerDelta: EmergenceLedgerDelta[];
  ledgerAfter: EmergenceLedgerEntry[];
  truncated: boolean;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  createdAt: string;
}

export interface EmergenceAdoptionRecord {
  adoptionId: string;
  candidateId: string;
  chapterId: string;
  chapterNumber: number;
  title: string;
  adoptedAt: string;
  beforeLedger: EmergenceLedgerEntry[];
  afterLedger: EmergenceLedgerEntry[];
  appliedDeltas: EmergenceLedgerDelta[];
  rolledBackAt: string | null;
  rollbackReason: string;
}

export interface EmergenceLibraryCharacter {
  entryId: string;
  name: string;
  role: string;
  aliases: string[];
  imported: boolean;
}

export interface EmergenceView {
  revision: number;
  characters: EmergenceCharacterState[];
  ledger: EmergenceLedgerEntry[];
  pendingPreview: EmergencePreview | null;
  adoptions: EmergenceAdoptionRecord[];
  libraryCharacters: EmergenceLibraryCharacter[];
  updatedAt: string | null;
}

export interface EmergenceStateInput {
  expectedRevision: number;
  characters: EmergenceCharacterState[];
  ledger: EmergenceLedgerEntry[];
}

export interface EmergenceGenerateInput {
  chapterId: string;
  hint: string;
  consentSendContext: boolean;
  expectedRevision: number;
}

export interface EmergenceAdoptResult {
  candidate: TextCandidate;
  adoption: EmergenceAdoptionRecord;
  ledger: EmergenceLedgerEntry[];
  revision: number;
}

// B2: long-form memory 2.0 (pending extraction ledger, canon adoption, recall)
export type MemoryItemKind = "character_state" | "relationship" | "foreshadow";
export type MemoryItemStatus = "pending" | "confirmed" | "dismissed";
export type MemoryForeshadowAction = "plant" | "advance" | "resolve";
export type MemoryItemSource = "manual" | "save" | "adopt";

export interface MemoryItem {
  itemId: string;
  kind: MemoryItemKind;
  status: MemoryItemStatus;
  chapterId: string;
  chapterNumber: number;
  subject: string;
  counterpart: string;
  action: string;
  foreshadowType: string;
  summary: string;
  detail: string;
  evidence: string;
  targetId: string;
  adoptedId: string;
  source: MemoryItemSource;
  model: string;
  createdAt: string;
  updatedAt: string;
}

export interface MemoryPendingChapter {
  chapterId: string;
  title: string;
  chapterNumber: number;
  volume: string;
  wordCount: number;
  reason: "new" | "changed";
}

export interface MemoryView {
  autoExtract: boolean;
  pending: MemoryItem[];
  confirmed: MemoryItem[];
  dismissed: MemoryItem[];
  pendingChapters: MemoryPendingChapter[];
  extractedChapterCount: number;
  updatedAt: string | null;
}

export interface MemoryExtractResult {
  chapterId: string;
  added: number;
  replaced: number;
  skipped: number;
  items: MemoryItem[];
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  latencyMs: number;
  contextPreview: ContextPreview | null;
  note: string;
}

export interface MemoryAdoptResult {
  item: MemoryItem;
  adoptedId: string;
  bibleSourceHash: string;
  foreshadowId: string;
  note: string;
}

export interface MemoryRecallHit {
  kind: string;
  resourceId: string;
  title: string;
  text: string;
  score: number;
  lexicalScore: number;
  vectorScore: number;
}

export interface MemoryRecallResult {
  query: string;
  hits: MemoryRecallHit[];
  mode: "hybrid";
  searched: number;
}

// B3: per-chapter incremental sync (incremental exchange, three-way merge, conflicts)
export type SyncChapterAction =
  | "pushed"
  | "pulled"
  | "merged"
  | "in_sync"
  | "conflict"
  | "skipped";
export type SyncConflictResolution = "keep_local" | "keep_remote";
export type SyncConflictStatus = "open" | "resolved_local" | "resolved_remote";

export interface SyncConflict {
  conflictId: string;
  chapterId: string;
  chapterTitle: string;
  baseHash: string;
  localHash: string;
  remoteHash: string;
  localCopy: string;
  remoteCopy: string;
  remoteDeviceName: string;
  remoteRevision: number;
  detectedAt: string;
  status: SyncConflictStatus;
  resolvedAt: string | null;
  resolutionNote: string;
}

export interface SyncRunSummary {
  pushed: number;
  pulled: number;
  merged: number;
  inSync: number;
  conflicts: number;
  skipped: number;
}

export interface SyncChapterResult {
  chapterId: string;
  title: string;
  action: SyncChapterAction;
  detail: string;
  conflictId: string;
  revision: number;
}

export interface SyncRunResult {
  projectId: string;
  syncedAt: string;
  dryRun: boolean;
  deviceId: string;
  deviceName: string;
  summary: SyncRunSummary;
  chapters: SyncChapterResult[];
  openConflicts: SyncConflict[];
  note: string;
}

export interface SyncStatus {
  configured: boolean;
  directory: string | null;
  deviceId: string;
  deviceName: string;
  lastSyncAt: string | null;
  lastResult: SyncRunSummary | null;
  localChapters: number;
  remoteChapters: number;
  openConflicts: SyncConflict[];
}

export interface SyncConflictResolveResult {
  conflict: SyncConflict;
  chapter: ChapterRecord | null;
  remoteRevision: number;
  note: string;
}

export * from "./types/book";
export * from "./types/creative";
export * from "./types/marketplace";
export * from "./types/checkup";
