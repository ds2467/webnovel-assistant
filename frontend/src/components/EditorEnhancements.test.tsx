import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import { resetTypewriterMirror } from "../editor/typewriter";
import type { ChapterRecord, Project, WritingStats } from "../types";
import { Workbench } from "./Workbench";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const selectDirectory = () => Promise.resolve<string | null>(null);

const BODY = "沈砚走进雾都。\n\n阿砚抬头看雾。";

function chapterRecord(body: string, wordCount: number): ChapterRecord {
  return {
    id: "c-1", title: "雨夜", volume: "卷一", body, relativePath: "05-正文/卷一/雨夜.md",
    fileHash: "a".repeat(64),
    metadata: {
      id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount,
      status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
    },
  };
}

const stats: WritingStats = {
  totalWords: 12000, chapterCount: 3, finishedCount: 1, draftCount: 2,
  targetWords: 100000, dailyGoalWords: 2500, todayWords: 1380, weekWords: 6000,
  streakDays: 2, progressPercent: 12,
  days: [{ date: "2026-01-01", words: 1380, netWords: 1380, writes: 3 }],
};

function fakeApi(body = BODY, overrides: Record<string, unknown> = {}): WorkbenchApi {
  const record = chapterRecord(body, 12);
  return {
    listChapters: vi.fn().mockResolvedValue([record.metadata]),
    getChapter: vi.fn().mockResolvedValue(record),
    recoveryCandidates: vi.fn().mockResolvedValue([]),
    appendEdit: vi.fn(),
    saveChapter: vi.fn(),
    adoptRecovery: vi.fn(),
    listSnapshots: vi.fn().mockResolvedValue([]), createSnapshot: vi.fn(), rollbackSnapshot: vi.fn(),
    listCandidates: vi.fn().mockResolvedValue([]), createCandidate: vi.fn(),
    adoptCandidate: vi.fn(), dismissCandidate: vi.fn(), rollbackCandidate: vi.fn(),
    issueGrant: vi.fn(), listMaterials: vi.fn().mockResolvedValue([]),
    getModelConfig: vi.fn().mockResolvedValue({
      provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
      keyConfigured: false, keyLabel: "",
      stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
    }),
    getDraftContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "a".repeat(64),
    }),
    getContinueContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "a".repeat(64),
    }),
    getReviewContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "",
    }),
    getOutlineAiContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "",
    }),
    getDeflavorContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "",
    }),
    getBackupStatus: vi.fn().mockResolvedValue({
      lastSuccessAt: null, lastBackupId: null, lastKind: null, lastTarget: null,
      targets: [], faultDomain: null, independentFaultDomain: false, rpoVerified: false,
    }),
    getMemo: vi.fn().mockResolvedValue({ content: "", sourceHash: "" }),
    updateMemo: vi.fn(),
    getMemos: vi.fn().mockResolvedValue({
      items: [{ id: "memo-default", title: "默认备忘录", content: "", updatedAt: "" }],
      sourceHash: "",
    }),
    createMemo: vi.fn(), updateMemoItem: vi.fn(), deleteMemo: vi.fn(),
    getBible: vi.fn().mockResolvedValue({
      entries: [
        { id: "s-1", type: "character", name: "沈砚", aliases: ["阿砚"],
          fields: { 身份: "捕快" }, refs: [], body: "冷静的捕快" },
        { id: "s-2", type: "worldview", name: "雾都", aliases: [], fields: {}, refs: [], body: "终年多雾" },
      ],
      sourceHash: "bible-hash",
    }),
    getDerivatives: vi.fn().mockResolvedValue([]),
    getHealth: vi.fn().mockResolvedValue({ issues: [] }),
    getEmergence: vi.fn().mockResolvedValue({
      revision: 1, characters: [], ledger: [], pendingPreview: null, adoptions: [],
      libraryCharacters: [], updatedAt: null,
    }),
    updateEmergenceState: vi.fn(),
    syncEmergenceCharacters: vi.fn(),
    generateEmergencePreview: vi.fn(),
    discardEmergencePreview: vi.fn(),
    adoptEmergencePreview: vi.fn(),
    ...overrides,
  } as unknown as WorkbenchApi;
}

async function renderWorkbench(api: WorkbenchApi, body = BODY) {
  const view = render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
  const textarea = await screen.findByLabelText("章节正文");
  await waitFor(() => expect(textarea).toHaveValue(body));
  return { ...view, textarea };
}

beforeEach(() => {
  window.localStorage.clear();
  resetTypewriterMirror();
});

afterEach(() => {
  window.localStorage.clear();
  resetTypewriterMirror();
});

describe("B5 inline term highlights and hover card", () => {
  it("highlights characters and glossary entries and shows a hover card with a library shortcut", async () => {
    const { container } = await renderWorkbench(fakeApi());
    await waitFor(() => expect(container.querySelectorAll(".editor-term-mark")).toHaveLength(3));
    const marks = Array.from(container.querySelectorAll<HTMLElement>(".editor-term-mark"));
    expect(marks.map((mark) => mark.textContent)).toEqual(["沈砚", "雾都", "阿砚"]);
    expect(marks[0]).toHaveClass("is-character");
    expect(marks[1]).toHaveClass("is-glossary");
    expect(marks[0]).toHaveAttribute("data-start", "0");
    expect(marks[0]).toHaveAttribute("data-end", "2");

    fireEvent.mouseOver(marks[0]);
    const card = await screen.findByRole("tooltip", { name: "设定浮卡" });
    expect(within(card).getByText("沈砚")).toBeInTheDocument();
    expect(within(card).getByText("人物")).toBeInTheDocument();
    expect(within(card).getByText("别名：阿砚")).toBeInTheDocument();
    expect(within(card).getByText("冷静的捕快")).toBeInTheDocument();

    // Clicking a mark moves the caret to its start without rewriting the text.
    const textarea = screen.getByLabelText("章节正文") as HTMLTextAreaElement;
    fireEvent.click(marks[0]);
    expect(textarea.selectionStart).toBe(0);

    await userEvent.click(within(card).getByRole("button", { name: "打开角色库" }));
    // P1-4：跳转角色库默认停靠左栏资料槽，不再弹窗遮挡正文。
    expect(await screen.findByRole("region", { name: "角色库" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "角色库" })).not.toBeInTheDocument();
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("toggles inline highlights from the toolbar and Ctrl+Shift+H, persisting the choice", async () => {
    const { container } = await renderWorkbench(fakeApi());
    await waitFor(() => expect(container.querySelectorAll(".editor-term-mark")).toHaveLength(3));
    const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
    const toggle = within(toolbar).getByRole("button", { name: "行内高亮" });
    expect(toggle).toHaveClass("is-active");

    await userEvent.click(toggle);
    await waitFor(() => expect(container.querySelectorAll(".editor-term-mark")).toHaveLength(0));
    expect(toggle).not.toHaveClass("is-active");
    expect(window.localStorage.getItem("shimo:editor-enhance")).toContain('"highlight":false');

    fireEvent.keyDown(window, { key: "H", ctrlKey: true, shiftKey: true });
    await waitFor(() => expect(container.querySelectorAll(".editor-term-mark")).toHaveLength(3));
    expect(toggle).toHaveClass("is-active");
  });
});

describe("B5 Markdown live preview", () => {
  it("renders a split preview that updates while the textarea keeps raw plain text", async () => {
    const markdown = "# 雨夜\n\n沈砚**走进**雾都。\n- 线索一\n- 线索二";
    const { textarea } = await renderWorkbench(fakeApi(markdown), markdown);
    const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
    await userEvent.click(within(toolbar).getByRole("button", { name: "Markdown 预览" }));

    const pane = screen.getByRole("complementary", { name: "Markdown 即时预览" });
    expect(pane).toHaveTextContent("存储仍为纯文本");
    const preview = within(pane).getByRole("document", { name: "Markdown 预览内容" });
    expect(within(preview).getByRole("heading", { name: "雨夜" })).toBeInTheDocument();
    expect(within(preview).getByText("走进").tagName).toBe("STRONG");
    expect(within(preview).getAllByRole("listitem").map((item) => item.textContent))
      .toEqual(["线索一", "线索二"]);
    expect(textarea).toHaveValue(markdown);

    fireEvent.change(textarea, { target: { value: "# 新标题\n\n内容 **加粗**" } });
    await waitFor(() => expect(within(preview).getByRole("heading", { name: "新标题" })).toBeInTheDocument());
    expect(within(preview).getByText("加粗").tagName).toBe("STRONG");
    expect(textarea).toHaveValue("# 新标题\n\n内容 **加粗**");

    await userEvent.click(within(pane).getByRole("button", { name: "关闭 Markdown 预览" }));
    expect(screen.queryByRole("complementary", { name: "Markdown 即时预览" })).not.toBeInTheDocument();
  });
});

describe("B5 word target HUD", () => {
  it("shows live chapter words plus daily goal progress and whole-book progress once HUD is turned on", async () => {
    const api = fakeApi(BODY, { getWritingStats: vi.fn().mockResolvedValue(stats) });
    const { textarea } = await renderWorkbench(api);
    // P0-2：字数/目标/全书进度已并入底部状态栏，浮层默认关闭，可从工具栏手动打开。
    expect(screen.queryByRole("complementary", { name: "字数目标 HUD" })).not.toBeInTheDocument();
    const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
    await userEvent.click(within(toolbar).getByRole("button", { name: "字数 HUD" }));
    const hud = await screen.findByRole("complementary", { name: "字数目标 HUD" });
    expect(within(hud).getByText("12")).toBeInTheDocument();
    await waitFor(() => expect(within(hud).getByText("1,380")).toBeInTheDocument());
    expect(hud).toHaveTextContent("/ 2,500 字");
    expect(within(hud).getByText("55%")).toBeInTheDocument();
    expect(within(hud).getByRole("progressbar", { name: "日更目标进度" })).toHaveAttribute("aria-valuenow", "55");
    expect(within(hud).getByText("12,000")).toBeInTheDocument();
    expect(hud).toHaveTextContent("/ 100,000 字");
    expect(within(hud).getByText("12%")).toBeInTheDocument();

    fireEvent.change(textarea, { target: { value: `${BODY}又` } });
    await waitFor(() => expect(within(hud).getByText("13")).toBeInTheDocument());
    expect(within(hud).getByText("保存后同步")).toBeInTheDocument();

    await userEvent.click(within(hud).getByRole("button", { name: "写作统计" }));
    const dialog = await screen.findByRole("dialog", { name: "写作统计" });
    await userEvent.click(within(dialog).getAllByRole("button", { name: "关闭" })[0]);

    // 浮层自带关闭按钮：关闭后字数与进度仍可在底部状态栏查看。
    await userEvent.click(screen.getByRole("button", { name: "关闭字数 HUD" }));
    expect(screen.queryByRole("complementary", { name: "字数目标 HUD" })).not.toBeInTheDocument();
    expect(window.localStorage.getItem("shimo:editor-enhance")).toContain('"wordHud":false');
  });

  it("keeps the HUD off by default, still shows live chapter words without stats, and honors the toolbar toggle", async () => {
    const { container } = await renderWorkbench(fakeApi());
    expect(screen.queryByRole("complementary", { name: "字数目标 HUD" })).not.toBeInTheDocument();
    expect(container.querySelector(".editor-word-hud")).toBeNull();

    const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
    await userEvent.click(within(toolbar).getByRole("button", { name: "字数 HUD" }));
    const hud = await screen.findByRole("complementary", { name: "字数目标 HUD" });
    expect(within(hud).getByText("12")).toBeInTheDocument();
    expect(within(hud).queryByText("今日")).not.toBeInTheDocument();
    expect(window.localStorage.getItem("shimo:editor-enhance")).toContain('"wordHud":true');

    await userEvent.click(within(toolbar).getByRole("button", { name: "字数 HUD" }));
    expect(screen.queryByRole("complementary", { name: "字数目标 HUD" })).not.toBeInTheDocument();
    expect(window.localStorage.getItem("shimo:editor-enhance")).toContain('"wordHud":false');
    expect(container.querySelector(".editor-word-hud")).toBeNull();
  });
});

describe("B5 paragraph focus and typewriter scrolling", () => {
  it("renders paragraph spans in the mirror only while paragraph focus is enabled", async () => {
    const { container } = await renderWorkbench(fakeApi("第一段\n\n第二段\n第三段", ), "第一段\n\n第二段\n第三段");
    expect(container.querySelector(".editor-mirror")).toBeNull();
    const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
    await userEvent.click(within(toolbar).getByRole("button", { name: "段落聚焦" }));
    expect(container.querySelector(".editor-stage")).toHaveClass("is-paragraph-focus");
    await waitFor(() => expect(container.querySelectorAll(".editor-para")).toHaveLength(3));
    expect(Array.from(container.querySelectorAll(".editor-para")).map((node) => node.textContent))
      .toEqual(["第一段", "第二段", "第三段"]);
    await userEvent.click(within(toolbar).getByRole("button", { name: "段落聚焦" }));
    await waitFor(() => expect(container.querySelector(".editor-mirror")).toBeNull());
    expect(container.querySelector(".editor-stage")).not.toHaveClass("is-paragraph-focus");
  });

  it("scrolls the caret line toward mid-screen when typewriter scrolling is on", async () => {
    const { textarea } = await renderWorkbench(fakeApi());
    const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
    const toggle = within(toolbar).getByRole("button", { name: "打字机滚动" });
    expect(toggle).not.toHaveClass("is-active");
    await userEvent.click(toggle);
    expect(toggle).toHaveClass("is-active");
    expect(window.localStorage.getItem("shimo:focus-settings")).toContain('"typewriter":true');

    const field = textarea as HTMLTextAreaElement;
    Object.defineProperty(field, "clientHeight", { configurable: true, value: 300 });
    Object.defineProperty(field, "scrollHeight", { configurable: true, value: 4000 });
    const long = Array.from({ length: 60 }, (_, index) => `第${index}行`).join("\n");
    fireEvent.change(field, { target: { value: long } });
    await waitFor(() => expect(field).toHaveValue(long));
    field.setSelectionRange(long.length, long.length);
    fireEvent.select(field);
    fireEvent.keyUp(field, { key: "ArrowDown" });
    expect(field.scrollTop).toBeGreaterThan(0);
    const scrolled = field.scrollTop;

    // Turning typewriter off stops recentering on later selections.
    await userEvent.click(toggle);
    field.scrollTop = 0;
    field.setSelectionRange(0, 0);
    fireEvent.select(field);
    fireEvent.keyUp(field, { key: "ArrowUp" });
    expect(field.scrollTop).toBe(0);
    expect(scrolled).toBeGreaterThan(0);
  });
});

describe("B5 keyboard shortcuts and command palette", () => {
  it("toggles preview and HUD via Ctrl+Shift shortcuts and runs the HUD command from the palette", async () => {
    await renderWorkbench(fakeApi());
    expect(screen.queryByRole("complementary", { name: "字数目标 HUD" })).not.toBeInTheDocument();

    fireEvent.keyDown(window, { key: "M", ctrlKey: true, shiftKey: true });
    expect(await screen.findByRole("complementary", { name: "Markdown 即时预览" })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "U", ctrlKey: true, shiftKey: true });
    await waitFor(() => expect(screen.getByRole("complementary", { name: "字数目标 HUD" })).toBeInTheDocument());

    fireEvent.keyDown(window, { key: "U", ctrlKey: true, shiftKey: true });
    await waitFor(() => expect(screen.queryByRole("complementary", { name: "字数目标 HUD" })).not.toBeInTheDocument());

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const palette = await screen.findByRole("dialog", { name: "命令面板" });
    await userEvent.type(within(palette).getByLabelText("搜索命令"), "显示字数 HUD");
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(screen.getByRole("complementary", { name: "字数目标 HUD" })).toBeInTheDocument());
  });
});
