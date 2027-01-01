import { expect, it } from "vitest";
import type {
  BookAnalysisRecord, ForeshadowView, KnowledgeCard, MaterialRecord, MemoItem, OutlineDocument,
  PromptCard, SearchResult, SettingEntry, SummaryView,
} from "../types";
import {
  EMPTY_LIBRARY_TREE_DATA, LIBRARY_KIND_LABELS, applyGroupOrder, buildLibraryTree, mergeSearchHits,
  moveGroupInOrder, normalizeServerHits, parseGroupOrder, searchLocalHits, searchSummaryLine,
  type LibraryTreeData,
} from "./libraryTree";

it("test_本地检索_同名无标题备忘录不会被合并去重", () => {
  const data: LibraryTreeData = {
    ...EMPTY_LIBRARY_TREE_DATA,
    memos: [
      { id: "m1", title: "", content: "雪夜的节奏要再压一压。", updatedAt: "" },
      { id: "m2", title: "", content: "雪夜的切口从玉佩开始。", updatedAt: "" },
    ],
  };
  const local = searchLocalHits(data, "雪夜");
  const { hits, localCount } = mergeSearchHits([], local);
  expect(local.map((hit) => hit.resourceId)).toEqual(["m1", "m2"]);
  expect(localCount).toBe(2);
  expect(hits.filter((hit) => hit.kind === "memo")).toHaveLength(2);
});


const entry = (id: string, type: SettingEntry["type"], name: string, aliases: string[] = [], body = ""): SettingEntry => ({
  id, type, name, aliases, fields: {}, refs: [], body,
});

function sampleData(): LibraryTreeData {
  const outline: OutlineDocument = {
    volumes: [
      { title: "卷一 · 出鞘", summary: "少年下山。", chapters: [
        { title: "雪落青冥", summary: "正文开头的一场雪。" },
        { title: "弃徒", summary: "逐出师门。" },
        { title: "玉佩", summary: "旧物。" },
      ] },
      { title: "卷二 · 归鞘", summary: "", chapters: [{ title: "旧约", summary: "" }] },
    ],
  };
  const memos: MemoItem[] = [
    { id: "m1", title: "灵感", content: "正文开头再压一压节奏，不要急着交代背景。", updatedAt: "" },
    { id: "m2", title: "人物小传", content: "沈砚左臂有旧伤。", updatedAt: "" },
  ];
  const materials: MaterialRecord[] = [
    { id: "mat-1", title: "雪夜行路参考", path: "04-资料/雪夜.md", tags: ["氛围", "冬天"], contentHash: "h", updatedAt: "" },
  ];
  const summaries = [{ item: { id: "sum-1" }, stale: false, currentSourceHashes: {}, candidates: [] },
    { item: { id: "sum-2" }, stale: false, currentSourceHashes: {}, candidates: [] }] as unknown as SummaryView[];
  const foreshadows: ForeshadowView[] = [
    { entry: { id: "f1", type: "物件", plantedChapterId: "c-1", plantedExcerpt: "玉佩发烫", entityRefs: [],
      expectedVolume: "卷二", expectedChapterStart: null, expectedChapterEnd: null, importance: "高",
      status: "未回收", resolvedChapterId: null, notes: "身世线索，正文里要回收" }, plantedParagraph: 3, due: true },
    { entry: { id: "f2", type: "台词", plantedChapterId: "c-2", plantedExcerpt: "你走", entityRefs: [],
      expectedVolume: "卷一", expectedChapterStart: null, expectedChapterEnd: null, importance: "中",
      status: "未回收", resolvedChapterId: null, notes: "" }, plantedParagraph: 1, due: false },
  ];
  const analyses: BookAnalysisRecord[] = [
    { id: "ba-1", title: "《雪中》拆书", filename: "雪中.txt", charCount: 1000, chapterCount: 12,
      chapterTitles: [], excerpt: "开篇雪景", textHash: "t", report: null, model: "m", totalTokens: 0,
      estimatedCostCny: 0, createdAt: "", updatedAt: "" },
  ];
  const prompts: PromptCard[] = [
    { id: "p1", title: "续写", category: "续写", content: "", updatedAt: "" },
    { id: "p2", title: "审查", category: "审查", content: "", updatedAt: "" },
    { id: "p3", title: "大纲", category: "大纲", content: "", updatedAt: "" },
  ];
  const knowledgeCards: KnowledgeCard[] = [
    { id: "k1", title: "雪景写法", tag: "描写", content: "", updatedAt: "" },
    { id: "k2", title: "对白节奏", tag: "对白", content: "", updatedAt: "" },
  ];
  return {
    bible: [
      entry("s-1", "worldview", "雾都", ["雾城"], "终年多雾的城。"),
      entry("s-2", "character", "沈砚", ["阿砚"], "冷静的捕快。"),
      entry("s-3", "rule", "三更不可出门"),
    ],
    outline, memos, materials, summaries, foreshadows,
    memory: { pending: 1, confirmed: 4 },
    analyses,
    style: { samples: 2, banned: 5, imitations: 1 },
    prompts, knowledgeCards,
  };
}

it("test_资料对象树_八个分组带计数与快捷入口", () => {
  const groups = buildLibraryTree(sampleData());
  expect(groups.map((group) => group.label)).toEqual([
    "设定", "角色", "词条", "大纲", "备忘录", "记录", "资料", "资产",
  ]);
  expect(groups.map((group) => group.count)).toEqual([2, 1, 1, 2, 2, 9, 2, 13]);

  const [settings, characters, glossary, outline, memos, records, materials, assets] = groups;
  expect(settings.items.map((item) => `${item.label}:${item.detail}`)).toEqual(["雾都:世界观", "三更不可出门:铁律"]);
  expect(settings.add.target).toEqual({ kind: "bible", view: "all" });
  expect(characters.items[0]).toMatchObject({ label: "沈砚", detail: "阿砚", target: { kind: "bible", view: "characters" } });
  expect(characters.add.target).toEqual({ kind: "bible", view: "characters" });
  // 词条库只收非人物设定：带别名的雾都在列，带别名的角色沈砚不重复出现
  expect(glossary.items).toHaveLength(1);
  expect(glossary.items[0]).toMatchObject({ label: "雾都", detail: "雾城", target: { kind: "bible", view: "glossary" } });
  expect(outline.items.map((item) => `${item.label}:${item.detail}`)).toEqual(["卷一 · 出鞘:3 章", "卷二 · 归鞘:1 章"]);
  expect(outline.add.target).toEqual({ kind: "outline" });
  expect(memos.items[0]?.detail).toBe("正文开头再压一压节奏，不要…");
  expect(memos.add.target).toEqual({ kind: "memo" });
  expect(records.items.map((item) => `${item.label}|${item.detail}`)).toEqual([
    "摘要|2 条", "伏笔|2 条 · 待回收 1", "记忆|4 条 · 待确认 1",
  ]);
  expect(records.items.map((item) => (item.target.kind === "tool" ? item.target.tool : ""))).toEqual([
    "summaries", "foreshadows", "memory",
  ]);
  expect(materials.items[0]).toMatchObject({ label: "雪夜行路参考", detail: "氛围 / 冬天", target: { kind: "rail", tab: "materials" } });
  expect(materials.items[1]).toMatchObject({ label: "《雪中》拆书", detail: "拆书 · 12 章", target: { kind: "module", module: "analysis" } });
  expect(assets.items.map((item) => item.detail)).toEqual([
    "样本 2 · 禁用词 5 · 仿写 1", "3 条", "2 条",
  ]);
  expect(assets.add.target).toEqual({ kind: "tool", tool: "style" });

  // 空数据也能给出稳定的 8 组（计数为 0，记录组仍含三个入口）。
  const empty = buildLibraryTree(EMPTY_LIBRARY_TREE_DATA);
  expect(empty).toHaveLength(8);
  expect(empty.map((group) => group.count)).toEqual([0, 0, 0, 0, 0, 0, 0, 0]);
  expect(empty[5]?.items.map((item) => item.label)).toEqual(["摘要", "伏笔", "记忆"]);
});

it("test_统一检索_本地匹配覆盖大纲备忘录伏笔拆书并标明类型", () => {
  const data = sampleData();
  const outlineHits = searchLocalHits(data, "正文");
  expect(outlineHits.some((hit) => hit.kind === "outline" && hit.title === "卷一 · 出鞘 · 雪落青冥")).toBe(true);
  expect(outlineHits.some((hit) => hit.kind === "memo" && hit.title === "灵感")).toBe(true);
  expect(outlineHits.some((hit) => hit.kind === "foreshadow" && hit.title === "玉佩发烫")).toBe(true);
  expect(outlineHits.every((hit) => hit.source === "local")).toBe(true);
  expect(outlineHits.find((hit) => hit.kind === "foreshadow")?.detail).toContain("该回收了");

  const analysisHits = searchLocalHits(data, "雪中");
  expect(analysisHits).toHaveLength(1);
  expect(analysisHits[0]).toMatchObject({ kind: "analysis", kindLabel: "拆书", target: { kind: "module", module: "analysis" } });

  const nothing = searchLocalHits(data, "   ");
  expect(nothing).toEqual([]);
  expect(LIBRARY_KIND_LABELS.chapter).toBe("章节");
  expect(LIBRARY_KIND_LABELS.memory).toBe("记忆");
});

it("test_统一检索_服务端与本地合并去重并按来源计数", () => {
  const data = sampleData();
  const serverResults: SearchResult[] = [
    { kind: "chapter", resourceId: "c-1", title: "雪落青冥", volume: "卷一", snippet: "霜落剑出鞘时…", score: 3, contentHash: "h1" },
    { kind: "setting", resourceId: "s-2", title: "沈砚", volume: "", snippet: "冷静的捕快", score: 2, contentHash: "h2" },
    { kind: "memory", resourceId: "mem-1", title: "沈砚 · 左臂旧伤", volume: "", snippet: "", score: 1, contentHash: "h3" },
  ];
  const server = normalizeServerHits(serverResults);
  expect(server.map((hit) => hit.kindLabel)).toEqual(["章节", "设定", "记忆"]);
  expect(server[0]).toMatchObject({ source: "server", detail: "卷一", title: "雪落青冥" });

  const local = searchLocalHits(data, "沈砚");
  expect(local.some((hit) => hit.kind === "setting" && hit.title === "沈砚")).toBe(true);
  expect(local.some((hit) => hit.kind === "memo" && hit.title === "人物小传")).toBe(true);

  const merged = mergeSearchHits(server, local);
  // 「设定·沈砚」本地兜底命中与全文检索重复，只保留服务端一条
  expect(merged.serverCount).toBe(3);
  expect(merged.localCount).toBe(1);
  expect(merged.hits.filter((hit) => hit.kind === "setting" && hit.title === "沈砚")).toHaveLength(1);
  expect(merged.hits.some((hit) => hit.kind === "memo" && hit.title === "人物小传")).toBe(true);
});

it("test_检索摘要行_说明来源与全文检索不可用兜底", () => {
  expect(searchSummaryLine(2, 3, "")).toBe(
    "共 5 条：全文检索 2 条（章节/素材/设定/摘要/记忆）· 本地对象 3 条（大纲/备忘录/伏笔/拆书等）。",
  );
  expect(searchSummaryLine(0, 2, "全文检索不可用。")).toBe("全文检索不可用。 本地对象匹配 2 条。");
  expect(searchSummaryLine(0, 0, "")).toContain("没有找到匹配的对象");
});

it("test_分组固定顺序_解析排序移动与坏数据兜底", () => {
  expect(parseGroupOrder(null)).toEqual([]);
  expect(parseGroupOrder("not-json")).toEqual([]);
  expect(parseGroupOrder(JSON.stringify({}))).toEqual([]);
  expect(parseGroupOrder(JSON.stringify(["assets", "settings", "assets", "bogus", 3])))
    .toEqual(["assets", "settings"]);

  const groups = buildLibraryTree(sampleData());
  const ordered = applyGroupOrder(groups, ["assets", "memos"]);
  expect(ordered.map((group) => group.key)).toEqual([
    "assets", "memos", "settings", "characters", "glossary", "outline", "records", "materials",
  ]);
  expect(applyGroupOrder(groups, []).map((group) => group.key)).toEqual(groups.map((group) => group.key));

  const all = groups.map((group) => group.key);
  // 向下移动：落在目标之后
  expect(moveGroupInOrder([], all, "settings", "outline").slice(0, 4))
    .toEqual(["characters", "glossary", "outline", "settings"]);
  // 向上移动：落在目标之前
  expect(moveGroupInOrder([], all, "assets", "settings")[0]).toBe("assets");
  expect(moveGroupInOrder([], all, "assets", "memos").slice(4, 7)).toEqual(["assets", "memos", "records"]);
  // 原地不动或目标未知时保持全部分组
  expect(moveGroupInOrder([], all, "settings", "settings")).toEqual(all);
  expect(moveGroupInOrder([], all, "settings", "bogus" as never)).toEqual(all);
  // 已有部分顺序时补齐其余分组（未列出的按默认顺序排在后面）
  expect(moveGroupInOrder(["assets"], all, "assets", "outline"))
    .toEqual(["settings", "characters", "glossary", "outline", "assets", "memos", "records", "materials"]);
});
