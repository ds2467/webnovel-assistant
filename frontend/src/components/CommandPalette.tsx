import { useEffect, useMemo, useRef, useState } from "react";

export interface CommandItem {
  id: string;
  label: string;
  detail?: string;
  hint?: string;
  shortcut?: string;
  disabled?: boolean;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  commands: CommandItem[];
  onClose: () => void;
}

/** Keyboard-driven command palette (Ctrl/Cmd+K). */
export function CommandPalette({ open, commands, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    if (!keyword) return commands;
    return commands.filter((item) => (
      `${item.label} ${item.detail ?? ""} ${item.hint ?? ""}`.toLowerCase().includes(keyword)
    ));
  }, [commands, query]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
    window.setTimeout(() => inputRef.current?.focus(), 0);
  }, [open]);

  useEffect(() => {
    setActiveIndex((index) => {
      if (filtered.length === 0) return 0;
      return Math.min(index, filtered.length - 1);
    });
  }, [filtered.length]);

  if (!open) return null;

  const run = (item: CommandItem | undefined) => {
    if (!item || item.disabled) return;
    onClose();
    item.run();
  };

  const move = (offset: number) => {
    if (filtered.length === 0) return;
    setActiveIndex((index) => (index + offset + filtered.length) % filtered.length);
  };

  return (
    <div className="command-palette-backdrop" onPointerDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <div className="command-palette" role="dialog" aria-modal="true" aria-label="命令面板"
        onKeyDown={(event) => {
          if (event.key === "Escape") { event.preventDefault(); onClose(); return; }
          if (event.key === "ArrowDown") { event.preventDefault(); move(1); return; }
          if (event.key === "ArrowUp") { event.preventDefault(); move(-1); return; }
          if (event.key === "Enter") {
            event.preventDefault();
            run(filtered[activeIndex]);
          }
        }}>
        <div className="command-palette-search">
          <span className="command-palette-mark">⌘</span>
          <input ref={inputRef} aria-label="搜索命令" autoFocus placeholder="输入命令名称，如：保存 / 专注 / 下一章"
            value={query} onChange={(event) => { setQuery(event.target.value); setActiveIndex(0); }} />
          <kbd>Esc</kbd>
        </div>
        <ul className="command-palette-list" role="listbox" aria-label="命令列表">
          {filtered.map((item, index) => (
            <li key={item.id} role="option" aria-selected={index === activeIndex}>
              <button type="button" disabled={item.disabled}
                className={`command-palette-item ${index === activeIndex ? "is-active" : ""}`}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => run(item)}>
                <span className="command-palette-text">
                  <strong>{item.label}</strong>
                  {(item.detail || item.hint) && <small>{item.detail || item.hint}</small>}
                </span>
                {item.shortcut && <kbd>{item.shortcut}</kbd>}
              </button>
            </li>
          ))}
          {filtered.length === 0 && <li className="command-palette-empty">没有匹配的命令</li>}
        </ul>
        <p className="command-palette-foot">↑↓ 选择 · Enter 执行 · Esc 关闭</p>
      </div>
    </div>
  );
}