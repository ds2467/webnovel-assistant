import { useState, type ReactNode } from "react";
import { NAV_COLLAPSED_KEY, readPreference, writePreference } from "../lib/preferences";
import { Icon, type IconName } from "./Icon";

/** 工作室功能分层：作品、创意、拆书（app 级只读参考）、提示词、知识卡。 */
export type StudioModule = "works" | "ideas" | "analysis" | "prompts" | "cards";

export const STUDIO_MODULES: readonly {
  key: StudioModule; label: string; icon: IconName; hint: string;
}[] = [
  { key: "works", label: "作品", icon: "book", hint: "管理作品与草稿 · 导入 TXT / Markdown / DOCX" },
  { key: "ideas", label: "创意", icon: "bulb", hint: "大纲 · 细纲 · 开篇 · 脑洞 · 起名" },
  { key: "analysis", label: "拆书", icon: "analysis", hint: "导入参考 TXT · AI 拆解报告" },
  { key: "prompts", label: "提示词", icon: "spark", hint: "我自己总结的提示词" },
  { key: "cards", label: "知识卡", icon: "cards", hint: "写作技巧小知识库" },
];

/** 用户手动选择过的折叠状态；未选择时小屏（≤1100px）默认收起。 */
const NARROW_QUERY = "(max-width: 1100px)";

function readInitialCollapsed(): boolean {
  const stored = readPreference(NAV_COLLAPSED_KEY);
  if (stored === "1") return true;
  if (stored === "0") return false;
  return typeof window.matchMedia === "function" && window.matchMedia(NARROW_QUERY).matches;
}

interface ModuleNavProps {
  active: StudioModule;
  onChange: (module: StudioModule) => void;
  accountMenu?: ReactNode;
}

/** 全站左侧模块导航：把入口按功能分层，不再把所有按钮堆进写作页；可折叠成图标窄条。 */
export function ModuleNav({ active, onChange, accountMenu }: ModuleNavProps) {
  const [collapsed, setCollapsed] = useState(readInitialCollapsed);

  const toggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    writePreference(NAV_COLLAPSED_KEY, next ? "1" : "0");
  };

  const toggleLabel = collapsed ? "展开侧边栏" : "收起侧边栏";

  return (
    <nav className={`module-nav ${collapsed ? "is-collapsed" : ""}`} aria-label="功能模块">
      <button type="button" className="module-nav-toggle" onClick={toggle}
        aria-label={toggleLabel} aria-expanded={!collapsed} title={toggleLabel}>
        <Icon name="chevron" className={`module-nav-chevron ${collapsed ? "" : "is-expanded"}`} />
      </button>
      {STUDIO_MODULES.map((item) => (
        <button key={item.key} type="button" aria-label={item.label}
          title={collapsed ? `${item.label} · ${item.hint}` : item.hint}
          className={`module-nav-item ${active === item.key ? "is-active" : ""}`}
          aria-current={active === item.key ? "page" : undefined}
          onClick={() => onChange(item.key)}>
          <Icon name={item.icon} /><span>{item.label}</span>
        </button>
      ))}
      {accountMenu}
      <span className="module-nav-note">本地 · 离线</span>
    </nav>
  );
}
