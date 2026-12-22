import { useEffect, useRef, useState } from "react";
import type { SaveStatus } from "../editor/useChapterEditor";
import { DIALOG_TOOLS, DIALOG_VISIBLE, RELEASE_SCOPE, toolLabel } from "../scope";
import type { BackupStatus, CandidateMode, CandidateView, Snapshot } from "../types";
import { CandidatePanel } from "./CandidatePanel";
import { Icon } from "./Icon";
import { SnapshotPanel } from "./SnapshotPanel";

interface WorkbenchMoreMenuProps {
  status: SaveStatus;
  recoveryCount: number;
  recoveryChapters: number;
  recoveryBody: string;
  onAdoptRecovery: () => void;
  snapshots: Snapshot[];
  snapshotLoading: boolean;
  snapshotError?: string;
  rollbackDisabled: boolean;
  readOnly?: boolean;
  onCreateSnapshot: (reason: string) => void;
  onRollbackSnapshot: (snapshotId: string) => void;
  onRenameSnapshot?: (snapshotId: string, name: string) => void;
  onCompareSnapshot?: (snapshotId: string) => void;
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
  backupStatus?: BackupStatus | null;
  onOpenTools: () => void;
  onOpenArchive: () => void;
  onOpenExport: () => void;
  onOpenBackup?: () => void;
  onOpenCloudSync?: () => void;
  onOpenSubmissions?: () => void;
}

type MenuView = "menu" | "candidates" | "snapshots";

/**
 * 编辑区顶部 AI 动作条旁的「更多功能」下拉框：收纳低频的作品工具
 * （数据与回看、候选、版本快照、恢复接管、冲突与留档、导出作品、备份与恢复）。
 * 不用时收起只占一个按钮，展开即用，避免挤占左侧章节与核心策划入口。
 */
export function WorkbenchMoreMenu(props: WorkbenchMoreMenuProps) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<MenuView>("menu");
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
        setView("menu");
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        setView("menu");
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  useEffect(() => {
    setOpen(false);
    setView("menu");
  }, [props.chapterId]);

  const close = () => { setOpen(false); setView("menu"); };
  const runDialog = (action: () => void) => { close(); action(); };
  const pendingCount = props.candidates.filter((item) => item.candidate.status === "pending").length;
  const recoveryEnabled = props.status === "recovery";
  const elsewhere = Math.max(0, props.recoveryChapters - (recoveryEnabled ? 1 : 0));

  return (
    <div className="more-menu" ref={rootRef}>
      <button type="button" className="editor-action more-menu-trigger" aria-label="更多功能"
        aria-haspopup="true" aria-expanded={open} onClick={() => {
          setView("menu");
          setOpen((value) => !value);
        }}>
        <Icon name="more" /><span>更多功能</span>
        <Icon name="chevron" className={`more-menu-chevron ${open ? "is-open" : ""}`} />
      </button>
      {open && (
        <div className="more-menu-popover" role="region" aria-label="更多功能面板">
          {view === "menu" && (
            <div className="more-menu-list">
              {DIALOG_VISIBLE && (
                <MenuAction icon="backup" label="数据与回看"
                  detail={DIALOG_TOOLS.map(toolLabel).join(" · ")}
                  onClick={() => runDialog(props.onOpenTools)} />
              )}
              {(RELEASE_SCOPE.snapshots || props.chapterId) && (
                <MenuAction icon="edit" label="候选"
                  detail={pendingCount > 0 ? `${pendingCount} 个待定` : `${props.candidates.length} 个`}
                  actionText="点击管理" onClick={() => setView("candidates")} />
              )}
              {RELEASE_SCOPE.snapshots && (
                <MenuAction icon="snapshot" label="版本快照"
                  detail={`${props.snapshots.length} 个`} actionText="点击管理"
                  onClick={() => setView("snapshots")} />
              )}
              <RecoveryAction enabled={recoveryEnabled}
                detail={props.recoveryCount ? `${props.recoveryCount} 个候选` : undefined}
                elsewhere={elsewhere} recoveryBody={props.recoveryBody}
                onAdopt={() => { props.onAdoptRecovery(); close(); }} />
              <MenuAction icon="shield" label="冲突与留档" detail="副本 · 隔离区"
                onClick={() => runDialog(props.onOpenArchive)} />
              <MenuAction icon="export" label="导出作品" detail="TXT · DOCX · EPUB"
                onClick={() => runDialog(props.onOpenExport)} />
              {RELEASE_SCOPE.backups && props.onOpenBackup && (
                <MenuAction icon="backup" label="备份与恢复"
                  detail={props.backupStatus?.lastSuccessAt
                    ? `上次 ${formatBackupTime(props.backupStatus.lastSuccessAt)}`
                    : "全量备份"}
                  onClick={() => runDialog(props.onOpenBackup!)} />
              )}
              {props.onOpenSubmissions && (
                <MenuAction icon="book" label="投稿管理" detail="平台 · 状态 · 材料"
                  onClick={() => runDialog(props.onOpenSubmissions!)} />
              )}
              {props.onOpenCloudSync && (
                <MenuAction icon="backup" label="云端同步" detail="同步盘文件夹 · 推送 / 拉取"
                  onClick={() => runDialog(props.onOpenCloudSync!)} />
              )}
            </div>
          )}
          {view === "candidates" && props.chapterId && (
            <CandidatePanel key={props.chapterId} candidates={props.candidates}
              loading={props.candidateLoading} error={props.candidateError} busy={props.candidateBusy}
              readOnly={!!props.readOnly} adoptDisabled={props.candidateAdoptDisabled}
              rollbackDisabled={props.rollbackDisabled} chapterBody={props.chapterBody}
              baselineFor={props.candidateBaselineFor} onCreate={props.onCreateCandidate}
              onAdopt={props.onAdoptCandidate} onDismiss={props.onDismissCandidate}
              onRollback={props.onRollbackCandidate}
              open onOpenChange={(next) => { if (!next) setView("menu"); }} />
          )}
          {view === "snapshots" && (
            <SnapshotPanel snapshots={props.snapshots} loading={props.snapshotLoading}
              error={props.snapshotError} rollbackDisabled={props.rollbackDisabled}
              readOnly={props.readOnly} onCreate={props.onCreateSnapshot}
              onRollback={props.onRollbackSnapshot}
              onRename={props.onRenameSnapshot}
              onCompare={props.onCompareSnapshot
                ? (snapshotId) => { props.onCompareSnapshot?.(snapshotId); close(); }
                : undefined}
              open onOpenChange={(next) => { if (!next) setView("menu"); }} />
          )}
        </div>
      )}
    </div>
  );
}

function MenuAction({ icon, label, detail, actionText, onClick }: {
  icon: "backup" | "edit" | "snapshot" | "shield" | "export" | "book";
  label: string; detail: string; actionText?: string; onClick: () => void;
}) {
  return (
    <button type="button" className="future-action is-active" onClick={onClick}>
      <Icon name={icon} />
      <span>{label}<small>{detail}</small></span>
      <em>{actionText ?? "点击操作"}</em>
    </button>
  );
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
      title={elsewhere ? "候选位于其他章节，请选择标有「待恢复」的章节" : "存在待恢复版本时可用"}>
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

function formatBackupTime(iso: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}