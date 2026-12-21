import { useEffect, useRef, useState } from "react";
import { RELEASE_SCOPE } from "../scope";
import type { BibleView } from "./BiblePanel";
import { Icon, type IconName } from "./Icon";

const BIBLE_MENU: { view: BibleView; label: string; detail: string; icon: IconName }[] = [
  { view: "all", label: "作品设定总览", detail: "圣经单源", icon: "book" },
  { view: "characters", label: "角色库", detail: "人物档案", icon: "book" },
  { view: "glossary", label: "词条库", detail: "世界观与专有名词", icon: "panel" },
];

const SETTING_MENU: { view: BibleView; label: string }[] = [
  { view: "worldview", label: "世界观" },
  { view: "storyline", label: "故事线" },
  { view: "ending", label: "结局" },
  { view: "relationship", label: "关系" },
  { view: "timeline", label: "时间线" },
  { view: "rule", label: "铁律" },
];

interface WorkbenchToolsPanelProps {
  onOpenMemo: () => void;
  onOpenBible: (view?: BibleView) => void;
  onOpenOutline: () => void;
  onOpenEmergence: () => void;
  memoPreview?: string;
}

/**
 * 作品页左侧栏顶部的核心策划入口：备忘录、作品设定（下拉收纳角色库/词条库/世界设定）
 * 与大纲与章卡，章节列表紧跟在它们下方；其余低频工具收进编辑区顶部的「更多功能」下拉框。
 */
export function WorkbenchToolsPanel({
  onOpenMemo, onOpenBible, onOpenOutline, onOpenEmergence, memoPreview = "",
}: WorkbenchToolsPanelProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setMenuOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [menuOpen]);

  const pick = (view: BibleView) => {
    setMenuOpen(false);
    onOpenBible(view);
  };

  return (
    <section className="workbench-tools" aria-label="作品功能模块">
      <button type="button" className="future-action is-active workbench-tool-button memo-tool"
        onClick={onOpenMemo}>
        <Icon name="edit" />
        <span>备忘录<small>{memoPreview ? memoPreview.slice(0, 18) : "写作提醒与伏笔"}</small></span>
        <em>点击查看</em>
      </button>
      {RELEASE_SCOPE.bible && (
        <div className="tool-dropdown" ref={rootRef}>
          <button type="button" className="future-action is-active workbench-tool-button"
            aria-haspopup="menu" aria-expanded={menuOpen}
            onClick={() => setMenuOpen((value) => !value)}>
            <Icon name="book" />
            <span>作品设定<small>角色库 · 词条库 · 世界设定</small></span>
            <em>{menuOpen ? "收起 ▴" : "展开 ▾"}</em>
          </button>
          {menuOpen && (
            <div className="tool-dropdown-popover" role="menu" aria-label="作品设定下拉菜单">
              <p className="tool-dropdown-heading">资料库</p>
              {BIBLE_MENU.map((item) => (
                <button key={item.view} type="button" role="menuitem" className="tool-dropdown-item"
                  onClick={() => pick(item.view)}>
                  <strong>{item.label}</strong><small>{item.detail}</small>
                </button>
              ))}
              <p className="tool-dropdown-heading">世界设定</p>
              <div className="tool-dropdown-grid">
                {SETTING_MENU.map((item) => (
                  <button key={item.view} type="button" role="menuitem" className="tool-dropdown-chip"
                    onClick={() => pick(item.view)}>
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
      {RELEASE_SCOPE.outline && (
        <ActiveAction icon="panel" label="大纲与章卡" detail="结构规划" onClick={onOpenOutline} />
      )}
      <ActiveAction icon="spark" label="世界涌现" detail="角色出手 · 碰撞 · 账本"
        onClick={onOpenEmergence} />
    </section>
  );
}

interface WorkbenchLeftRailProps {
  onExpand: () => void;
  onOpenChapters: () => void;
  onOpenMemo: () => void;
  onOpenBible: () => void;
  onOpenOutline: () => void;
  onOpenEmergence: () => void;
}

/**
 * 作品页左侧栏收起态：与一级导航同宽的图标窄条，保留章节列表与核心入口。
 * 低频工具在编辑区顶部的「更多功能」下拉框中，不占用左侧栏。
 */
export function WorkbenchLeftRail(props: WorkbenchLeftRailProps) {
  return (
    <nav className="workbench-rail" aria-label="作品页侧边栏">
      <button type="button" className="workbench-rail-toggle" onClick={props.onExpand}
        aria-label="展开侧边栏" aria-expanded="false" title="展开侧边栏">
        <Icon name="chevron" />
      </button>
      <button type="button" className="workbench-rail-item" onClick={props.onOpenChapters}
        aria-label="章节列表" title="章节列表 · 展开查看章节">
        <Icon name="book" /><span>章节</span>
      </button>
      <span className="workbench-rail-sep" aria-hidden="true" />
      <button type="button" className="workbench-rail-item" onClick={props.onOpenMemo}
        aria-label="备忘录" title="备忘录 · 写作提醒与伏笔">
        <Icon name="edit" /><span>备忘录</span>
      </button>
      {RELEASE_SCOPE.bible && (
        <button type="button" className="workbench-rail-item" onClick={props.onOpenBible}
          aria-label="作品设定" title="作品设定 · 角色库 / 词条库">
          <Icon name="book" /><span>作品设定</span>
        </button>
      )}
      {RELEASE_SCOPE.outline && (
        <button type="button" className="workbench-rail-item" onClick={props.onOpenOutline}
          aria-label="大纲与章卡" title="大纲与章卡 · 结构规划">
          <Icon name="panel" /><span>大纲与章卡</span>
        </button>
      )}
      <button type="button" className="workbench-rail-item" onClick={props.onOpenEmergence}
        aria-label="世界涌现" title="世界涌现 · 角色出手与账本">
        <Icon name="spark" /><span>世界涌现</span>
      </button>
    </nav>
  );
}

/** An enabled future-style action that opens a workflow dialog. */
function ActiveAction({ icon, label, detail, onClick }: {
  icon: IconName; label: string; detail?: string; onClick: () => void;
}) {
  return <button type="button" className="future-action is-active" onClick={onClick}>
    <Icon name={icon} /><span>{label}{detail && <small>{detail}</small>}</span><em>点击操作</em></button>;
}