/**
 * P2-1 资料对象树 + 统一检索入口的纯函数：
 * 把设定/角色/词条/大纲/备忘录/记录/资料/资产汇总成左栏对象树分组，
 * 并把「全文检索」（章节/素材/设定/摘要/记忆）与本地对象匹配（大纲/备忘录/伏笔/拆书等）
 * 合并成带来源类型标注的结果列表。不新增后端契约，缺失的接口按空数据处理。
 */
import type { ToolKey } from "../scope";
import type {
  BookAnalysisRecord, ForeshadowView, KnowledgeCard, MaterialRecord, MemoItem, OutlineDocument,
  PromptCard, SearchResult, SettingEntry, SettingEntryType, SummaryView,
} from "../types";

/** 与 BiblePanel 的 BibleView 同构；lib 不反向依赖组件。 */
export type LibraryBibleView = "all" | "characters" | "glossary" | SettingEntryType;

export type LibraryGroupKey =
  | "settings" | "characters" | "glossary" | "outline" | "memos" | "records" | "materials" | "assets";

export type LibraryTarget =
  | { kind: "bible"; view: LibraryBibleView }
  | { kind: "outline" }
  | { kind: "memo" }
  | { kind: "tool"; tool: ToolKey }
  | { kind: "rail"; tab: "materials" }
  | { kind: "module"; module: "analysis" | "prompts" | "cards" };

export interface LibraryTreeItem {
  id: string;
  label: string;
  detail?: string;
  target: LibraryTarget;
}

export interface LibraryGroupAdd {
  /** 悬停说明：快捷入口会打开哪个对象/面板。 */
  hint: string;
  target: LibraryTarget;
}

export interface LibraryGroup {
  key: LibraryGroupKey;
  label: string;
  desc: string;
  /** 组头计数（叶子对象总数）。 */
  count: number;
  items: LibraryTreeItem[];
  add: LibraryGroupAdd;
}

export interface LibraryTreeData {
  bible: SettingEntry[];
  outline: OutlineDocument;
  memos: MemoItem[];
  materials: MaterialRecord[];
  summaries: SummaryView[];
  foreshadows: ForeshadowView[];
  memory: { pending: number; confirmed: number } | null;
  analyses: BookAnalysisRecord[];
  style: { samples: number; banned: number; imitations: number } | null;
  prompts: PromptCard[];
  knowledgeCards: KnowledgeCard[];
}

export const EMPTY_LIBRARY_TREE_DATA: LibraryTreeData = {
  bible: [], outline: { volumes: [] }, memos: [], materials: [], summaries: [], foreshadows: [],
  memory: null, analyses: [], style: null, prompts: [], knowledgeCards: [],
};

export const SETTING_TYPE_LABELS: Record<SettingEntryType, string> = {
  worldview: "世界观",
  storyline: "故事线",
  ending: "结局",
  character: "人物",
  relationship: "关系",
  timeline: "时间线",
  rule: "铁律",
};

/** 与服务端 search 的 kind 对齐，另加本地对象类型（大纲/备忘录/伏笔/拆书）。 */
export type LibraryKind = SearchResult["kind"] | "outline" | "memo" | "foreshadow" | "analysis";

export const LIBRARY_KIND_LABELS: Record<LibraryKind, string> = {
  chapter: "章节",
  material: "素材",
  setting: "设定",
  summary: "摘要",
  memory: "记忆",
  outline: "大纲",
  memo: "备忘录",
  foreshadow: "伏笔",
  analysis: "拆书",
};

function clip(text: string, limit = 80): string {
  const clean = text.replace(/\s+/g, " ").trim();
  return clean.length <= limit ? clean : `${clean.slice(0, limit - 1)}…`;
}

/** 资料树默认分组顺序。 */
export const LIBRARY_GROUP_ORDER: LibraryGroupKey[] = [
  "settings", "characters", "glossary", "outline", "memos", "records", "materials", "assets",
];

/** 解析本地保存的分组顺序：只保留已知分组键并去重，坏数据不影响默认顺序。 */
export function parseGroupOrder(raw: string | null | undefined): LibraryGroupKey[] {
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const seen = new Set<string>();
    const order: LibraryGroupKey[] = [];
    for (const value of parsed) {
      if (typeof value !== "string") continue;
      if (!(LIBRARY_GROUP_ORDER as string[]).includes(value) || seen.has(value)) continue;
      seen.add(value);
      order.push(value as LibraryGroupKey);
    }
    return order;
  } catch {
    return [];
  }
}

/** 按固定顺序排列分组：顺序里没有的分组按原顺序排在最后。 */
export function applyGroupOrder<T extends { key: LibraryGroupKey }>(
  groups: readonly T[],
  order: readonly LibraryGroupKey[],
): T[] {
  if (order.length === 0) return [...groups];
  const rank = (key: LibraryGroupKey) => {
    const index = order.indexOf(key);
    return index === -1 ? order.length : index;
  };
  return groups
    .map((group, index) => ({ group, index }))
    .sort((a, b) => rank(a.group.key) - rank(b.group.key) || a.index - b.index)
    .map(({ group }) => group);
}

/**
 * 把 from 分组移到 to 分组的位置（向下拖放到目标之后，向上拖放到目标之前）。
 * order 为空时按 all 的默认顺序起步；结果始终包含全部分组键。
 */
export function moveGroupInOrder(
  order: readonly LibraryGroupKey[],
  all: readonly LibraryGroupKey[],
  from: LibraryGroupKey,
  to: LibraryGroupKey,
): LibraryGroupKey[] {
  const base = order.length > 0 ? [...order] : [...all];
  for (const key of all) if (!base.includes(key)) base.push(key);
  if (from === to) return base;
  const fromIndex = base.indexOf(from);
  if (fromIndex === -1 || !base.includes(to)) return base;
  base.splice(fromIndex, 1);
  const targetIndex = base.indexOf(to);
  const insertAt = fromIndex < targetIndex + 1 ? targetIndex + 1 : targetIndex;
  base.splice(insertAt, 0, from);
  return base;
}

/** 组装左栏资料对象树：8 个分组，每组带计数、条目与快捷入口。 */
export function buildLibraryTree(data: LibraryTreeData): LibraryGroup[] {
  const settings = data.bible.filter((entry) => entry.type !== "character");
  const characters = data.bible.filter((entry) => entry.type === "character");
  // 词条库视图只收非人物条目；这里同样只列带别名的非人物设定，避免与角色重复、点进去对不上。
  const glossary = settings.filter((entry) => (entry.aliases ?? []).length > 0);
  const volumes = data.outline.volumes ?? [];
  const dueForeshadows = data.foreshadows.filter((view) => view.due).length;
  const memoryConfirmed = data.memory?.confirmed ?? 0;
  const memoryPending = data.memory?.pending ?? 0;
  const style = data.style;

  return [
    {
      key: "settings",
      label: "设定",
      desc: "世界观 · 故事线 · 铁律…",
      count: settings.length,
      items: settings.map((entry) => ({
        id: `entry:${entry.id}`,
        label: entry.name,
        detail: SETTING_TYPE_LABELS[entry.type] ?? entry.type,
        target: { kind: "bible", view: entry.type },
      })),
      add: { hint: "打开作品设定，新建世界观/故事线/铁律等条目", target: { kind: "bible", view: "all" } },
    },
    {
      key: "characters",
      label: "角色",
      desc: "人物档案与关系",
      count: characters.length,
      items: characters.map((entry) => ({
        id: `entry:${entry.id}`,
        label: entry.name,
        detail: (entry.aliases ?? []).join("、") || undefined,
        target: { kind: "bible", view: "characters" },
      })),
      add: { hint: "打开角色库，新建人物条目", target: { kind: "bible", view: "characters" } },
    },
    {
      key: "glossary",
      label: "词条",
      desc: "带别名的设定条目",
      count: glossary.length,
      items: glossary.map((entry) => ({
        id: `entry:${entry.id}`,
        label: entry.name,
        detail: (entry.aliases ?? []).join("、"),
        target: { kind: "bible", view: "glossary" },
      })),
      add: { hint: "打开词条库（在设定条目里维护别名）", target: { kind: "bible", view: "glossary" } },
    },
    {
      key: "outline",
      label: "大纲",
      desc: "分卷 · 章节 · 细纲",
      count: volumes.length,
      items: volumes.map((volume, index) => ({
        id: `volume:${volume.title || index}`,
        label: volume.title || `第 ${index + 1} 卷`,
        detail: `${volume.chapters?.length ?? 0} 章`,
        target: { kind: "outline" },
      })),
      add: { hint: "打开大纲与章卡，新建分卷与章节", target: { kind: "outline" } },
    },
    {
      key: "memos",
      label: "备忘录",
      desc: "灵感与写作提醒",
      count: data.memos.length,
      items: data.memos.map((memo) => ({
        id: `memo:${memo.id}`,
        label: memo.title || "未命名备忘录",
        detail: clip(memo.content, 14) || undefined,
        target: { kind: "memo" },
      })),
      add: { hint: "打开备忘录，新建或编辑备忘录", target: { kind: "memo" } },
    },
    {
      key: "records",
      label: "记录",
      desc: "摘要 · 伏笔 · 记忆",
      count: data.summaries.length + data.foreshadows.length + memoryConfirmed + memoryPending,
      items: [
        {
          id: "records:summaries",
          label: "摘要",
          detail: `${data.summaries.length} 条`,
          target: { kind: "tool", tool: "summaries" },
        },
        {
          id: "records:foreshadows",
          label: "伏笔",
          detail: data.foreshadows.length > 0
            ? `${data.foreshadows.length} 条 · 待回收 ${dueForeshadows}`
            : "0 条",
          target: { kind: "tool", tool: "foreshadows" },
        },
        {
          id: "records:memory",
          label: "记忆",
          detail: memoryPending > 0
            ? `${memoryConfirmed} 条 · 待确认 ${memoryPending}`
            : `${memoryConfirmed} 条`,
          target: { kind: "tool", tool: "memory" },
        },
      ],
      add: { hint: "打开「摘要」生成或新建摘要；伏笔与记忆在各自页签管理", target: { kind: "tool", tool: "summaries" } },
    },
    {
      key: "materials",
      label: "资料",
      desc: "素材 · 拆书",
      count: data.materials.length + data.analyses.length,
      items: [
        ...data.materials.map((material) => ({
          id: `material:${material.id}`,
          label: material.title,
          detail: material.tags.length > 0 ? material.tags.join(" / ") : undefined,
          target: { kind: "rail", tab: "materials" } as LibraryTarget,
        })),
        ...data.analyses.map((analysis) => ({
          id: `analysis:${analysis.id}`,
          label: analysis.title,
          detail: `拆书 · ${analysis.chapterCount} 章`,
          target: { kind: "module", module: "analysis" } as LibraryTarget,
        })),
      ],
      add: { hint: "打开右栏「检索」新建素材；拆书在「拆书」模块导入", target: { kind: "rail", tab: "materials" } },
    },
    {
      key: "assets",
      label: "资产",
      desc: "风格档案 · 提示词 · 知识卡",
      count: (style ? style.samples + style.banned + style.imitations : 0)
        + data.prompts.length + data.knowledgeCards.length,
      items: [
        {
          id: "assets:style",
          label: "风格档案",
          detail: style
            ? `样本 ${style.samples} · 禁用词 ${style.banned} · 仿写 ${style.imitations}`
            : "暂无数据",
          target: { kind: "tool", tool: "style" },
        },
        {
          id: "assets:prompts",
          label: "提示词模板",
          detail: `${data.prompts.length} 条`,
          target: { kind: "module", module: "prompts" },
        },
        {
          id: "assets:cards",
          label: "知识卡",
          detail: `${data.knowledgeCards.length} 条`,
          target: { kind: "module", module: "cards" },
        },
      ],
      add: { hint: "打开风格档案管理样本、禁用词与仿写；提示词与知识卡在各自模块管理", target: { kind: "tool", tool: "style" } },
    },
  ];
}

export interface LibrarySearchHit {
  key: string;
  kind: LibraryKind;
  kindLabel: string;
  title: string;
  detail: string;
  snippet: string;
  source: "server" | "local";
  /** 去重标识：服务端 resourceId 或本地对象 id；缺省用标题。 */
  resourceId?: string;
  /** 服务端命中回传原始结果（用于定位章节/打开面板）。 */
  result?: SearchResult;
  /** 本地命中的打开目标。 */
  target?: LibraryTarget;
}

/** 把服务端全文检索结果转成带来源类型标注的命中项。 */
export function normalizeServerHits(results: readonly SearchResult[]): LibrarySearchHit[] {
  return results.map((result) => ({
    key: `server:${result.kind}:${result.resourceId}`,
    kind: result.kind,
    kindLabel: LIBRARY_KIND_LABELS[result.kind] ?? result.kind,
    title: result.title,
    detail: result.volume || "",
    snippet: clip(result.snippet ?? ""),
    source: "server",
    resourceId: result.resourceId,
    result,
  }));
}

/** 本地对象匹配：覆盖全文索引之外的 大纲 / 备忘录 / 伏笔 / 拆书，并兜底素材与设定的标题匹配。 */
export function searchLocalHits(data: LibraryTreeData, keyword: string): LibrarySearchHit[] {
  const query = keyword.trim().toLowerCase();
  if (!query) return [];
  const hits: LibrarySearchHit[] = [];
  const matches = (...values: Array<string | undefined>) =>
    values.some((value) => (value ?? "").toLowerCase().includes(query));
  const push = (hit: {
    kind: LibraryKind; title: string; detail: string; snippet: string;
    target: LibraryTarget; resourceId?: string;
  }) => {
    hits.push({
      ...hit,
      key: `local:${hit.kind}:${hit.resourceId ?? hit.title}:${hits.length}`,
      kindLabel: LIBRARY_KIND_LABELS[hit.kind] ?? hit.kind,
      source: "local",
    });
  };

  (data.outline.volumes ?? []).forEach((volume, index) => {
    const volumeTitle = volume.title || `第 ${index + 1} 卷`;
    if (matches(volume.title, volume.summary)) {
      push({
        kind: "outline", title: volumeTitle, detail: `${volume.chapters?.length ?? 0} 章`,
        snippet: clip(volume.summary ?? ""), target: { kind: "outline" },
        // Without a resource id, two volumes sharing a title collapse into one
        // hit during the server/local merge.
        resourceId: `volume:${volumeTitle}`,
      });
    }
    (volume.chapters ?? []).forEach((chapter, chapterIndex) => {
      if (!matches(chapter.title, chapter.summary)) return;
      push({
        kind: "outline", title: `${volumeTitle} · ${chapter.title}`, detail: "大纲章节",
        snippet: clip(chapter.summary ?? ""), target: { kind: "outline" },
        resourceId: `chapter:${volumeTitle}:${chapterIndex}:${chapter.title}`,
      });
    });
  });
  data.memos.forEach((memo) => {
    if (!matches(memo.title, memo.content)) return;
    push({
      kind: "memo", title: memo.title || "未命名备忘录", detail: "备忘录",
      snippet: clip(memo.content ?? ""), target: { kind: "memo" },
      resourceId: memo.id,
    });
  });
  data.foreshadows.forEach((view) => {
    const entry = view.entry;
    if (!matches(entry.plantedExcerpt, entry.notes, entry.type, entry.expectedVolume)) return;
    push({
      kind: "foreshadow", title: clip(entry.plantedExcerpt || entry.type, 30) || "伏笔",
      detail: `${entry.status}${view.due ? " · 该回收了" : ""}`,
      snippet: clip(entry.notes || entry.expectedVolume || ""), target: { kind: "tool", tool: "foreshadows" },
      resourceId: entry.id,
    });
  });
  data.analyses.forEach((analysis) => {
    if (!matches(analysis.title, analysis.filename)) return;
    push({
      kind: "analysis", title: analysis.title, detail: `拆书 · ${analysis.chapterCount} 章`,
      snippet: clip(analysis.excerpt ?? ""), target: { kind: "module", module: "analysis" },
      resourceId: analysis.id,
    });
  });
  // 素材/设定由服务端全文检索覆盖；服务端不可用时用标题与标签做兜底匹配（合并时会去重）。
  data.materials.forEach((material) => {
    if (!matches(material.title, material.tags.join(" "))) return;
    push({
      kind: "material", title: material.title, detail: material.tags.join(" / "),
      snippet: "", target: { kind: "rail", tab: "materials" }, resourceId: material.id,
    });
  });
  data.bible.forEach((entry) => {
    if (!matches(entry.name, (entry.aliases ?? []).join(" "))) return;
    push({
      kind: "setting", title: entry.name,
      detail: entry.type === "character" ? "角色" : (SETTING_TYPE_LABELS[entry.type] ?? entry.type),
      snippet: clip(entry.body ?? ""),
      target: { kind: "bible", view: entry.type === "character" ? "characters" : entry.type },
      resourceId: entry.id,
    });
  });
  return hits;
}

/** 合并服务端与本地命中并去重（同类型同对象优先保留服务端结果），并给出两侧计数。 */
export function mergeSearchHits(
  server: readonly LibrarySearchHit[],
  local: readonly LibrarySearchHit[],
): { hits: LibrarySearchHit[]; serverCount: number; localCount: number } {
  const seen = new Set<string>();
  const hits: LibrarySearchHit[] = [];
  let serverCount = 0;
  let localCount = 0;
  const identity = (hit: LibrarySearchHit) => `${hit.kind}:${hit.resourceId ?? hit.title}`;
  for (const hit of server) {
    const key = identity(hit);
    if (seen.has(key)) continue;
    seen.add(key);
    hits.push(hit);
    serverCount += 1;
  }
  for (const hit of local) {
    const key = identity(hit);
    if (seen.has(key)) continue;
    seen.add(key);
    hits.push(hit);
    localCount += 1;
  }
  return { hits, serverCount, localCount };
}

/** 检索结果摘要行：说明命中数来自全文检索还是本地对象匹配。 */
export function searchSummaryLine(serverCount: number, localCount: number, serverNote: string): string {
  const total = serverCount + localCount;
  if (total === 0) return "没有找到匹配的对象。可换个关键词，或检查素材/设定是否已写入磁盘。";
  if (serverNote) return `${serverNote} 本地对象匹配 ${localCount} 条。`;
  return `共 ${total} 条：全文检索 ${serverCount} 条（章节/素材/设定/摘要/记忆）· 本地对象 ${localCount} 条（大纲/备忘录/伏笔/拆书等）。`;
}
