/**
 * Single source of truth for optional workbench entries.
 * 1.2 opens the extended tools one capability at a time; every switch stays false
 * until that capability passes real-workbench acceptance.
 */

/** 工具子页签的唯一定义：顺序即页签顺序，文案即入口文案。 */
export const TOOL_TABS = [
  ["materials", "素材", "创作资料与全文检索"],
  ["summaries", "摘要", "章节摘要回看"],
  ["foreshadows", "伏笔", "埋点与回收台账"],
  ["consistency", "检查", "只报不判的一致性"],
  ["comparison", "对比", "两版差异比较"],
] as const;

export type ToolKey = typeof TOOL_TABS[number][0];

export const RELEASE_SCOPE = {
  bible: false,
  outline: false,
  tools: {
    materials: false,
    summaries: false,
    foreshadows: false,
    consistency: false,
    comparison: false,
  },
  snapshots: true,
  backups: true,
} as const;

/** 已放开的工具子项，顺序与 TOOL_TABS 一致；全关时为空数组。 */
export const ENABLED_TOOLS: readonly ToolKey[] = TOOL_TABS
  .filter(([key]) => Boolean(RELEASE_SCOPE.tools[key]))
  .map(([key]) => key);

/** 任一子项放开才出现「数据与回看」入口，否则入口不显示。 */
export const TOOLS_VISIBLE = ENABLED_TOOLS.length > 0;

export function toolLabel(key: ToolKey): string {
  return TOOL_TABS.find(([value]) => value === key)?.[1] ?? key;
}
