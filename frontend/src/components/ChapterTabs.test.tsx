import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ChapterMetadata } from "../types";
import { ChapterTabs } from "./ChapterTabs";

const chapters: ChapterMetadata[] = [
  { id: "c-1", title: "雪落青冥", volume: "第一卷", order: 1, wordCount: 2400,
    status: "定稿", lastAppliedSeq: 0, updatedAt: "" },
  { id: "c-2", title: "钟断三声", volume: "第一卷", order: 2, wordCount: 1500,
    status: "草稿", lastAppliedSeq: 0, updatedAt: "" },
];

describe("ChapterTabs", () => {
  it("test_章节标签_今日标签固定最前且当前章节高亮", async () => {
    const user = userEvent.setup();
    const on = { onSelectTab: vi.fn(), onSelectToday: vi.fn(), onCloseTab: vi.fn(), onToggleSplit: vi.fn() };
    render(<ChapterTabs openTabs={chapters} activeId="c-2" todayOpen={false} splitOpen={false} {...on} />);

    const bar = screen.getByRole("tablist", { name: "章节标签" });
    const tabs = within(bar).getAllByRole("tab");
    expect(tabs[0]).toHaveTextContent("今日");
    expect(within(bar).getByRole("tab", { name: /钟断三声/ })).toHaveAttribute("aria-selected", "true");
    expect(within(bar).getByRole("tab", { name: /雪落青冥/ })).toHaveAttribute("aria-selected", "false");

    await user.click(within(bar).getByRole("tab", { name: "今日" }));
    expect(on.onSelectToday).toHaveBeenCalledTimes(1);
    await user.click(within(bar).getByRole("tab", { name: /雪落青冥/ }));
    expect(on.onSelectTab).toHaveBeenCalledWith("c-1");
  });

  it("test_章节标签_可关闭单个标签且拆分开关带按下状态", async () => {
    const user = userEvent.setup();
    const on = { onSelectTab: vi.fn(), onSelectToday: vi.fn(), onCloseTab: vi.fn(), onToggleSplit: vi.fn() };
    render(<ChapterTabs openTabs={chapters} activeId="c-1" todayOpen={false} splitOpen {...on} />);

    const bar = screen.getByRole("tablist", { name: "章节标签" });
    const split = within(bar).getByRole("button", { name: /拆分/ });
    expect(split).toHaveAttribute("aria-pressed", "true");

    await user.click(within(bar).getByRole("button", { name: "关闭标签 钟断三声" }));
    expect(on.onCloseTab).toHaveBeenCalledWith("c-2");
    await user.click(split);
    expect(on.onToggleSplit).toHaveBeenCalledTimes(1);
  });

  it("test_章节标签_无标签无今日无拆分时不渲染", () => {
    const on = { onSelectTab: vi.fn(), onSelectToday: vi.fn(), onCloseTab: vi.fn(), onToggleSplit: vi.fn() };
    render(<ChapterTabs openTabs={[]} activeId={null} todayOpen={false} splitOpen={false} {...on} />);
    expect(screen.queryByRole("tablist", { name: "章节标签" })).not.toBeInTheDocument();
  });
});
