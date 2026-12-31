import { useEffect, useRef, useState } from "react";
import { RELEASE_SCOPE } from "../scope";
import type { BibleView } from "./BiblePanel";
import { Icon } from "./Icon";

const BIBLE_MENU: { view: BibleView; label: string; detail: string }[] = [
  { view: "all", label: "作品设定总览", detail: "圣经单源" },
  { view: "characters", label: "角色库", detail: "人物档案" },
  { view: "glossary", label: "词条库", detail: "世界观与专有名词" },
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
  /** P1-4：当前停靠在资料槽的策划对象（null 表示章节模式）。 */
  activeTool?: "memo" | "bible" | "outline" | "emergence" | null;
}

const MEMO_PREVIEW_LIMIT = 14;

/**
 * P0-4 D 组「策划」入口：左栏顶部 2×2 紧凑图标条（总高约 80–96px）。
 * 只显示图标 + 名称，说明与「角色库 / 词条库 / 世界设定」收进悬停提示与下拉；
 * 备忘录保留一行预览（最多 14 字）。章节列表紧跟其下，首屏能多看几章。
 */
export function WorkbenchToolsPanel({
  onOpenMemo, onOpenBible, onOpenOutline, onOpenEmergence, memoPreview = "",
  activeTool = null,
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
  const preview = memoPreview.length > MEMO_PREVIEW_LIMIT
    ? `${memoPreview.slice(0, MEMO_PREVIEW_LIMIT)}…`
    : memoPreview;

  return (
    <section className="workbench-tools" aria-label="作品功能模块">
      <button type="button" className="workbench-tool-tile memo-tool" onClick={onOpenMemo}
        aria-pressed={activeTool === "memo"}
        title={memoPreview ? `备忘录 · ${memoPreview}` : "备忘录 · 写作提醒与伏笔"}>
        <span className="workbench-tool-line"><Icon name="edit" /><span className="workbench-tool-name">备忘录</span></span>
        {preview && <small className="workbench-tool-preview">{preview}</small>}
      </button>
      {RELEASE_SCOPE.bible && (
        <div className="tool-dropdown" ref={rootRef}>
          <button type="button" className="workbench-tool-tile"
            aria-haspopup="menu" aria-expanded={menuOpen} aria-pressed={activeTool === "bible"}
            title="作品设定 · 角色库 / 词条库 / 世界设定"
            onClick={() => setMenuOpen((value) => !value)}>
            <span className="workbench-tool-line">
              <Icon name="book" /><span className="workbench-tool-name">作品设定</span>
            </span>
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
        <button type="button" className="workbench-tool-tile" onClick={onOpenOutline}
          aria-pressed={activeTool === "outline"}
          title="大纲与章卡 · 分卷、章节与细纲">
          <span className="workbench-tool-line"><Icon name="panel" /><span className="workbench-tool-name">大纲与章卡</span></span>
        </button>
      )}
      <button type="button" className="workbench-tool-tile" onClick={onOpenEmergence}
        aria-pressed={activeTool === "emergence"}
        title="世界涌现 · 角色出手 · 碰撞 · 账本">
        <span className="workbench-tool-line"><Icon name="spark" /><span className="workbench-tool-name">世界涌现</span></span>
      </button>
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
 * 作品页左侧栏收起态：与一级导航同宽的图标窄条，保留章节列表与策划入口。
 * 低频工具在编辑区顶部「项目」与顶栏「⋯」菜单里，不占用左侧栏。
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
