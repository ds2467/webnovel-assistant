import type { ChapterMetadata, ForeshadowView } from "../types";
import { HintTip } from "./HintTip";

interface ForeshadowTimelineProps {
  items: ForeshadowView[];
  chapters: ChapterMetadata[];
}

function chapterOrder(
  chapterId: string | null,
  chapterById: Map<string, ChapterMetadata>,
): number | null {
  if (!chapterId) return null;
  const chapter = chapterById.get(chapterId);
  if (chapter) return chapter.order;
  const matched = /^c-(\d+)$/.exec(chapterId);
  return matched ? Number(matched[1]) : null;
}

/** P1-9: chapter-ordered timeline of planted / expected / resolved foreshadows. */
export function ForeshadowTimeline({ items, chapters }: ForeshadowTimelineProps) {
  if (items.length === 0) return null;
  const chapterById = new Map(chapters.map((chapter) => [chapter.id, chapter]));
  const ordered = [...items].sort((left, right) => (
    (chapterOrder(left.entry.plantedChapterId, chapterById) ?? 0)
    - (chapterOrder(right.entry.plantedChapterId, chapterById) ?? 0)
  ));

  return (
    <section className="foreshadow-timeline" aria-label="伏笔时间线">
      <div className="foreshadow-timeline-head">
        <h5>伏笔时间线</h5>
        <span className="s1-hint"><HintTip>按埋点章节顺序查看回收位置与预计回收章</HintTip></span>
      </div>
      <ol className="foreshadow-timeline-list">
        {ordered.map((view) => {
          const entry = view.entry;
          const plantedOrder = chapterOrder(entry.plantedChapterId, chapterById);
          const plantedTitle = chapterById.get(entry.plantedChapterId)?.title;
          const resolvedOrder = chapterOrder(entry.resolvedChapterId, chapterById);
          const resolvedTitle = entry.resolvedChapterId
            ? chapterById.get(entry.resolvedChapterId)?.title : undefined;
          const expected = entry.expectedChapterStart
            ? (entry.expectedChapterEnd && entry.expectedChapterEnd !== entry.expectedChapterStart
              ? `第${entry.expectedChapterStart}-${entry.expectedChapterEnd}章`
              : `第${entry.expectedChapterStart}章`)
            : "";
          const status = entry.status === "已回收" ? "已回收" : view.due ? "待回收" : "跟踪中";
          return (
            <li key={entry.id} className={`foreshadow-timeline-item ${view.due ? "is-due" : ""}`}>
              <div className="foreshadow-timeline-track">
                <span className="foreshadow-marker is-planted">
                  埋点 · {plantedOrder ? `第${plantedOrder}章` : entry.plantedChapterId}
                  {plantedTitle ? ` ${plantedTitle}` : ""}
                </span>
                <span className="foreshadow-arrow" aria-hidden="true">→</span>
                {entry.status === "已回收" && entry.resolvedChapterId ? (
                  <span className="foreshadow-marker is-resolved">
                    回收 · {resolvedOrder ? `第${resolvedOrder}章` : entry.resolvedChapterId}
                    {resolvedTitle ? ` ${resolvedTitle}` : ""}
                  </span>
                ) : expected ? (
                  <span className="foreshadow-marker is-expected">
                    预计回收 · {expected}
                    {entry.expectedVolume ? `（${entry.expectedVolume}）` : ""}
                  </span>
                ) : (
                  <span className="foreshadow-marker is-pending">未设预计回收章</span>
                )}
                <span className={`foreshadow-timeline-status ${view.due ? "is-due" : ""}`}>{status}</span>
              </div>
              <p>{entry.type}：{entry.plantedExcerpt}</p>
            </li>
          );
        })}
      </ol>
    </section>
  );
}