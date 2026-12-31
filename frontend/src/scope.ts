/**
 * Single source of truth for optional workbench entries.
 * 1.2 opens the extended tools one capability at a time; every switch stays false
 * until that capability passes real-workbench acceptance.
 */

/**
 * 工具子项定义：`[key, 中文名, 说明, 宿主]`。
 * 顺序即入口顺序，文案即入口文案；宿主决定它的工作面落在右栏助手槽
 * （入口为编辑区顶部 AI 动作条的药丸按钮）还是「复盘与质检」弹窗。
 *
 * P0-3 四组重划：
 * - A 写作中（右栏助手槽）：检索、续写、审查、去味、AI 草稿（选区改写由选区工具条触发）
 * - B 复盘与质检（项目级弹窗）：摘要、伏笔、记忆、一致性、对比、审稿、章节体检、风格档案
 * - C 项目与文件（「项目」菜单）：候选与快照、恢复接管、冲突与留档、导出作品、备份与恢复、云端同步
 * - D 策划（左栏）：备忘录、作品设定、大纲与章卡、世界涌现
 */
export const TOOL_TABS = [
  // A 写作中：入口在编辑区顶部动作条，工作面在右栏展开，打字不弹窗。
  ["materials", "检索", "创作资料与全文检索", "rail"],
  ["continue", "续写", "带正文结尾节选生成续写候选", "rail"],
  ["review", "审查", "AI 对照设定只报可疑点", "rail"],
  // 去味（整章去 AI 腔改写，只存候选、采纳替换、可回滚）。
  ["deflavor", "去味", "整章去 AI 腔改写并产出候选", "rail"],
  // AI 草稿：与「检索」并存于右栏助手槽，打字不弹窗、草稿不遮正文。
  ["draft", "AI 草稿", "上下文预览与候选草稿", "rail"],
  // B 复盘与质检：项目级回看与自检，允许占用整屏。
  ["summaries", "摘要", "章节摘要回看", "dialog"],
  ["foreshadows", "伏笔", "埋点与回收台账", "dialog"],
  // 2.x 长篇记忆：保存/采纳后抽取人物状态、关系与伏笔变化，确认入典与混合召回。
  ["memory", "记忆", "自动抽取与确认入典", "dialog"],
  // 一致性检查已补数据就绪度门禁：四类输入不全时只提示“依据不足”，不出报告。
  ["consistency", "一致性", "只报不判的一致性", "dialog"],
  ["comparison", "对比", "两版差异比较", "dialog"],
  ["reviewnotes", "审稿", "协作审稿批注与审稿包", "dialog"],
  // B4 章节体检：按方法论量化规则给出 warn/fail 自检报告，只读不改正文。
  ["checkup", "章节体检", "风格量化 warn/fail 自检", "dialog"],
  // A10 风格档案为纯本地确定性能力，不调用模型；样本不足时只作中性提示。
  ["style", "风格档案", "禁用词·句式·样本", "dialog"],
] as const;

export type ToolKey = typeof TOOL_TABS[number][0];
export type ToolHost = typeof TOOL_TABS[number][3];

export const RELEASE_SCOPE = {
  bible: true,
  outline: true,
  tools: {
    // A 写作中
    materials: true,
    // 2.0 AI 续写：携带正文结尾节选，逐次确认发送；只产候选，采纳需追加到末尾。
    continue: true,
    // 2.0 AI 审查：只返回可疑点与引用条目，不改写正文、不落盘。
    review: true,
    // 2.0 AI 去味：整章改写只进候选（替换正文需采纳），采纳后可回滚。
    deflavor: true,
    // 2.0 A11 候选草稿：需先配置本机密钥，且每次生成都要显式确认发送上下文。
    draft: true,
    // B 复盘与质检
    summaries: true,
    foreshadows: true,
    // 长篇记忆 2.0：抽取结果先入待确认账本，确认入典才写设定圣经/伏笔台账。
    memory: true,
    consistency: true,
    comparison: true,
    reviewnotes: true,
    // B4 章节体检：本地确定性规则（不调用模型），只作自检提示，不阻止保存与发布。
    checkup: true,
    style: true,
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

/** A 组：落在右栏助手槽的子项。写作时顺手能查，不遮正文。 */
export const RAIL_TOOLS: readonly ToolKey[] = ENABLED_TOOLS.filter((key) => hostOf(key) === "rail");

/** B 组：落在「复盘与质检」弹窗的子项。项目级回看，允许占用整屏。 */
export const DIALOG_TOOLS: readonly ToolKey[] = ENABLED_TOOLS.filter((key) => hostOf(key) === "dialog");

/** 仅当弹窗内有子项时才出现「复盘与质检」入口。 */
export const DIALOG_VISIBLE = DIALOG_TOOLS.length > 0;

export function toolLabel(key: ToolKey): string {
  return TOOL_TABS.find(([value]) => value === key)?.[1] ?? key;
}

/** 工具说明（入口提示与菜单副标题共用）。 */
export function toolDetail(key: ToolKey): string {
  return TOOL_TABS.find(([value]) => value === key)?.[2] ?? "";
}

function hostOf(key: ToolKey): ToolHost {
  return TOOL_TABS.find(([value]) => value === key)?.[3] ?? "dialog";
}
