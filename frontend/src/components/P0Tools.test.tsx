import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, ContextPreview, ProjectOverview, ProjectSummary } from "../types";
import { BookMetaWorkspace } from "./BookMetaWorkspace";
import { ComplianceDialog } from "./ComplianceDialog";
import { SelectionRewriteDialog } from "./SelectionRewriteDialog";

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 8,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

const contextPreview: ContextPreview = {
  blocks: [
    { key: "selection", label: "选中的正文（待改写）", text: "怀表滴答。", chars: 5 },
    { key: "task", label: "本章任务", text: "章节：雨夜", chars: 6 },
  ],
  totalChars: 11, estimatedPromptTokens: 9, containsManuscript: true, styleSourceHash: "",
};

const modelConfig = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "sk-***",
  stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
};

it("test_选区改写_确认后才生成并显式替换选区", async () => {
  const user = userEvent.setup();
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(modelConfig),
    getRewriteContextPreview: vi.fn().mockResolvedValue(contextPreview),
    generateRewrite: vi.fn().mockResolvedValue({
      chapterId: "c-1", action: "expand", text: "怀表在雨里滴答作响。", filteredHits: [],
      latencyMs: 12, model: "deepseek-chat", totalTokens: 120, estimatedCostCny: 0.001,
      contextPreview, originalChars: 5, rewrittenChars: 10, note: "改写结果不会自动改动正文",
    }),
  } as unknown as WorkbenchApi;
  const onApply = vi.fn().mockResolvedValue(true);
  const onClose = vi.fn();
  render(<SelectionRewriteDialog projectId="p-1" chapter={chapter} api={api} readOnly={false}
    initialAction="expand" selection={{ start: 0, end: 5, text: "怀表滴答。" }}
    onClose={onClose} onApply={onApply} />);

  const dialog = screen.getByRole("dialog", { name: "选区改写" });
  await waitFor(() => expect(api.getRewriteContextPreview)
    .toHaveBeenCalledWith("p-1", { chapterId: "c-1", selection: "怀表滴答。" }));
  const generate = within(dialog).getByRole("button", { name: /生成「扩写」建议/ });
  expect(generate).toBeDisabled();

  await user.click(within(dialog).getByLabelText("确认发送所选片段与上下文"));
  await user.click(generate);
  expect(api.generateRewrite).toHaveBeenCalledWith("p-1", {
    chapterId: "c-1", action: "expand", selection: "怀表滴答。",
    instruction: "", consentSendContext: true,
  }, expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() }));

  const resultBox = await within(dialog).findByLabelText("选区改写结果");
  expect(within(resultBox).getByText("怀表在雨里滴答作响。")).toBeInTheDocument();
  await user.click(within(resultBox).getByRole("button", { name: "替换选区" }));
  expect(onApply).toHaveBeenCalledWith(
    { start: 0, end: 5, text: "怀表滴答。" }, "怀表在雨里滴答作响。",
  );
  expect(await within(resultBox).findByText(/已替换选区并保存/)).toBeInTheDocument();
});

it("test_选区改写_切换动作重算按钮并受只读限制", async () => {
  const user = userEvent.setup();
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(modelConfig),
    getRewriteContextPreview: vi.fn().mockResolvedValue(contextPreview),
    generateRewrite: vi.fn(),
  } as unknown as WorkbenchApi;
  render(<SelectionRewriteDialog projectId="p-1" chapter={chapter} api={api} readOnly
    initialAction="polish" selection={{ start: 0, end: 5, text: "怀表滴答。" }}
    onClose={() => {}} onApply={vi.fn().mockResolvedValue(true)} />);
  const dialog = screen.getByRole("dialog", { name: "选区改写" });
  expect(within(dialog).getByText(/当前项目只读/)).toBeInTheDocument();

  await user.click(within(dialog).getByRole("button", { name: "改写对话" }));
  expect(within(dialog).getByRole("button", { name: /生成「改写对话」建议/ })).toBeInTheDocument();
});

it("test_合规检查_展示风险项并切到一键排版应用预览", async () => {
  const user = userEvent.setup();
  const api = {
    checkCompliance: vi.fn().mockResolvedValue({
      issueCount: 1, highCount: 1, mediumCount: 0, lowCount: 0,
      issues: [{
        category: "risk", severity: "high", message: "命中风险词「加微信」（广告导流）",
        excerpt: "…加微信…", start: 1, end: 4, suggestion: "疑似导流用语，建议删除",
      }],
    }),
    previewFormat: vi.fn().mockResolvedValue({ text: "　　第一段。", totalParagraphs: 1, changedParagraphs: 1 }),
  } as unknown as WorkbenchApi;
  const onApplyFormat = vi.fn().mockResolvedValue(true);
  render(<ComplianceDialog projectId="p-1" chapter={chapter} api={api} body="第一段."
    readOnly={false} onClose={() => {}} onApplyFormat={onApplyFormat} />);

  const dialog = screen.getByRole("dialog", { name: "合规与排版" });
  expect(await within(dialog).findByText(/命中风险词「加微信」/)).toBeInTheDocument();
  expect(within(dialog).getByText("建议：疑似导流用语，建议删除")).toBeInTheDocument();
  expect(api.checkCompliance).toHaveBeenCalledWith("p-1", "第一段.");

  await user.click(within(dialog).getByRole("tab", { name: "一键排版" }));
  const preview = await within(dialog).findByLabelText("排版预览");
  expect(preview.textContent).toBe("　　第一段。");
  expect(within(dialog).getByText(/共 1 段，将调整 1 段/)).toBeInTheDocument();
  await user.click(within(dialog).getByRole("button", { name: "应用排版" }));
  expect(onApplyFormat).toHaveBeenCalledWith("　　第一段。");
  expect(await within(dialog).findByText(/排版已应用到正文并保存/)).toBeInTheDocument();
  expect(api.previewFormat).toHaveBeenCalledWith("p-1", {
    text: "第一段.", indent: true, normalizePunctuation: true, trimTrailing: true, collapseBlankLines: true,
  });
});

it("test_合规检查_只读时禁用应用排版", async () => {
  const user = userEvent.setup();
  const api = {
    checkCompliance: vi.fn().mockResolvedValue({
      issueCount: 0, highCount: 0, mediumCount: 0, lowCount: 0, issues: [],
    }),
    previewFormat: vi.fn().mockResolvedValue({ text: "　　第一段。", totalParagraphs: 1, changedParagraphs: 1 }),
  } as unknown as WorkbenchApi;
  render(<ComplianceDialog projectId="p-1" chapter={chapter} api={api} body="第一段."
    readOnly onClose={() => {}} onApplyFormat={vi.fn()} />);
  const dialog = screen.getByRole("dialog", { name: "合规与排版" });
  expect(await within(dialog).findByText(/未发现明显问题/)).toBeInTheDocument();
  await user.click(within(dialog).getByRole("tab", { name: "一键排版" }));
  await within(dialog).findByLabelText("排版预览");
  expect(within(dialog).getByRole("button", { name: "应用排版" })).toBeDisabled();
});

it("test_书名生成_采用候选后才写入作品信息并通知外部", async () => {
  const user = userEvent.setup();
  const overview: ProjectOverview = {
    projectId: "p-1", name: "旧梦", root: "C:/Books/旧梦", platform: "无", schemaVersion: 2,
    chapterCount: 1, totalWords: 10, description: "", tags: [], targetWords: null,
  };
  const updated: ProjectSummary = {
    projectId: "p-1", name: "雾都修表人", root: "C:/Books/旧梦", platform: "无", schemaVersion: 2,
  };
  const metaPreview: ContextPreview = {
    blocks: [
      { key: "task", label: "作品现状", text: "现书名：旧梦", chars: 7 },
      { key: "outline", label: "大纲", text: "卷：卷一", chars: 4 },
    ],
    totalChars: 11, estimatedPromptTokens: 9, containsManuscript: false, styleSourceHash: "",
  };
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(modelConfig),
    getBookMetaContextPreview: vi.fn().mockResolvedValue(metaPreview),
    getProjectOverview: vi.fn().mockResolvedValue(overview),
    generateBookMeta: vi.fn().mockResolvedValue({
      kind: "title",
      items: [{ text: "雾都修表人", note: "题材清晰" }, { text: "听见机械的心跳", note: "悬念" }],
      latencyMs: 15, model: "deepseek-chat", totalTokens: 150, estimatedCostCny: 0.001,
      contextPreview: metaPreview, note: "生成结果只作候选建议",
    }),
    updateProjectMetadata: vi.fn().mockResolvedValue(updated),
  } as unknown as WorkbenchApi;
  const onProjectUpdated = vi.fn();
  render(<BookMetaWorkspace api={api} projectId="p-1" initialKind="title" readOnly={false}
    onProjectUpdated={onProjectUpdated} />);

  expect(await screen.findByText(/当前书名：/)).toHaveTextContent("旧梦");
  const generate = screen.getByRole("button", { name: "生成书名候选" });
  expect(generate).toBeDisabled();
  await user.click(screen.getByLabelText("确认发送作品设定与大纲"));
  await user.click(generate);
  expect(api.generateBookMeta).toHaveBeenCalledWith("p-1", {
    kind: "title", instruction: "", consentSendContext: true,
  }, expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() }));

  const results = await screen.findByLabelText("书名或简介候选");
  expect(within(results).getByText("雾都修表人")).toBeInTheDocument();
  expect(within(results).getByText("听见机械的心跳")).toBeInTheDocument();
  await user.click(within(results).getAllByRole("button", { name: "采用为书名" })[0]);
  expect(api.updateProjectMetadata).toHaveBeenCalledWith("p-1", { name: "雾都修表人" });
  await waitFor(() => expect(onProjectUpdated).toHaveBeenCalledWith(updated));
  expect(await screen.findByText(/已将「雾都修表人」采用为作品书名/)).toBeInTheDocument();
  expect(api.getProjectOverview).toHaveBeenCalledTimes(2);
});

it("test_生成期间切换类型_旧书名结果仍只写入书名", async () => {
  const user = userEvent.setup();
  const overview: ProjectOverview = {
    projectId: "p-1", name: "旧梦", root: "C:/Books/旧梦", platform: "无", schemaVersion: 2,
    chapterCount: 1, totalWords: 10, description: "旧简介", tags: [], targetWords: null,
  };
  const preview: ContextPreview = {
    blocks: [{ key: "outline", label: "大纲", text: "卷：卷一", chars: 5 }],
    totalChars: 5, estimatedPromptTokens: 5, containsManuscript: false, styleSourceHash: "",
  };
  type MetaResult = Awaited<ReturnType<WorkbenchApi["generateBookMeta"]>>;
  let resolveGenerate!: (value: MetaResult) => void;
  const generated = new Promise<MetaResult>((resolve) => { resolveGenerate = resolve; });
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(modelConfig),
    getBookMetaContextPreview: vi.fn().mockResolvedValue(preview),
    getProjectOverview: vi.fn().mockResolvedValue(overview),
    generateBookMeta: vi.fn().mockReturnValue(generated),
    updateProjectMetadata: vi.fn().mockResolvedValue({ ...overview, name: "雾都修表人" }),
  } as unknown as WorkbenchApi;
  render(<BookMetaWorkspace api={api} projectId="p-1" initialKind="title" readOnly={false} />);
  await waitFor(() => expect(api.getProjectOverview).toHaveBeenCalled());
  await user.click(screen.getByLabelText("确认发送作品设定与大纲"));
  await user.click(screen.getByRole("button", { name: "生成书名候选" }));
  await user.click(screen.getByRole("tab", { name: "简介" }));

  await act(async () => {
    resolveGenerate({
      kind: "title", items: [{ text: "雾都修表人", note: "" }],
      latencyMs: 15, model: "deepseek-chat", totalTokens: 150, estimatedCostCny: 0.001,
      contextPreview: preview, note: "",
    });
    await generated;
  });
  const results = await screen.findByLabelText("书名或简介候选");
  await user.click(within(results).getByRole("button", { name: "采用为书名" }));

  expect(api.updateProjectMetadata).toHaveBeenCalledWith("p-1", { name: "雾都修表人" });
  expect(api.updateProjectMetadata).not.toHaveBeenCalledWith("p-1", { description: "雾都修表人" });
});

it("test_书名生成_无大纲设定且无附加要求时提示先补充", async () => {
  const user = userEvent.setup();
  const emptyPreview: ContextPreview = {
    blocks: [
      { key: "task", label: "作品现状", text: "现书名：旧梦", chars: 7 },
      { key: "outline", label: "大纲", text: "（暂无大纲）", chars: 6 },
    ],
    totalChars: 13, estimatedPromptTokens: 9, containsManuscript: false, styleSourceHash: "",
  };
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(modelConfig),
    getBookMetaContextPreview: vi.fn().mockResolvedValue(emptyPreview),
    getProjectOverview: vi.fn().mockResolvedValue({
      projectId: "p-1", name: "旧梦", root: "C:/Books/旧梦", platform: "无",
      schemaVersion: 2, chapterCount: 0, totalWords: 0,
    }),
    generateBookMeta: vi.fn(),
  } as unknown as WorkbenchApi;
  render(<BookMetaWorkspace api={api} projectId="p-1" initialKind="synopsis" readOnly={false} />);
  await waitFor(() => expect(screen.getByText(/作品还没有大纲与设定/)).toBeInTheDocument());
  await user.click(screen.getByLabelText("确认发送作品设定与大纲"));
  await user.click(screen.getByRole("button", { name: "生成简介候选" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("请先补充大纲/设定");
  expect(api.generateBookMeta).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText("书名或简介的附加要求"), "重生复仇爽文");
  await user.click(screen.getByRole("button", { name: "生成简介候选" }));
  expect(api.generateBookMeta).toHaveBeenCalledWith("p-1", {
    kind: "synopsis", instruction: "重生复仇爽文", consentSendContext: true,
  }, expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() }));
});