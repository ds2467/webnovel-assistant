import { useState } from "react";
import { NAV_COLLAPSED_KEY, readPreference, writePreference } from "../lib/preferences";
import { Icon, type IconName } from "./Icon";

/** 工作室功能分层：作品、创意、拆书（app 级只读参考）、技能、知识卡、模型设置。 */
export type StudioModule = "works" | "ideas" | "analysis" | "prompts" | "cards" | "settings";

export const STUDIO_MODULES: readonly {
  key: StudioModule; label: string; icon: IconName; hint: string;
}[] = [
  { key: "works", label: "作品", icon: "book", hint: "写作台与管理作品 · 导入 TXT / Markdown / DOCX" },
  { key: "ideas", label: "创意", icon: "bulb", hint: "大纲 · 细纲 · 开篇 · 脑洞 · 起名" },
  { key: "analysis", label: "拆书", icon: "analysis", hint: "导入参考 TXT · AI 拆解报告" },
  { key: "prompts", label: "技能", icon: "spark", hint: "我的技能 · 模板与插件包" },
  { key: "cards", label: "知识卡", icon: "cards", hint: "写作技巧小知识库" },
  { key: "settings", label: "模型设置", icon: "settings", hint: "选择模型通道 · 配置接口与密钥" },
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
  /**
   * 工作台（写作台）内常驻的收起态导航：始终为 56px 图标窄条、不显示展开开关，
   * 也不再随用户的展开偏好变化，保证写作时空间位置恒定、不与正文抢宽度。
   */
  compact?: boolean;
}

/** 全站左侧模块导航：把入口按功能分层，不再把所有按钮堆进写作页；可折叠成图标窄条。 */
export function ModuleNav({ active, onChange, compact = false }: ModuleNavProps) {
  const [collapsed, setCollapsed] = useState(readInitialCollapsed);
  const isCollapsed = compact || collapsed;

  const toggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    writePreference(NAV_COLLAPSED_KEY, next ? "1" : "0");
  };

  const toggleLabel = collapsed ? "展开侧边栏" : "收起侧边栏";

  return (
    <nav className={`module-nav ${isCollapsed ? "is-collapsed" : ""} ${compact ? "is-compact" : ""}`}
      aria-label="功能模块" data-compact={compact ? "true" : undefined}>
      {!compact && (
        <button type="button" className="module-nav-toggle" onClick={toggle}
          aria-label={toggleLabel} aria-expanded={!collapsed} title={toggleLabel}>
          <Icon name="chevron" className={`module-nav-chevron ${collapsed ? "" : "is-expanded"}`} />
        </button>
      )}
      {STUDIO_MODULES.map((item) => {
        const current = active === item.key;
        const compactHint = item.key === "works" && compact ? "作品 · 写作台" : `${item.label} · ${item.hint}`;
        return (
          <button key={item.key} type="button" aria-label={item.label}
            title={isCollapsed ? compactHint : item.hint}
            className={`module-nav-item ${current ? "is-active" : ""}`}
            aria-current={current ? "page" : undefined}
            onClick={() => onChange(item.key)}>
            <Icon name={item.icon} /><span>{item.label}</span>
          </button>
        );
      })}
      <span className="module-nav-note">本地 · 离线</span>
    </nav>
  );
}
