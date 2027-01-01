/**
 * 开发期布局验收入口：内存假数据渲染真实 Workbench，不需要起后端与 pywebview。
 * `npx vite --port 5199` 后访问 /preview.html。不参与 build（rollup 只打包 workbench.html）。
 */
import ReactDOM from "react-dom/client";
import type { WorkbenchApi } from "./api/client";
import { DetachedWindow } from "./components/DetachedWindow";
import { Workbench } from "./components/Workbench";
import { initAppearance } from "./lib/appearance";
import { parseDetachedSpec } from "./lib/detached";
import type { ChapterMetadata, ChapterRecord, Project, ReviewNote, ReviewNoteDocument, Snapshot } from "./types";
import "./styles.css";

initAppearance();

const project: Project = { projectId: "preview", name: "霜落长河" };

const seeds: Array<[string, number, ChapterMetadata["status"], boolean]> = [
  ["雪落青冥", 2381, "定稿", false],
  ["弃徒", 1942, "定稿", false],
  ["玉佩里的温度", 2105, "定稿", true],
  ["剑名霜落", 1284, "草稿", false],
  ["第三场雪", 0, "草稿", false],
  ["钟断三声", 0, "草稿", false],
  ["山门旧账", 0, "草稿", false],
  ["回收", 0, "草稿", false],
  ["旧约", 0, "草稿", false],
  ["雪线", 0, "草稿", false],
  ["青冥钟", 0, "草稿", false],
  ["断刃", 0, "草稿", false],
  ["北行", 0, "草稿", false],
  ["白塔", 0, "草稿", false],
  ["旧年雪", 0, "草稿", false],
  ["归鞘", 0, "草稿", false],
];

const chapters: ChapterMetadata[] = seeds.map(([title, wordCount, status, recovery], index) => ({
  id: `c-${index + 1}`, title, volume: "卷一 · 出鞘", order: index + 1,
  wordCount, status, lastAppliedSeq: 1, updatedAt: "2026-12-14T02:00:00Z",
  ...(recovery ? { hasRecoveryCandidate: true } : {}),
}));

const body = [
  "霜落剑出鞘时，天边正落着第三场雪。",
  "李寒山没有再回头。青冥宗的钟声隔着一整座山传来，一声，两声，到第三声时被风削断了。",
  "「你走。」他说。",
  "少女握住剑柄，指尖冰得发抖。那枚玉佩贴在她胸口，隔着粗布衣裳，仍在发烫——三个月前从死人堆里翻出来时，它就一直是这个温度。",
  "他把霜雪剑横在膝上，指尖抚过剑脊上那道旧痕。那是三月初三留下的。",
  "雪停了。山道上有人踏雪而来，步子很轻，轻得不像活人。",
].join("\n\n");

const snaps: Snapshot[] = [
  { snapshotId: "s-2", chapterId: "c-5", reason: "第三场雪 · 初稿", timestamp: "2026-12-14T06:22:00Z",
    wordCount: 1284, spanCount: 12, contentHash: "h2", fileHash: "b".repeat(64), snapshotFile: "s-2.json" },
  { snapshotId: "s-1", chapterId: "c-5", reason: "剑名霜落 · 定稿", timestamp: "2026-12-14T05:05:00Z",
    wordCount: 1180, spanCount: 10, contentHash: "h1", fileHash: "a".repeat(64), snapshotFile: "s-1.json" },
];

const previewCandidate = {
  candidate: {
    candidateId: `cand-${"1".repeat(32)}`, chapterId: "c-5", title: "第三场雪 · 候选开头",
    source: "ai" as const, text: "雪停之后，山道上多了一行脚印，浅浅的，一直伸向山门。",
    baseFileHash: "a".repeat(64), status: "pending" as const,
    createdAt: "2026-12-14T06:30:00Z", updatedAt: "2026-12-14T06:30:00Z",
    adoption: null, rolledBackAt: null,
  },
  stale: false,
};

const memoryPending = {
  itemId: "mem-111111111111", kind: "character_state" as const, status: "pending" as const,
  chapterId: "c-1", chapterNumber: 1, subject: "林岚", counterpart: "", action: "",
  foreshadowType: "", summary: "林岚左臂旧伤复发，仍执意北上。", detail: "本章末段写她握剑时旧伤作痛。",
  evidence: "左臂旧伤隐隐作痛", targetId: "", adoptedId: "", source: "save" as const,
  model: "deepseek-chat", createdAt: "2026-12-14T02:00:00Z", updatedAt: "2026-12-14T02:00:00Z",
};
const memoryConfirmed = {
  ...memoryPending, itemId: "mem-222222222222", status: "confirmed" as const,
  summary: "林岚：左臂旧伤复发，持有青铜钥匙。", adoptedId: "ch-1",
};
const memoryView = {
  autoExtract: false, pending: [memoryPending], confirmed: [memoryConfirmed], dismissed: [],
  pendingChapters: [{ chapterId: "c-2", title: "弃徒", chapterNumber: 2, volume: "卷一 · 出鞘",
    wordCount: 1942, reason: "changed" as const }],
  extractedChapterCount: 1, updatedAt: "2026-12-14T02:00:00Z",
};

const previewSyncConflict = {
  conflictId: `sync-${"1".repeat(32)}`, chapterId: "c-1", chapterTitle: "雪落青冥",
  baseHash: "a".repeat(64), localHash: "b".repeat(64), remoteHash: "c".repeat(64),
  localCopy: `.recovery/conflicts/${"1".repeat(32)}-sync-local.md`,
  remoteCopy: `.recovery/conflicts/${"1".repeat(32)}-sync-remote.md`,
  remoteDeviceName: "另一台电脑", remoteRevision: 2,
  detectedAt: "2026-12-14T06:10:00Z", status: "open" as const,
  resolvedAt: null, resolutionNote: "",
};

const previewOnlinePack = {
  id: "female-lead-romance", name: "女频感情线心法包", version: "1.0.0",
  author: "拾墨官方", ownerName: "拾墨官方", description: "女频感情线推进节点、心动瞬间与克制表达提示词与知识卡",
  kind: "pack" as const, tags: ["女频", "感情线"], promptCount: 2, cardCount: 6,
  promptTitles: ["感情线推进节点模板", "克制心动描写模板"],
  cardTitles: ["感情线张力清单", "男主魅力锚点", "女主动机自检", "心动瞬间写作卡", "感情戏避雷清单", "配角助攻设计"],
  downloads: 36, ratingAverage: 4.5, ratingCount: 2, myRating: null,
  mine: false, official: true, publishedAt: "2026-12-20T00:00:00Z", updatedAt: "2026-12-20T00:00:00Z",
};

let previewNotes: ReviewNote[] = [
  { id: "note-1", chapterId: "c-1", author: "编辑", quote: "李寒山没有再回头。",
    body: "这里可以补一个动作细节，让决绝更有落点。", status: "open",
    createdAt: "2026-12-14T02:10:00Z", updatedAt: "2026-12-14T02:10:00Z" },
  { id: "note-2", chapterId: "c-1", author: "书友甲", quote: "「你走。」他说。",
    body: "对白节奏很好，建议保留。", status: "resolved",
    createdAt: "2026-12-14T02:20:00Z", updatedAt: "2026-12-14T02:30:00Z" },
];
const notesDocument = (): ReviewNoteDocument => ({
  schemaVersion: 1, notes: previewNotes, updatedAt: null,
});

const api = {
  listChapters: async () => chapters,
  listReviewNotes: async () => notesDocument(),
  createReviewNote: async (_p: string, payload: { chapterId: string; author?: string; quote?: string; body: string }) => {
    previewNotes = [...previewNotes, {
      id: `note-${previewNotes.length + 1}`, chapterId: payload.chapterId,
      author: payload.author ?? "", quote: payload.quote ?? "", body: payload.body,
      status: "open" as const, createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(),
    }];
    return notesDocument();
  },
  updateReviewNote: async (_p: string, noteId: string, payload: { status?: "open" | "resolved" }) => {
    previewNotes = previewNotes.map((note) => note.id === noteId
      ? { ...note, status: payload.status ?? note.status, updatedAt: new Date().toISOString() } : note);
    return notesDocument();
  },
  deleteReviewNote: async (_p: string, noteId: string) => {
    previewNotes = previewNotes.filter((note) => note.id !== noteId);
    return notesDocument();
  },
  getChapter: async (_p: string, id: string): Promise<ChapterRecord> => {
    const metadata = chapters.find((item) => item.id === id) ?? chapters[0];
    return { id: metadata.id, title: metadata.title, volume: metadata.volume, body,
      relativePath: `05-正文/${metadata.volume}/${metadata.title}.md`,
      fileHash: "a".repeat(64), metadata };
  },
  recoveryCandidates: async () => [],
  appendEdit: async () => ({ seq: 1, requestHash: "r1", resultSeq: 1, checksum: "c1", editorRevision: 1 }),
  saveChapter: async () => ({ fileHash: "a".repeat(64), contentHash: "h1", lastAppliedSeq: 1 }),
  adoptRecovery: async () => ({ fileHash: "a".repeat(64), contentHash: "h1", lastAppliedSeq: 1 }),
  listSnapshots: async () => snaps,
  createSnapshot: async () => snaps[0],
  rollbackSnapshot: async () => ({ fileHash: "a".repeat(64), contentHash: "h1", lastAppliedSeq: 1 }),
  listCandidates: async (_p: string, chapterId: string) => chapterId === "c-5" ? [previewCandidate] : [],
  createCandidate: async (_p: string, chapterId: string, payload: { title?: string; text: string }) => ({
    candidate: { ...previewCandidate.candidate, candidateId: `cand-${"2".repeat(32)}`, chapterId,
      title: payload.title ?? "", text: payload.text, createdAt: new Date().toISOString(), updatedAt: new Date().toISOString() },
    stale: false,
  }),
  adoptCandidate: async (_p: string, _c: string, candidateId: string, mode: "replace" | "append") => ({
    candidate: { ...previewCandidate.candidate, candidateId, status: "adopted" as const,
      adoption: { mode, adoptedAt: new Date().toISOString(), snapshotId: `snapshot-${"3".repeat(32)}`,
        beforeFileHash: "a".repeat(64), afterFileHash: "b".repeat(64),
        beforeBodyHash: "c".repeat(64), afterBodyHash: "d".repeat(64) } },
    snapshotId: `snapshot-${"3".repeat(32)}`, fileHash: "b".repeat(64), contentHash: "h1",
  }),
  dismissCandidate: async (_p: string, _c: string, candidateId: string) => ({
    candidate: { ...previewCandidate.candidate, candidateId, status: "dismissed" as const }, stale: false,
  }),
  rollbackCandidate: async (_p: string, _c: string, candidateId: string) => ({
    candidate: { ...previewCandidate.candidate, candidateId, status: "rolled_back" as const,
      rolledBackAt: new Date().toISOString() },
    fileHash: "a".repeat(64), contentHash: "h1",
  }),
  issueGrant: async () => ({ token: "preview" }),
  getBackupStatus: async () => ({
    lastSuccessAt: "2026-12-14T05:05:00Z", lastBackupId: `backup-${"1".repeat(32)}`,
    lastKind: "full" as const, lastTarget: "D:/备份/霜落长河",
    targets: ["D:/备份/霜落长河"], faultDomain: "independent-disk" as const,
    independentFaultDomain: true, rpoVerified: true,
  }),
  createBackup: async (_p: string, target: string) => ({
    backupId: `backup-${"2".repeat(32)}`, baseBackupId: null, projectId: "preview",
    kind: "full" as const, timestamp: new Date().toISOString(), target,
    manifestPath: `${target}/backup-manifest.json`, fileCount: 12,
    faultDomain: "independent-disk" as const, independentFaultDomain: true, rpoVerified: true,
  }),
  listBackups: async () => [],
  exportChapters: async (_p: string, chapterIds: string[], destination: string) => ({
    path: destination, fileHash: "a".repeat(64), wordCount: 0, chapterIds,
  }),
  listMaterials: async () => [
    { id: "m-1", title: "霜落的来历", path: "08-素材/files/m-1.md", tags: [],
      contentHash: "h1", updatedAt: "2026-12-14T02:00:00Z" },
    { id: "m-2", title: "青冥宗人物关系", path: "08-素材/files/m-2.md", tags: [],
      contentHash: "h2", updatedAt: "2026-12-14T02:00:00Z" },
  ],
  getMaterial: async (_p: string, id: string) => ({
    id, title: id === "m-1" ? "霜落的来历" : "青冥宗人物关系",
    path: `08-素材/files/${id}.md`, tags: [], contentHash: "h1",
    updatedAt: "2026-12-14T02:00:00Z", body: "黑市所得，剑脊有旧痕。", fileHash: "a".repeat(64),
  }),
  createMaterial: async () => ({
    material: { id: "m-3", title: "新素材", path: "08-素材/files/m-3.md", tags: [],
      contentHash: "h3", updatedAt: "2026-12-14T02:00:00Z", body: "", fileHash: "a".repeat(64) },
    indexUpdated: true,
  }),
  updateMaterial: async () => ({
    material: { id: "m-1", title: "霜落的来历", path: "08-素材/files/m-1.md", tags: [],
      contentHash: "h1", updatedAt: "2026-12-14T02:00:00Z", body: "", fileHash: "a".repeat(64) },
    indexUpdated: true,
  }),
  deleteMaterial: async () => ({ indexUpdated: true }),
  search: async () => [
    { kind: "chapter" as const, resourceId: "c-1", title: "雪落青冥", volume: "卷一 · 出鞘",
      snippet: "霜落剑出鞘时，天边正落着第三场雪。李寒山没有再回头。", score: 1, contentHash: "h1" },
    { kind: "chapter" as const, resourceId: "c-4", title: "剑名霜落", volume: "卷一 · 出鞘",
      snippet: "他把霜雪剑横在膝上，指尖抚过剑脊上那道旧痕。", score: 1, contentHash: "h2" },
    { kind: "material" as const, resourceId: "m-1", title: "霜落的来历", volume: null,
      snippet: "黑市所得，剑脊有旧痕。", score: 1, contentHash: "h3" },
  ],
  rebuildSearchIndex: async () => ({ documentCount: 10 }),
  checkConsistency: async () => ({
    chapterId: null, sourceHashes: { "c-1": "h1" },
    generatedAt: new Date().toISOString(), mode: "rules" as const, checkedChapterCount: 8,
    readiness: {
      ready: true, missing: [],
      inputs: [
        { key: "settings" as const, label: "设定圣经", count: 6, ready: true },
        { key: "cards" as const, label: "章卡", count: 8, ready: true },
        { key: "foreshadows" as const, label: "伏笔", count: 3, ready: true },
        { key: "summaries" as const, label: "摘要", count: 8, ready: true },
      ],
    },
    issues: [
      { severity: "warning" as const, code: "SUMMARY_STALE", message: "章摘要与当前正文哈希不一致",
        chapterId: "c-5", entityId: "s-3", quote: "" },
    ],
  }),
  createChapter: async () => ({ id: "c-9", metadata: chapters[0] }),
  renameChapter: async () => ({ id: "c-1", metadata: chapters[0] }),
  deleteChapter: async () => undefined,
  getBible: async () => ({
    entries: [
      { id: "s-1", type: "character" as const, name: "李寒山", aliases: ["寒山"],
        fields: { 身份: "青冥宗弃徒", 佩剑: "霜雪剑" }, refs: [], body: "青冥宗大弟子，三月初三后携霜雪剑下山。" },
      { id: "s-2", type: "worldview" as const, name: "青冥宗", aliases: [], fields: {}, refs: [], body: "北地第一剑宗，钟声传遍整座山。" },
      { id: "s-3", type: "rule" as const, name: "霜雪剑", aliases: [], fields: {}, refs: [], body: "剑脊有旧痕，遇雪则鸣。" },
    ],
    sourceHash: "bible-preview",
  }),
  getWritingStats: async () => ({
    totalWords: 9180, chapterCount: 8, finishedCount: 2, draftCount: 6,
    targetWords: 200000, dailyGoalWords: 2500, todayWords: 1380, weekWords: 6420,
    streakDays: 3, progressPercent: 4,
    days: [{ date: "2026-12-14", words: 1380, netWords: 1380, writes: 3 }],
  }),
  getStyleProfile: async () => ({
    document: {
      samples: {
        "st-111111111111": {
          sampleId: "st-111111111111", label: "雨夜对白", text: "「你走。」他说。她没有回头，雪落了一肩。",
          sourceChapterId: "c-1", wordCount: 18, textHash: "h-st", createdAt: "2026-12-14T02:00:00Z",
        },
      },
      banned: {
        "bt-222222222222": {
          termId: "bt-222222222222", term: "突然", note: "出场太偷懒", createdAt: "2026-12-14T02:00:00Z",
        },
      },
      targets: { avgSentenceChars: null, dialogueRatio: null },
      updatedAt: "2026-12-14T02:00:00Z",
    },
    parameters: {
      sampleCount: 1, totalSampleWords: 18, avgSentenceChars: 9, medianSentenceChars: 9,
      dialogueRatio: 0.3, avgParagraphChars: 18, exclamationPer1k: 0, ellipsisPer1k: 0,
      sourceHash: "e".repeat(64),
    },
    readiness: {
      level: "insufficient", ready: false, sampleCount: 1, corpusWords: 9700,
      minSamples: 10, minCorpusWords: 200000, missing: ["风格样本", "真实正文"],
      note: "依据不足，参数仅供参考，暂不建议据此生成草稿。",
    },
    corpusWords: 9700, corpusChapters: 8,
  }),
  createStyleSample: async () => ({ document: {}, parameters: {}, readiness: {} }) as never,
  deleteStyleSample: async () => ({ document: {}, parameters: {}, readiness: {} }) as never,
  createBannedTerm: async () => ({ document: {}, parameters: {}, readiness: {} }) as never,
  deleteBannedTerm: async () => ({ document: {}, parameters: {}, readiness: {} }) as never,
  updateStyleTargets: async () => ({ document: {}, parameters: {}, readiness: {} }) as never,
  filterStyleText: async (_p: string, text: string) => ({
    textLength: text.length,
    hitCount: text.includes("突然") ? 1 : 0,
    hits: text.includes("突然") ? [{ termId: "bt-222222222222", term: "突然", start: text.indexOf("突然"), end: text.indexOf("突然") + 2, excerpt: text.slice(0, 12) }] : [],
  }),
  getModelConfig: async () => ({
    provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
    keyConfigured: false, keyLabel: "",
    stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
  }),
  saveModelConfig: async (payload: { provider: string; baseUrl: string; model: string; apiKey?: string }) => ({
    provider: payload.provider, baseUrl: payload.baseUrl, model: payload.model,
    keyConfigured: Boolean(payload.apiKey), keyLabel: payload.apiKey ? "已配置（末尾 ****）" : "",
    stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
  }),
  checkModelConnection: async () => ({ ok: false, latencyMs: 0, model: "", code: "E_LLM_NO_KEY", message: "预览模式未配置密钥" }),
  getDraftContextPreview: async () => ({
    blocks: [
      { key: "task", label: "本章任务", text: "雨夜，林岚抵达雾都，寻找失散的同伴。", chars: 20 },
      { key: "characters", label: "出场人物", text: "林岚、店小二", chars: 6 },
    ],
    totalChars: 26, estimatedPromptTokens: 26, containsManuscript: false, styleSourceHash: "e".repeat(64),
  }),
  generateDraft: async () => ({
    candidateId: "cand-demo", chapterId: "c-1",
    text: "雨还在下。林岚收起伞，踏进客栈，目光扫过角落里那个熟悉的身影。",
    filteredHits: [], latencyMs: 820, model: "deepseek-chat", totalTokens: 96,
    estimatedCostCny: 0.0002,
    contextPreview: { blocks: [], totalChars: 26, estimatedPromptTokens: 26, containsManuscript: false, styleSourceHash: "e".repeat(64) },
    readinessLevel: "insufficient", note: "依据不足，参数仅供参考，暂不建议据此生成草稿。",
  }),
  getContinueContextPreview: async () => ({
    blocks: [
      { key: "task", label: "本章任务", text: "雨夜，林岚抵达雾都，寻找失散的同伴。", chars: 20 },
      { key: "characters", label: "出场人物", text: "林岚、店小二", chars: 6 },
      { key: "manuscript_tail", label: "本章已写（结尾节选）", text: "林岚停在客栈门口，抬手推了推门。", chars: 16 },
    ],
    totalChars: 42, estimatedPromptTokens: 42, containsManuscript: true, styleSourceHash: "e".repeat(64),
  }),
  generateContinue: async () => ({
    candidateId: "cand-continue-demo", chapterId: "c-1",
    text: "门吱呀一声开了，一股潮湿的药香扑面而来。",
    filteredHits: [], latencyMs: 760, model: "deepseek-chat", totalTokens: 88,
    estimatedCostCny: 0.0002,
    contextPreview: {
      blocks: [{ key: "manuscript_tail", label: "本章已写（结尾节选）", text: "林岚停在客栈门口，抬手推了推门。", chars: 16 }],
      totalChars: 42, estimatedPromptTokens: 42, containsManuscript: true, styleSourceHash: "e".repeat(64),
    },
    readinessLevel: "insufficient", note: "依据不足，参数仅供参考。 采纳时选「追加到末尾」即可把续写接在正文结尾；采纳前正文不变。",
    tailCharsSent: 16,
  }),
  getReviewContextPreview: async () => ({
    blocks: [
      { key: "task", label: "本章任务", text: "雨夜，林岚抵达雾都，寻找失散的同伴。", chars: 20 },
      { key: "settings", label: "相关设定", text: "人物·林岚：雾都剑客，左臂有旧伤", chars: 16 },
      { key: "manuscript_body", label: "本章正文（待审查）", text: "林岚推门而入。窗外雨声很大。", chars: 14 },
    ],
    totalChars: 50, estimatedPromptTokens: 50, containsManuscript: true, styleSourceHash: "",
  }),
  generateReview: async () => ({
    chapterId: "c-1",
    findings: [
      { category: "设定冲突", excerpt: "左臂有旧伤", reason: "上一段写他双手举剑，与旧伤设定可能冲突。", suggestion: "核对受伤时间线", source: "林岚" },
      { category: "前后衔接", excerpt: "窗外雨声很大。", reason: "前文写雨已停，此处景象略有断裂。", suggestion: "补一句天气转雨", source: "" },
    ],
    citedEntries: ["林岚"], latencyMs: 980, model: "deepseek-chat", totalTokens: 132,
    estimatedCostCny: 0.0003,
    contextPreview: {
      blocks: [{ key: "manuscript_body", label: "本章正文（待审查）", text: "林岚推门而入。窗外雨声很大。", chars: 14 }],
      totalChars: 50, estimatedPromptTokens: 50, containsManuscript: true, styleSourceHash: "",
    },
    note: "本地设定与章卡较少，审查主要基于正文本身，结论请以原文核对为准。",
  }),
  getCostLedger: async () => ({
    totals: {
      calls: 3, failedCalls: 0, promptTokens: 360, completionTokens: 120,
      totalTokens: 480, estimatedCostCny: 0.0006, lastErrorCode: "",
      byOperation: {
        draft: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0002 },
        outline: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0002 },
        deflavor: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0002 },
      },
    },
    entries: [
      { entryId: "ce-111111111111", timestamp: "2026-12-17T02:00:00Z", operation: "deflavor",
        chapterId: "c-1", model: "deepseek-chat", ok: true, errorCode: "", promptTokens: 120,
        completionTokens: 40, totalTokens: 160, estimatedCostCny: 0.0002, latencyMs: 880,
        usageReported: true, attempts: 1 },
      { entryId: "ce-222222222222", timestamp: "2026-12-17T01:50:00Z", operation: "outline",
        chapterId: "c-1", model: "deepseek-chat", ok: true, errorCode: "", promptTokens: 120,
        completionTokens: 40, totalTokens: 160, estimatedCostCny: 0.0002, latencyMs: 760,
        usageReported: true, attempts: 1 },
    ],
    droppedEntries: 0, maxEntries: 200, updatedAt: "2026-12-17T02:00:00Z",
    budget: {
      dailyLimitCny: null, monthlyLimitCny: 50, todayCostCny: 0.0006, monthCostCny: 0.0006,
      dailyRatio: null, monthlyRatio: 0.000012, level: "ok", warningRatio: 0.8, message: "",
    },
  }),
  saveCostBudget: async (
    _projectId: string,
    payload: { dailyLimitCny: number | null; monthlyLimitCny: number | null },
  ) => ({
    totals: {
      calls: 3, failedCalls: 0, promptTokens: 360, completionTokens: 120,
      totalTokens: 480, estimatedCostCny: 0.0006, lastErrorCode: "", byOperation: {},
    },
    entries: [],
    droppedEntries: 0, maxEntries: 200, updatedAt: "2026-12-17T02:00:00Z",
    budget: {
      dailyLimitCny: payload.dailyLimitCny, monthlyLimitCny: payload.monthlyLimitCny,
      todayCostCny: 0.0006, monthCostCny: 0.0006, dailyRatio: null, monthlyRatio: null,
      level: payload.dailyLimitCny == null && payload.monthlyLimitCny == null ? "unconfigured" : "ok",
      warningRatio: 0.8, message: "",
    },
  }),
  getOutlineAiContextPreview: async () => ({
    blocks: [
      { key: "task", label: "本章任务", text: "雨夜，林岚抵达雾都，寻找失散的同伴。", chars: 20 },
      { key: "characters", label: "出场人物", text: "林岚、店小二", chars: 6 },
      { key: "summaries", label: "前文摘要", text: "上一章：她带着旧剑离山。", chars: 13 },
    ],
    totalChars: 39, estimatedPromptTokens: 39, containsManuscript: false, styleSourceHash: "",
  }),
  generateOutlineAi: async () => ({
    chapterId: "c-1",
    scenes: [
      { index: 1, title: "客栈门前", purpose: "交代抵达与窘境", beats: ["雨夜敲门", "掌柜打量旧剑"],
        conflict: "房钱不够", turn: "二楼有人喊出他的名字" },
      { index: 2, title: "旧识重逢", purpose: "引出旧案线索", beats: ["上楼见故人", "对质三年前旧事"],
        conflict: "彼此隐瞒", turn: "故人递来半枚玉佩" },
    ],
    latencyMs: 760, model: "deepseek-chat", totalTokens: 160, estimatedCostCny: 0.0002,
    contextPreview: { blocks: [], totalChars: 39, estimatedPromptTokens: 39, containsManuscript: false, styleSourceHash: "" },
    note: "细纲只作写作参考，不会改动正文或章卡。",
  }),
  getDeflavorContextPreview: async () => ({
    blocks: [
      { key: "task", label: "本章任务", text: "雨夜，林岚抵达雾都，寻找失散的同伴。", chars: 20 },
      { key: "manuscript_body", label: "本章正文（待去味）", text: "他缓缓地抽出了长剑，仿佛一切都静止了。", chars: 20 },
      { key: "style_params", label: "风格参数（参考）", text: "平均句长≈9字；对话占比≈30%。", chars: 18 },
    ],
    totalChars: 58, estimatedPromptTokens: 58, containsManuscript: true, styleSourceHash: "e".repeat(64),
  }),
  generateDeflavor: async () => ({
    candidateId: "cand-deflavor-demo", chapterId: "c-1",
    text: "他抽出长剑，剑身映着雪光。屋里静了一瞬。",
    filteredHits: [], latencyMs: 880, model: "deepseek-chat", totalTokens: 160,
    estimatedCostCny: 0.0002,
    contextPreview: {
      blocks: [{ key: "manuscript_body", label: "本章正文（待去味）", text: "他缓缓地抽出了长剑，仿佛一切都静止了。", chars: 20 }],
      totalChars: 58, estimatedPromptTokens: 58, containsManuscript: true, styleSourceHash: "e".repeat(64),
    },
    note: "去味改写已存入「候选」面板；采纳时选「替换正文」应用到正文，采纳前正文不变，采纳后可回滚。",
    originalChars: 20, rewrittenChars: 20,
  }),
  // P1-4：备忘录多份接口（左栏资料槽打开时加载）。
  getMemos: async () => ({
    items: [{ id: "memo-default", title: "默认备忘录", content: "角色出手要过账本；第三章埋玉佩伏笔。", updatedAt: "" }],
    sourceHash: "memo-preview-hash",
  }),
  getMemo: async () => ({ content: "角色出手要过账本；第三章埋玉佩伏笔。", sourceHash: "memo-preview-hash" }),
  updateMemo: async (_projectId: string, content: string) => ({ content, sourceHash: "memo-preview-hash-2" }),
  updateMemoItem: async (_projectId: string, _id: string,
    item: { title: string; content: string; sourceHash: string | null }) =>
    ({ id: _id, title: item.title, content: item.content, updatedAt: "" }),
  createMemo: async (_projectId: string, item: { title: string; content: string }) =>
    ({ id: `memo-${Date.now()}`, ...item, updatedAt: "" }),
  deleteMemo: async () => ({
    items: [{ id: "memo-default", title: "默认备忘录", content: "", updatedAt: "" }],
    sourceHash: "memo-preview-hash",
  }),
  getOutline: async () => ({
    volumes: [
      { title: "卷一 · 出鞘", summary: "少年携剑出山，霜落城初遇。",
        chapters: [
          { title: "雪落青冥", summary: "雪夜出鞘，师门旧事初露。" },
          { title: "弃徒", summary: "被逐出山门的第一夜。" },
          { title: "玉佩里的温度", summary: "玉佩异动，女二身份存疑。" },
        ] },
      { title: "卷二 · 归鞘", summary: "旧账揭开，钟断三声。",
        chapters: [
          { title: "钟断三声", summary: "山门钟楼三声断响。" },
          { title: "山门旧账", summary: "掌门与弃徒的对峙。" },
        ] },
    ],
  }),
  getMemory: async () => memoryView,
  updateMemorySettings: async (_projectId: string, autoExtract: boolean) => ({ ...memoryView, autoExtract }),
  getMemoryExtractionPreview: async () => ({
    blocks: [
      { key: "task", label: "抽取范围", text: "第 1 章《雪落青冥》", chars: 13 },
      { key: "characters", label: "已知角色", text: "林岚、苏晚", chars: 5 },
      { key: "foreshadows", label: "未回收伏笔", text: "- fs-1｜物品｜青铜钥匙", chars: 18 },
      { key: "manuscript_body", label: "本章正文（用于抽取记忆）", text: "林岚握住青铜钥匙，左臂旧伤隐隐作痛。", chars: 19 },
    ],
    totalChars: 55, estimatedPromptTokens: 55, containsManuscript: true, styleSourceHash: "",
  }),
  extractMemory: async (_projectId: string, chapterId: string) => ({
    chapterId, added: 1, replaced: 0, skipped: 0, items: [memoryPending], model: "deepseek-chat",
    totalTokens: 420, estimatedCostCny: 0.0006, latencyMs: 720,
    contextPreview: null, note: "抽取结果仅进入待确认账本，尚未写入设定与伏笔。",
  }),
  confirmMemoryItem: async (_projectId: string, itemId: string) => ({
    item: { ...memoryPending, itemId, status: "confirmed" as const },
    adoptedId: "ch-1", bibleSourceHash: "a".repeat(64), foreshadowId: "",
    note: "已入典：人物「林岚」的当前状态已更新。",
  }),
  dismissMemoryItem: async (_projectId: string, itemId: string) => ({
    ...memoryPending, itemId, status: "dismissed" as const,
  }),
  recallMemory: async (_projectId: string, payload: { query: string }) => ({
    query: payload.query, mode: "hybrid" as const, searched: 2,
    hits: [{
      kind: "memory", resourceId: memoryConfirmed.itemId, title: "人物状态·林岚",
      text: "林岚：左臂旧伤复发，持有青铜钥匙。", score: 0.912, lexicalScore: 0.824, vectorScore: 1,
    }],
  }),
  getCloudSyncStatus: async () => ({
    directory: "D:/云同步/拾墨", configured: true,
    lastSyncAt: "2026-12-14T06:00:00Z", lastBackupId: `backup-${"1".repeat(32)}`,
    lastAction: "push" as const, remoteBackups: [], latestRemoteAt: "2026-12-14T06:00:00Z",
  }),
  configureCloudSync: async (_projectId: string, directory: string) => ({
    directory, configured: true, lastSyncAt: null, lastBackupId: null,
    lastAction: null, remoteBackups: [], latestRemoteAt: null,
  }),
  pushCloudSync: async () => ({
    backupId: `backup-${"2".repeat(32)}`, baseBackupId: null, projectId: "preview",
    kind: "full" as const, timestamp: new Date().toISOString(), target: "D:/云同步/拾墨",
    manifestPath: "manifest.json", fileCount: 12,
    faultDomain: "independent-disk" as const, independentFaultDomain: true, rpoVerified: true,
  }),
  pullCloudSync: async (_projectId: string, destination: string) => ({
    projectId: "preview-restored", backupId: `backup-${"1".repeat(32)}`, destination,
    fileCount: 12, totalBytes: 1024, verified: true,
  }),
  getSyncStatus: async () => ({
    configured: true, directory: "D:/云同步/拾墨", deviceId: "device-preview",
    deviceName: "预览电脑", lastSyncAt: "2026-12-14T06:00:00Z",
    lastResult: { pushed: 0, pulled: 0, merged: 0, inSync: 7, conflicts: 1, skipped: 0 },
    localChapters: 8, remoteChapters: 8, openConflicts: [previewSyncConflict],
  }),
  runSync: async (_projectId: string, payload?: { dryRun?: boolean }) => ({
    projectId: "preview", syncedAt: new Date().toISOString(), dryRun: payload?.dryRun ?? false,
    deviceId: "device-preview", deviceName: "预览电脑",
    summary: { pushed: 0, pulled: 0, merged: 0, inSync: 7, conflicts: 1, skipped: 0 },
    chapters: [{
      chapterId: "c-1", title: "雪落青冥", action: "conflict" as const,
      detail: "正文在相同段落被两侧修改；已保留本地与云端两侧冲突副本，等待确认",
      conflictId: previewSyncConflict.conflictId, revision: 2,
    }],
    openConflicts: [previewSyncConflict],
    note: "预演模式：未写入任何本地或云端文件。",
  }),
  resolveSyncConflict: async (
    _projectId: string, conflictId: string, resolution: "keep_local" | "keep_remote",
  ) => ({
    conflict: {
      ...previewSyncConflict, conflictId,
      status: resolution === "keep_local" ? "resolved_local" as const : "resolved_remote" as const,
      resolvedAt: new Date().toISOString(),
      resolutionNote: resolution === "keep_local"
        ? "以本地版本为准，已覆盖云端章节文件；两侧旧版本仍保留在冲突副本中。"
        : "以云端版本为准，已覆盖本地章节；本地旧版本仍保留在冲突副本中。",
    },
    chapter: null, remoteRevision: 2,
    note: resolution === "keep_local"
      ? "以本地版本为准，已覆盖云端章节文件；两侧旧版本仍保留在冲突副本中。"
      : "以云端版本为准，已覆盖本地章节；本地旧版本仍保留在冲突副本中。",
  }),
  getMarketplace: async () => ({ packs: [], installedCount: 0, promptCount: 0, cardCount: 0 }),
  getOnlineMarketplace: async (query = "", tag = "", sort = "hot") => {
    const keyword = query.trim().toLowerCase();
    const packs = [previewOnlinePack].filter((pack) => {
      if (tag && !pack.tags.includes(tag)) return false;
      if (!keyword) return true;
      return `${pack.name}\n${pack.author}\n${pack.description}\n${pack.tags.join(" ")}`
        .toLowerCase().includes(keyword);
    });
    return { packs, total: packs.length, query, tag, sort, available: true, note: "" };
  },
  publishOnlinePack: async (packId: string) => ({
    pack: { ...previewOnlinePack, id: packId, mine: true, official: false, ownerName: "预览作者" },
  }),
  installOnlinePack: async (packId: string) => ({
    packId, name: previewOnlinePack.name, version: previewOnlinePack.version,
    promptsAdded: previewOnlinePack.promptCount, cardsAdded: previewOnlinePack.cardCount,
    installedAt: new Date().toISOString(), downloads: previewOnlinePack.downloads + 1,
    ratingAverage: previewOnlinePack.ratingAverage, ratingCount: previewOnlinePack.ratingCount,
    myRating: previewOnlinePack.myRating, note: "已下载并安装到本地",
  }),
  rateOnlinePack: async (packId: string, stars: number) => ({
    packId, ratingAverage: stars, ratingCount: 1, myRating: stars,
  }),
  unpublishOnlinePack: async (packId: string) => ({ packId }),
  runCheckup: async (_projectId: string, chapterId: string) => ({
    chapterId, chapterTitle: "雪落青冥", wordCount: 2380, sourceHash: "a".repeat(64),
    generatedAt: new Date().toISOString(), verdict: "warn" as const,
    counts: { passCount: 9, warnCount: 2, failCount: 1 },
    items: [
      { code: "S0", name: "单章字数", status: "pass" as const, value: "2380 字", target: "2100–2600 字", advice: "", veto: true },
      { code: "S1", name: "平均句长", status: "warn" as const, value: "26.4 字", target: "15–24 字", advice: "长句偏多，可适当拆短。", veto: false },
      { code: "S3", name: "短句独立成段", status: "fail" as const, value: "3 处", target: "≥7 处", advice: "可让关键动作或转折独立成段。", veto: true },
      { code: "D1", name: "对话占比", status: "pass" as const, value: "35%", target: "30%–45%", advice: "", veto: true },
    ],
    appliedTargets: ["未设置风格档案目标：按默认量化规则体检（字数 2100–2600、句长 15–24、对话占比 30%–45%）"],
    note: "体检为本地确定性规则（不调用模型），结果只作自检提示，不阻止保存与发布；内心戏占比、温度、潜台词、形容词密度等需人工或 AI 审读的条目不在自动体检范围内。",
  }),
} as unknown as WorkbenchApi;

// P2-2：预览里同样支持拆离窗口（/?detached=review …），子窗口渲染只读快照。
const detachedSpec = typeof window === "undefined" ? null : parseDetachedSpec(window.location.search);

ReactDOM.createRoot(document.getElementById("root")!).render(
  detachedSpec
    ? <DetachedWindow spec={detachedSpec} />
    : <Workbench api={api} project={project} onSelectDirectory={async () => null} />,
);
