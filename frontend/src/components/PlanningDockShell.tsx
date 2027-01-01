import { useEffect, useRef, type ReactNode } from "react";
import { Icon } from "./Icon";

interface PlanningDockShellProps {
  /** Accessible name of the docked region, e.g. "备忘录". */
  label: string;
  /** Header title shown next to the expand / close actions. */
  title: string;
  /** Extra classes for the body so panel content styles keep applying. */
  panelClassName?: string;
  /** Hide (keep mounted) when another planning object occupies the dock. */
  hidden?: boolean;
  /** 放大为弹窗：切回 ModalWindow 承载长编辑。 */
  onExpand: () => void;
  /** P2-1：回到资料对象树（由资料树进入的对象面板提供）。 */
  onBack?: () => void;
  /** 退出资料模式 / 关闭面板。 */
  onClose: () => void;
  children: ReactNode;
}

/**
 * P1-4：策划对象的可停靠外壳。与 ModalWindow 同一份内容布局，但
 * 渲染在左栏「资料」槽位里，不再遮挡正文；标题栏提供「放大为弹窗」
 * 供长编辑，以及关闭（回到章节模式）。
 */
export function PlanningDockShell({
  label, title, panelClassName = "", hidden = false, onExpand, onBack, onClose, children,
}: PlanningDockShellProps) {
  const bodyRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (hidden) return;
    const body = bodyRef.current;
    if (body && !body.contains(document.activeElement)) body.focus();
  }, [hidden]);

  return (
    <section className={`planning-dock ${hidden ? "is-hidden" : ""}`} role="region" aria-label={label}>
      <header className="planning-dock-head">
        {onBack && (
          <button type="button" className="planning-dock-action planning-dock-back"
            title="返回资料树" aria-label="返回资料树" onClick={onBack}>←</button>
        )}
        <h3 className="planning-dock-title">{title}</h3>
        <div className="planning-dock-actions">
          <button type="button" className="planning-dock-action" title="放大为弹窗"
            aria-label={`放大为弹窗：${title}`} onClick={onExpand}>
            <Icon name="maximize" />
          </button>
          <button type="button" className="planning-dock-action" title="关闭，回到章节列表"
            aria-label={`关闭${title}`} onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>
      </header>
      <div ref={bodyRef} tabIndex={-1} className={`planning-dock-body ${panelClassName}`}>
        {children}
      </div>
    </section>
  );
}
