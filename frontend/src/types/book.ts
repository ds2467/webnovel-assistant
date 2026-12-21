// Book analysis, reusable templates and multi-book series contracts.

import type { ContextPreview } from "../types";

// P1-4: AI 拆书（app 级参考分析，不登记作品书架）。
export interface BookAnalysisCharacter {
  name: string;
  role: string;
  arc: string;
}

export interface BookAnalysisReport {
  summary: string;
  structure: string;
  pacing: string;
  characters: BookAnalysisCharacter[];
  hooks: string[];
  style: string;
  techniques: string[];
  advice: string[];
}

export interface BookAnalysisRecord {
  id: string;
  title: string;
  filename: string;
  charCount: number;
  chapterCount: number;
  chapterTitles: string[];
  excerpt: string;
  textHash: string;
  report: BookAnalysisReport | null;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  createdAt: string;
  updatedAt: string;
}

export interface BookAnalysisImportInput {
  filename: string;
  content: string;
  title?: string;
}

export interface BookAnalysisGenerateInput {
  consentSendContext: boolean;
  instruction?: string;
}

export interface BookAnalysisGenerateResult {
  analysis: BookAnalysisRecord;
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
}

export type BookAnalysisConvertTarget = "settings" | "characters" | "outline";

export interface BookAnalysisConvertInput {
  targets: BookAnalysisConvertTarget[];
}

export interface BookAnalysisConvertResult {
  settingsCreated: string[];
  charactersCreated: string[];
  outlineCreated: boolean;
  outlineVolumeTitle: string;
  outlineChaptersCreated: number;
  skipped: string[];
  note: string;
}

// P2-20: reusable structured templates built from book-analysis reports.
export interface BookTemplate {
  id: string;
  name: string;
  sourceAnalysisId?: string | null;
  sourceTitle: string;
  summary: string;
  structure: string;
  pacing: string;
  characters: BookAnalysisCharacter[];
  hooks: string[];
  style: string;
  techniques: string[];
  advice: string[];
  createdAt: string;
  updatedAt: string;
}

export interface BookTemplateCreateInput {
  name: string;
}

export interface BookTemplateUpdateInput {
  name?: string;
  summary?: string;
  structure?: string;
  pacing?: string;
  characters?: BookAnalysisCharacter[];
  hooks?: string[];
  style?: string;
  techniques?: string[];
  advice?: string[];
}

export interface BookTemplateApplyResult {
  templateId: string;
  templateName: string;
  settingsCreated: string[];
  charactersCreated: string[];
  outlineCreated: boolean;
  outlineVolumeTitle: string;
  outlineChaptersCreated: number;
  skipped: string[];
  note: string;
}

// P2-19: multi-book series / shared worldview.
export type SeriesSharedEntryType = "worldview" | "rule" | "timeline" | "relationship";

export interface SeriesSharedEntry {
  id: string;
  type: SeriesSharedEntryType;
  name: string;
  aliases: string[];
  fields: Record<string, string>;
  body: string;
}

export interface SeriesSharedEntryInput {
  type: SeriesSharedEntryType;
  name: string;
  aliases?: string[];
  fields?: Record<string, string>;
  body?: string;
}

export interface SeriesMember {
  projectId: string;
  name: string;
}

export interface SeriesView {
  id: string;
  name: string;
  description: string;
  members: SeriesMember[];
  sharedEntries: SeriesSharedEntry[];
  createdAt: string;
  updatedAt: string;
}

export interface SeriesInput {
  name: string;
  description?: string;
}

export interface SeriesSyncResult {
  seriesId: string;
  seriesName: string;
  projectId: string;
  entriesCreated: string[];
  skipped: string[];
  note: string;
}

