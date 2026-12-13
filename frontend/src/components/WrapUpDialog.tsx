import { RELEASE_SCOPE } from "../scope";
import type { Snapshot } from "../types";
import { Icon } from "./Icon";

interface WrapUpDialogProps {
  open: boolean;
  onClose: () => void;
  chapterTitle: string | null;
  chapterWords: number;
  chapterTotal: number;
  bookWords: number;
  lastSavedAt: Date | null;
  recoveryChapters: number;
  snapshots: Snapshot[];
  readOnly: boolean;
  note: string;
}

function formatClock(value: Date | string): string {
  return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" })
    .format(typeof value === "string" ? new Date(value) : value);
}

/**
 * End-of-session summary. All checks are deferred to here by design: nothing may
 * interrupt typing. Only facts that already exist (save state, snapshots, pending
 * recovery) are reported — nothing is judged, and no placeholder findings are invented.
 */
export function WrapUpDialog(props: WrapUpDialogProps) {
  if (!props.open) return null;
  const latest = props.snapshots[0];
  const hasPending = props.recoveryChapters > 0;

  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="今日收工">
      <div className="modal-panel wrapup-panel">
        <button type="button" className="modal-close" aria-label="关闭" onClick={props.onClose}>
          <Icon name="close" />
        </button>
        <h3 className="modal-title">今日收工</h3>
        <p className="modal-subtitle">
          {props.chapterTitle
            ? `《${props.chapterTitle}》已经落盘，可以关掉这一章了。`
            : "还没有打开的章节，可以先看今天的整体进度。"}
        </p>

        <div className="wrapup-summary">
          这本书 <strong>{props.chapterTotal}</strong> 章，共 <strong>{props.bookWords.toLocaleString("zh-CN")}</strong> 字。
          {props.chapterTitle && <>
            <br />当前章 <strong>{props.chapterWords.toLocaleString("zh-CN")}</strong> 字，
            {props.lastSavedAt ? `${formatClock(props.lastSavedAt)} 已保存` : "尚未保存"}。
          </>}
        </div>

        {props.note && <p className="wrapup-note" role="status">{props.note}</p>}

        <div className="wrapup-list">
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
                <p>原因：{latest.reason}，{latest.wordCount.toLocaleString("zh-CN")} 字。想回到那时的版本，右栏可以回滚。</p>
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
          {!hasPending && !latest && !props.readOnly && (
            <div className="wrapup-empty">没有需要你处理的事，收工吧。</div>
          )}
        </div>

        {!RELEASE_SCOPE.tools.consistency && !RELEASE_SCOPE.tools.foreshadows && (
          <p className="wrapup-note">
            一致性、伏笔、时间线检查还没开；开了会并进这张清单，同样只报可疑、不打叉，也可以一键忽略。
          </p>
        )}

        <div className="modal-actions">
          <button type="button" className="primary-button" onClick={props.onClose}>
            {props.readOnly ? "知道了" : "收工"}
          </button>
        </div>
      </div>
    </div>
  );
}
