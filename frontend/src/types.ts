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
