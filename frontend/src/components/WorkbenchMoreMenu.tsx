import { useEffect, useRef, useState } from "react";
import type { SaveStatus } from "../editor/useChapterEditor";
import { RELEASE_SCOPE } from "../scope";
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
  onOpenArchive: () => void;
  onOpenExport: () => void;
  onOpenBackup?: () => void;
  onOpenCloudSync?: () => void;
}

type MenuView = "menu" | "versions";
type VersionTab = "candidates" | "snapshots";

/**
 * P0-3 C 组「项目与文件」菜单：贴在 AI 动作条旁，只收作品级的低频操作——
 * 候选与快照、恢复接管、冲突与留档、导出作品、备份与恢复、云端同步。
 * 复盘与质检、写作统计、外观等「看」的入口在顶栏「⋯」视图与工具菜单里。
 */
export function WorkbenchMoreMenu(props: WorkbenchMoreMenuProps) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<MenuView>("menu");
  const [versionTab, setVersionTab] = useState<VersionTab>("candidates");
  const rootRef = useRef<HTMLDivElement>(null);
  const close = () => { setOpen(false); setView("menu"); };

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) close();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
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

  const runDialog = (action: () => void) => { close(); action(); };
  const pendingCount = props.candidates.filter((item) => item.candidate.status === "pending").length;
  const recoveryEnabled = props.status === "recovery";
  const elsewhere = Math.max(0, props.recoveryChapters - (recoveryEnabled ? 1 : 0));
  const snapshotCount = RELEASE_SCOPE.snapshots ? props.snapshots.length : 0;
  const versionDetail = pendingCount > 0
    ? `${pendingCount} 个待定 · ${snapshotCount} 个快照`
    : `${props.candidates.length} 个候选 · ${snapshotCount} 个快照`;

  return (
    <div className="more-menu" ref={rootRef}>
      <button type="button" className="editor-action more-menu-trigger" aria-label="项目"
        aria-haspopup="true" aria-expanded={open} title="项目与文件：候选与快照、恢复接管、留档、导出、备份、同步"
        onClick={() => {
          setView("menu");
          setVersionTab("candidates");
          setOpen((value) => !value);
        }}>
        <Icon name="more" /><span>项目</span>
        <Icon name="chevron" className={`more-menu-chevron ${open ? "is-open" : ""}`} />
      </button>
      {open && (
        <div className="more-menu-popover" role="region" aria-label="项目菜单">
          {view === "menu" && (
            <div className="more-menu-list">
              {(RELEASE_SCOPE.snapshots || props.chapterId) && (
                <MenuAction icon="snapshot" label="候选与快照" detail={versionDetail}
                  actionText="管理" onClick={() => { setVersionTab("candidates"); setView("versions"); }} />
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
              {props.onOpenCloudSync && (
                <MenuAction icon="backup" label="云端同步" detail="同步盘文件夹 · 推送 / 拉取"
                  onClick={() => runDialog(props.onOpenCloudSync!)} />
              )}
            </div>
          )}
          {view === "versions" && (
            <div className="more-menu-versions">
              <div className="more-menu-subtabs" role="tablist" aria-label="候选与快照">
                <button type="button" role="tab" aria-selected={versionTab === "candidates"}
                  className={versionTab === "candidates" ? "is-active" : ""}
                  onClick={() => setVersionTab("candidates")}>候选</button>
                {RELEASE_SCOPE.snapshots && (
                  <button type="button" role="tab" aria-selected={versionTab === "snapshots"}
                    className={versionTab === "snapshots" ? "is-active" : ""}
                    onClick={() => setVersionTab("snapshots")}>版本快照</button>
                )}
              </div>
              {versionTab === "candidates" && props.chapterId && (
                <CandidatePanel key={props.chapterId} candidates={props.candidates}
                  loading={props.candidateLoading} error={props.candidateError} busy={props.candidateBusy}
                  readOnly={!!props.readOnly} adoptDisabled={props.candidateAdoptDisabled}
                  rollbackDisabled={props.rollbackDisabled} chapterBody={props.chapterBody}
                  baselineFor={props.candidateBaselineFor} onCreate={props.onCreateCandidate}
                  onAdopt={props.onAdoptCandidate} onDismiss={props.onDismissCandidate}
                  onRollback={props.onRollbackCandidate}
                  open onOpenChange={(next) => { if (!next) setView("menu"); }} />
              )}
              {versionTab === "snapshots" && (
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
