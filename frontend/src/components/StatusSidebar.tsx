import { useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { SaveStatus } from "../editor/useChapterEditor";
import { DIALOG_TOOLS, DIALOG_VISIBLE, RAIL_TOOLS, RELEASE_SCOPE, toolLabel } from "../scope";
import type { RailTab } from "../useAssistantRail";
import type { BackupStatus, CandidateMode, CandidateView, ChapterMetadata, Project, Snapshot } from "../types";
import { CandidatePanel } from "./CandidatePanel";
import { ContinueWorkspace } from "./ContinueWorkspace";
import { DeflavorWorkspace } from "./DeflavorWorkspace";
import { DraftWorkspace } from "./DraftWorkspace";
import { Icon, type IconName } from "./Icon";
import { MaterialWorkspace } from "./MaterialWorkspace";
import { OutlineWorkspace } from "./OutlineWorkspace";
import { ReviewWorkspace } from "./ReviewWorkspace";
import { SnapshotPanel } from "./SnapshotPanel";

interface StatusSidebarProps {
  status: SaveStatus;
  recoveryCount: number;
  /** Chapters across the project that still hold recovery candidates. */
  recoveryChapters: number;
  recoveryBody: string;
  message: string;
  snapshots: Snapshot[];
  snapshotLoading: boolean;
  snapshotError?: string;
  rollbackDisabled: boolean;
  /** A9 candidate inbox for the open chapter. */
  chapterId: string;
  chapterBody: string;
  candidates: CandidateView[];
  candidateLoading: boolean;
  candidateError?: string;
  candidateBusy: boolean;
  candidateAdoptDisabled: boolean;
  candidateBaselineFor?: (candidateId: string) => string | null;
  onCreateCandidate: (title: string, text: string) => Promise<boolean>;
  onAdoptCandidate: (candidateId: string, mode: CandidateMode) => void;
  onDismissCandidate: (candidateId: string) => void;
  onRollbackCandidate: (candidateId: string) => void;
  readOnly?: boolean;
  /** Server-reported reason codes that keep the project read-only. */
  readOnlyReasons?: string[];
  /** 右栏查询区所需；缺失时（例如单测只渲染状态栏）不渲染查询。 */
  project?: Project;
  api?: WorkbenchApi;
  /** 当前打开的章节元数据，供 AI 助手页签生成草稿使用。 */
  chapter?: ChapterMetadata | null;
  /** 右栏助手槽页签与宽度（由 Workbench 持有，cross-render 保留状态）。 */
  railTabs?: readonly RailTab[];
  railTab?: RailTab;
  onRailTabChange?: (tab: RailTab) => void;
  railDragging?: boolean;
  onRailResizeStart?: (event: React.PointerEvent<HTMLDivElement>) => void;
  backupStatus?: BackupStatus | null;
  onClose: () => void;
  onRetry: () => void;
  onAdoptRecovery: () => void;
  onDisposeRecovery?: () => void;
  onCreateSnapshot: (reason: string) => void;
  onRollbackSnapshot: (snapshotId: string) => void;
  onOpenExport: () => void;
  onOpenBackup?: () => void;
  onOpenArchive?: () => void;
  onOpenBible?: () => void;
  onOpenOutline?: () => void;
  onOpenTools?: () => void;
}

const statusText: Record<SaveStatus, string> = {
  loading: "正在读取章节", clean: "正文已保存", pending: "正在记录编辑",
  dirty: "恢复日志已记录", saving: "正在保存正文", saved: "正文已保存",
  offline: "本地连接中断", conflict: "检测到版本冲突",
  readonly: "项目处于只读保护", recovery: "存在待恢复版本",
  "recovery-invalid": "恢复数据需处置", error: "写入尚未完成",
};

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

/** 右栏助手槽：「查 / 续写 / 审查 / 细纲 / 去味 / AI 助手」六页签并存，随后是本章状态与版本入口。 */
export function StatusSidebar(props: StatusSidebarProps) {
  const warning = ["offline", "conflict", "readonly", "recovery", "recovery-invalid", "error"].includes(props.status);
  const reasons = props.readOnlyReasons ?? [];
  const showAssistant = RAIL_TOOLS.length > 0 && props.project && props.api;
  const tabs = props.railTabs?.length
    ? props.railTabs
    : (["materials", "continue", "review", "outline", "deflavor", "draft"] as const);
  const active = props.railTab && tabs.includes(props.railTab) ? props.railTab : tabs[0];
  return (
    <aside className="status-sidebar" aria-label="助手与章节状态">
      {showAssistant && props.onRailResizeStart && (
        <div className={`rail-resizer${props.railDragging ? " is-dragging" : ""}`}
          role="separator" aria-label="拖拽调整助手栏宽度" aria-orientation="vertical"
          onPointerDown={props.onRailResizeStart} />
      )}
      <div className="status-inner">
        <div className="sidebar-heading"><span>助手</span>
          <button type="button" className="icon-button" onClick={props.onClose} aria-label="收起状态栏">
            <Icon name="close" className="h-4 w-4" /></button></div>
        {showAssistant && (
          <>
            {tabs.length > 1 && (
              <div className="rail-tabs" role="tablist" aria-label="助手槽">
                {tabs.map((tab) => (
                  <button key={tab} type="button" role="tab" aria-selected={active === tab}
                    className={`rail-tab ${active === tab ? "is-active" : ""}`}
                    onClick={() => props.onRailTabChange?.(tab)}>{toolLabel(tab)}</button>
                ))}
              </div>
            )}
            {/* 各工作面始终挂载、用 hidden 切换，保证切换页签不丢各自的输入与状态。 */}
            <section className="rail-section" aria-label={toolLabel(active)}>
              <div className="rail-query" hidden={active !== "materials"}>
                <MaterialWorkspace project={props.project!} api={props.api!} readOnly={!!props.readOnly} />
              </div>
              <div className="rail-query" hidden={active !== "continue"}>
                <ContinueWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "continue"} />
              </div>
              <div className="rail-query" hidden={active !== "review"}>
                <ReviewWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "review"} />
              </div>
              <div className="rail-query" hidden={active !== "outline"}>
                <OutlineWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "outline"} />
              </div>
              <div className="rail-query" hidden={active !== "deflavor"}>
                <DeflavorWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "deflavor"} />
              </div>
              <div className="rail-pane" hidden={active !== "draft"}>
                <DraftWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "draft"} />
              </div>
            </section>
          </>
        )}
        <section className="px-5 py-6">
          <div className={`save-state ${warning ? "is-warning" : ""}`}>
            <span className="state-icon"><Icon name={warning ? "alert" : "check"} /></span>
            <div><h2>{statusText[props.status]}</h2>
              <p>{props.message || stateDescription(props.status)}</p></div>
          </div>
          {props.status === "offline" && <button type="button" className="secondary-button mt-5 w-full" onClick={props.onRetry}>
            <Icon name="retry" className="h-4 w-4" />重试本地连接</button>}
          {props.status === "recovery-invalid" && props.onDisposeRecovery && (
            <button type="button" className="secondary-button mt-5 w-full" onClick={props.onDisposeRecovery}>
              <Icon name="recovery" className="h-4 w-4" />以磁盘为准并处置恢复数据</button>
          )}
          {reasons.length > 0 && (
            <ul className="readonly-reasons mt-4 space-y-1">
              {reasons.map((code) => (
                <li key={code}><code>{code}</code><span>{REASON_HINTS[code] ?? "请按提示处理后重试。"}</span></li>
              ))}
            </ul>
          )}
          <div className="recovery-indicator"><span className={warning ? "bg-accent" : "bg-[#6e8973]"} />
            {warning ? "自动写入保护已启用" : "恢复日志与 Markdown 存储正常"}</div>
        </section>
        <section className="border-t border-line px-5 py-5">
          <p className="section-kicker">版本与书库</p>
          <div className="mt-2 space-y-2">
            {RELEASE_SCOPE.bible && props.onOpenBible && (
              <ActiveAction icon="book" label="作品设定" detail="圣经单源" onClick={props.onOpenBible} />
            )}
            {RELEASE_SCOPE.outline && props.onOpenOutline && (
              <ActiveAction icon="panel" label="大纲与章卡" detail="结构规划" onClick={props.onOpenOutline} />
            )}
            {DIALOG_VISIBLE && props.onOpenTools && (
              <ActiveAction icon="backup" label="数据与回看" detail={DIALOG_TOOLS.map(toolLabel).join(" · ")}
                onClick={props.onOpenTools} />
            )}
            {props.chapterId && (
              <CandidatePanel key={props.chapterId} candidates={props.candidates}
                loading={props.candidateLoading} error={props.candidateError} busy={props.candidateBusy}
                readOnly={!!props.readOnly} adoptDisabled={props.candidateAdoptDisabled}
                rollbackDisabled={props.rollbackDisabled} chapterBody={props.chapterBody}
                baselineFor={props.candidateBaselineFor} onCreate={props.onCreateCandidate}
                onAdopt={props.onAdoptCandidate} onDismiss={props.onDismissCandidate}
                onRollback={props.onRollbackCandidate} />
            )}
            {RELEASE_SCOPE.snapshots && (
              <SnapshotPanel snapshots={props.snapshots} loading={props.snapshotLoading}
                error={props.snapshotError} rollbackDisabled={props.rollbackDisabled}
                readOnly={props.readOnly} onCreate={props.onCreateSnapshot} onRollback={props.onRollbackSnapshot} />
            )}
            <RecoveryAction enabled={props.status === "recovery"}
              detail={props.recoveryCount ? `${props.recoveryCount} 个候选` : undefined}
              elsewhere={Math.max(0, props.recoveryChapters - (props.status === "recovery" ? 1 : 0))}
              recoveryBody={props.recoveryBody} onAdopt={props.onAdoptRecovery} />
            {props.onOpenArchive && (
              <ActiveAction icon="shield" label="冲突与留档" detail="副本 · 隔离区"
                onClick={props.onOpenArchive} />
            )}
            <ActiveAction icon="export" label="导出作品" detail="整书 TXT" onClick={props.onOpenExport} />
            {RELEASE_SCOPE.backups && (props.onOpenBackup
              ? <ActiveAction icon="backup" label="备份与恢复"
                  detail={props.backupStatus?.lastSuccessAt
                    ? `上次 ${formatBackupTime(props.backupStatus.lastSuccessAt)}`
                    : "全量备份"}
                  onClick={props.onOpenBackup} />
              : <FutureAction icon="backup" label="备份与恢复" />)}
          </div>
        </section>
        <div className="mt-auto px-5 pb-6">
          <div className="shortcut-note"><p><kbd>Ctrl</kbd><span>+</span><kbd>S</kbd><span>立即保存</span></p>
            <p>失焦保存 · 30 秒空闲自动保存</p></div>
        </div>
      </div>
    </aside>
  );
}

function formatBackupTime(iso: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

function FutureAction({ icon, label, detail }: { icon: IconName; label: string; detail?: string }) {
  return <button type="button" disabled className="future-action" title="下一阶段开放">
    <Icon name={icon} /><span>{label}{detail && <small>{detail}</small>}</span><em>下一阶段开放</em></button>;
}

/** An enabled future-style action that opens a workflow dialog. */
function ActiveAction({ icon, label, detail, onClick }: {
  icon: IconName; label: string; detail?: string; onClick: () => void;
}) {
  return <button type="button" className="future-action is-active" onClick={onClick}>
    <Icon name={icon} /><span>{label}{detail && <small>{detail}</small>}</span><em>点击操作</em></button>;
}

/** Offer recovery adoption only when a candidate exists, with explicit confirmation. */
function RecoveryAction({
  enabled, detail, elsewhere, recoveryBody, onAdopt,
}: {
  enabled: boolean; detail?: string; elsewhere: number; recoveryBody: string; onAdopt: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  if (!enabled) {
    return <button type="button" disabled className="future-action"
      title={elsewhere ? "候选位于其他章节，请选择左侧标有「待恢复」的章节" : "存在待恢复版本时可用"}>
      <Icon name="recovery" /><span>恢复接管{detail && <small>{detail}</small>}</span>
      <em>{elsewhere ? `其他章节 ${elsewhere} 个待恢复` : "暂无待恢复"}</em></button>;
  }
  if (!confirming) {
    return <button type="button" className="future-action is-active" onClick={() => setConfirming(true)}>
      <Icon name="recovery" /><span>恢复接管{detail && <small>{detail}</small>}</span><em>点击查看</em></button>;
  }
  return <div className="recovery-confirm">
    <p>将用待恢复版本覆盖当前正文，此操作写入书库后不可撤销。</p>
    {recoveryBody && <pre className="recovery-preview">{recoveryBody.slice(0, 160)}{recoveryBody.length > 160 ? "…" : ""}</pre>}
    <div className="flex gap-2">
      <button type="button" className="primary-button flex-1" onClick={onAdopt}>确认接管</button>
      <button type="button" className="secondary-button" onClick={() => setConfirming(false)}>取消</button>
    </div>
  </div>;
}

function stateDescription(status: SaveStatus): string {
  if (status === "dirty") return "编辑已持久化，保存后更新 Markdown。";
  if (status === "recovery") return "为避免覆盖，当前正文已设为只读。";
  if (status === "recovery-invalid") return "磁盘正文可查看；损坏的恢复日志需人工处置后才能写入。";
  if (status === "readonly") return "项目只读已启用，请按上方原因处理后继续。";
  if (status === "pending" || status === "saving") return "请稍候，正在确认本地写入。";
  return "所有已确认修改均已写入本地书库。";
}
