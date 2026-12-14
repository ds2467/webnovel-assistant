/**
 * Single source of truth for optional workbench entries.
 * 1.2 opens the extended tools one capability at a time; every switch stays false
 * until that capability passes real-workbench acceptance.
 */

/**
 * 工具子项定义：`[key, 中文名, 说明, 宿主]`。
 * 顺序即页签顺序，文案即入口文案；宿主决定它落在右栏助手槽还是「数据与回看」弹窗。
 */
export const TOOL_TABS = [
  ["materials", "素材", "创作资料与全文检索", "rail"],
  ["summaries", "摘要", "章节摘要回看", "dialog"],
  ["foreshadows", "伏笔", "埋点与回收台账", "dialog"],
  ["consistency", "检查", "只报不判的一致性", "dialog"],
  ["comparison", "对比", "两版差异比较", "dialog"],
] as const;

export type ToolKey = typeof TOOL_TABS[number][0];
export type ToolHost = typeof TOOL_TABS[number][3];

export const RELEASE_SCOPE = {
  bible: true,
  outline: true,
  tools: {
    materials: true,
    summaries: true,
    foreshadows: true,
    // 一致性检查仍关闭：四类输入不齐时只会输出噪音，规划 1.3 T2-4 明确本期不开。
    consistency: false,
    comparison: true,
  },
  snapshots: true,
  backups: true,
} as const;

/** 已放开的工具子项，顺序与 TOOL_TABS 一致；全关时为空数组。 */
export const ENABLED_TOOLS: readonly ToolKey[] = TOOL_TABS
  .filter(([key]) => Boolean(RELEASE_SCOPE.tools[key]))
  .map(([key]) => key);

/** 任一子项放开即为 true。 */
export const TOOLS_VISIBLE = ENABLED_TOOLS.length > 0;

/** 落在右栏助手槽的子项：写作时顺手能查，不遮正文。 */
export const RAIL_TOOLS: readonly ToolKey[] = ENABLED_TOOLS.filter((key) => hostOf(key) === "rail");

/** 落在「数据与回看」弹窗的子项：低频回看，允许占用整屏。 */
export const DIALOG_TOOLS: readonly ToolKey[] = ENABLED_TOOLS.filter((key) => hostOf(key) === "dialog");

/** 仅当弹窗内有子项时才出现「数据与回看」入口。 */
export const DIALOG_VISIBLE = DIALOG_TOOLS.length > 0;

export function toolLabel(key: ToolKey): string {
  return TOOL_TABS.find(([value]) => value === key)?.[1] ?? key;
}

function hostOf(key: ToolKey): ToolHost {
  return TOOL_TABS.find(([value]) => value === key)?.[3] ?? "dialog";
}
