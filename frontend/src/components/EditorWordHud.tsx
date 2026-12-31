import { useEffect, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { WritingStats } from "../types";
import { countWords } from "../editor/wordCount";

interface EditorWordHudProps {
  api: WorkbenchApi;
  projectId: string;
  body: string;
  /** Word count of the last persisted body; differs from live count while typing. */
  savedWordCount: number;
  /** Changes whenever a save/load lands so daily totals refresh. */
  savedToken: number;
  onOpenStats?: () => void;
  /** 关闭浮层（收回到状态栏）；传入时右上角显示关闭按钮。 */
  onClose?: () => void;
}

/**
 * Floating word-target HUD: live chapter count, today's words against the daily
 * goal, and whole-book progress when a target exists. Stats are optional: older
 * API fakes without getWritingStats still show the live chapter count.
 * P0-2 起默认关闭：同样的信息已并入底部状态栏，此浮层是可关闭的可选增强。
 */
export function EditorWordHud({
  api, projectId, body, savedWordCount, savedToken, onOpenStats, onClose,
}: EditorWordHudProps) {
  const [stats, setStats] = useState<WritingStats | null>(null);
  const [statsError, setStatsError] = useState(false);
  const liveWords = countWords(body);
  const dirty = liveWords !== savedWordCount;

  useEffect(() => {
    const fetchStats = (api as unknown as { getWritingStats?: WorkbenchApi["getWritingStats"] }).getWritingStats;
    if (typeof fetchStats !== "function") {
      setStats(null);
      return;
    }
    let active = true;
    setStatsError(false);
    void Promise.resolve(fetchStats.call(api, projectId)).then((next) => {
      if (!active) return;
      setStats(next ?? null);
    }).catch(() => {
      if (!active) return;
      setStats(null);
      setStatsError(true);
    });
    return () => { active = false; };
  }, [api, projectId, savedToken]);

  const goal = stats?.dailyGoalWords ?? 0;
  const today = stats?.todayWords ?? 0;
  const percent = goal > 0 ? Math.min(100, Math.round((today / goal) * 100)) : 0;
  const targetWords = stats?.targetWords ?? 0;
  const totalWords = stats?.totalWords ?? 0;
  const bookPercent = targetWords > 0
    ? Math.min(100, Math.round((totalWords / targetWords) * 100)) : 0;

  return (
    <aside className="editor-word-hud" aria-label="字数目标 HUD">
      {onClose && (
        <button type="button" className="word-hud-close" aria-label="关闭字数 HUD" title="关闭浮层，字数与进度仍在底部状态栏" onClick={onClose}>
          ×
        </button>
      )}
      <div className="word-hud-row word-hud-chapter">
        <span className="word-hud-label">本章</span>
        <strong>{liveWords.toLocaleString("zh-CN")}</strong>
        <span>字</span>
        {dirty && <em className="word-hud-dirty">保存后同步</em>}
      </div>
      {stats && (
        <div className="word-hud-row">
          <span className="word-hud-label">今日</span>
          {goal > 0 ? (
            <>
              <strong>{today.toLocaleString("zh-CN")}</strong>
              <span>/ {goal.toLocaleString("zh-CN")} 字</span>
              <span className="word-hud-percent">{percent}%</span>
            </>
          ) : (
            <span>未设日更目标</span>
          )}
        </div>
      )}
      {stats && goal > 0 && (
        <div className="word-hud-bar" role="progressbar" aria-label="日更目标进度"
          aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
          <span style={{ width: `${percent}%` }} />
        </div>
      )}
      {stats && targetWords > 0 && (
        <div className="word-hud-row word-hud-book">
          <span className="word-hud-label">全书</span>
          <strong>{totalWords.toLocaleString("zh-CN")}</strong>
          <span>/ {targetWords.toLocaleString("zh-CN")} 字</span>
          <span className="word-hud-percent">{bookPercent}%</span>
        </div>
      )}
      {statsError && <p className="word-hud-error">写作统计暂不可用，仅显示本章实时字数</p>}
      {onOpenStats && (
        <button type="button" className="word-hud-link" onClick={onOpenStats}>写作统计</button>
      )}
    </aside>
  );
}
