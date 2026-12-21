import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { ChapterMetadata, VolumeInfo } from "../types";
import { ChapterSidebar } from "./ChapterSidebar";

const chapters: ChapterMetadata[] = [
  { id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2, status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z" },
  { id: "c-2", title: "长街", volume: "卷二", order: 1, wordCount: 3, status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z" },
];
const volumes: VolumeInfo[] = [
  { name: "卷一", order: 1, chapterCount: 1, wordCount: 2 },
  { name: "卷二", order: 2, chapterCount: 1, wordCount: 3 },
];

it("test_章节侧栏_按分卷折叠并更新无障碍展开状态", async () => {
  const onSelect = vi.fn().mockResolvedValue(undefined);
  render(<ChapterSidebar projectName="雾都余烬" chapters={chapters} volumes={volumes} selectedId="c-1"
    busy={false} error="" onSelect={onSelect} onCreate={vi.fn()} onRename={vi.fn()} onDelete={vi.fn()} />);

  const toggle = screen.getByRole("button", { name: "折叠分卷 卷一" });
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText("雨夜")).toBeInTheDocument();
  expect(screen.getByText("长街")).toBeInTheDocument();

  await userEvent.click(toggle);
  expect(screen.getByRole("button", { name: "展开分卷 卷一" })).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByText("雨夜")).not.toBeInTheDocument();
  expect(screen.getByText("长街")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "展开分卷 卷一" }));
  expect(screen.getByText("雨夜")).toBeInTheDocument();
});

it("test_章节列表_支持方向键切换且当前章节带完整读屏标签", async () => {
  const onSelect = vi.fn().mockResolvedValue(undefined);
  render(<ChapterSidebar projectName="雾都余烬" chapters={chapters} volumes={volumes} selectedId="c-1"
    busy={false} error="" onSelect={onSelect} onCreate={vi.fn()} onRename={vi.fn()} onDelete={vi.fn()} />);

  const active = screen.getByRole("button", { name: /^01 雨夜，草稿，2 字/ });
  expect(active).toHaveAttribute("aria-current", "true");
  expect(active).toHaveAttribute("tabindex", "0");
  expect(active).toHaveAttribute("aria-setsize", "1");
  expect(screen.getByRole("button", { name: /^01 长街/ })).toHaveAttribute("tabindex", "-1");

  const nav = screen.getByRole("navigation", { name: "章节列表" });
  fireEvent.keyDown(nav, { key: "ArrowDown" });
  expect(onSelect).toHaveBeenCalledWith("c-2");
  fireEvent.keyDown(nav, { key: "Home" });
  expect(active).toHaveFocus();
  expect(onSelect).toHaveBeenLastCalledWith("c-2");
  fireEvent.keyDown(nav, { key: "End" });
  expect(onSelect).toHaveBeenLastCalledWith("c-2");
});

it("test_长目录虚拟滚动_只渲染可视窗口滑动的章节", async () => {
  const many: ChapterMetadata[] = Array.from({ length: 300 }, (_, index) => ({
    id: `c-${index + 1}`,
    title: `章节 ${index + 1}`,
    volume: "卷一",
    order: index + 1,
    wordCount: 100,
    status: "草稿",
    lastAppliedSeq: 0,
    updatedAt: "2026-01-01T00:00:00Z",
  }));
  const volume: VolumeInfo[] = [{ name: "卷一", order: 1, chapterCount: 300, wordCount: 30_000 }];
  render(<ChapterSidebar projectName="长书" chapters={many} volumes={volume} selectedId="c-1"
    busy={false} error="" onSelect={vi.fn()} onCreate={vi.fn()} onRename={vi.fn()} onDelete={vi.fn()} />);

  expect(document.querySelectorAll("[data-chapter-id]").length).toBeLessThan(60);
  expect(screen.getByText("章节 1")).toBeInTheDocument();
  expect(screen.queryByText("章节 300")).not.toBeInTheDocument();

  const nav = screen.getByRole("navigation", { name: "章节列表" });
  nav.scrollTop = 6_000;
  fireEvent.scroll(nav);
  await waitFor(() => expect(screen.getByText("章节 130")).toBeInTheDocument());
  expect(screen.queryByText("章节 1")).not.toBeInTheDocument();
  expect(document.querySelectorAll("[data-chapter-id]").length).toBeLessThan(60);
});