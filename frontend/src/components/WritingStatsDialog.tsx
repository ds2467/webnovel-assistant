import { useCallback, useEffect, useMemo, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project, WritingStats } from "../types";
import { ModalWindow } from "./ModalWindow";

interface WritingStatsDialogProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  chapters: ChapterMetadata[];
  readOnly?: boolean;
}

/** Daily goal, 14-day writing trend, and whole-book progress in one dialog. */
export function WritingStatsDialog({ open, onClose, project, api, chapters, readOnly }: WritingStatsDialogProps) {
  const [stats, setStats] = useState<WritingStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [goalInput, setGoalInput] = useState("");
  const [targetInput, setTargetInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const next = await api.getWritingStats(project.projectId);
      setStats(next);
      setGoalInput(next.dailyGoalWords ? String(next.dailyGoalWords) : "");
      setTargetInput(next.targetWords ? String(next.targetWords) : "");
    } catch {
      setError("写作统计读取失败，请确认本地服务仍在运行。");
    } finally {
      setLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (open) {
      setFeedback("");
      void load();
    }
  }, [open, load]);

  const maxDay = useMemo(
    () => Math.max(1, ...(stats?.days ?? []).map((day) => day.words)),
    [stats],
  );
  const volumeWords = useMemo(() => {
    const map = new Map<string, number>();
    chapters.forEach((chapter) => map.set(chapter.volume, (map.get(chapter.volume) ?? 0) + chapter.wordCount));
    const largest = Math.max(1, ...[...map.values()]);
    return [...map.entries()].map(([name, words]) => ({
      name, words, percent: Math.round((words / largest) * 100),
    }));
  }, [chapters]);

  const saveGoals = async () => {
    if (saving || readOnly) return;
    const parseValue = (raw: string): number | null => {
      const trimmed = raw.trim();
      if (!trimmed) return null;
      const value = Number(trimmed);
      if (!Number.isFinite(value) || value < 0) return -1;
      return Math.floor(value);
    };
    const dailyGoal = parseValue(goalInput);
    const targetWords = parseValue(targetInput);
    if (dailyGoal === -1 || targetWords === -1) {
      setFeedback("目标字数需要是非负整数，留空表示不设目标。");
      return;
    }
    setSaving(true);
    setFeedback("");
    try {
      await api.updateProjectMetadata(project.projectId, {
        dailyGoalWords: dailyGoal || null,
        targetWords: targetWords || null,
      });
      await load();
      setFeedback("目标已保存。");
    } catch {
      setFeedback("目标保存失败，请稍后重试。");
    } finally {
      setSaving(false);
    }
  };

  if (!open) return null;

  const goal = stats?.dailyGoalWords ?? 0;
  const goalPercent = goal > 0 ? Math.min(100, Math.round(((stats?.todayWords ?? 0) / goal) * 100)) : 0;

  return (
    <ModalWindow label="写作统计" title="写作统计与目标" onClose={onClose}>
      <div className="stats-dialog">
        {error && <p className="s1-error" role="alert">{error}</p>}
        {loading && !stats && <p className="s1-hint">正在统计字数…</p>}
        {stats && (
          <>
            <div className="stats-cards">
              <div className="stats-card"><span>总字数</span><strong>{stats.totalWords.toLocaleString("zh-CN")}</strong></div>
              <div className="stats-card"><span>今日码字</span><strong>{stats.todayWords.toLocaleString("zh-CN")}</strong></div>
              <div className="stats-card"><span>连续码字</span><strong>{stats.streakDays} 天</strong></div>
              <div className="stats-card"><span>章节 / 定稿</span><strong>{stats.chapterCount} / {stats.finishedCount}</strong></div>
            </div>

            <section className="stats-section" aria-label="全书进度">
              <div className="stats-section-head">
                <strong>全书进度</strong>
                <span>
                  {stats.targetWords
                    ? `${stats.totalWords.toLocaleString("zh-CN")} / ${stats.targetWords.toLocaleString("zh-CN")} 字（${stats.progressPercent}%）`
                    : `已写 ${stats.totalWords.toLocaleString("zh-CN")} 字，尚未设置全书目标`}
                </span>
              </div>
              <div className="stats-progress" role="progressbar" aria-label="全书目标进度"
                aria-valuenow={Math.round(stats.progressPercent)} aria-valuemin={0} aria-valuemax={100}>
                <span style={{ width: `${Math.min(100, stats.progressPercent)}%` }} />
              </div>
              <div className="stats-section-head mt-3">
                <strong>今日日更</strong>
                <span>
                  {goal > 0
                    ? `${stats.todayWords.toLocaleString("zh-CN")} / ${goal.toLocaleString("zh-CN")} 字（${goalPercent}%）`
                    : "尚未设置每日目标"}
                </span>
              </div>
              <div className="stats-progress" role="progressbar" aria-label="今日目标进度"
                aria-valuenow={goalPercent} aria-valuemin={0} aria-valuemax={100}>
                <span style={{ width: `${goalPercent}%` }} />
              </div>
            </section>

            <section className="stats-section" aria-label="近14天码字趋势">
              <div className="stats-section-head">
                <strong>近 14 天码字趋势</strong>
                <span>本周累计 {stats.weekWords.toLocaleString("zh-CN")} 字</span>
              </div>
              <div className="stats-chart" role="img"
                aria-label={`近14天码字趋势，今日 ${stats.todayWords} 字`}>
                {stats.days.map((day) => (
                  <div key={day.date} className="stats-bar-column" title={`${day.date}：${day.words} 字`}>
                    <span className="stats-bar-value">{day.words > 0 ? day.words : ""}</span>
                    <div className="stats-bar-track">
                      <span className="stats-bar-fill"
                        style={{ height: `${day.words > 0 ? Math.max(6, (day.words / maxDay) * 100) : 0}%` }} />
                    </div>
                    <span className="stats-bar-label">{day.date.slice(5)}</span>
                  </div>
                ))}
              </div>
            </section>

            {volumeWords.length > 0 && (
              <section className="stats-section" aria-label="分卷字数分布">
                <div className="stats-section-head"><strong>分卷字数</strong><span>按当前分卷统计</span></div>
                {volumeWords.map((item) => (
                  <div key={item.name} className="stats-volume-row">
                    <span className="stats-volume-name">{item.name}</span>
                    <div className="stats-progress flex-1">
                      <span style={{ width: `${item.percent}%` }} />
                    </div>
                    <span className="stats-volume-words">{item.words.toLocaleString("zh-CN")}</span>
                  </div>
                ))}
              </section>
            )}

            <section className="stats-section" aria-label="目标设置">
              <div className="stats-section-head"><strong>写作目标</strong><span>留空表示不设目标</span></div>
              <div className="stats-goal-row">
                <label>
                  <span>每日字数目标</span>
                  <input className="form-input" type="number" min={0} aria-label="每日字数目标"
                    value={goalInput} disabled={readOnly || saving} placeholder="如 2000"
                    onChange={(event) => setGoalInput(event.target.value)} />
                </label>
                <label>
                  <span>全书目标字数</span>
                  <input className="form-input" type="number" min={0} aria-label="全书目标字数"
                    value={targetInput} disabled={readOnly || saving} placeholder="如 300000"
                    onChange={(event) => setTargetInput(event.target.value)} />
                </label>
                <button type="button" className="primary-button" disabled={readOnly || saving}
                  onClick={() => void saveGoals()}>{saving ? "保存中…" : "保存目标"}</button>
              </div>
              {feedback && <p className="stats-feedback" role="status">{feedback}</p>}
            </section>
          </>
        )}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={() => void load()} disabled={loading}>
            {loading ? "刷新中…" : "刷新统计"}
          </button>
          <button type="button" className="secondary-button" onClick={onClose}>关闭</button>
        </div>
      </div>
    </ModalWindow>
  );
}