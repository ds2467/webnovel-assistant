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

// B4: online skill plaza (central service). Packs are shared by authors, no pricing.
export type OnlinePackSort = "hot" | "new" | "rating";

export interface OnlinePackView {
  id: string;
  name: string;
  version: string;
  author: string;
  ownerName: string;
  description: string;
  kind: PluginKind;
  tags: string[];
  promptCount: number;
  cardCount: number;
  promptTitles: string[];
  cardTitles: string[];
  downloads: number;
  ratingAverage: number;
  ratingCount: number;
  myRating: number | null;
  mine: boolean;
  official: boolean;
  publishedAt: string;
  updatedAt: string;
}

export interface OnlineMarketplaceView {
  packs: OnlinePackView[];
  total: number;
  query: string;
  tag: string;
  sort: OnlinePackSort;
  available: boolean;
  note: string;
}

export interface OnlinePackPublishLocalRequest {
  packId: string;
}

export interface OnlinePackRatingRequest {
  stars: number;
  comment: string;
}

export interface OnlinePackUnpublishRequest {
  confirmation: string;
}

export interface OnlinePackRatingResult {
  packId: string;
  ratingAverage: number;
  ratingCount: number;
  myRating: number | null;
}

export interface OnlinePackPublishResult {
  pack: OnlinePackView;
}

export interface OnlinePackUnpublishResult {
  packId: string;
}

export interface OnlinePackInstallResult {
  packId: string;
  name: string;
  version: string;
  promptsAdded: number;
  cardsAdded: number;
  installedAt: string;
  downloads: number;
  ratingAverage: number;
  ratingCount: number;
  myRating: number | null;
  note: string;
}