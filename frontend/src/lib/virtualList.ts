/** Fixed-row windowing helpers for long chapter catalogs. */
export interface VirtualWindow {
  start: number;
  end: number;
  topPad: number;
  bottomPad: number;
}

/** Below this count the DOM cost is small and all rows stay rendered. */
export const VIRTUALIZE_AFTER = 120;
export const CHAPTER_HEADER_HEIGHT = 44;
export const CHAPTER_ROW_HEIGHT = 46;

export function computeVirtualWindow(
  count: number,
  scrollOffset: number,
  viewportHeight: number,
  rowHeight = CHAPTER_ROW_HEIGHT,
  overscan = 6,
): VirtualWindow {
  if (count <= 0 || rowHeight <= 0) return { start: 0, end: 0, topPad: 0, bottomPad: 0 };
  const totalHeight = count * rowHeight;
  const viewTop = Math.max(0, scrollOffset);
  if (viewTop >= totalHeight || scrollOffset + viewportHeight < -overscan * rowHeight) {
    return { start: 0, end: 0, topPad: totalHeight, bottomPad: 0 };
  }
  const visibleCount = Math.ceil(Math.max(viewportHeight, rowHeight) / rowHeight);
  const start = Math.max(0, Math.min(count - 1, Math.floor(viewTop / rowHeight) - overscan));
  const end = Math.min(count, start + visibleCount + overscan * 2);
  return {
    start,
    end,
    topPad: start * rowHeight,
    bottomPad: Math.max(0, totalHeight - end * rowHeight),
  };
}

/** Estimated offset of one chapter inside a scroll container, used to reveal it after selection. */
export function estimateChapterOffset(
  chapters: readonly { id: string; volume: string }[],
  volumes: readonly { name: string }[],
  collapsedVolumes: ReadonlySet<string>,
  targetId: string,
): number | null {
  const names: string[] = volumes.map((volume) => volume.name);
  for (const chapter of chapters) if (!names.includes(chapter.volume)) names.push(chapter.volume);
  let top = 0;
  for (const name of names) {
    const group = chapters.filter((chapter) => chapter.volume === name);
    if (collapsedVolumes.has(name)) { top += CHAPTER_HEADER_HEIGHT; continue; }
    const index = group.findIndex((chapter) => chapter.id === targetId);
    if (index >= 0) return top + CHAPTER_HEADER_HEIGHT + index * CHAPTER_ROW_HEIGHT;
    top += CHAPTER_HEADER_HEIGHT + group.length * CHAPTER_ROW_HEIGHT;
  }
  return null;
}