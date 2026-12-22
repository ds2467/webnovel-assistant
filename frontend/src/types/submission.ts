export type SubmissionStatus =
  | "preparing"
  | "submitted"
  | "reviewing"
  | "signed"
  | "rejected"
  | "withdrawn";

export interface SubmissionRecord {
  id: string;
  platform: string;
  channel: string;
  target: string;
  status: SubmissionStatus;
  submittedAt: string | null;
  responseAt: string | null;
  wordCount: number | null;
  materials: string[];
  notes: string;
  createdAt: string;
  updatedAt: string;
}

export interface SubmissionInput {
  platform: string;
  channel?: string;
  target?: string;
  status?: SubmissionStatus;
  submittedAt?: string | null;
  responseAt?: string | null;
  wordCount?: number | null;
  materials?: string[];
  notes?: string;
}

export interface SubmissionDocument {
  schemaVersion: number;
  items: SubmissionRecord[];
  updatedAt: string | null;
}