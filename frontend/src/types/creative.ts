// Creative toolbox and standalone creative studio contracts.

import type {
  ContextPreview, CreativeBriefFields, OutlineDocument, SettingEntryType,
} from "../types";

// P1-5: 创意工具箱（黄金开篇 / 金手指与脑洞 / 名字生成）。
export type CreativeKind = "opening" | "golden_finger" | "names";
export type CreativeOutlineKind = CreativeKind | "outline";

export interface CreativeGenerateInput extends CreativeBriefFields {
  kind: CreativeOutlineKind;
  count?: number | null;
  consentSendContext: boolean;
}

export interface CreativeSuggestion {
  text: string;
  note: string;
}

export interface CreativeGenerateResult {
  kind: CreativeOutlineKind;
  items: CreativeSuggestion[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
}

// Standalone creative studio: app-level idea scratchpad (no project required).
export type CreativeStudioKind = CreativeOutlineKind | "book_title" | "book_synopsis" | "detailed_outline";

export interface CreativeBibleEntry {
  id: string;
  type: SettingEntryType;
  name: string;
  body: string;
}

export interface CreativeStudioDraft {
  idea: string;
  workingTitle: string;
  synopsis: string;
  memo?: string;
  outline: OutlineDocument;
  bibleEntries: CreativeBibleEntry[];
}

export interface CreativeStudioDocument extends CreativeStudioDraft {
  updatedAt: string | null;
}

export interface CreativeStudioGenerateInput extends CreativeBriefFields {
  kind: CreativeStudioKind;
  count?: number | null;
  consentSendContext: boolean;
  draft: CreativeStudioDraft;
}

export interface CreativeStudioGenerateResult {
  kind: CreativeStudioKind;
  items: CreativeSuggestion[];
  latencyMs: number;
  model: string;
  totalTokens: number;
  estimatedCostCny: number;
  contextPreview: ContextPreview;
  note: string;
}
