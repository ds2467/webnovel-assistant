import { expect, it } from "vitest";
import {
  CHAPTER_HEADER_HEIGHT, CHAPTER_ROW_HEIGHT,
  computeVirtualWindow, estimateChapterOffset, VIRTUALIZE_AFTER,
} from "./virtualList";

it("test_虚拟窗口_长目录只渲染可视区与缓冲行", () => {
  const win = computeVirtualWindow(1_000, 4_600, 460, 46, 4);
  expect(win.start).toBe(96);
  expect(win.end).toBe(114);
  expect(win.topPad).toBe(96 * 46);
  expect(win.bottomPad).toBe((1_000 - 114) * 46);
});

it("test_虚拟窗口_未滚动时从首行开始且总数很少时全量渲染", () => {
  expect(computeVirtualWindow(0, 0, 800)).toEqual({ start: 0, end: 0, topPad: 0, bottomPad: 0 });
  const first = computeVirtualWindow(50, 0, 460, 46, 2);
  expect(first.start).toBe(0);
  expect(first.end).toBeGreaterThan(0);
  expect(VIRTUALIZE_AFTER).toBeGreaterThan(50);
});

it("test_虚拟窗口_远离视口的区域不渲染行但保留占位高度", () => {
  const below = computeVirtualWindow(300, 30_000, 600, 46, 4);
  expect(below).toEqual({ start: 0, end: 0, topPad: 300 * 46, bottomPad: 0 });
  const above = computeVirtualWindow(300, -8_000, 600, 46, 4);
  expect(above).toEqual({ start: 0, end: 0, topPad: 300 * 46, bottomPad: 0 });
});

it("test_目录偏移估算_跳过折叠分卷并定位目标章节", () => {
  const chapters = [
    { id: "c-1", volume: "卷一" }, { id: "c-2", volume: "卷一" },
    { id: "c-3", volume: "卷二" }, { id: "c-4", volume: "卷三" },
  ];
  // P0-4：章节行与卷标题压缩后的偏移估算（卷一标题 + 两行章节 + 卷二标题）。
  expect(estimateChapterOffset(chapters, [{ name: "卷一" }, { name: "卷二" }], new Set(), "c-3"))
    .toBe(CHAPTER_HEADER_HEIGHT + CHAPTER_ROW_HEIGHT * 2 + CHAPTER_HEADER_HEIGHT);
  expect(estimateChapterOffset(chapters, [{ name: "卷一" }], new Set(["卷一"]), "c-3"))
    .toBe(CHAPTER_HEADER_HEIGHT + CHAPTER_HEADER_HEIGHT);
  expect(estimateChapterOffset(chapters, [], new Set(), "missing")).toBeNull();
});