export type PluginKind = "template" | "plugin" | "pack";

export interface PluginPromptItem {
  title: string;
  category?: string;
  content: string;
}

export interface PluginKnowledgeItem {
  title: string;
  tag?: string;
  content: string;
}

export interface PluginPackage {
  schemaVersion?: number;
  id: string;
  name: string;
  version?: string;
  author?: string;
  description?: string;
  kind?: PluginKind;
  tags?: string[];
  prompts: PluginPromptItem[];
  knowledgeCards: PluginKnowledgeItem[];
}

export interface MarketPackView {
  id: string;
  name: string;
  version: string;
  author: string;
  description: string;
  kind: PluginKind;
  tags: string[];
  promptCount: number;
  cardCount: number;
  promptTitles: string[];
  cardTitles: string[];
  builtin: boolean;
  installed: boolean;
  installedAt: string | null;
}

export interface MarketplaceView {
  packs: MarketPackView[];
  installedCount: number;
  promptCount: number;
  cardCount: number;
}

export interface PluginInstallResult {
  packId: string;
  promptsAdded: number;
  cardsAdded: number;
  installedAt: string;
}

export interface PluginUninstallResult {
  packId: string;
  promptsRemoved: number;
  cardsRemoved: number;
}

export interface SkillGenerateRequest {
  idea: string;
}

/** AI 生成的技能包预览：保存前不会写入素材库或市场。 */
export interface SkillGenerateResult {
  package: PluginPackage;
  model: string;
  latencyMs: number;
  totalTokens: number;
  estimatedCostCny: number;
  note: string;
}