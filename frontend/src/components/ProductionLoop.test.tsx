import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project, VolumeInfo, WritingStats } from "../types";
import { ChapterSidebar } from "./ChapterSidebar";
import { WritingStatsDialog } from "./WritingStatsDialog";

const chapter = (id: string, title: string, volume: string, order: number): ChapterMetadata => ({
  id, title, volume, order, wordCount: 120, status: "草稿", lastAppliedSeq: 0,
  updatedAt: "2026-12-19T00:00:00Z",
});

const volumes: VolumeInfo[] = [
  { name: "卷一", order: 0, chapterCount: 2, wordCount: 240 },
  { name: "卷二", order: 1, chapterCount: 0, wordCount: 0 },
];

it("test_分卷管理_支持新增重命名排序移动章节与空分卷删除", async () => {
  const chapters = [chapter("c-1", "雨夜", "卷一", 1), chapter("c-2", "晨雾", "卷一", 2)];
  const handlers = {
    onSelect: vi.fn().mockResolvedValue(undefined),
    onCreate: vi.fn().mockResolvedValue(true),
    onRename: vi.fn().mockResolvedValue(true),
    onDelete: vi.fn().mockResolvedValue(true),
    onCreateVolume: vi.fn().mockResolvedValue(true),
    onRenameVolume: vi.fn().mockResolvedValue(true),
    onDeleteVolume: vi.fn().mockResolvedValue(true),
    onReorderVolumes: vi.fn().mockResolvedValue(true),
    onMoveChapter: vi.fn().mockResolvedValue(true),
    onToggleStatus: vi.fn().mockResolvedValue(true),
  };
  render(<ChapterSidebar projectName="雾都" chapters={chapters} volumes={volumes}
    selectedId="c-1" busy={false} error="" {...handlers} />);

  expect(screen.getByRole("heading", { name: /卷二/ })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "下移分卷 卷一" }));
  expect(handlers.onReorderVolumes).toHaveBeenCalledWith(["卷二", "卷一"]);

  await userEvent.click(screen.getByRole("button", { name: "重命名分卷 卷一" }));
  const renameInput = screen.getByLabelText("分卷新名称");
  await userEvent.clear(renameInput);
  await userEvent.type(renameInput, "第一卷");
  await userEvent.click(screen.getByRole("button", { name: "保存分卷" }));
  await waitFor(() => expect(handlers.onRenameVolume).toHaveBeenCalledWith("卷一", "第一卷"));

  await userEvent.selectOptions(screen.getByLabelText("设置章节状态 雨夜"), "定稿");
  expect(handlers.onToggleStatus).toHaveBeenCalledWith("c-1", "定稿");

  await userEvent.click(screen.getByRole("button", { name: "下移 雨夜" }));
  expect(handlers.onMoveChapter).toHaveBeenCalledWith("c-1", "卷一", 1);
  await userEvent.selectOptions(screen.getByLabelText("移至分卷 雨夜"), "卷二");
  expect(handlers.onMoveChapter).toHaveBeenCalledWith("c-1", "卷二", 999);

  await userEvent.click(screen.getByRole("button", { name: "删除分卷 卷二" }));
  await userEvent.click(screen.getByRole("button", { name: "确认删除分卷" }));
  await waitFor(() => expect(handlers.onDeleteVolume).toHaveBeenCalledWith("卷二"));

  await userEvent.click(screen.getByRole("button", { name: "新建分卷" }));
  await userEvent.type(screen.getByLabelText("新分卷名称"), "卷三");
  await userEvent.click(screen.getByRole("button", { name: "创建分卷" }));
  await waitFor(() => expect(handlers.onCreateVolume).toHaveBeenCalledWith("卷三"));
});

it("test_写作统计_展示进度趋势并可保存每日与全书目标", async () => {
  const days = Array.from({ length: 14 }, (_, index) => ({
    date: `2026-12-${String(6 + index).padStart(2, "0")}`,
    words: index === 13 ? 1500 : index * 100,
    netWords: index === 13 ? 1500 : index * 100,
    writes: 1,
  }));
  const stats: WritingStats = {
    totalWords: 25000, chapterCount: 3, finishedCount: 1, draftCount: 2,
    targetWords: 100000, dailyGoalWords: 2000, todayWords: 1500, weekWords: 8000,
    streakDays: 4, progressPercent: 25, days,
  };
  const getWritingStats = vi.fn().mockResolvedValue(stats);
  const updateProjectMetadata = vi.fn().mockResolvedValue({});
  const api = { getWritingStats, updateProjectMetadata } as unknown as WorkbenchApi;
  const project: Project = { projectId: "p-1", name: "雾都" };
  render(<WritingStatsDialog open onClose={() => {}} project={project} api={api}
    chapters={[chapter("c-1", "雨夜", "卷一", 1)]} />);

  expect(await screen.findByText("25,000")).toBeInTheDocument();
  expect(screen.getByRole("progressbar", { name: "今日目标进度" })).toHaveAttribute("aria-valuenow", "75");
  expect(screen.getByRole("img", { name: /近14天码字趋势/ })).toBeInTheDocument();
  expect(screen.getByText("12-19")).toBeInTheDocument();

  const dailyGoal = screen.getByLabelText("每日字数目标");
  await userEvent.clear(dailyGoal);
  await userEvent.type(dailyGoal, "3000");
  await userEvent.click(screen.getByRole("button", { name: "保存目标" }));

  await waitFor(() => expect(updateProjectMetadata).toHaveBeenCalledWith("p-1", {
    dailyGoalWords: 3000, targetWords: 100000,
  }));
  expect(screen.getByText("目标已保存。")).toBeInTheDocument();
});