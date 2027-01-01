import { useEffect, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { BackupStatus, ChapterMetadata, ChapterRecord, Project, WritingStats } from "../types";
import { Icon } from "./Icon";

interface TodayPanelProps {
  project: Project;
  api: WorkbenchApi;
  chapters: ChapterMetadata[];
  selectedId: string | null;
  /** 变化时重新拉取写作统计（与底部状态栏共用 savedToken 语义）。 */
  savedToken: number;
  pendingCandidates: number;
  recoveryCount: number;
  recoveryChapters: number;
  backupStatus: BackupStatus | null;
  readOnly: boolean;
  /** 收工后落到今日页时为 true：显示收工总结语气。 */
  justWrappedUp?: boolean;
  onOpenChapter: (chapterId: string) => void;
  onOpenPlanning: (tool: "memo" | "bible" | "outline") => void;
  onOpenStats: () => void;
  onOpenBackup?: () => void;
  /** 回到正文写作。 */
  onStartWriting: () => void;
}

interface ContinueCard {
  chapter: ChapterMetadata;
  preview: string;
}

const SHORTCUTS: Array<[string, string]> = [
  ["Ctrl S", "保存正文"],
  ["Ctrl K", "命令面板"],
  ["Ctrl Shift F", "专注写作"],
  ["Ctrl Alt ← / →", "上一章 / 下一章"],
];

function formatClock(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

function tailPreview(body: string): string {
  const trimmed = body.trim();
  if (!trimmed) return "这一章还没有正文。";
  const compact = trimmed.replace(/\s+/g, " ");
  return compact.length > 48 ? `…${compact.slice(-48)}` : compact;
}

/**
 * P1-1：工作台的「今日」页。空项目默认打开、收工后落到这里：
 * 继续写作、今日进度、下一步建议、待处理与快捷键，把分散的
 * 统计 / 恢复 / 候选 / 备份能力串成每天开工的第一屏。
 */
export function TodayPanel(props: TodayPanelProps) {
  const {
    project, api, chapters, selectedId, savedToken, pendingCandidates,
    recoveryCount, recoveryChapters, backupStatus, readOnly,
    justWrappedUp = false,
  } = props;

  const [syncConflicts, setSyncConflicts] = useState(0);

  const [stats, setStats] = useState<WritingStats | null>(null);
  const [continueCard, setContinueCard] = useState<ContinueCard | null>(null);

  useEffect(() => {
    let alive = true;
    // 继续写作：优先当前章节，否则取最近更新的一章；预览取末句。
    const target = chapters.find((item) => item.id === selectedId)
      ?? [...chapters].sort((a, b) => (b.updatedAt ?? "").localeCompare(a.updatedAt ?? ""))[0] ?? null;
    if (!target) { setContinueCard(null); return () => { alive = false; }; }
    setContinueCard({ chapter: target, preview: "" });
    api.getChapter(project.projectId, target.id)
      .then((record: ChapterRecord) => {
        if (alive) setContinueCard({ chapter: target, preview: tailPreview(record.body) });
      })
      .catch(() => { /* 预览失败只影响文案，不阻塞今日页 */ });
    return () => { alive = false; };
  }, [api, project.projectId, chapters, selectedId]);

  useEffect(() => {
    const fetchSync = (api as unknown as { getSyncStatus?: WorkbenchApi["getSyncStatus"] }).getSyncStatus;
    if (typeof fetchSync !== "function") { setSyncConflicts(0); return; }
    let active = true;
    void Promise.resolve(fetchSync.call(api, project.projectId)).then((next) => {
      if (active) setSyncConflicts(next?.openConflicts?.length ?? 0);
    }).catch(() => { if (active) setSyncConflicts(0); });
    return () => { active = false; };
  }, [api, project.projectId, savedToken]);

  useEffect(() => {
    let alive = true;
    if (typeof api.getWritingStats !== "function") { setStats(null); return; }
    api.getWritingStats(project.projectId)
      .then((next: WritingStats) => { if (alive) setStats(next); })
      .catch(() => { if (alive) setStats(null); });
    return () => { alive = false; };
  }, [api, project.projectId, savedToken]);

  const goal = stats?.dailyGoalWords ?? null;
  const today = stats?.todayWords ?? 0;
  const goalPercent = goal && goal > 0 ? Math.min(100, Math.round((today / goal) * 100)) : null;
  const bookPercent = stats?.progressPercent ?? null;

  // 下一步建议：按项目状态给出唯一的第一件事。
  const suggestion = (() => {
    if (chapters.length === 0) {
      return { icon: "plus" as const, text: "书库还是空的：写下第一章，故事便开始了。", action: null };
    }
    if ((stats?.draftCount ?? 0) > 0 && (stats?.finishedCount ?? 0) === 0 && (stats?.chapterCount ?? 0) > 2) {
      return {
        icon: "panel" as const,
        text: "前几章已有草稿：去「创意」用 AI 规划这一卷的结构与细纲，已成稿的可在顶部「大纲与章卡」查阅。",
        action: "outline" as const,
      };
    }
    if ((stats?.finishedCount ?? 0) > 0 && (stats?.draftCount ?? 0) === 0) {
      return { icon: "book" as const, text: "当前没有在写的草稿：开新一章，或复盘已有定稿。", action: "outline" as const };
    }
    return { icon: "spark" as const, text: "继续写当前章节；卡住时先看备忘录里的提醒。", action: "memo" as const };
  })();

  const pendingRows: Array<{ label: string; value: string; warn: boolean; action?: () => void }> = [
    recoveryCount > 0
      ? { label: "待恢复版本", value: `${recoveryCount} 章${recoveryChapters !== recoveryCount ? `（共 ${recoveryChapters} 个候选）` : ""}`, warn: true }
      : { label: "待恢复版本", value: "无", warn: false },
    { label: "待处理候选稿", value: pendingCandidates > 0 ? `${pendingCandidates} 条` : "无", warn: pendingCandidates > 0 },
    { label: "同步冲突", value: syncConflicts > 0 ? `${syncConflicts} 处` : "无", warn: syncConflicts > 0 },
    {
      label: "备份",
      value: backupStatus?.lastSuccessAt ? `最近 ${formatClock(backupStatus.lastSuccessAt)}` : "尚未备份",
      warn: !backupStatus?.lastSuccessAt,
      action: props.onOpenBackup,
    },
  ];

  const dateText = new Intl.DateTimeFormat("zh-CN",
    { month: "long", day: "numeric", weekday: "long" }).format(new Date());

  return (
    <section className="today-panel" role="region" aria-label="今日">
      <header className="today-head">
        <div>
          <p className="eyebrow">{justWrappedUp ? "收工总结" : "今日"}</p>
          <h1>{justWrappedUp ? "今天到这里，辛苦了。" : dateText}</h1>
          {justWrappedUp && <p className="today-sub">正文已保存并落盘；下面是今天的进度与明天的第一件事。</p>}
        </div>
        <button type="button" className="secondary-button today-start" onClick={props.onStartWriting}
          disabled={chapters.length === 0 && !continueCard}>
          {chapters.length === 0 ? "先去新建章节" : "回到写作"}
        </button>
      </header>

      <div className="today-grid">
        {continueCard && (
          <button type="button" className="today-card today-continue" onClick={() => props.onOpenChapter(continueCard.chapter.id)}>
            <p className="today-card-title">继续写作</p>
            <p className="today-chapter">
              第 {continueCard.chapter.order} 章 · {continueCard.chapter.title}
              <span className="chapter-status-dot" data-status={continueCard.chapter.status} aria-hidden="true" />
              <em>{continueCard.chapter.status}</em>
            </p>
            <p className="today-preview">{continueCard.preview}</p>
            <span className="today-cta">打开这一章 →</span>
          </button>
        )}

        <div className="today-card" aria-label="今日进度">
          <p className="today-card-title">今日进度</p>
          <p className="today-number">
            <strong>{today.toLocaleString("zh-CN")}</strong> 字
            {goal ? <em> / 目标 {goal.toLocaleString("zh-CN")}</em> : <em> · 未设目标</em>}
          </p>
          {goalPercent !== null && (
            <div className="today-bar" aria-hidden="true"><span style={{ width: `${goalPercent}%` }} /></div>
          )}
          <p className="today-meta">
            {stats ? <>连续写作 <strong>{stats.streakDays}</strong> 天 · 本周 {stats.weekWords.toLocaleString("zh-CN")} 字</> : "统计不可用"}
            {bookPercent !== null && <> · 全书进度 <strong>{bookPercent}%</strong></>}
            <button type="button" className="link-button" onClick={props.onOpenStats}>写作统计</button>
          </p>
        </div>

        <div className="today-card" aria-label="下一步建议">
          <p className="today-card-title">下一步建议</p>
          <p className="today-suggestion">
            <Icon name={suggestion.icon} />
            <span>{suggestion.text}</span>
          </p>
          {suggestion.action && (
            <button type="button" className="secondary-button today-action"
              disabled={readOnly}
              onClick={() => props.onOpenPlanning(suggestion.action!)}>
              {suggestion.action === "outline" ? "打开大纲与章卡" : "打开备忘录"}
            </button>
          )}
        </div>

        <div className="today-card" aria-label="待处理">
          <p className="today-card-title">待处理</p>
          <ul className="today-pending">
            {pendingRows.map((row) => (
              <li key={row.label} className={row.warn ? "is-warn" : ""}>
                <span>{row.label}</span>
                <span className="today-pending-value">
                  {row.value}
                  {row.action && (
                    <button type="button" className="link-button" onClick={row.action}>
                      {backupStatus?.lastSuccessAt ? "查看" : "去备份"}
                    </button>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div className="today-card" aria-label="小技巧与快捷键">
          <p className="today-card-title">小技巧</p>
          <ul className="today-shortcuts">
            {SHORTCUTS.map(([keys, desc]) => (
              <li key={keys}><kbd>{keys}</kbd><span>{desc}</span></li>
            ))}
          </ul>
          <p className="today-meta">章节状态只影响整理与筛选，四种状态都会进入 AI 上下文。</p>
        </div>
      </div>
    </section>
  );
}
