export interface Project {
  projectId: string;
  name: string;
}

export interface ChapterMetadata {
  id: string;
  title: string;
  volume: string;
  order: number;
  wordCount: number;
  status: "草稿" | "定稿";
  lastAppliedSeq: number;
  updatedAt: string;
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

export interface ShellBootstrap {
  startupToken: string;
  csrfToken: string;
}

export interface Snapshot {
  snapshotId: string;
  chapterId: string;
  reason: string;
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

export interface ExportResult {
  path: string;
  fileHash: string;
  wordCount: number;
  chapterIds: string[];
}

export interface BackupResult {
  backupId: string;
  baseBackupId: string | null;
  projectId: string;
  kind: "full" | "incremental";
  timestamp: string;
  target: string;
  manifestPath: string;
  fileCount: number;
  faultDomain: string;
  independentFaultDomain: boolean;
  rpoVerified: boolean;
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
