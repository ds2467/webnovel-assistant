/**
 * 开发期布局验收入口：内存假数据渲染真实 Workbench，不需要起后端与 pywebview。
 * `npx vite --port 5199` 后访问 /preview.html。不参与 build（rollup 只打包 workbench.html）。
 */
import ReactDOM from "react-dom/client";
import type { WorkbenchApi } from "./api/client";
import { Workbench } from "./components/Workbench";
import type { ChapterMetadata, ChapterRecord, Project, Snapshot } from "./types";
import "./styles.css";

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

const api = {
  listChapters: async () => chapters,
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
} as unknown as WorkbenchApi;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <Workbench api={api} project={project} onSelectDirectory={async () => null} />,
);
