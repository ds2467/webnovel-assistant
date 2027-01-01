import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, CreativeStudioDraft, OutlineDocument, Project } from "../types";
import { CreativeModule } from "./CreativeModule";

const project: Project = { projectId: "p-1", name: "雾都余烬" };
const chapters: ChapterMetadata[] = [{
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2, status: "草稿",
  lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
}];
const emptyOutline: OutlineDocument = { volumes: [] };
const emptyStudio: CreativeStudioDraft = {
  idea: "", workingTitle: "", synopsis: "", outline: emptyOutline, bibleEntries: [],
};
const studioPreview = {
  blocks: [
    { key: "task", label: "作品现状", text: "模式：独立灵感草稿（不依附任何作品）", chars: 18 },
    { key: "idea", label: "灵感与想法", text: "雾港与停摆怀表", chars: 7 },
  ],
  totalChars: 25, estimatedPromptTokens: 20, containsManuscript: false, styleSourceHash: "",
};

type MockedApi = WorkbenchApi & {
  getCreativeStudio: ReturnType<typeof vi.fn>;
  saveCreativeStudio: ReturnType<typeof vi.fn>;
  previewCreativeStudio: ReturnType<typeof vi.fn>;
  generateCreativeStudio: ReturnType<typeof vi.fn>;
  createPrompt: ReturnType<typeof vi.fn>;
};

function fakeApi(overrides: Record<string, unknown> = {}): MockedApi {
  const api = {
    listChapters: vi.fn().mockResolvedValue(chapters),
    getOutline: vi.fn().mockResolvedValue(emptyOutline),
    updateOutline: vi.fn().mockImplementation(async (_projectId: string, outline: OutlineDocument) => outline),
    listCards: vi.fn().mockResolvedValue([]),
    getBible: vi.fn().mockResolvedValue({ entries: [], sourceHash: "h1" }),
    getDerivatives: vi.fn().mockResolvedValue([]),
    getHealth: vi.fn().mockResolvedValue({ issues: [] }),
    getModelConfig: vi.fn().mockResolvedValue({
      provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
      keyConfigured: false, keyLabel: "",
      stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
    }),
    getOutlineAiContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false, styleSourceHash: "",
    }),
    getCreativeStudio: vi.fn().mockResolvedValue({ ...emptyStudio, updatedAt: null }),
    saveCreativeStudio: vi.fn().mockImplementation(async (draft: CreativeStudioDraft) => ({
      ...draft, updatedAt: "2026-12-19T10:00:00Z",
    })),
    previewCreativeStudio: vi.fn().mockResolvedValue(studioPreview),
    generateCreativeStudio: vi.fn().mockResolvedValue({
      kind: "names", items: [], latencyMs: 10, model: "deepseek-chat",
      totalTokens: 100, estimatedCostCny: 0.001, contextPreview: studioPreview, note: "",
    }),
    createPrompt: vi.fn().mockResolvedValue({ id: "pr-1", title: "x", category: "创意", content: "x", updatedAt: "" }),
    ...overrides,
  };
  return api as unknown as MockedApi;
}

const smartConfig = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "sk-t****",
  stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
};

it("test_创意模块_未打开作品时进入独立灵感模式且全部工具可用", async () => {
  const api = fakeApi();
  render(<CreativeModule api={api} project={null} readOnly={false} onGoWorks={() => {}} />);
  expect(screen.getByRole("heading", { name: "创意" })).toBeInTheDocument();
  expect(screen.getByText(/独立灵感模式：不需要打开作品/)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: /独立灵感草稿/ })).toBeInTheDocument();
  for (const name of [/^大纲/, /^细纲/, /^黄金开篇/, /^金手指/, /^名字生成器/, /^圣经/]) {
    expect(screen.getByRole("button", { name })).toBeEnabled();
  }
  expect(screen.queryByText("后续开放")).not.toBeInTheDocument();
  expect(screen.queryByText(/需先打开作品/)).not.toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("灵感与想法"), "雾港与停摆怀表");
  await userEvent.click(screen.getByRole("button", { name: "保存灵感草稿" }));
  await waitFor(() => expect(api.saveCreativeStudio).toHaveBeenCalledTimes(1));
  expect(api.saveCreativeStudio.mock.calls[0][0]).toMatchObject({ idea: "雾港与停摆怀表" });
  expect(await screen.findByText(/灵感草稿已保存到本机/)).toBeInTheDocument();
});

it("test_创意模块_保存期间继续输入_旧响应不覆盖新草稿", async () => {
  let resolveSave!: (value: CreativeStudioDraft & { updatedAt: string }) => void;
  const pendingSave = new Promise<CreativeStudioDraft & { updatedAt: string }>(
    (resolve) => { resolveSave = resolve; },
  );
  const api = fakeApi({ saveCreativeStudio: vi.fn().mockReturnValue(pendingSave) });
  render(<CreativeModule api={api} project={null} readOnly={false} />);
  await waitFor(() => expect(api.getCreativeStudio).toHaveBeenCalled());
  const idea = await screen.findByLabelText("灵感与想法");
  await userEvent.type(idea, "旧内容");
  await userEvent.click(screen.getByRole("button", { name: "保存灵感草稿" }));

  await userEvent.type(idea, "新内容");
  await act(async () => {
    resolveSave({ ...emptyStudio, idea: "旧内容", updatedAt: "2026-12-19T10:00:00Z" });
    await pendingSave;
  });

  expect(screen.getByLabelText("灵感与想法")).toHaveValue("旧内容新内容");
});

it("test_创意模块_独立灵感下名字生成可查重并存入灵感设定与追加到灵感", async () => {
  const draft: CreativeStudioDraft = {
    ...emptyStudio,
    idea: "雾港与停摆怀表",
    bibleEntries: [{ id: "cr-1", type: "character", name: "陆沉舟", body: "旧角色" }],
  };
  const api = fakeApi({
    getCreativeStudio: vi.fn().mockResolvedValue({ ...draft, updatedAt: null }),
    getModelConfig: vi.fn().mockResolvedValue(smartConfig),
    generateCreativeStudio: vi.fn().mockResolvedValue({
      kind: "names",
      items: [{ text: "陆沉舟", note: "沉稳男主" }, { text: "苏晚照", note: "清冷女主" }],
      latencyMs: 30, model: "deepseek-chat", totalTokens: 200, estimatedCostCny: 0.002,
      contextPreview: studioPreview, note: "名字：独立灵感候选",
    }),
  });
  render(<CreativeModule api={api} project={null} readOnly={false} />);
  await screen.findByRole("heading", { name: /独立灵感草稿/ });
  await userEvent.click(screen.getByRole("button", { name: /^名字生成器/ }));
  expect(screen.getByRole("heading", { level: 1, name: "名字生成器" })).toBeInTheDocument();
  await waitFor(() => expect(api.previewCreativeStudio).toHaveBeenCalled());
  expect(screen.getByText(/只携带灵感草稿中的想法、大纲与设定/)).toBeInTheDocument();

  await userEvent.click(screen.getByLabelText("确认发送灵感草稿用于名字"));
  await userEvent.click(screen.getByRole("button", { name: "生成名字候选" }));
  await waitFor(() => expect(api.generateCreativeStudio).toHaveBeenCalled());
  expect(api.generateCreativeStudio.mock.calls[0][0]).toMatchObject({
    kind: "names", consentSendContext: true, draft: expect.objectContaining({ idea: "雾港与停摆怀表" }),
  });
  expect(await screen.findByText("苏晚照")).toBeInTheDocument();

  const first = screen.getByText("陆沉舟").closest("li")!;
  await userEvent.click(within(first).getByRole("button", { name: "查重" }));
  expect(await within(first).findByText("查重结果：与灵感设定重名 —— 陆沉舟")).toBeInTheDocument();

  await userEvent.click(within(first).getByRole("button", { name: "存入灵感角色" }));
  await waitFor(() => expect(api.saveCreativeStudio).toHaveBeenCalled());
  expect(api.saveCreativeStudio.mock.calls.at(-1)![0].bibleEntries).toHaveLength(2);
  expect(await within(first).findByText("已存入灵感角色设定。")).toBeInTheDocument();

  const second = screen.getByText("苏晚照").closest("li")!;
  await userEvent.click(within(second).getByRole("button", { name: "追加到灵感" }));
  await waitFor(() => expect(api.saveCreativeStudio.mock.calls.at(-1)![0].idea).toContain("【名字候选】苏晚照"));
  expect(await within(second).findByText("已追加到灵感草稿。")).toBeInTheDocument();
});

it("test_创意模块_独立灵感下大纲与圣经可编辑并保存到草稿", async () => {
  const api = fakeApi();
  render(<CreativeModule api={api} project={null} readOnly={false} />);
  await userEvent.click(screen.getByRole("button", { name: /^大纲/ }));
  expect(screen.getByRole("heading", { level: 1, name: "大纲" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "添加卷" }));
  await userEvent.clear(screen.getByLabelText("卷1标题"));
  await userEvent.type(screen.getByLabelText("卷1标题"), "卷一 · 雾港");
  await userEvent.click(screen.getByRole("button", { name: "保存大纲" }));
  await waitFor(() => expect(api.saveCreativeStudio).toHaveBeenCalledTimes(1));
  expect(api.saveCreativeStudio.mock.calls[0][0].outline.volumes[0].title).toBe("卷一 · 雾港");
  expect(await screen.findByText(/灵感草稿的大纲已保存/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: /返回创意/ }));
  await userEvent.click(screen.getByRole("button", { name: /^圣经/ }));
  expect(screen.getByRole("heading", { level: 1, name: "圣经" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("灵感条目名称"), "雾港");
  await userEvent.type(screen.getByLabelText("灵感条目描述"), "终年大雾的蒸汽港口");
  await userEvent.click(screen.getByRole("button", { name: "添加条目" }));
  await userEvent.click(screen.getByRole("button", { name: "保存灵感设定" }));
  await waitFor(() => expect(api.saveCreativeStudio).toHaveBeenCalledTimes(2));
  expect(api.saveCreativeStudio.mock.calls[1][0].bibleEntries[0]).toMatchObject({ name: "雾港", body: "终年大雾的蒸汽港口" });
});

it("test_创意模块_独立灵感下细纲可写入章节纲要", async () => {
  const draft: CreativeStudioDraft = {
    ...emptyStudio,
    idea: "雾港与停摆怀表",
    outline: { volumes: [{
      title: "卷一", summary: "", chapters: [{ title: "停摆", summary: "" }],
    }] },
  };
  const api = fakeApi({
    getCreativeStudio: vi.fn().mockResolvedValue({ ...draft, updatedAt: null }),
    getModelConfig: vi.fn().mockResolvedValue(smartConfig),
    generateCreativeStudio: vi.fn().mockResolvedValue({
      kind: "detailed_outline",
      items: [{ text: "场景1 雨夜捡表：主角发现怀表倒流三息。", note: "强冲突" }],
      latencyMs: 20, model: "deepseek-chat", totalTokens: 300, estimatedCostCny: 0.003,
      contextPreview: studioPreview, note: "细纲：独立灵感候选",
    }),
  });
  render(<CreativeModule api={api} project={null} readOnly={false} />);
  await screen.findByRole("heading", { name: /独立灵感草稿/ });
  await userEvent.click(screen.getByRole("button", { name: /^细纲/ }));
  expect(screen.getByRole("heading", { level: 1, name: "细纲" })).toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText("选择灵感细纲章节")).toHaveValue("0-0"));
  await userEvent.click(screen.getByLabelText("确认发送灵感草稿用于生成细纲"));
  await userEvent.click(screen.getByRole("button", { name: "生成细纲候选" }));
  await waitFor(() => expect(api.generateCreativeStudio).toHaveBeenCalled());
  expect(api.generateCreativeStudio.mock.calls[0][0]).toMatchObject({ kind: "detailed_outline", count: 2 });
  expect(await screen.findByText("场景1 雨夜捡表：主角发现怀表倒流三息。")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "写入该章纲要" }));
  await waitFor(() => expect(api.saveCreativeStudio).toHaveBeenCalled());
  expect(api.saveCreativeStudio.mock.calls[0][0].outline.volumes[0].chapters[0].summary)
    .toContain("场景1 雨夜捡表");
});

it("test_创意模块_独立灵感下书名生成并采用为工作书名", async () => {
  const draft: CreativeStudioDraft = { ...emptyStudio, idea: "雾港与停摆怀表" };
  const api = fakeApi({
    getCreativeStudio: vi.fn().mockResolvedValue({ ...draft, updatedAt: null }),
    getModelConfig: vi.fn().mockResolvedValue(smartConfig),
    generateCreativeStudio: vi.fn().mockResolvedValue({
      kind: "book_title",
      items: [{ text: "雾港十二年", note: "强调时间悬念" }],
      latencyMs: 15, model: "deepseek-chat", totalTokens: 120, estimatedCostCny: 0.001,
      contextPreview: studioPreview, note: "书名：独立灵感候选",
    }),
  });
  render(<CreativeModule api={api} project={null} readOnly={false} />);
  await screen.findByRole("heading", { name: /独立灵感草稿/ });
  await userEvent.click(screen.getByRole("button", { name: /^书名/ }));
  expect(screen.getByRole("heading", { level: 1, name: "书名" })).toBeInTheDocument();
  await waitFor(() => expect(screen.getByText("包含章节正文：否。")).toBeInTheDocument());
  await userEvent.click(screen.getByLabelText("确认发送灵感草稿"));
  await userEvent.click(screen.getByRole("button", { name: "生成书名候选" }));
  await waitFor(() => expect(api.generateCreativeStudio).toHaveBeenCalled());
  expect(api.generateCreativeStudio.mock.calls[0][0]).toMatchObject({ kind: "book_title" });
  await userEvent.click(await screen.findByRole("button", { name: "采用为工作书名" }));
  await waitFor(() => expect(api.saveCreativeStudio).toHaveBeenCalled());
  expect(api.saveCreativeStudio.mock.calls[0][0].workingTitle).toBe("雾港十二年");
});

it("test_创意模块_已打开作品可进入大纲与圣经面板", async () => {
  const api = fakeApi();
  render(<CreativeModule api={api} project={project} readOnly={false} onGoWorks={() => {}} onContinue={() => {}} />);
  await waitFor(() => expect(screen.getByRole("button", { name: /^大纲/ })).toBeEnabled());
  expect(screen.getByRole("button", { name: /^金手指/ })).toBeEnabled();
  expect(screen.getByRole("button", { name: /^黄金开篇/ })).toBeEnabled();
  expect(screen.getByRole("button", { name: /^名字生成器/ })).toBeEnabled();
  expect(screen.getByRole("button", { name: "返回写作台 · 雾都余烬" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /当前作品 · 雾都余烬/ })).toHaveAttribute("aria-pressed", "true");

  // 作品模式下的大纲以 AI 生成为主：进入页面内工作区而不是只读成品弹窗。
  await userEvent.click(screen.getByRole("button", { name: /^大纲/ }));
  expect(screen.queryByRole("dialog", { name: "大纲与章卡" })).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1, name: "大纲" })).toBeInTheDocument();
  const outlineTabs = screen.getByRole("tablist", { name: "大纲工具" });
  expect(within(outlineTabs).getByRole("tab", { name: "AI 生成大纲" })).toHaveAttribute("aria-selected", "true");
  await userEvent.click(within(outlineTabs).getByRole("tab", { name: "手动编辑" }));
  expect(await screen.findByRole("button", { name: "保存大纲" })).toBeInTheDocument();
  await waitFor(() => expect(api.getOutline).toHaveBeenCalledWith("p-1"));
  await userEvent.click(screen.getByRole("button", { name: /返回创意/ }));

  await userEvent.click(screen.getByRole("button", { name: /^圣经/ }));
  expect(await screen.findByRole("dialog", { name: "作品设定" })).toBeInTheDocument();
  await userEvent.click(screen.getAllByRole("button", { name: "关闭" })[0]);
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("test_创意模块_已打开作品可切到独立灵感模式", async () => {
  const api = fakeApi();
  render(<CreativeModule api={api} project={project} readOnly={false} onGoWorks={() => {}} />);
  await waitFor(() => expect(screen.getByRole("button", { name: /^大纲/ })).toBeEnabled());
  expect(screen.queryByRole("heading", { name: /独立灵感草稿/ })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /独立灵感（不依附作品）/ }));
  expect(screen.getByRole("heading", { name: /独立灵感草稿/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /独立灵感（不依附作品）/ })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(screen.getByRole("button", { name: /^大纲/ }));
  // 独立模式下打开的是页面内编辑器，不弹出绑定作品的对话框。
  expect(screen.queryByRole("dialog", { name: "大纲与章卡" })).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1, name: "大纲" })).toBeInTheDocument();
});

it("test_创意模块_细纲页可选章节并可返回创意网格", async () => {
  const api = fakeApi();
  render(<CreativeModule api={api} project={project} readOnly={false} onGoWorks={() => {}} />);
  await waitFor(() => expect(screen.getByRole("button", { name: /^细纲/ })).toBeEnabled());
  await userEvent.click(screen.getByRole("button", { name: /^细纲/ }));

  expect(screen.getByRole("heading", { name: "细纲" })).toBeInTheDocument();
  const picker = screen.getByLabelText("选择细纲章节");
  await waitFor(() => expect(picker).toHaveValue("c-1"));
  expect(await screen.findByRole("heading", { name: /细纲 · 雨夜/ })).toBeInTheDocument();
  expect(api.getOutlineAiContextPreview).toHaveBeenCalledWith("p-1", "c-1");

  await userEvent.click(screen.getByRole("button", { name: /返回创意/ }));
  expect(screen.getByRole("heading", { name: "创意" })).toBeInTheDocument();
  expect(screen.queryByLabelText("选择细纲章节")).not.toBeInTheDocument();
});

it("test_创意模块_书名与简介页可进入并展示上下文", async () => {
  const onProjectUpdated = vi.fn();
  const api = fakeApi({
    getBookMetaContextPreview: vi.fn().mockResolvedValue({
      blocks: [
        { key: "task", label: "作品现状", text: "现书名：雾都余烬", chars: 7 },
        { key: "outline", label: "大纲", text: "卷：卷一 · 第1章：雨夜", chars: 12 },
      ],
      totalChars: 19, estimatedPromptTokens: 15, containsManuscript: false, styleSourceHash: "",
    }),
    getProjectOverview: vi.fn().mockResolvedValue({
      projectId: "p-1", name: "雾都余烬", root: "C:/Books/雾都余烬", platform: "无",
      schemaVersion: 2, chapterCount: 1, totalWords: 2,
      description: "", tags: [], targetWords: null,
    }),
  });
  render(<CreativeModule api={api} project={project} readOnly={false}
    onGoWorks={() => {}} onProjectUpdated={onProjectUpdated} />);
  await waitFor(() => expect(screen.getByRole("button", { name: /^书名/ })).toBeEnabled());
  await userEvent.click(screen.getByRole("button", { name: /^书名/ }));

  expect(screen.getByRole("heading", { name: "书名", level: 1 })).toBeInTheDocument();
  expect(await screen.findByText("现书名：雾都余烬")).toBeInTheDocument();
  expect(screen.getByText("包含章节正文：否。")).toBeInTheDocument();
  expect(api.getBookMetaContextPreview).toHaveBeenCalledWith("p-1");

  await userEvent.click(screen.getByRole("button", { name: /返回创意/ }));
  await userEvent.click(screen.getByRole("button", { name: /^简介/ }));
  expect(screen.getByRole("heading", { name: "简介", level: 1 })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "生成简介候选" })).toBeInTheDocument();
});