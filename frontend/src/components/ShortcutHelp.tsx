import { useEffect, useRef, useState } from "react";
import { SHORTCUT_DEFS, formatBinding, resolveShortcut } from "../lib/shortcuts";

/**
 * 角落里的快捷键入口：默认收成一个小小的「快捷键」按钮，
 * 点击后在按钮上方展开说明；点击页面其他位置或按 Esc 自动收起，不再常驻占用右栏底部。
 * P2-3：说明列表读取快捷键注册表，用户自定义的绑定会直接反映在这里。
 */
export function ShortcutHelp() {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div className="shortcut-help" ref={rootRef}>
      <button
        type="button"
        className="shortcut-help-toggle"
        aria-label="快捷键说明"
        aria-expanded={open}
        title="快捷键"
        onClick={() => setOpen((value) => !value)}
      >
        <kbd>?</kbd><span>快捷键</span>
      </button>
      {open && (
        <div className="shortcut-note shortcut-help-popover" role="dialog" aria-label="快捷键说明">
          <p><kbd>Ctrl</kbd><span>+</span><kbd>S</kbd><span>立即保存</span></p>
          {SHORTCUT_DEFS.map((def) => (
            <p key={def.id}>
              <kbd>{formatBinding(resolveShortcut(def.id))}</kbd>
              <span>{def.label}</span>
            </p>
          ))}
          <p>失焦保存 · 30 秒空闲自动保存</p>
        </div>
      )}
    </div>
  );
}
