import type { SaveStatus } from "../editor/useChapterEditor";
import { Icon, type IconName } from "./Icon";

interface StatusSidebarProps {
  status: SaveStatus;
  recoveryCount: number;
  message: string;
  onClose: () => void;
  onRetry: () => void;
}

const statusText: Record<SaveStatus, string> = {
  loading: "正在读取章节", clean: "正文已保存", pending: "正在记录编辑",
  dirty: "恢复日志已记录", saving: "正在保存正文", saved: "正文已保存",
  offline: "本地连接中断", conflict: "检测到版本冲突",
  recovery: "存在待恢复版本", error: "写入尚未完成",
};

/** Explain durable state and keep unavailable S1 actions visibly disabled. */
export function StatusSidebar(props: StatusSidebarProps) {
  const warning = ["offline", "conflict", "recovery", "error"].includes(props.status);
  return (
    <aside className="status-sidebar" aria-label="章节状态">
      <div className="status-inner">
        <div className="sidebar-heading"><span>本章状态</span>
          <button type="button" className="icon-button" onClick={props.onClose} aria-label="收起状态栏">
            <Icon name="close" className="h-4 w-4" /></button></div>
        <section className="px-5 py-6">
          <div className={`save-state ${warning ? "is-warning" : ""}`}>
            <span className="state-icon"><Icon name={warning ? "alert" : "check"} /></span>
            <div><h2>{statusText[props.status]}</h2>
              <p>{props.message || stateDescription(props.status)}</p></div>
          </div>
          {props.status === "offline" && <button type="button" className="secondary-button mt-5 w-full" onClick={props.onRetry}>
            <Icon name="retry" className="h-4 w-4" />重试本地连接</button>}
          <div className="recovery-indicator"><span className={warning ? "bg-accent" : "bg-[#6e8973]"} />
            {warning ? "自动写入保护已启用" : "恢复日志与 Markdown 存储正常"}</div>
        </section>
        <section className="border-t border-line px-5 py-5">
          <p className="section-kicker">版本与书库</p>
          <div className="mt-2 space-y-1">
            <FutureAction icon="snapshot" label="版本快照" />
            <FutureAction icon="recovery" label="恢复接管" detail={props.recoveryCount ? `${props.recoveryCount} 个候选` : undefined} />
            <FutureAction icon="export" label="导出 Markdown" />
            <FutureAction icon="backup" label="备份与恢复" />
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

function FutureAction({ icon, label, detail }: { icon: IconName; label: string; detail?: string }) {
  return <button type="button" disabled className="future-action" title="下一阶段开放">
    <Icon name={icon} /><span>{label}{detail && <small>{detail}</small>}</span><em>下一阶段开放</em></button>;
}

function stateDescription(status: SaveStatus): string {
  if (status === "dirty") return "编辑已持久化，保存后更新 Markdown。";
  if (status === "recovery") return "为避免覆盖，当前正文已设为只读。";
  if (status === "pending" || status === "saving") return "请稍候，正在确认本地写入。";
  return "所有已确认修改均已写入本地书库。";
}
