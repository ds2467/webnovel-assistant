import { render, screen } from "@testing-library/react";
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