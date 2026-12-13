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
  issueGrant: async () => ({ token: "preview" }),
  listMaterials: async () => [],
  createChapter: async () => ({ id: "c-9", metadata: chapters[0] }),
  renameChapter: async () => ({ id: "c-1", metadata: chapters[0] }),
  deleteChapter: async () => undefined,
} as unknown as WorkbenchApi;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <Workbench api={api} project={project} onSelectDirectory={async () => null} />,
);
