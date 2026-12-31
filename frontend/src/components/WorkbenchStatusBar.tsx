import { useEffect, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { SaveStatus } from "../editor/useChapterEditor";
import { CHAPTER_STATUS_HINTS } from "../lib/aiScope";
import type { BackupStatus, ChapterMetadata, Project, WritingStats } from "../types";
import { Icon } from "./Icon";

/** Full status wording, shown in the status detail popover (moved from the right rail). */
const STATUS_TEXT: Record<SaveStatus, string> = {
  loading: "正在读取章节", clean: "正文已保存", pending: "正在记录编辑",
  dirty: "恢复日志已记录", saving: "正在保存正文", saved: "正文已保存",
  offline: "本地连接中断", conflict: "检测到版本冲突",
  readonly: "项目处于只读保护", recovery: "存在待恢复版本",
  "recovery-invalid": "恢复数据需处置", error: "写入尚未完成",
};

const WARNING_STATUSES: SaveStatus[] = [
  "offline", "conflict", "readonly", "recovery", "recovery-invalid", "error",
];

/** Human-readable, actionable hints for server read-only reason codes. */
const REASON_HINTS: Record<string, string> = {
  RECOVERY_CANDIDATES: "有未接管的恢复候选，请打开章节接管或以磁盘为准丢弃。",
  RECOVERY_INVALID: "恢复日志校验失败，请在章节内处置损坏的恢复数据。",
  RECOVERY_LOG_INVALID: "恢复日志格式损坏，请以磁盘为准丢弃。",
  RECOVERY_CHAIN_BROKEN: "恢复日志哈希链断裂，请以磁盘为准丢弃。",
  RECOVERY_CHECKSUM_MISMATCH: "恢复日志校验和不匹配，请以磁盘为准丢弃。",
  JOURNAL_RECOVERY_FAILED: "中断事务恢复失败，请检查书库目录。",
  BIBLE_INVALID: "作品设定文件校验失败，请修复设定圣经。",
  HEALTH_CHECK_FAILED: "数据体检未通过，请查看健康报告。",
};

const EMPTY_REASONS: string[] = [];

/** Describe durable persistence without treating failures as saved content. */
export function editorPersistenceLabel(status: SaveStatus): string {
  if (status === "clean" || status === "saved") return "正文已落盘";
  if (["pending", "dirty", "saving"].includes(status)) {
    return "有未落盘的改动 · 失焦或 Ctrl S 立即保存";
  }
  if (status === "loading") return "正在读取正文…";
  if (status === "offline") return "离线 · 草稿尚未落盘";
  if (status === "error") return "保存失败 · 草稿尚未落盘";
  return "正文未确认落盘 · 请先处理当前状态";
}

function formatSavedAt(value: Date | null): string {
  if (!value) return "尚未保存";
  return `最后保存 ${new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(value)}`;
}

function formatBackup(iso: string | null | undefined): string {
  if (!iso) return "未备份";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

function formatSyncAt(iso: string | null | undefined): string {
  if (!iso) return "尚未同步";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

function stateDescription(status: SaveStatus): string {
  if (status === "dirty") return "编辑已持久化，保存后更新 Markdown。";
  if (status === "recovery") return "为避免覆盖，当前正文已设为只读。";
  if (status === "recovery-invalid") return "磁盘正文可查看；损坏的恢复日志需人工处置后才能写入。";
  if (status === "readonly") return "项目只读已启用，请按上方原因处理后继续。";
  if (status === "pending" || status === "saving") return "请稍候，正在确认本地写入。";
  return "所有已确认修改均已写入本地书库。";
}

interface WorkbenchStatusBarProps {
  api: WorkbenchApi;
  project: Project;
  chapter: ChapterMetadata | null;
  /** Live word count in the editor (may differ from the persisted count while typing). */
  liveWords: number;
  savedWordCount: number;
  status: SaveStatus;
  message: string;
  lastSavedAt: Date | null;
  readOnly: boolean;
  readOnlyReasons?: string[];
  /** Bumped whenever a save/load lands so writing stats & sync state refresh. */
  savedToken: number;
  backupStatus: BackupStatus | null;
  pendingCandidates: number;
  recoveryCount: number;
  recoveryChapters: number;
  onOpenStats: () => void;
  onOpenBackup?: () => void;
  onRetry: () => void;
  onDisposeRecovery?: () => void;
}

/**
 * P0-2 底部统一状态栏（30px）：保存状态、字数（本章/今日/全书）、备份、待处理数与同步
 * 只在这里出现一次。异常状态（冲突/离线/恢复/只读）在右侧保存位给出「详情」浮层，
 * 重试与处置动作随浮层展开；右栏不再承担任何运行状态。
 */
export function WorkbenchStatusBar(props: WorkbenchStatusBarProps) {
  const {
    api, project, chapter, liveWords, savedWordCount, status, message, lastSavedAt,
    readOnly, savedToken, backupStatus, pendingCandidates, recoveryCount, recoveryChapters,
    onOpenStats, onOpenBackup, onRetry, onDisposeRecovery,
  } = props;
  const reasons = props.readOnlyReasons ?? EMPTY_REASONS;
  const [stats, setStats] = useState<WritingStats | null>(null);
  const [sync, setSync] = useState<{ configured: boolean; conflicts: number; lastSyncAt: string | null } | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);

  useEffect(() => {
    const fetchStats = (api as unknown as { getWritingStats?: WorkbenchApi["getWritingStats"] }).getWritingStats;
    if (typeof fetchStats !== "function") { setStats(null); return; }
    let active = true;
    void Promise.resolve(fetchStats.call(api, project.projectId)).then((next) => {
      if (active) setStats(next ?? null);
    }).catch(() => { if (active) setStats(null); });
    return () => { active = false; };
  }, [api, project.projectId, savedToken]);

  useEffect(() => {
    const fetchSync = (api as unknown as { getSyncStatus?: WorkbenchApi["getSyncStatus"] }).getSyncStatus;
    if (typeof fetchSync !== "function") { setSync(null); return; }
    let active = true;
    void Promise.resolve(fetchSync.call(api, project.projectId)).then((next) => {
      if (!active) return;
      setSync(next ? {
        configured: Boolean(next.configured),
        conflicts: next.openConflicts?.length ?? 0,
        lastSyncAt: next.lastSyncAt ?? null,
      } : null);
    }).catch(() => { if (active) setSync(null); });
    return () => { active = false; };
  }, [api, project.projectId, savedToken]);

  const warning = WARNING_STATUSES.includes(status) || reasons.length > 0;
  const dirty = liveWords !== savedWordCount;
  const goal = stats?.dailyGoalWords ?? 0;
  const today = stats?.todayWords ?? 0;
  const percent = goal > 0 ? Math.min(100, Math.round((today / goal) * 100)) : 0;
  const targetWords = stats?.targetWords ?? 0;
  const totalWords = stats?.totalWords ?? 0;
  const bookPercent = targetWords > 0 ? Math.min(100, Math.round((totalWords / targetWords) * 100)) : 0;
  const pending = pendingCandidates + recoveryCount;
  const elsewhere = Math.max(0, recoveryChapters - (status === "recovery" ? 1 : 0));

  useEffect(() => {
    if (!warning) setDetailOpen(false);
  }, [warning]);

  return (
    <footer className="workbench-statusbar" aria-label="工作台状态栏">
      <div className="statusbar-left">
        <span className="statusbar-project" title={`当前作品：${project.name}`}>{project.name}</span>
        <span className="statusbar-sep" aria-hidden="true">·</span>
        <span className="statusbar-chapter" title={chapter ? `${chapter.volume} · 第 ${chapter.order} 章` : "未选择章节"}>
          {chapter ? chapter.title : "未选择章节"}</span>
        {chapter && (
          <span className="statusbar-status" data-status={chapter.status}
            title={`章节状态 · ${CHAPTER_STATUS_HINTS[chapter.status]}`}>{chapter.status}</span>
        )}
        <span className="statusbar-sep" aria-hidden="true">·</span>
        <button type="button" className="statusbar-words" onClick={onOpenStats} title="打开写作统计">
          本章 <strong>{liveWords.toLocaleString("zh-CN")}</strong> 字
          {dirty && <em> · 保存后同步</em>}
        </button>
        {stats && (goal > 0 ? (
          <span className="statusbar-stat" title="今日字数 / 日更目标">
            今日 <strong>{today.toLocaleString("zh-CN")}</strong> / {goal.toLocaleString("zh-CN")} 字
            <em>{percent}%</em>
          </span>
        ) : (
          <span className="statusbar-stat" title="尚未设置日更目标">今日 {today.toLocaleString("zh-CN")} 字</span>
        ))}
        {stats && targetWords > 0 && (
          <span className="statusbar-stat" title="全书字数 / 全书目标">
            全书 <strong>{totalWords.toLocaleString("zh-CN")}</strong> / {targetWords.toLocaleString("zh-CN")} 字
            <em>{bookPercent}%</em>
          </span>
        )}
      </div>
      <div className="statusbar-right">
        {pending > 0 ? (
          <span className="statusbar-item is-pending"
            title={`候选 ${pendingCandidates} 个待定 · 本章待恢复 ${recoveryCount} 个${elsewhere ? ` · 其他章节待恢复 ${elsewhere} 个` : ""}`}>
            待处理 <strong>{pending}</strong>
          </span>
        ) : (
          <span className="statusbar-item" title="没有待定候选或待恢复版本">待处理 0</span>
        )}
        {onOpenBackup && (
          <button type="button" className="statusbar-button" onClick={onOpenBackup} title="打开备份与恢复">
            <Icon name="backup" className="h-3.5 w-3.5" />备份 {formatBackup(backupStatus?.lastSuccessAt)}
          </button>
        )}
        {sync && (
          <span className={`statusbar-item ${sync.conflicts > 0 ? "is-warning" : ""}`}
            title={sync.configured ? `云端同步目录已配置 · ${formatSyncAt(sync.lastSyncAt)}` : "尚未配置云端同步"}>
            {!sync.configured ? "同步未配置" : sync.conflicts > 0
              ? `同步冲突 ${sync.conflicts}` : `已同步 ${formatSyncAt(sync.lastSyncAt)}`}
          </span>
        )}
        <div id="editor-status-hint" className={`statusbar-save ${warning ? "is-warning" : ""}`}
          aria-label="正文保存状态" aria-live="polite">
          <span className="statusbar-dot" aria-hidden="true" />
          <span className="statusbar-save-label">{editorPersistenceLabel(status)}</span>
          <span className="statusbar-save-time">{formatSavedAt(lastSavedAt)}</span>
          {warning && (
            <button type="button" className="statusbar-detail-button" aria-expanded={detailOpen}
              onClick={() => setDetailOpen((value) => !value)}>
              {detailOpen ? "收起" : "详情"}</button>
          )}
        </div>
      </div>
      {detailOpen && warning && (
        <div className="statusbar-popover" role="region" aria-label="状态详情">
          <div className="statusbar-popover-head">
            <Icon name="alert" className="h-4 w-4" />
            <strong>{STATUS_TEXT[status]}</strong>
          </div>
          <p>{message || stateDescription(status)}</p>
          {["offline", "error"].includes(status) && (
            <button type="button" className="secondary-button statusbar-popover-action" onClick={onRetry}>
              <Icon name="retry" />重试本地连接</button>
          )}
          {status === "recovery-invalid" && onDisposeRecovery && (
            <button type="button" className="secondary-button statusbar-popover-action" onClick={onDisposeRecovery}>
              <Icon name="recovery" />以磁盘为准并处置恢复数据</button>
          )}
          {reasons.length > 0 && (
            <ul className="readonly-reasons">
              {reasons.map((code) => (
                <li key={code}><code>{code}</code><span>{REASON_HINTS[code] ?? "请按提示处理后重试。"}</span></li>
              ))}
            </ul>
          )}
          {readOnly && <p className="statusbar-popover-note">只读保护期间可查看正文与处理恢复候选，写入会被拒绝。</p>}
        </div>
      )}
    </footer>
  );
}
