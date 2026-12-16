import { useRef } from "react";
import { toolLabel } from "../scope";
import type { RailTab } from "../useAssistantRail";

interface AssistantActionBarProps {
  tabs: readonly RailTab[];
  /** 当前工作面；右栏收起时仍记住，重新展开回到同一工作面。 */
  active: RailTab;
  /** 右栏是否展开；收起时所有药丸都不显示选中态。 */
  open: boolean;
  onSelect: (tab: RailTab) => void;
}

/**
 * 中间编辑区顶部的 AI 动作条：把原来挤在右栏的助手页签改成药丸按钮，
 * 按写作软件的习惯排在正文标题上方。药丸只做入口——点击即在右栏助手槽
 * 展开对应工作面，打字时不弹窗、不遮正文。
 */
export function AssistantActionBar({ tabs, active, open, onSelect }: AssistantActionBarProps) {
  const listRef = useRef<HTMLDivElement>(null);
  if (tabs.length === 0) return null;

  const step = (from: RailTab, delta: number) => {
    const index = tabs.indexOf(from);
    if (index < 0) return;
    const next = tabs[(index + delta + tabs.length) % tabs.length];
    onSelect(next);
    listRef.current?.querySelector<HTMLButtonElement>(`#rail-tab-${next}`)?.focus();
  };

  return (
    <div className="editor-actionbar">
      <div ref={listRef} className="editor-actionbar-tabs" role="tablist" aria-label="AI 动作"
        onKeyDown={(event) => {
          if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
          event.preventDefault();
          step(active, event.key === "ArrowRight" ? 1 : -1);
        }}>
        {tabs.map((tab) => {
          const selected = open && active === tab;
          return (
            <button key={tab} type="button" role="tab" id={`rail-tab-${tab}`}
              aria-selected={selected} aria-controls="assistant-rail-panel"
              tabIndex={active === tab ? 0 : -1}
              className={`editor-action ${selected ? "is-active" : ""}`}
              onClick={() => onSelect(tab)}>{toolLabel(tab)}</button>
          );
        })}
      </div>
    </div>
  );
}
