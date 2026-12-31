import type { ChapterMetadata } from "../types";
import { Icon } from "./Icon";

interface ChapterTabsProps {
  /** 已打开的章节标签（最近打开在前，最多 8 个）。 */
  openTabs: ChapterMetadata[];
  /** 当前激活的标签：今日页或某个章节。 */
  activeId: string | null;
  todayOpen: boolean;
  splitOpen: boolean;
  onSelectTab: (chapterId: string) => void;
  onSelectToday: () => void;
  onCloseTab: (chapterId: string) => void;
  onToggleSplit: () => void;
}

/**
 * P1-2：章节标签栏。固定「今日」标签在最前，最近打开的章节跟在其后；
 * 标签可关闭；右侧「拆分」开关展开只读参考槽（P1-4 资料槽的正文侧容器）。
 */
export function ChapterTabs({
  openTabs, activeId, todayOpen, splitOpen,
  onSelectTab, onSelectToday, onCloseTab, onToggleSplit,
}: ChapterTabsProps) {
  if (openTabs.length === 0 && !todayOpen && !splitOpen) return null;
  return (
    <div className="chapter-tabs" role="tablist" aria-label="章节标签">
      <button type="button" role="tab" aria-selected={todayOpen}
        className={`chapter-tab ${todayOpen ? "is-active" : ""}`} onClick={onSelectToday}>
        <Icon name="spark" />今日
      </button>
      {openTabs.map((chapter) => {
        const active = !todayOpen && chapter.id === activeId;
        return (
          <div key={chapter.id} className={`chapter-tab-wrap ${active ? "is-active" : ""}`}>
            <button type="button" role="tab" aria-selected={active}
              className={`chapter-tab ${active ? "is-active" : ""}`}
              title={`${chapter.volume} · 第 ${chapter.order} 章 ${chapter.title}`}
              onClick={() => onSelectTab(chapter.id)}>
              <span className="chapter-status-dot" data-status={chapter.status} aria-hidden="true" />
              <span className="chapter-tab-name">{chapter.title}</span>
            </button>
            <button type="button" className="chapter-tab-close" aria-label={`关闭标签 ${chapter.title}`}
              title="关闭标签" onClick={() => onCloseTab(chapter.id)}>×</button>
          </div>
        );
      })}
      <button type="button" className="chapter-tab chapter-tab-split" aria-pressed={splitOpen}
        title="向右拆分：并排查看大纲或另一章（只读）"
        onClick={onToggleSplit}>
        <Icon name="panel" />拆分
      </button>
    </div>
  );
}
