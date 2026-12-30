import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, ContextPreview, TrashEntry } from "../types";
import { BeginnerGuide } from "./BeginnerGuide";
import { SelectionRewriteDialog } from "./SelectionRewriteDialog";
import { TrashDialog } from "./TrashDialog";

beforeEach(() => {
  window.localStorage.clear();
});

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 8,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const contextPreview: ContextPreview = {
  blocks: [{ key: "selection", label: "选中的正文（待改写）", text: "怀表滴答。", chars: 5 }],
  totalChars: 5, estimatedPromptTokens: 6, containsManuscript: true, styleSourceHash: "a".repeat(64),
};
const modelConfig = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "sk-***",
  stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
};
const entry: TrashEntry = {
  trashId: "tr-1", kind: "chapter", title: "雨夜", projectId: "p-1", projectName: "雾都余烬",
  root: "", platform: "无", chapterId: "c-1", detail: "卷一", deletedAt: "2026-12-19T10:00:00Z",
};
const projectEntry: TrashEntry = {
  ...entry, trashId: "tr-2", kind: "project", title: "旧梦", projectId: "p-2",
  projectName: "旧梦", chapterId: null, detail: "", root: "C:/Books/旧梦",
};

it("test_文风转换_展示预设与参考文风并传递目标", async () => {
  const user = userEvent.setup();
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(modelConfig),
    getRewriteContextPreview: vi.fn().mockResolvedValue(contextPreview),
    getStyleProfile: vi.fn().mockResolvedValue({
      document: {
        samples: {}, banned: {}, targets: { avgSentenceChars: null, dialogueRatio: null },
        updatedAt: "2026-01-01T00:00:00Z",
        imitations: {
          "si-1": {
            imitationId: "si-1", label: "冷峻短句", summary: "短句、克制", narrative: "第三人称",
            sentences: "短", diction: "冷", dialogue: "少", atmosphere: "雨夜", techniques: [], avoid: [],
            sourceHash: "b".repeat(64), createdAt: "2026-12-19T00:00:00Z",
          },
        },
      },
      parameters: {}, readiness: {}, corpusWords: 0, corpusChapters: 0,
      presets: [{ id: "ancient", label: "古风", description: "古典" }, { id: "suspense", label: "悬疑", description: "紧张" }],
    }),
    generateRewrite: vi.fn().mockResolvedValue({
      chapterId: "c-1", action: "style", text: "更冷的句子。", filteredHits: [],
      latencyMs: 10, model: "deepseek-chat", totalTokens: 100, estimatedCostCny: 0.001,
      contextPreview, originalChars: 5, rewrittenChars: 6, note: "文风：冷峻短句",
    }),
  } as unknown as WorkbenchApi;
  render(<SelectionRewriteDialog projectId="p-1" chapter={chapter} api={api} readOnly={false}
    initialAction="style" selection={{ start: 0, end: 5, text: "怀表滴答。" }}
    onClose={() => {}} onApply={vi.fn().mockResolvedValue(true)} />);

  const dialog = screen.getByRole("dialog", { name: "选区改写" });
  const select = await within(dialog).findByLabelText("目标文风");
  await waitFor(() => expect(within(select).getByRole("option", { name: "冷峻短句" })).toBeInTheDocument());
  await user.selectOptions(select, "imitation:si-1");
  await user.click(within(dialog).getByLabelText("确认发送所选片段与上下文"));
  await user.click(within(dialog).getByRole("button", { name: /生成「文风转换·冷峻短句」建议/ }));
  expect(api.generateRewrite).toHaveBeenCalledWith("p-1", {
    chapterId: "c-1", action: "style", selection: "怀表滴答。", instruction: "",
    consentSendContext: true, styleTarget: "imitation:si-1",
  }, expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() }));
});

it("test_回收站_恢复与两步确认彻底删除", async () => {
  const user = userEvent.setup();
  const api = {
    listTrash: vi.fn().mockResolvedValue([entry, projectEntry]),
    restoreTrash: vi.fn().mockResolvedValue({
      trashId: "tr-1", kind: "chapter", projectId: "p-1", projectName: "雾都余烬",
      chapterId: "c-1", message: "已恢复章节「雨夜」",
    }),
    deleteTrashPermanent: vi.fn().mockResolvedValue(undefined),
  } as unknown as WorkbenchApi;
  const onRestored = vi.fn();
  render(<TrashDialog open api={api} onClose={() => {}} onRestored={onRestored} />);
  const list = await screen.findByLabelText("回收站条目");
  expect(within(list).getAllByRole("listitem")).toHaveLength(2);

  await user.click(within(list).getAllByRole("button", { name: "恢复" })[0]);
  expect(api.restoreTrash).toHaveBeenCalledWith("tr-1");
  await waitFor(() => expect(onRestored).toHaveBeenCalled());
  expect(screen.getByRole("status")).toHaveTextContent("已恢复章节「雨夜」");
  expect(within(list).getAllByRole("listitem")).toHaveLength(1);

  await user.click(within(list).getByRole("button", { name: "彻底删除" }));
  expect(api.deleteTrashPermanent).not.toHaveBeenCalled();
  await user.click(within(list).getByRole("button", { name: "确认彻底删除" }));
  expect(api.deleteTrashPermanent).toHaveBeenCalledWith("tr-2");
  await waitFor(() => expect(screen.queryByLabelText("回收站条目")).not.toBeInTheDocument());
});

it("test_新手引导_可收起并记住收起状态", async () => {
  const user = userEvent.setup();
  const view = render(<BeginnerGuide />);
  expect(screen.getByRole("region", { name: "新手引导" })).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: /收起引导/ }));
  expect(screen.queryByRole("region", { name: "新手引导" })).not.toBeInTheDocument();
  expect(window.localStorage.getItem("shimo.guide.dismissed")).toBe("1");
  view.unmount();
  render(<BeginnerGuide />);
  expect(screen.queryByRole("region", { name: "新手引导" })).not.toBeInTheDocument();
});