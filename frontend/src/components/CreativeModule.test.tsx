import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, OutlineDocument, Project } from "../types";
import { CreativeModule } from "./CreativeModule";

const project: Project = { projectId: "p-1", name: "雾都余烬" };
const chapters: ChapterMetadata[] = [{
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2, status: "草稿",
  lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
}];
const emptyOutline: OutlineDocument = { volumes: [] };

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listChapters: vi.fn().mockResolvedValue(chapters),
    getOutline: vi.fn().mockResolvedValue(emptyOutline),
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
    ...overrides,
  } as unknown as WorkbenchApi;
}

it("test_创意模块_未打开作品时提示先去作品且工具禁用", async () => {
  const onGoWorks = vi.fn();
  render(<CreativeModule api={fakeApi()} project={null} readOnly={false} onGoWorks={onGoWorks} />);
  expect(screen.getByRole("heading", { name: "创意" })).toBeInTheDocument();
  expect(screen.getByText(/请先在「作品」里打开一部作品/)).toBeInTheDocument();
  for (const name of [/^大纲/, /^细纲/, /^脑洞/, /^圣经/]) {
    expect(screen.getByRole("button", { name })).toBeDisabled();
  }
  expect(screen.getByText("后续开放")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "去作品库" }));
  expect(onGoWorks).toHaveBeenCalled();
});

it("test_创意模块_已打开作品可进入大纲与圣经面板", async () => {
  const api = fakeApi();
  render(<CreativeModule api={api} project={project} readOnly={false} onGoWorks={() => {}} onContinue={() => {}} />);
  await waitFor(() => expect(screen.getByRole("button", { name: /^大纲/ })).toBeEnabled());
  expect(screen.getByRole("button", { name: /^脑洞/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: "继续写作 · 雾都余烬" })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: /^大纲/ }));
  const outline = await screen.findByRole("dialog", { name: "大纲与章卡" });
  expect(outline).toBeInTheDocument();
  await userEvent.click(screen.getAllByRole("button", { name: "关闭" })[0]);
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: /^圣经/ }));
  expect(await screen.findByRole("dialog", { name: "作品设定" })).toBeInTheDocument();
  await userEvent.click(screen.getAllByRole("button", { name: "关闭" })[0]);
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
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
