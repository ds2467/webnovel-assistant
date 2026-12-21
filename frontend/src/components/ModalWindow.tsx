import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Icon } from "./Icon";

interface ModalWindowProps {
  /** Accessible name of the dialog, kept identical to the previous modal markup. */
  label: string;
  /** Text shown in the title bar; replaces the former standalone h3 title. */
  title: string;
  /** Extra classes for the panel, e.g. "bible-panel s1-panel". */
  panelClassName?: string;
  onClose: () => void;
  children: ReactNode;
}

/**
 * Shared dialog shell with the three conventional window controls: minimize,
 * maximize/restore and close. State is local so a closed dialog always reopens
 * at its normal size. Children stay as direct panel children so existing flex
 * layouts (tabs + scrolling workspace) keep working unchanged.
 */
export function ModalWindow({
  label, title, panelClassName = "", onClose, children,
}: ModalWindowProps) {
  const [maximized, setMaximized] = useState(false);
  const [minimized, setMinimized] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);

  // P2-22: keep keyboard focus inside the dialog, close on Escape and restore
  // the trigger element when the dialog unmounts.
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const panel = panelRef.current;
    if (panel && !panel.contains(document.activeElement)) panel.focus();
    return () => {
      if (previous && previous.isConnected) previous.focus();
    };
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      if (event.defaultPrevented) return;
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key !== "Tab") return;
    const panel = panelRef.current;
    if (!panel) return;
    const focusable = Array.from(panel.querySelectorAll<HTMLElement>(
      "button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])",
    )).filter((element) => element.getAttribute("aria-hidden") !== "true");
    if (focusable.length === 0) {
      event.preventDefault();
      panel.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && (document.activeElement === first || document.activeElement === panel)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const panelState = [
    maximized ? "is-maximized" : "",
    minimized ? "is-minimized" : "",
  ].filter(Boolean).join(" ");

  return (
    <div className={`modal-overlay${minimized ? " is-minimized" : ""}`}
      role="dialog" aria-modal={!minimized} aria-label={label} onKeyDown={handleKeyDown}>
      <div ref={panelRef} tabIndex={-1} className={`modal-panel ${panelClassName} ${panelState}`}>
        <div className="window-titlebar">
          <h3 className="window-title modal-title">{title}</h3>
          <div className="window-controls">
            <button type="button" className="window-control" title={minimized ? "还原" : "最小化"}
              aria-label={minimized ? "还原" : "最小化"}
              onClick={() => setMinimized((value) => !value)}>
              <Icon name={minimized ? "restore" : "minimize"} />
            </button>
            <button type="button" className="window-control" title={maximized ? "还原" : "最大化"}
              aria-label={maximized ? "还原" : "最大化"} disabled={minimized}
              onClick={() => setMaximized((value) => !value)}>
              <Icon name={maximized ? "restore" : "maximize"} />
            </button>
            <button type="button" className="window-control is-close" title="关闭" aria-label="关闭"
              onClick={onClose}>
              <Icon name="close" />
            </button>
          </div>
        </div>
        {children}
      </div>
    </div>
  );
}
