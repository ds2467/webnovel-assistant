import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, CheckupReport, Project } from "../types";
import { CheckupWorkspace } from "./CheckupWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 17,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

function report(overrides: Partial<CheckupReport> = {}): CheckupReport {
  return {
    chapterId: "c-1", chapterTitle: "雨夜", wordCount: 17, sourceHash: "a".repeat(64),
    generatedAt: "2026-12-31T00:00:00Z", verdict: "fail",
    counts: { passCount: 8, warnCount: 1, failCount: 3 },
    items: [
      { code: "S0", name: "单章字数", status: "fail", value: "17 字", target: "2100–2600 字",
        advice: "本章字数不足。", veto: true },
      { code: "S1", name: "平均句长", status: "warn", value: "26.4 字", target: "15–24 字",
        advice: "", veto: false },
      { code: "S6", name: "禁用词", status: "pass", value: "0 处", target: "0 处",
        advice: "", veto: false },
    ],
    appliedTargets: ["未设置风格档案目标：按默认量化规则体检（字数 2100–2600、句长 15–24、对话占比 30%–45%）"],
    note: "体检为本地确定性规则（不调用模型），结果只作自检提示，不阻止保存与发布。",
    ...overrides,
  };
}

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return { runCheckup: vi.fn().mockResolvedValue(report()), ...overrides } as unknown as WorkbenchApi;
}

it("test_一键体检_展示结论计数与逐项明细", async () => {
  const runCheckup = vi.fn().mockResolvedValue(report());
  const api = fakeApi({ runCheckup });
  render(<CheckupWorkspace project={project} api={api} chapter={chapter} />);
  expect(screen.getByText(/当前章节：雨夜（c-1，17 字）/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "一键体检" }));
  await waitFor(() => expect(runCheckup).toHaveBeenCalledWith("project-1", "c-1"));

  expect(await screen.findByText("体检结论：不通过")).toBeInTheDocument();
  expect(screen.getByText(/通过 8 · 警告 1 · 不通过 3/)).toBeInTheDocument();
  expect(screen.getByText(/未设置风格档案目标：按默认量化规则体检/)).toBeInTheDocument();
  expect(screen.getByText(/^体检为本地确定性规则（不调用模型），结果只作自检提示，不阻止保存与发布。$/)).toBeInTheDocument();
  expect(screen.getByText("否决项")).toBeInTheDocument();

  const list = screen.getByRole("list", { name: "体检条目" });
  const rows = within(list).getAllByRole("listitem");
  expect(rows).toHaveLength(3);
  expect(within(rows[0]).getByText("单章字数")).toBeInTheDocument();
  expect(within(rows[0]).getByText("实测：17 字")).toBeInTheDocument();
  expect(within(rows[0]).getByText("目标：2100–2600 字")).toBeInTheDocument();
  expect(within(rows[0]).getByText("本章字数不足。")).toBeInTheDocument();
  expect(within(rows[1]).getByText("警告")).toBeInTheDocument();
  expect(within(rows[2]).getByText("通过")).toBeInTheDocument();
});

it("test_无当前章节_按钮禁用并提示先打开章节", () => {
  render(<CheckupWorkspace project={project} api={fakeApi()} chapter={null} />);
  expect(screen.getByRole("button", { name: "一键体检" })).toBeDisabled();
  expect(screen.getAllByText(/请先在左侧打开一个章节/).length).toBeGreaterThan(0);
});

it("test_只读项目仍可体检", async () => {
  const runCheckup = vi.fn().mockResolvedValue(report({ verdict: "pass", counts: { passCount: 10, warnCount: 0, failCount: 0 } }));
  const api = fakeApi({ runCheckup });
  render(<CheckupWorkspace project={project} api={api} chapter={chapter} readOnly />);
  expect(screen.getByText(/只读项目（体检不受影响）/)).toBeInTheDocument();
  const button = screen.getByRole("button", { name: "一键体检" });
  expect(button).toBeEnabled();
  await userEvent.click(button);
  await waitFor(() => expect(runCheckup).toHaveBeenCalledWith("project-1", "c-1"));
  expect(await screen.findByText("体检结论：通过")).toBeInTheDocument();
});

it("test_体检失败_展示后端错误信息", async () => {
  const api = fakeApi({
    runCheckup: vi.fn().mockRejectedValue(new ApiError("章节不存在", "NOT_FOUND", 404)),
  });
  render(<CheckupWorkspace project={project} api={api} chapter={chapter} />);
  await userEvent.click(screen.getByRole("button", { name: "一键体检" }));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("章节不存在"));
});

it("test_切换章节_清空旧报告", async () => {
  const api = fakeApi();
  const { rerender } = render(<CheckupWorkspace project={project} api={api} chapter={chapter} />);
  await userEvent.click(screen.getByRole("button", { name: "一键体检" }));
  expect(await screen.findByText("体检结论：不通过")).toBeInTheDocument();

  const nextChapter: ChapterMetadata = { ...chapter, id: "c-2", title: "客栈" };
  rerender(<CheckupWorkspace project={project} api={api} chapter={nextChapter} />);
  expect(screen.queryByText("体检结论：不通过")).not.toBeInTheDocument();
  expect(screen.getByText(/当前章节：客栈（c-2/)).toBeInTheDocument();
});

it("test_体检途中切换章节_旧章节返回的报告不会覆盖新章节", async () => {
  let resolveFirst!: (value: CheckupReport) => void;
  const runCheckup = vi.fn()
    .mockImplementationOnce(() => new Promise<CheckupReport>((resolve) => { resolveFirst = resolve; }))
    .mockResolvedValueOnce(report({
      chapterId: "c-2", chapterTitle: "客栈", verdict: "pass",
      counts: { passCount: 12, warnCount: 0, failCount: 0 },
    }));
  const api = fakeApi({ runCheckup });
  const { rerender } = render(<CheckupWorkspace project={project} api={api} chapter={chapter} />);
  await userEvent.click(screen.getByRole("button", { name: "一键体检" }));
  expect(screen.getByRole("button", { name: "体检中…" })).toBeDisabled();

  const nextChapter: ChapterMetadata = { ...chapter, id: "c-2", title: "客栈" };
  rerender(<CheckupWorkspace project={project} api={api} chapter={nextChapter} />);
  expect(screen.getByRole("button", { name: "一键体检" })).toBeEnabled();

  await act(async () => { resolveFirst(report()); });
  expect(screen.queryByText("体检结论：不通过")).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "一键体检" }));
  await waitFor(() => expect(runCheckup).toHaveBeenLastCalledWith("project-1", "c-2"));
  expect(await screen.findByText("体检结论：通过")).toBeInTheDocument();
});
