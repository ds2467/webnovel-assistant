import { useEffect, useRef, useState } from "react";
import { DIALOG_TOOLS, toolDetail, toolLabel, type ToolKey } from "../scope";
import type { EditorEnhanceControls } from "./EditorToolbar";
import type { FocusSettings, FocusTheme } from "./FocusModeControls";
import { Icon } from "./Icon";

const THEMES: readonly { key: FocusTheme; label: string }[] = [
  { key: "paper", label: "纸白" },
  { key: "sepia", label: "羊皮" },
  { key: "night", label: "夜墨" },
];

interface WorkbenchViewMenuProps {
  focusMode: boolean;
  onToggleFocus: () => void;
  onOpenStats: () => void;
  onOpenCompliance: (tab: "check" | "format") => void;
  onOpenExport: () => void;
  onOpenTool: (key: ToolKey) => void;
  enhancements: EditorEnhanceControls;
  focusSettings: FocusSettings;
  onFocusSettingsChange: (settings: FocusSettings) => void;
  /** P2-3：打开「外观与快捷键」完整设置（主题 / 密度 / 界面字号 / 快捷键自定义）。 */
  onOpenAppearanceSettings?: () => void;
}

type ViewMenuView = "menu" | "appearance";

/**
 * P0-3 / P0-5 顶栏右侧「⋯」视图与工具菜单：把原来混在一起的「更多功能」拆开后，
 * 这里只放「看」的东西——复盘与质检（B 组 8 项）与视图（写作统计、合规排版、导出、
 * 专注写作、外观/设置）。「项目」与文件类低频操作在 AI 动作条旁的「项目」菜单里。
 */
export function WorkbenchViewMenu(props: WorkbenchViewMenuProps) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<ViewMenuView>("menu");
  const rootRef = useRef<HTMLDivElement>(null);
  const { enhancements, focusSettings, onFocusSettingsChange } = props;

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

  function close() {
    setOpen(false);
    setView("menu");
  }
  const run = (action: () => void) => {
    close();
    action();
  };
  const patch = (next: Partial<FocusSettings>) => onFocusSettingsChange({ ...focusSettings, ...next });

  return (
    <div className="view-menu" ref={rootRef}>
      <button type="button" className="icon-button view-menu-trigger" aria-label="视图与工具"
        aria-haspopup="menu" aria-expanded={open} title="视图与工具（复盘与质检 · 写作统计 · 外观）"
        onClick={() => { setView("menu"); setOpen((value) => !value); }}>
        <Icon name="more" />
      </button>
      {open && view === "menu" && (
        <div className="view-menu-popover" role="menu" aria-label="视图与工具菜单">
          {DIALOG_TOOLS.length > 0 && <p className="view-menu-heading">复盘与质检</p>}
          {DIALOG_TOOLS.map((key) => (
            <button key={key} type="button" role="menuitem" aria-label={toolLabel(key)}
              className="view-menu-item view-menu-tool"
              onClick={() => run(() => props.onOpenTool(key))}>
              <span className="view-menu-item-main">{toolLabel(key)}</span>
              <small>{toolDetail(key)}</small>
            </button>
          ))}
          <p className="view-menu-heading">视图</p>
          <button type="button" role="menuitem" aria-label="写作统计" className="view-menu-item"
            onClick={() => run(props.onOpenStats)}>
            <span className="view-menu-item-main">写作统计</span><small>字数与写作节奏</small>
          </button>
          <div className="view-menu-item is-static">
            <span className="view-menu-item-main">合规排版</span>
            <span className="view-menu-inline-actions">
              <button type="button" role="menuitem" aria-label="合规检查" className="view-menu-chip"
                onClick={() => run(() => props.onOpenCompliance("check"))}>合规检查</button>
              <button type="button" role="menuitem" aria-label="智能排版" className="view-menu-chip"
                onClick={() => run(() => props.onOpenCompliance("format"))}>智能排版</button>
            </span>
          </div>
          <button type="button" role="menuitem" aria-label="导出作品" className="view-menu-item"
            onClick={() => run(props.onOpenExport)}>
            <span className="view-menu-item-main">导出作品</span><small>TXT · DOCX · EPUB · Markdown</small>
          </button>
          <button type="button" role="menuitem" aria-label={props.focusMode ? "退出专注写作" : "专注写作"}
            aria-pressed={props.focusMode} className="view-menu-item"
            onClick={() => run(props.onToggleFocus)}>
            <span className="view-menu-item-main">专注写作</span>
            <kbd className="view-menu-kbd">Ctrl Shift F</kbd>
          </button>
          <button type="button" role="menuitem" aria-label="外观与设置" className="view-menu-item"
            onClick={() => setView("appearance")}>
            <span className="view-menu-item-main">外观与设置</span><small>字号 · 主题 · 编辑器增强</small>
          </button>
        </div>
      )}
      {open && view === "appearance" && (
        <div className="view-menu-popover view-menu-appearance" role="region" aria-label="外观与设置">
          <div className="view-menu-subhead">
            <button type="button" className="view-menu-back" aria-label="返回视图与工具"
              onClick={() => setView("menu")}>←</button>
            <strong>外观与设置</strong>
          </div>
          <div className="view-menu-row">
            <span>字号</span>
            <div className="view-menu-stepper" role="group" aria-label="字号">
              <button type="button" aria-label="减小字号" disabled={focusSettings.fontSize <= 14}
                onClick={() => patch({ fontSize: focusSettings.fontSize - 1 })}>A−</button>
              <span>{focusSettings.fontSize}px</span>
              <button type="button" aria-label="增大字号" disabled={focusSettings.fontSize >= 32}
                onClick={() => patch({ fontSize: focusSettings.fontSize + 1 })}>A+</button>
            </div>
          </div>
          <div className="view-menu-row">
            <span>行距</span>
            <div className="view-menu-stepper" role="group" aria-label="行距">
              <button type="button" aria-label="减小行距" disabled={focusSettings.lineHeight <= 1.4}
                onClick={() => patch({ lineHeight: Number((focusSettings.lineHeight - 0.1).toFixed(1)) })}>行−</button>
              <span>{focusSettings.lineHeight.toFixed(1)}</span>
              <button type="button" aria-label="增大行距" disabled={focusSettings.lineHeight >= 2.8}
                onClick={() => patch({ lineHeight: Number((focusSettings.lineHeight + 0.1).toFixed(1)) })}>行+</button>
            </div>
          </div>
          <div className="view-menu-row">
            <span>主题</span>
            <div className="view-menu-themes" role="group" aria-label="背景主题">
              {THEMES.map((theme) => (
                <button key={theme.key} type="button" aria-pressed={focusSettings.theme === theme.key}
                  className={`view-menu-theme is-${theme.key}`}
                  onClick={() => patch({ theme: theme.key })}>{theme.label}</button>
              ))}
            </div>
          </div>
          <div className="view-menu-toggles">
            <label className="view-menu-check">
              <span>行内高亮浮卡</span>
              <button type="button" className="view-menu-switch" aria-pressed={enhancements.highlight}
                aria-label="行内高亮浮卡" onClick={enhancements.onToggleHighlight} />
            </label>
            <label className="view-menu-check">
              <span>段落聚焦</span>
              <button type="button" className="view-menu-switch" aria-pressed={enhancements.paragraphFocus}
                aria-label="段落聚焦" onClick={enhancements.onToggleParagraphFocus} />
            </label>
            <label className="view-menu-check">
              <span>Markdown 即时预览</span>
              <button type="button" className="view-menu-switch" aria-pressed={enhancements.markdown}
                aria-label="Markdown 即时预览" onClick={enhancements.onToggleMarkdown} />
            </label>
            <label className="view-menu-check">
              <span>打字机滚动</span>
              <button type="button" className="view-menu-switch" aria-pressed={enhancements.typewriter}
                aria-label="打字机滚动" onClick={enhancements.onToggleTypewriter} />
            </label>
            <label className="view-menu-check">
              <span>字数 HUD 浮层</span>
              <button type="button" className="view-menu-switch" aria-pressed={enhancements.wordHud}
                aria-label="字数 HUD 浮层" onClick={enhancements.onToggleWordHud} />
            </label>
          </div>
          {props.onOpenAppearanceSettings && (
            <button type="button" role="menuitem" aria-label="打开外观与快捷键设置"
              className="view-menu-item view-menu-more" onClick={() => run(props.onOpenAppearanceSettings!)}>
              <span className="view-menu-item-main">主题 · 密度 · 界面字号 · 快捷键</span>
              <small>完整外观与快捷键设置…</small>
            </button>
          )}
          <p className="view-menu-note">
            字号、行距与主题作用于专注写作；增强开关立即生效，字数与进度已并入底部状态栏。
          </p>
        </div>
      )}
    </div>
  );
}
