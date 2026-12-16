import { Icon, type IconName } from "./Icon";

/** 工作室四个功能分层：作品（作品与草稿 / TXT 导入）、创意、提示词、知识卡。 */
export type StudioModule = "works" | "ideas" | "prompts" | "cards";

export const STUDIO_MODULES: readonly {
  key: StudioModule; label: string; icon: IconName; hint: string;
}[] = [
  { key: "works", label: "作品", icon: "book", hint: "管理作品与草稿 · 导入 TXT" },
  { key: "ideas", label: "创意", icon: "bulb", hint: "大纲 · 细纲 · 脑洞 · 圣经" },
  { key: "prompts", label: "提示词", icon: "spark", hint: "我自己总结的提示词" },
  { key: "cards", label: "知识卡", icon: "cards", hint: "写作技巧小知识库" },
];

interface ModuleNavProps {
  active: StudioModule;
  onChange: (module: StudioModule) => void;
}

/** 全站左侧模块导航：把入口按功能分层，不再把所有按钮堆进写作页。 */
export function ModuleNav({ active, onChange }: ModuleNavProps) {
  return (
    <nav className="module-nav" aria-label="功能模块">
      {STUDIO_MODULES.map((item) => (
        <button key={item.key} type="button" title={item.hint}
          className={`module-nav-item ${active === item.key ? "is-active" : ""}`}
          aria-current={active === item.key ? "page" : undefined}
          onClick={() => onChange(item.key)}>
          <Icon name={item.icon} /><span>{item.label}</span>
        </button>
      ))}
      <span className="module-nav-note">本地 · 离线</span>
    </nav>
  );
}
