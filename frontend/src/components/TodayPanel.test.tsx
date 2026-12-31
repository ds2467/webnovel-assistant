import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, WritingStats } from "../types";
import { TodayPanel } from "./TodayPanel";

const chapters: ChapterMetadata[] = [
  { id: "c-2", title: "钟断三声", volume: "第一卷", order: 2, wordCount: 1500,
    status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-12-31T20:00:00Z" },
  { id: "c-1", title: "雪落青冥", volume: "第一卷", order: 1, wordCount: 2400,
    status: "定稿", lastAppliedSeq: 0, updatedAt: "2026-12-30T09:00:00Z" },
];

const stats: WritingStats = {
  totalWords: 100_000, chapterCount: 24, finishedCount: 10, draftCount: 8,
  targetWords: 400_000, dailyGoalWords: 2000, todayWords: 1380, weekWords: 9100,
  streakDays: 6, progressPercent: 25, days: [],
};

const backup = {
  lastSuccessAt: "2026-12-31T18:00:00Z", lastBackupId: "b-1", lastKind: "full" as const,
  lastTarget: "本地", targets: [], faultDomain: null, independentFaultDomain: false, rpoVerified: false,
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getChapter: vi.fn().mockResolvedValue({
      id: "c-2", title: "钟断三声", volume: "第一卷", body: "第一段。\n钟断三声，雪还没停。他把剑收回鞘中，转身下山。",
      relativePath: "", fileHash: "a".repeat(64), metadata: chapters[0],
    }),
    getWritingStats: vi.fn().mockResolvedValue(stats),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function renderToday(overrides: Partial<ComponentProps<typeof TodayPanel>> = {}, api = fakeApi()) {
  const props: ComponentProps<typeof TodayPanel> = {
    project: { projectId: "project-1", name: "雾都余烬" },
    api, chapters, selectedId: null, savedToken: 0,
    pendingCandidates: 2, recoveryCount: 1, recoveryChapters: 1,
    backupStatus: backup, readOnly: false,
    onOpenChapter: vi.fn(), onOpenPlanning: vi.fn(), onOpenStats: vi.fn(),
    onStartWriting: vi.fn(),
    ...overrides,
  };
  return { api, ...render(<TodayPanel {...props} />), props };
}

describe("TodayPanel", () => {
  it("test_今日页_继续写作卡显示最近章节与末句预览并可打开", async () => {
    const { props } = renderToday();
    const panel = screen.getByRole("region", { name: "今日" });

    const card = within(panel).getByText("继续写作").closest("button") as HTMLElement;
    expect(within(card).getByText(/钟断三声/)).toBeInTheDocument();
    expect(await within(card).findByText(/转身下山/)).toBeInTheDocument();

    await userEvent.click(card);
    expect(props.onOpenChapter).toHaveBeenCalledWith("c-2");
  });

  it("test_今日页_今日进度显示字数目标连续天数与全书进度", async () => {
    renderToday();
    const card = screen.getByLabelText("今日进度");
    expect(await within(card).findByText("1,380")).toBeInTheDocument();
    expect(await within(card).findByText(/目标 2,000/)).toBeInTheDocument();
    expect(within(card).getByText("6")).toBeInTheDocument();
    expect(within(card).getByText(/本周 9,100/)).toBeInTheDocument();
    expect(within(card).getByText("25%")).toBeInTheDocument();
    expect(card.querySelector(".today-bar")).not.toBeNull();
  });

  it("test_今日页_待处理列出恢复候选同步冲突与备份", async () => {
    renderToday({ backupStatus: { ...backup, lastSuccessAt: null } });
    const card = screen.getByLabelText("待处理");
    expect(within(card).getByText("待恢复版本")).toBeInTheDocument();
    expect(within(card).getByText("2 条")).toBeInTheDocument();
    expect(within(card).getByText("尚未备份")).toBeInTheDocument();
  });

  it("test_今日页_下一步建议按项目状态给出唯一动作", async () => {
    // 有草稿无定稿且超过两章 → 建议规划大纲。
    const draftStats: WritingStats = { ...stats, finishedCount: 0, draftCount: 6 };
    const { props } = renderToday({}, fakeApi({ getWritingStats: vi.fn().mockResolvedValue(draftStats) }));
    const card = screen.getByLabelText("下一步建议");
    expect(await within(card).findByText(/规划这一卷的结构与细纲/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "打开大纲与章卡" }));
    expect(props.onOpenPlanning).toHaveBeenCalledWith("outline");

    // 空书库 → 建议写第一章，无跳转动作。
    const { props: emptyProps } = renderToday({ chapters: [] }, fakeApi());
    const emptyCard = screen.getAllByLabelText("下一步建议")[1];
    expect(await within(emptyCard).findByText(/写下第一章/)).toBeInTheDocument();
    expect(within(emptyCard).queryByRole("button")).not.toBeInTheDocument();
    expect(emptyProps.onStartWriting).not.toHaveBeenCalled();
  });

  it("test_今日页_收工后落点显示总结语气", () => {
    renderToday({ justWrappedUp: true });
    expect(screen.getByText("收工总结")).toBeInTheDocument();
    expect(screen.getByText(/今天到这里，辛苦了/)).toBeInTheDocument();
  });

  it("test_今日页_统计不可用时保持可用并提示", () => {
    renderToday({}, fakeApi({ getWritingStats: undefined }));
    const card = screen.getByLabelText("今日进度");
    expect(within(card).getByText("统计不可用")).toBeInTheDocument();
    expect(within(card).getByText("0")).toBeInTheDocument();
  });
});
