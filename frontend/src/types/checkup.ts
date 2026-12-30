/** B4: deterministic chapter checkup (style quant rules -> pass / warn / fail). */
export type CheckupStatus = "pass" | "warn" | "fail";
export type CheckupVerdict = "pass" | "warn" | "fail";

export interface CheckupRequest {
  chapterId: string;
}

export interface CheckupItem {
  code: string;
  name: string;
  status: CheckupStatus;
  value: string;
  target: string;
  advice: string;
  veto: boolean;
}

export interface CheckupCounts {
  passCount: number;
  warnCount: number;
  failCount: number;
}

export interface CheckupReport {
  chapterId: string;
  chapterTitle: string;
  wordCount: number;
  sourceHash: string;
  generatedAt: string;
  verdict: CheckupVerdict;
  counts: CheckupCounts;
  items: CheckupItem[];
  appliedTargets: string[];
  note: string;
}
