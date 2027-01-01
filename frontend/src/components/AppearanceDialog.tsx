import { useEffect, useState } from "react";
import {
  APP_THEMES, DENSITIES, DEFAULT_APPEARANCE, UI_SCALES, useAppearance,
} from "../lib/appearance";
import {
  SHORTCUT_DEFS, bindingFromEvent, findShortcutConflict, formatBinding,
  isCustomShortcut, resetAllShortcuts, resetShortcut, resolveShortcut, setShortcut, shortcutDef,
} from "../lib/shortcuts";
import { ModalWindow } from "./ModalWindow";

interface AppearanceDialogProps {
  open: boolean;
  onClose: () => void;
}

/**
 * P2-3 外观与快捷键设置：
 * - 主题（纸张默认 / 护眼 / 夜读）、密度（舒适 / 紧凑）、界面字号（小 / 中 / 大）
 * - 快捷键可自定义：点击某项后直接按下新组合键；与其他动作冲突时不保存并给出提示。
 */
export function AppearanceDialog({ open, onClose }: AppearanceDialogProps) {
  const [appearance, updateAppearance] = useAppearance();
  const [editing, setEditing] = useState<string | null>(null);
  const [conflict, setConflict] = useState("");
  const [notice, setNotice] = useState("");
  // 快捷键读写走 localStorage，保存/重置后 bump 一次以刷新列表显示。
  const [, setVersion] = useState(0);
  const refresh = () => setVersion((value) => value + 1);

  useEffect(() => {
    if (!open) { setEditing(null); setConflict(""); }
  }, [open]);

  useEffect(() => {
    if (!editing) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopImmediatePropagation();
        setEditing(null);
        setConflict("");
        return;
      }
      const next = bindingFromEvent(event);
      // Modifier-only presses and Tab must stay usable: the dialog keeps a focus
      // trap and a keyboard user needs Tab to leave the recording state.
      if (!next) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const clash = findShortcutConflict(editing, next);
      if (clash) {
        setConflict(`与「${clash.label}」（${formatBinding(resolveShortcut(clash.id))}）冲突，未保存，请换一组按键。`);
        return;
      }
      setShortcut(editing, next);
      const def = shortcutDef(editing);
      setConflict("");
      setEditing(null);
      refresh();
      setNotice(`已把「${def?.label ?? editing}」改为 ${formatBinding(next)}。`);
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [editing]);

  if (!open) return null;

  const resetOne = (id: string, label: string) => {
    resetShortcut(id);
    setEditing(null);
    setConflict("");
    refresh();
    setNotice(`已恢复「${label}」的默认快捷键。`);
  };

  return (
    <ModalWindow label="外观与快捷键" title="外观与快捷键" panelClassName="appearance-panel" onClose={onClose}>
      <p className="modal-subtitle">纸张仍是默认视觉；主题、密度与字号只影响界面，不改正文排版设置与专注模式字号。</p>
      <div className="appearance-body">
        <section className="appearance-section" aria-label="主题">
          <h4>主题</h4>
          <div className="appearance-theme-grid" role="group" aria-label="主题">
            {APP_THEMES.map((theme) => (
              <button key={theme.key} type="button" aria-pressed={appearance.theme === theme.key}
                className={`appearance-theme is-${theme.key}`}
                onClick={() => updateAppearance({ theme: theme.key })}>
                <span className="appearance-swatch" aria-hidden="true" />
                <strong>{theme.label}</strong>
                <small>{theme.detail}</small>
              </button>
            ))}
          </div>
        </section>

        <section className="appearance-section" aria-label="界面密度">
          <h4>密度</h4>
          <div className="appearance-option-row" role="group" aria-label="界面密度">
            {DENSITIES.map((item) => (
              <button key={item.key} type="button" className="appearance-option"
                aria-pressed={appearance.density === item.key}
                title={item.detail}
                onClick={() => updateAppearance({ density: item.key })}>{item.label}</button>
            ))}
          </div>
        </section>

        <section className="appearance-section" aria-label="界面字号">
          <h4>界面字号</h4>
          <div className="appearance-option-row" role="group" aria-label="界面字号">
            {UI_SCALES.map((item) => (
              <button key={item.key} type="button" className="appearance-option"
                aria-pressed={appearance.uiScale === item.key}
                title={item.detail}
                onClick={() => updateAppearance({ uiScale: item.key })}>{item.label}</button>
            ))}
          </div>
        </section>

        <section className="appearance-section" aria-label="快捷键">
          <div className="appearance-shortcut-head">
            <h4>快捷键</h4>
            <button type="button" className="secondary-button appearance-reset-all"
              onClick={() => {
                resetAllShortcuts();
                setEditing(null);
                setConflict("");
                refresh();
                setNotice("已恢复全部默认快捷键。");
              }}>全部恢复默认</button>
          </div>
          <p className="appearance-hint">点击某一项后按下新的组合键（需含 Ctrl 或 Alt，Esc 取消）；与其他动作冲突时不会保存。</p>
          <ul className="appearance-shortcuts">
            {SHORTCUT_DEFS.map((def) => {
              const current = resolveShortcut(def.id);
              const custom = isCustomShortcut(def.id);
              const recording = editing === def.id;
              return (
                <li key={def.id} className={recording ? "is-recording" : ""}>
                  <span className="appearance-shortcut-label">
                    <strong>{def.label}</strong><small>{def.group}</small>
                  </span>
                  <button type="button" className="appearance-binding"
                    aria-label={`修改快捷键：${def.label}`}
                    aria-pressed={recording}
                    onClick={() => { setEditing(recording ? null : def.id); setConflict(""); setNotice(""); }}>
                    {recording ? "按下新组合键…" : formatBinding(current)}
                  </button>
                  {custom && (
                    <button type="button" className="link-button appearance-binding-reset"
                      aria-label={`恢复默认快捷键：${def.label}`}
                      onClick={() => resetOne(def.id, def.label)}>恢复默认</button>
                  )}
                </li>
              );
            })}
          </ul>
          {conflict && <p className="appearance-conflict" role="alert">{conflict}</p>}
          {notice && <p className="appearance-notice" role="status">{notice}</p>}
        </section>

        <div className="appearance-footer">
          <button type="button" className="secondary-button"
            onClick={() => { updateAppearance({ ...DEFAULT_APPEARANCE }); setNotice("已恢复默认外观（纸张 · 舒适 · 中号）。"); }}>
            恢复默认外观
          </button>
        </div>
      </div>
    </ModalWindow>
  );
}
