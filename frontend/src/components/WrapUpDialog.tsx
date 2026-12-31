import { RELEASE_SCOPE } from "../scope";
import { CHAPTER_STATUSES, type ChapterStatus, type Snapshot } from "../types";
import { ModalWindow } from "./ModalWindow";

interface WrapUpDialogProps {
  open: boolean;
  onClose: () => void;
  /** P1-1：点「收工」确认时回调——落到今日页看收工总结。 */
  onDone?: () => void;
  chapterTitle: string | null;
  chapterWords: number;
  chapterStatus?: ChapterStatus | null;
  lastSavedAt: Date | null;
  recoveryChapters: number;
  snapshots: Snapshot[];
  readOnly: boolean;
  note: string;
  statusBusy?: boolean;
  onChangeStatus?: (status: ChapterStatus) => Promise<boolean>;
}

function formatClock(value: Date | string): string {
  return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" })
    .format(typeof value === "string" ? new Date(value) : value);
}

const STATUS_ORDER: Record<ChapterStatus, number> = {
  "草稿": 0, "修改中": 1, "定稿": 2, "已发布": 3,
};

/** Status-driven next step: keep the wrap-up list short and tied to the chapter lifecycle. */
function statusChecklist(
  status: ChapterStatus,
  words: number,
  snapshots: number,
) {
  if (status === "草稿") {
    return {
      tag: "草稿",
      title: words > 0 ? "初稿已有正文，可转入「修改中」继续打磨" : "本章仍是空白草稿",
      detail: words > 0
        ? "收工前确认正文已落盘；下一班次进入修订时，把状态改为「修改中」，修改完成后再定稿。"
        : "先写下一段正文，再根据进度把状态改为「修改中」；空白章不建议直接定稿。",
      action: "修改中" as ChapterStatus,
      actionLabel: "标为修改中",
    };
  }
  if (status === "修改中") {
    return {
      tag: "修改中",
      title: "本章正在修改，定稿前建议留一个版本快照",
      detail: snapshots > 0
        ? `本章已有 ${snapshots} 个快照；确认本轮修改完成后可标为「定稿」。`
        : "本章还没有快照；建议先创建版本快照，再标为「定稿」，方便之后对比与回滚。",
      action: "定稿" as ChapterStatus,
      actionLabel: "标为定稿",
    };
  }
  if (status === "定稿") {
    return {
      tag: "定稿",
      title: "已定稿：发布前建议做一次一致性复核",
      detail: "到「数据与回看 → 检查」核对规则与 AI 一致性复核；确认无误后可标记为「已发布」。",
      action: "已发布" as ChapterStatus,
      actionLabel: "标记已发布",
    };
  }
  return {
    tag: "已发布",
    title: "本章已发布；若还需改动，请先退回「修改中」",
    detail: "已发布状态不会自动跟随正文变化；继续修订前先退回「修改中」，避免状态与正文不一致。",
    action: "修改中" as ChapterStatus,
    actionLabel: "退回修改中",
  };
}

/**
 * End-of-session summary. All checks are deferred to here by design: nothing may
 * interrupt typing. Only facts that already exist (status, save state, snapshots,
 * pending recovery) are reported — nothing is judged, and no placeholder findings
 * are invented.
 */
export function WrapUpDialog(props: WrapUpDialogProps) {
  if (!props.open) return null;
  const latest = props.snapshots[0];
  const hasPending = props.recoveryChapters > 0;
  const status = props.chapterTitle && props.chapterStatus
    ? statusChecklist(props.chapterStatus, props.chapterWords, props.snapshots.length)
    : null;
  const statusActionDisabled = props.readOnly || Boolean(props.statusBusy)
    || !props.onChangeStatus;
  const currentStatusIndex = props.chapterStatus
    ? STATUS_ORDER[props.chapterStatus]
    : -1;

  return (
    <ModalWindow label="今日收工" title="今日收工" panelClassName="wrapup-panel" onClose={props.onClose}>
        <p className="modal-subtitle">
          {props.chapterTitle
            ? `《${props.chapterTitle}》已经落盘，可以关掉这一章了。`
            : "还没有打开的章节，可以先看下面的收工清单。"}
        </p>

        {props.chapterTitle && (
          <div className="wrapup-summary">
            当前章 <strong>{props.chapterWords.toLocaleString("zh-CN")}</strong> 字，
            {props.lastSavedAt ? `${formatClock(props.lastSavedAt)} 已保存` : "尚未保存"}。
          </div>
        )}

        {props.chapterStatus && (
          <div className="wrapup-status">
            <div className="wrapup-status-flow" aria-label="章节状态流">
              {CHAPTER_STATUSES.map((item, index) => (
                <span key={item}
                  className={`wrapup-status-step${
                    item === props.chapterStatus
                      ? " is-current"
                      : index < currentStatusIndex ? " is-done" : ""
                  }`}
                  aria-current={item === props.chapterStatus ? "step" : undefined}>
                  {item}
                </span>
              ))}
            </div>
            <p className="wrapup-note">当前状态：{props.chapterStatus}</p>
          </div>
        )}

        {props.note && <p className="wrapup-note" role="status">{props.note}</p>}

        <div className="wrapup-list">
          {status && props.chapterStatus && (
            <div className="wrapup-item">
              <span className="wrapup-tag is-info">{status.tag}</span>
              <div className="wrapup-body">
                <strong>{status.title}</strong>
                <p>{status.detail}</p>
                {props.onChangeStatus && (
                  <div className="wrapup-status-actions">
                    <button type="button" className="secondary-button wrapup-status-action"
                      disabled={statusActionDisabled}
                      onClick={() => void props.onChangeStatus?.(status.action)}>
                      {props.statusBusy ? "更新中…" : status.actionLabel}
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
          {hasPending && (
            <div className="wrapup-item">
              <span className="wrapup-tag is-warn">待处理</span>
              <div className="wrapup-body">
                <strong>{props.recoveryChapters} 章有未处置的恢复候选</strong>
                <p>章节列表里标着「待恢复」。点进去可以接管或丢弃，处置前这些章节不会被覆盖。</p>
              </div>
            </div>
          )}
          {latest && (
            <div className="wrapup-item">
              <span className="wrapup-tag is-info">快照</span>
              <div className="wrapup-body">
                <strong>本章有 {props.snapshots.length} 个快照，最近一个 {formatClock(latest.timestamp)}</strong>
                <p>原因：{latest.reason}。想回到那时的版本，右栏可以回滚。</p>
              </div>
            </div>
          )}
          {props.readOnly && (
            <div className="wrapup-item">
              <span className="wrapup-tag is-warn">只读</span>
              <div className="wrapup-body">
                <strong>项目处于只读保护</strong>
                <p>原因见顶栏。只读期间正文不会被改动，恢复候选仍可处置。</p>
              </div>
            </div>
          )}
          {!status && !hasPending && !latest && !props.readOnly && (
            <div className="wrapup-empty">没有需要你处理的事，收工吧。</div>
          )}
        </div>

        {!RELEASE_SCOPE.tools.consistency && !RELEASE_SCOPE.tools.foreshadows && (
          <p className="wrapup-note">
            一致性、伏笔、时间线检查还没开；开了会并进这张清单，同样只报可疑、不打叉，也可以一键忽略。
          </p>
        )}

        <div className="modal-actions">
          <button type="button" className="primary-button"
            onClick={() => { if (props.readOnly) props.onClose(); else props.onDone?.(); }}>
            {props.readOnly ? "知道了" : "收工"}
          </button>
        </div>
    </ModalWindow>
  );
}